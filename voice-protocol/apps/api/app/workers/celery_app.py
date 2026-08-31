"""Celery application shared by every worker role.

Task *names* are stable strings so the API can enqueue work without importing
worker modules (and therefore without importing torch, whisper or pyannote).
"""

from __future__ import annotations

from celery import Celery
from kombu import Queue

from app.core.config import settings
from app.core.logging import configure_logging

TASK_PREPROCESS = "media.preprocess"
TASK_TRANSCRIBE = "transcription.run"
TASK_DIARIZE = "diarization.run"
TASK_ALIGN = "alignment.run"
TASK_ANALYZE = "analysis.run"
TASK_RETENTION_SWEEP = "maintenance.retention_sweep"
TASK_QUEUE_DEPTH = "maintenance.queue_depth"

TASK_QUEUES: dict[str, str] = {
    TASK_PREPROCESS: settings.queue_media,
    TASK_TRANSCRIBE: settings.queue_transcription,
    TASK_DIARIZE: settings.queue_diarization,
    TASK_ALIGN: settings.queue_media,
    TASK_ANALYZE: settings.queue_analysis,
    TASK_RETENTION_SWEEP: settings.queue_maintenance,
    TASK_QUEUE_DEPTH: settings.queue_maintenance,
}

ALL_QUEUES = sorted(set(TASK_QUEUES.values()) | {"transcription_gpu", "diarization_gpu"})

celery_app = Celery("voice_protocol", broker=settings.broker_url, backend=settings.result_backend)
celery_app.conf.update(
    task_default_queue=settings.queue_media,
    task_queues=tuple(Queue(name) for name in ALL_QUEUES),
    task_routes={name: {"queue": queue} for name, queue in TASK_QUEUES.items()},
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_track_started=True,
    task_always_eager=settings.task_always_eager,
    task_eager_propagates=settings.task_always_eager,
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=None,  # AI models stay loaded for the process life
    broker_connection_retry_on_startup=True,
    result_expires=60 * 60 * 24,
    timezone="UTC",
    beat_schedule={
        "retention-sweep": {
            "task": TASK_RETENTION_SWEEP,
            "schedule": float(settings.retention_sweep_interval_seconds),
        },
        "queue-depth": {"task": TASK_QUEUE_DEPTH, "schedule": 30.0},
    },
)

# Worker roles import their own task modules via ``--include``/autodiscovery; the
# media role also owns alignment because it is cheap and CPU bound.
celery_app.autodiscover_tasks(["app.workers"], related_name="tasks", force=False)

configure_logging()


def enqueue(task_name: str, *args: object, **kwargs: object) -> str | None:
    """Send a task to its configured queue and return the Celery task id."""
    queue = TASK_QUEUES.get(task_name, settings.queue_media)
    result = celery_app.send_task(task_name, args=list(args), kwargs=kwargs, queue=queue)
    return getattr(result, "id", None)
