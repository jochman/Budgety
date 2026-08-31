# Development

Working on Voice Protocol day to day.

- [Getting set up](#getting-set-up)
- [The inner loop](#the-inner-loop)
- [Testing](#testing)
- [Conventions](#conventions)
- [Common tasks](#common-tasks)
- [Troubleshooting](#troubleshooting)

## Getting set up

```bash
make setup     # .env with generated secrets, python venv, node_modules
make dev       # docker stack without the AI workers
make seed      # dev@voice-protocol.local / devpassword123
```

`make help` lists every target.

The fastest useful loop skips the AI workers entirely: the API, the frontend,
uploads, exports and the whole UI work without them. Add them when you need to
touch the pipeline:

```bash
# HF_TOKEN in .env first, with the pyannote terms accepted
make dev-ai
make warm-models   # download weights ahead of the first meeting
```

For analysis you need an LLM endpoint. LM Studio or Ollama on the host is the
cheapest option:

```bash
ollama serve
ollama pull qwen2.5:7b-instruct
# .env
LLM_BASE_URL=http://host.docker.internal:11434/v1
LLM_MODEL=qwen2.5:7b-instruct
```

Small models often fail schema validation on the reduce step. If analysis keeps
returning `LLM_INVALID_OUTPUT`, lower `LLM_CHUNK_TOKENS` or use a larger model.

## The inner loop

**Backend.** The Compose `api` service bind-mounts `apps/api/app` and runs
uvicorn with `--reload`, so an edit restarts it. Workers mount the same tree but
do *not* reload — Celery would drop in-flight tasks — so restart the one you
changed:

```bash
docker compose restart worker-analysis
```

**Frontend.** The Compose `web` service runs a production build. For UI work,
stop it and run the dev server on the host:

```bash
docker compose stop web
make web        # next dev on :3000, talking to the containerised API
```

**Everything on the host.** No Docker except Postgres and Redis:

```bash
make api                 # terminal 1
make worker ROLE=all     # terminal 2
make web                 # terminal 3
```

## Testing

```bash
make verify         # everything CI runs, reporting all failures rather than the first
make test-api       # pytest
make test-web       # vitest
./scripts/verify.sh api    # backend checks only
```

**The backend suite touches nothing real.** No PostgreSQL, no S3, no Redis, no
Whisper, no pyannote, no LLM. Storage is an in-memory fake, Celery dispatch is
recorded instead of executed, and the AI models are deterministic doubles — all
wired up in `apps/api/tests/conftest.py`. That is what keeps it under a minute
in CI, and it means a test failure is a logic failure rather than a flaky
dependency.

The trade-off is that migrations are not exercised by it, so CI runs them
separately against real PostgreSQL, including a downgrade and an
`alembic check` for model drift.

**Frontend tests** use Vitest and Testing Library. Two things to know:

`vitest.setup.ts` polyfills the DOM APIs jsdom lacks and Radix depends on —
`scrollIntoView`, `ResizeObserver`, `matchMedia`, `HTMLMediaElement.play`, and
the Pointer Events capture API. If a Radix component throws something
inscrutable in a test, that file is the first place to look.

Where a component's logic is worth testing but its Radix interaction is not
reliably drivable in jsdom, extract the logic into a pure function and test that
directly. `resolveExpectedSpeakers` in `new-meeting-panel.tsx` is the pattern:
the dropdown is not worth fighting, the "auto vs custom vs out-of-range"
decision is worth testing.

## Conventions

**Python.** Ruff for lint and format (100 columns), mypy for types. Async in
the API, synchronous SQLAlchemy in workers — Celery has no event loop and
pretending otherwise buys nothing.

**Errors.** Raise `AppError` subclasses, never bare `HTTPException`. Each
carries a stable `ErrorCode`, a user-safe `message`, and an optional
`internal_detail` that goes to the logs and the job row but never to a client.

**Pipeline state.** Only `app/services/pipeline.py` writes `meeting.status` or
`processing_jobs.status`. If you need a new transition, add it there.

**Database sessions in workers.** Use `session_scope()` and keep transactions
short. Never hold one across a model invocation: a transcription task that ran
an hour inside a transaction would hold a connection and a row lock for that
hour.

**TypeScript.** Strict, with `noUncheckedIndexedAccess`. Types that mirror the
API live in `packages/shared-types` and must be updated alongside the Pydantic
schemas — they are hand-maintained, and a mismatch is a runtime bug rather than
a compile error.

**Data fetching.** TanStack Query, with keys centralised in
`lib/query-keys.ts`. When a mutation invalidates derived data, add it to
`derivedKeys` rather than scattering `invalidateQueries` calls.

**Comments** explain why, not what. If a line needs a comment to say what it
does, rename something instead.

## Common tasks

### Add a pipeline stage

1. Add the value to `ProcessingStage` and put it in `PIPELINE_ORDER`.
2. Give it a slice of `STAGE_PROGRESS_WEIGHT` (they must remain contiguous and
   sum to 1.0) and a `MeetingStatus` in `STAGE_STATUS`.
3. Add the task name and its queue to `app/workers/celery_app.py`, and map it in
   `STAGE_TASKS`.
4. Write the task in `app/workers/tasks/`, following the existing shape:
   `mark_running` → work → `mark_succeeded` → `advance`, with `mark_failed` on
   error. Make it idempotent.
5. Add prerequisites to `check_prerequisites` so a targeted retry stays safe.
6. Add a `case` to `infrastructure/docker/entrypoint-worker.sh` if it needs its
   own worker role.
7. Mirror the enum in `packages/shared-types` and add a label to
   `STAGE_LABELS`.

### Add a protocol template

1. Add the key to `ProtocolTemplateKey`.
2. Create `apps/api/prompts/meeting-<key>-v1.txt`. Copy an existing one — they
   share a structure and the instructions about not inventing content matter.
3. Add a label to `TEMPLATE_LABELS` in `packages/shared-types`.

Templates only change the reduce-step instructions. Chunking, evidence
resolution and validation are shared.

### Change a prompt

Bump the version in the filename (`-v1` → `-v2`) rather than editing in place.
The version is stored on every `MeetingAnalysis`, so when output quality shifts
you can tell whether the prompt, the model or the input changed. Editing in
place destroys that.

### Add an endpoint

1. Pydantic schemas in `app/schemas/`.
2. Handler in `app/api/v1/`, using `CurrentUser` or `MeetingDep` for
   authorization and a rate-limit scope if it is expensive.
3. Mirror the types in `packages/shared-types` and add a method to
   `packages/api-client`.
4. Test the authorization path, not just the happy path — that a non-member
   gets `404` is the assertion that matters.

### Create a migration

```bash
make migration NAME="add speaker embeddings"
```

Review the generated file before committing; autogenerate is a starting point,
not an oracle. Write migrations to be backwards-compatible with the currently
deployed version, because both run simultaneously during a rollout.

## Troubleshooting

**`make dev` fails on the `migrate` service.** Postgres was not ready. Compose
waits on the healthcheck, but a cold volume can be slow; `make dev` again.

**Uploads fail with a CORS error against MinIO.** The `minio-init` service
applies the rules. Check it completed: `docker compose logs minio-init`.

**The AI image takes forever to build.** It downloads PyTorch. It is cached
after the first build; `make dev` (without `-ai`) skips it entirely.

**Transcription is very slow on a laptop.** Expected on CPU. Use
`WHISPER_MODEL=base` or `small` for development — you are testing the pipeline,
not the transcription quality.

**Analysis returns `LLM_INVALID_OUTPUT`.** The model could not produce
schema-valid JSON. The raw response is in the worker logs. Lower
`LLM_CHUNK_TOKENS`, or use a model that supports `response_format: json_schema`.

**A Radix component throws in a Vitest test.** jsdom is missing a DOM API. Add
the polyfill to `vitest.setup.ts`, or extract the logic and test it directly.
