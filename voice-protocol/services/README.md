# Worker services

There is no code in this directory, and that is deliberate.

Every worker role — media, transcription, diarization, analysis, maintenance —
runs the same `app` package that backs the API. They share the SQLAlchemy
models, the storage client, the pipeline state machine and the error types. If
each role owned a source tree, a change to `ProcessingJob` would have to be
applied in five places, and the five copies would drift.

What separates the roles is **runtime**, not source:

| Role | Queue | Task module | Image | Where it runs |
| --- | --- | --- | --- | --- |
| `media` | `media` | `app.workers.tasks.media` | `voice-protocol/api` | CPU, needs ffmpeg and scratch disk |
| `transcription` | `transcription_cpu` / `transcription_gpu` | `app.workers.tasks.transcription` | `voice-protocol/worker-ai` | GPU node group |
| `diarization` | `diarization_cpu` / `diarization_gpu` | `app.workers.tasks.diarization` | `voice-protocol/worker-ai` | GPU node group |
| `analysis` | `analysis` | `app.workers.tasks.analysis` | `voice-protocol/api` | CPU, network bound |
| `maintenance` | `maintenance` | `app.workers.tasks.maintenance` | `voice-protocol/api` | CPU, one replica |
| `beat` | — | — | `voice-protocol/api` | CPU, exactly one replica |

`WORKER_ROLE` selects the row.
[`infrastructure/docker/entrypoint-worker.sh`](../infrastructure/docker/entrypoint-worker.sh)
turns it into the right `celery worker --queues ... --include ...` invocation,
including the pool choice (`solo` for the GPU roles, so a loaded model is not
duplicated per child process).

Two images, not one, because the split that matters is dependencies: the AI
roles need torch, faster-whisper and pyannote, and the rest must never pull
them. An API pod that imported torch would take minutes to start and gigabytes
of memory to do nothing with it.

## Running one locally

```bash
make worker ROLE=analysis          # host, uses apps/api/.venv
docker compose up worker-analysis  # container
```

## Adding a role

1. Add the task module under `apps/api/app/workers/tasks/`.
2. Register its task name and queue in `app/workers/celery_app.py`.
3. Add a `case` to `entrypoint-worker.sh`.
4. Add a Compose service and a Kubernetes Deployment.

No new package, no new image, unless the role brings new heavyweight
dependencies with it.
