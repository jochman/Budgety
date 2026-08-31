# Voice Protocol

Upload a meeting recording. Get back a transcript with the speakers separated,
rename `SPEAKER_00` to `Alex`, and receive a protocol, a summary, decisions,
risks, open questions and action items — each one linked to the moment in the
audio it came from.

Renaming a speaker never re-runs transcription or diarization. It regenerates
only what actually depends on the name.

---

## Contents

- [What it does](#what-it-does)
- [Quick start](#quick-start)
- [How it fits together](#how-it-fits-together)
- [The processing pipeline](#the-processing-pipeline)
- [Repository layout](#repository-layout)
- [Configuration](#configuration)
- [Running without Docker](#running-without-docker)
- [Testing](#testing)
- [Documentation](#documentation)

---

## What it does

**Ingest.** Drag in an audio or video file, or record straight from the
browser. The file goes directly from the browser to object storage through a
presigned URL — it never passes through the API, so a three-hour recording does
not tie up a web worker.

**Understand.** FFmpeg normalizes the media to 16 kHz mono,
[faster-whisper](https://github.com/SYSTRAN/faster-whisper) transcribes it with
word-level timestamps, [pyannote.audio](https://github.com/pyannote/pyannote-audio)
works out who spoke when, and an alignment pass matches the two on temporal
overlap.

**Name.** Every speaker gets a 5–15 second voice sample cut from a stretch
where they were speaking alone. Play it, type the person's name, save. The
transcript, the participant list and the analysis update; the transcript itself
is untouched, because the words did not change.

**Analyse.** An LLM produces a structured protocol against a template
(general, engineering, project management, customer). Long meetings are
summarised hierarchically — map over chunks, then reduce — so a four-hour
recording still fits a modest context window. Every decision, risk, question
and action item carries the transcript segment it was derived from, and
clicking it seeks the audio player to that second.

**Keep or forget.** Retention is a per-workspace setting: keep everything,
delete the recording after N days, or delete everything after N days. A
background sweep enforces it. Users can export a meeting as Markdown, JSON,
DOCX or PDF at any time.

## Quick start

Requirements: Docker with Compose v2, and roughly 10 GB of free disk if you run
the AI workers locally.

```bash
git clone <this repository>
cd voice-protocol

make setup     # writes .env with freshly generated secrets
make dev       # postgres, redis, minio, api, cpu workers, web
make seed      # creates dev@voice-protocol.local / devpassword123
```

Then open <http://localhost:3000>.

At this point everything works except transcription and diarization, because
those workers are not running yet. To start them:

```bash
# Accept the model terms at huggingface.co/pyannote/speaker-diarization-community-1
# then put the token in .env:
#   HF_TOKEN=hf_...
make dev-ai
```

The first build downloads PyTorch (a few GB) and the first meeting downloads
the Whisper and pyannote weights. `make warm-models` does the download ahead of
time so no user waits for it.

You also need an LLM endpoint for the analysis stage. Anything
OpenAI-compatible works — set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` in
`.env`:

| Provider | `LLM_BASE_URL` |
| --- | --- |
| OpenAI | `https://api.openai.com/v1` |
| Azure OpenAI | `https://<resource>.openai.azure.com/openai/deployments/<deployment>` with `LLM_API_STYLE=azure` |
| LM Studio | `http://host.docker.internal:1234/v1` |
| Ollama | `http://host.docker.internal:11434/v1` |
| vLLM | `http://vllm:8000/v1` |

With a local Whisper model and a local LLM, no audio and no transcript ever
leaves the machine.

Useful commands:

```bash
make help      # every target
make logs SERVICE=worker-transcription
make down      # stop, keep data
make clean     # stop, delete data
```

## How it fits together

```
                    ┌──────────────┐
   browser ────────▶│   Next.js    │  auth, SSR, /api/proxy
      │             │   (web)      │  holds the API token server-side
      │             └──────┬───────┘
      │                    │ bearer token attached here
      │                    ▼
      │             ┌──────────────┐        ┌────────────┐
      │             │   FastAPI    │───────▶│ PostgreSQL │
      │             │    (api)     │        └────────────┘
      │             └──────┬───────┘
      │                    │ enqueue                ┌────────────┐
      │                    ▼                        │   Redis    │
      │             ┌──────────────────────────┐    │  (broker)  │
      │             │  celery queues           │◀──▶└────────────┘
      │             │  media · transcription   │
      │             │  diarization · analysis  │
      │             │  maintenance             │
      │             └──────┬───────────────────┘
      │                    │
      │      ┌─────────────┼─────────────┬──────────────┐
      │      ▼             ▼             ▼              ▼
      │  media worker  transcription  diarization   analysis
      │  (ffmpeg)      (faster-       (pyannote)    (LLM)
      │                 whisper)
      │      │             │             │              │
      │      └─────────────┴──────┬──────┴──────────────┘
      │                           ▼
      └──────────────────▶ ┌────────────┐
        presigned PUT/GET  │ S3 / MinIO │
        (never through     └────────────┘
         the API)
```

Three properties hold this together:

**No AI in an HTTP request.** The API only ever writes a row and pushes a task
name onto a queue. Every model invocation happens in a worker.

**No local state.** Workers keep nothing on their own filesystem beyond the
scratch space a single job needs. All durable state is in PostgreSQL, Redis or
object storage, so any replica can pick up any job and a pod can be killed at
any moment.

**The browser never holds an API token.** Auth.js stores the token inside an
encrypted, HTTP-only session cookie. Client-side code calls
`/api/proxy/<path>`, a Next.js route handler that reads the cookie server-side
and forwards the request. An XSS bug cannot exfiltrate a credential that never
reaches JavaScript.

## The processing pipeline

Five stages, each a separate Celery task with its own queue, its own retry
policy and its own row in `processing_jobs`:

| Stage | Queue | Does | Progress |
| --- | --- | --- | --- |
| `preprocess` | `media` | FFmpeg probe and normalize to 16 kHz mono WAV | 0–10% |
| `transcription` | `transcription_cpu` / `transcription_gpu` | faster-whisper, word-level timestamps | 10–55% |
| `diarization` | `diarization_cpu` / `diarization_gpu` | pyannote speaker turns | 55–80% |
| `alignment` | `media` | Overlap-match words to speakers, cut voice samples | 80–85% |
| `analysis` | `analysis` | LLM protocol, summary, decisions, risks, questions, actions | 85–100% |

Each stage is **idempotent** (re-running it produces the same result rather
than a duplicate), **independently retryable** (`POST /meetings/{id}/retry?stage=diarization`
re-runs diarization against the transcript that already exists) and **records
its own failure** in a way the UI can render: the stage that failed, the error
code, the attempt count, and whether a retry is worth trying.

Two consequences worth calling out:

- **A failed diarization is never silently reported as one speaker.** The
  meeting carries a `diarization_outcome` of `succeeded`, `failed` or
  `not_run`, and the UI distinguishes "this was a monologue" from "we could not
  work out who was speaking".
- **Renaming re-runs only `analysis`.** `PATCH /meetings/{id}/speakers` with
  `reanalyze: true` enqueues the analysis stage alone. Preprocessing,
  transcription, diarization and alignment are already `succeeded` and stay
  that way.

Progress reaches the browser over Server-Sent Events
(`GET /meetings/{id}/processing/stream`), with polling as a fallback if the
stream drops.

## Repository layout

```
voice-protocol/
├── apps/
│   ├── api/                    FastAPI app + every Celery worker role
│   │   ├── app/
│   │   │   ├── api/v1/         route handlers
│   │   │   ├── ai/             faster-whisper and pyannote wrappers
│   │   │   ├── core/           config, errors, logging, metrics, security
│   │   │   ├── db/             SQLAlchemy models and session management
│   │   │   ├── domain/         enums and media rules
│   │   │   ├── llm/            provider abstraction, prompts, schemas
│   │   │   ├── schemas/        Pydantic request/response models
│   │   │   ├── services/       pipeline, storage, alignment, analysis, exports
│   │   │   └── workers/        celery app and task modules
│   │   ├── alembic/            migrations
│   │   ├── prompts/            versioned prompt templates
│   │   └── tests/
│   └── web/                    Next.js 15 App Router frontend
├── packages/
│   ├── shared-types/           TypeScript mirror of the API contract
│   └── api-client/             typed client, including multipart upload
├── services/                   worker role documentation (no code; see its README)
├── infrastructure/
│   ├── docker/                 Dockerfiles and entrypoints
│   ├── kubernetes/             kustomize base + production overlay
│   └── terraform/              S3, RDS, ElastiCache, IRSA
├── scripts/                    bootstrap, seed, secrets, verify
└── docs/
```

Workers do not have their own source tree; they run the same `app` package as
the API with a different `WORKER_ROLE`. [`services/README.md`](services/README.md)
explains why and lists the roles.

## Configuration

Everything is an environment variable, documented in
[`.env.example`](.env.example). The same file feeds the API, the workers and
the Next.js server.

The three you must change before deploying anywhere real:

| Variable | Why |
| --- | --- |
| `SECRET_KEY` | Signs API access tokens and magic links |
| `INTERNAL_AUTH_SECRET` | Authenticates the Next.js server to the API for OAuth exchange; must match on both sides |
| `AUTH_SECRET` | Encrypts the Auth.js session cookie |

`./scripts/generate-secrets.sh --write` rotates all three in `.env`.

## Running without Docker

Requires Python 3.11+, Node 20+, FFmpeg, and a local PostgreSQL and Redis.

```bash
make setup                 # venv + node_modules
make venv-ai               # only if you want to run whisper/pyannote on the host
make migrate

make api                   # terminal 1
make worker ROLE=all       # terminal 2
make web                   # terminal 3
```

On Apple Silicon, set `WHISPER_DEVICE=auto` and the transcription worker picks
Metal via CTranslate2's CPU path with `int8` compute; pyannote uses the `mps`
backend when torch reports it available. Both are considerably slower than a
CUDA node but perfectly usable for testing.

## Testing

```bash
make verify           # everything CI runs
make test-api         # pytest
make test-web         # vitest
```

The backend suite never touches PostgreSQL, S3, Redis, Whisper, pyannote or an
LLM: storage is an in-memory fake, Celery dispatch is recorded rather than
executed, and the AI models are replaced by deterministic doubles
(`apps/api/tests/conftest.py`). That is what makes it runnable in CI in under a
minute. Migrations are separately exercised against real PostgreSQL in the CI
`migrations` job, including a downgrade and a model-drift check.

## Documentation

| Document | Covers |
| --- | --- |
| [docs/architecture.md](docs/architecture.md) | Data model, pipeline state machine, alignment and analysis algorithms, scaling |
| [docs/api.md](docs/api.md) | Every endpoint, the error envelope, pagination, SSE, streaming |
| [docs/deployment.md](docs/deployment.md) | Kubernetes, GPU nodes, migrations, scaling, observability, runbook |
| [docs/privacy.md](docs/privacy.md) | GDPR posture, retention, deletion, export, local-only operation |
| [docs/development.md](docs/development.md) | Local workflow, conventions, adding a stage or template |
| [services/README.md](services/README.md) | Worker roles, queues and images |
| [infrastructure/terraform/README.md](infrastructure/terraform/README.md) | AWS resources and what is deliberately absent |
