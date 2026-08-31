#!/usr/bin/env bash
# Celery worker entrypoint, shared by every worker role.
#
# WORKER_ROLE selects which task modules are imported and which queues are
# consumed. Roles are separate so a GPU node never imports the analysis stack
# and an API-tier CPU node never imports torch.
#
#   media          media + alignment (ffmpeg bound, CPU)
#   transcription  faster-whisper (GPU or CPU)
#   diarization    pyannote.audio (GPU or CPU)
#   analysis       LLM calls (network bound, CPU)
#   maintenance    retention sweeps and queue-depth gauges
#   beat           periodic task scheduler (exactly one replica)
#   all            everything in one process; local development only
set -euo pipefail

ROLE="${WORKER_ROLE:-all}"
CONCURRENCY="${WORKER_CONCURRENCY:-}"
LOGLEVEL="$(echo "${WORKER_LOGLEVEL:-${LOG_LEVEL:-info}}" | tr '[:upper:]' '[:lower:]')"

# Queue names are configurable so transcription/diarization can be pinned to
# GPU-only queues without rebuilding the image.
Q_MEDIA="${QUEUE_MEDIA:-media}"
Q_TRANSCRIPTION="${QUEUE_TRANSCRIPTION:-transcription_cpu}"
Q_DIARIZATION="${QUEUE_DIARIZATION:-diarization_cpu}"
Q_ANALYSIS="${QUEUE_ANALYSIS:-analysis}"
Q_MAINTENANCE="${QUEUE_MAINTENANCE:-maintenance}"

case "${ROLE}" in
  media)
    QUEUES="${Q_MEDIA}"
    INCLUDE="app.workers.tasks.media"
    : "${CONCURRENCY:=2}"
    ;;
  transcription)
    QUEUES="${Q_TRANSCRIPTION}"
    INCLUDE="app.workers.tasks.transcription"
    # One model per process: a second concurrent task would double VRAM.
    : "${CONCURRENCY:=1}"
    ;;
  diarization)
    QUEUES="${Q_DIARIZATION}"
    INCLUDE="app.workers.tasks.diarization"
    : "${CONCURRENCY:=1}"
    ;;
  analysis)
    QUEUES="${Q_ANALYSIS}"
    INCLUDE="app.workers.tasks.analysis"
    : "${CONCURRENCY:=4}"
    ;;
  maintenance)
    QUEUES="${Q_MAINTENANCE}"
    INCLUDE="app.workers.tasks.maintenance"
    : "${CONCURRENCY:=1}"
    ;;
  all)
    QUEUES="${Q_MEDIA},${Q_TRANSCRIPTION},${Q_DIARIZATION},${Q_ANALYSIS},${Q_MAINTENANCE}"
    INCLUDE="app.workers.tasks.media,app.workers.tasks.transcription,app.workers.tasks.diarization,app.workers.tasks.analysis,app.workers.tasks.maintenance"
    : "${CONCURRENCY:=2}"
    ;;
  beat)
    # The schedule DB goes to /tmp because the image root filesystem is
    # read-only in Kubernetes.
    echo "[entrypoint] starting celery beat"
    exec celery -A app.workers.celery_app:celery_app beat \
      --loglevel "${LOGLEVEL}" \
      --schedule "${BEAT_SCHEDULE_PATH:-/tmp/celerybeat-schedule}"
    ;;
  *)
    echo "[entrypoint] unknown WORKER_ROLE '${ROLE}'" >&2
    exit 64
    ;;
esac

# Solo pool keeps CUDA contexts and loaded models in the parent process; prefork
# would reload the model in every child.
POOL="${WORKER_POOL:-prefork}"
if [[ "${ROLE}" == "transcription" || "${ROLE}" == "diarization" ]]; then
  POOL="${WORKER_POOL:-solo}"
fi

EXTRA_ARGS=()
if [[ "${POOL}" != "solo" ]]; then
  EXTRA_ARGS+=(--concurrency "${CONCURRENCY}")
fi
if [[ -n "${WORKER_MAX_TASKS_PER_CHILD:-}" ]]; then
  EXTRA_ARGS+=(--max-tasks-per-child "${WORKER_MAX_TASKS_PER_CHILD}")
fi

echo "[entrypoint] role=${ROLE} pool=${POOL} queues=${QUEUES}"
exec celery -A app.workers.celery_app:celery_app worker \
  --hostname "${ROLE}@%h" \
  --queues "${QUEUES}" \
  --pool "${POOL}" \
  --loglevel "${LOGLEVEL}" \
  --include "${INCLUDE}" \
  "${EXTRA_ARGS[@]}"
