# Architecture

How Voice Protocol is put together and, more usefully, why. Start with
[the README](../README.md) for the high-level picture; this document covers the
decisions that are not obvious from reading the code.

- [Components](#components)
- [Data model](#data-model)
- [Upload path](#upload-path)
- [Pipeline state machine](#pipeline-state-machine)
- [Alignment: who said what](#alignment-who-said-what)
- [Speaker naming and derived-output invalidation](#speaker-naming-and-derived-output-invalidation)
- [Analysis and hallucination control](#analysis-and-hallucination-control)
- [LLM provider abstraction](#llm-provider-abstraction)
- [Authentication and authorization](#authentication-and-authorization)
- [Scaling](#scaling)
- [Failure handling](#failure-handling)
- [Observability](#observability)

## Components

| Component | Runtime | Scales on |
| --- | --- | --- |
| `web` | Next.js 15 App Router, Node 20 | Request CPU |
| `api` | FastAPI on Gunicorn + Uvicorn workers | Request CPU |
| `worker-media` | Celery, ffmpeg | `media` queue depth |
| `worker-transcription` | Celery, faster-whisper, GPU | `transcription_gpu` queue depth |
| `worker-diarization` | Celery, pyannote.audio, GPU | `diarization_gpu` queue depth |
| `worker-analysis` | Celery, HTTP to an LLM | `analysis` queue depth |
| `worker-maintenance` + `beat` | Celery | Fixed (1 replica each) |

The API and all CPU workers ship in one image; the two GPU roles ship in
another. The split is dependency-driven: torch, faster-whisper and pyannote add
several gigabytes and minutes of import time, and an API pod has no use for
them. See [`services/README.md`](../services/README.md).

## Data model

```
User ──< WorkspaceMember >── Workspace ──< Meeting
                                              │
        ┌─────────────────────────────────────┼──────────────────────┐
        │                 │                   │                      │
      Speaker      TranscriptSegment    ProcessingJob         MeetingAnalysis
        │                 │                                          │
        └────────┬────────┘                          ┌───────────────┼────────────┐
                 │                                   │       │       │            │
    segment.speaker_id → speaker.id              Decision ActionItem Risk   OpenQuestion
```

Notable columns:

**`Meeting`** carries the whole lifecycle: `status` (`created` → `uploaded` →
`queued` → `preprocessing` → `transcribing` → `diarizing` → `aligning` →
`analyzing` → `completed` | `failed`), `processing_stage`,
`processing_progress`, `failure_reason` and `failure_code`, the object keys for
the original recording and the normalized audio, and `diarization_outcome`.

`diarization_outcome` exists because "one speaker" and "diarization broke" must
never look the same. It is `succeeded`, `failed` or `not_run`, and it is set
independently of `status`.

**`Speaker`** holds `label` (the diarization output, `SPEAKER_00`),
`display_name` (what the user typed), `is_named`, `color_index`, speaking
statistics, and `sample_object_key` / `sample_start` / `sample_end` for the
voice clip. Keeping `label` after renaming means the alignment output stays
interpretable and a re-run of diarization can be matched back.

**`TranscriptSegment`** stores `start`/`end`, `text`, `speaker_id`,
`confidence`, `words` (JSONB, word-level timings), `is_edited` and
`original_text`. Manual corrections are non-destructive: the original is
retained.

**`ProcessingJob`** is one row per `(meeting, stage)`: `status`, `progress`,
`attempts`, `task_id`, `started_at`, `completed_at`, `duration_seconds`,
`error` (user-safe), `error_code`, `internal_error` (never returned to a
client) and `result_meta` (model, device, compute seconds, token usage).

**`Decision` / `ActionItem` / `Risk` / `OpenQuestion`** each carry
`transcript_segment_id`, `evidence_quote` and `timestamp_seconds`. That is what
makes "jump to the moment this was decided" a foreign key rather than a search.

Portability: `UUIDType` is `sqlalchemy.Uuid`, and JSON columns are
`JSON().with_variant(JSONB, "postgresql")`, so the same models run on
PostgreSQL in production and SQLite in the test suite.

## Upload path

Recordings never pass through the API.

```
browser                          api                        S3 / MinIO
   │                              │                              │
   │ POST /uploads/presign        │                              │
   ├─────────────────────────────▶│  validate extension, size    │
   │                              │  mint UUID object key        │
   │◀─────────────────────────────┤  presigned PUT (or N parts)  │
   │                                                             │
   │ PUT part 1..N  (XHR, progress events)                       │
   ├────────────────────────────────────────────────────────────▶│
   │                              │                              │
   │ POST /meetings/{id}/upload-complete                         │
   ├─────────────────────────────▶│  HEAD the object, verify     │
   │                              │  size/type, then enqueue     │
```

Design points:

- **Object keys are server-generated UUIDs.** The user's filename is stored as
  metadata and sanitised for display; it never becomes a path. Directory
  traversal and collision are not possible.
- **Files above the multipart threshold are chunked**, each part presigned
  separately, so a dropped connection retries one part rather than five
  gigabytes. `POST /uploads/abort` cleans up a cancelled upload, and an S3
  lifecycle rule reclaims anything the client never aborted.
- **Validation happens twice**: on presign, against the declared filename,
  content type and size; and on completion, against what actually landed in the
  bucket. The first is a courtesy to the user, the second is the one that
  counts.
- **`MAX_REQUEST_BODY_BYTES` is 2 MiB.** The API has no endpoint that should
  ever receive a large body, so the limit is set where it will catch mistakes
  rather than where the biggest recording is.

Browser recording uses `MediaRecorder` and follows the same path: chunks
accumulate in memory, and on stop the blob is uploaded exactly as a picked file
would be. A `beforeunload` handler warns before a tab close discards an active
recording.

## Pipeline state machine

`app/services/pipeline.py` owns every transition. Nothing else writes
`meeting.status` or `processing_jobs.status`.

```
       ┌──────────┐  upload-complete
       │ created  │───────────────────┐
       └──────────┘                   ▼
                              ┌──────────────┐
                              │   uploaded   │
                              └──────┬───────┘
                                     │ POST /process
                                     ▼
   ┌────────────┐   ┌────────────────┐   ┌──────────────┐   ┌───────────┐   ┌──────────┐
   │ preprocess │──▶│  transcription │──▶│ diarization  │──▶│ alignment │──▶│ analysis │
   └─────┬──────┘   └───────┬────────┘   └──────┬───────┘   └─────┬─────┘   └────┬─────┘
         │                  │                   │                 │              │
         └──────────────────┴─────────┬─────────┴─────────────────┴──────────────┘
                                      ▼ on final failure
                                 ┌─────────┐                              ┌───────────┐
                                 │ failed  │                              │ completed │
                                 └─────────┘                              └───────────┘
```

Each stage runs as its own Celery task and calls back into the state machine:
`mark_running` → `report_progress`* → `mark_succeeded` → `advance`, or
`mark_failed`.

**Idempotency.** `enqueue_stage` returns the existing job when one is already
`queued` or `running`, so a double-clicked "Process" button cannot start two
transcriptions. Tasks themselves are idempotent at the data level: alignment
deletes and rewrites the segments for the meeting rather than appending, and
analysis replaces the previous `MeetingAnalysis` row.

**Prerequisites are checked, not assumed.** `check_prerequisites` refuses to
start transcription without normalized audio, or analysis without a transcript,
raising `STAGE_NOT_READY` with the stage that must run first. This is what makes
targeted retries safe.

**Retry granularity is the point.** `POST /meetings/{id}/retry?stage=diarization`
re-runs one stage and everything after it, leaving the expensive stages before
it alone. A pyannote failure costs a diarization re-run, not an hour of GPU
transcription. `resume_from_failure` restarts at the first stage that has not
succeeded.

**Late acknowledgement.** `task_acks_late=True` with
`task_reject_on_worker_lost=True` means a job killed mid-flight returns to the
queue rather than vanishing. Combined with idempotent stages, a spot-instance
eviction costs time, not data.

**Progress is monotonic and global.** Each stage owns a slice of the 0–1 range
(`STAGE_PROGRESS_WEIGHT`), so the bar the user sees never jumps backwards when
a stage hands over.

## Alignment: who said what

`app/services/alignment.py` is pure: no database, no models, no I/O. That is
deliberate — it is the piece most likely to be wrong, so it is unit tested in
isolation against hand-built inputs.

Whisper produces segments (and, when enabled, words) with timestamps. pyannote
produces speaker turns. Neither knows about the other, and their frame
boundaries disagree by a few hundred milliseconds.

The algorithm:

1. **Assign per word, not per segment.** For each word, sum the overlap between
   the word's interval and each speaker's turns, and take the maximum. A Whisper
   segment that spans a hand-over is therefore split at the actual hand-over
   rather than attributed wholesale to whoever spoke most of it.
2. **Fall back to the nearest turn** within `NEAREST_TURN_TOLERANCE` (1.0s) for
   words that overlap nothing — typically at a boundary — and leave the speaker
   `None` if nothing is close enough. An unknown speaker is an honest output; a
   guessed one is not.
3. **Repair single-word gaps.** One unassigned word between two words of the
   same speaker belongs to that speaker. Without this, filler words fragment the
   transcript into unreadable one-word rows.
4. **Merge adjacent runs** from the same speaker when the gap is under 0.75s and
   the combined segment stays under 45s, so the reader gets paragraphs rather
   than a stream of fragments.

Overlapping speech is handled by the overlap-maximum rule: during a genuine
overlap the word goes to whoever has more of it, and the losing speaker's turn
still appears in their speaking-time statistics.

**Voice samples** are cut during alignment. For each speaker,
`app/services/speaker_samples.py` scores every candidate window on three
things: length inside the 5–15 second band, absence of overlap with another
diarization turn, and transcription confidence. The best-scoring window wins,
so the clip is continuous speech from one person rather than whatever they said
first. A speaker who was diarized but never produced transcript text still gets
a window from their longest turn, because a speaker card with no playable audio
cannot be named with any confidence. The clip is encoded to MP3, stored in
object storage, and served through an authenticated, Range-capable endpoint —
never a public URL.

## Speaker naming and derived-output invalidation

The requirement that shapes the whole design: **renaming a speaker must not
re-run transcription or diarization.**

It does not, because the name is not an input to either. `TranscriptSegment`
references `speaker_id`, and `Speaker.display_name` is a single column. Renaming
is one `UPDATE`.

What *does* depend on the name is the analysis: the summary refers to people,
action items have owners, the protocol has a participant list. So
`PATCH /meetings/{id}/speakers` accepts `reanalyze: true`, which enqueues the
`analysis` stage — and only that stage. The four stages before it are already
`succeeded` and are not touched.

On the frontend, `derivedKeys` in `lib/query-keys.ts` lists exactly the query
caches that a rename invalidates (analysis, decisions, action items, the
meeting itself) so the UI refreshes what changed and nothing else.

## Analysis and hallucination control

Long meetings do not fit in a context window, so analysis is map-reduce
(`app/services/analysis.py`):

```
transcript lines
      │  build_chunks(max_tokens=LLM_CHUNK_TOKENS)
      ▼
  chunk 1 ──▶ ChunkSummary ─┐
  chunk 2 ──▶ ChunkSummary ─┤
  chunk N ──▶ ChunkSummary ─┴──▶ reduce ──▶ MeetingAnalysisOutput ──▶ protocol markdown
```

Chunks split on speaker turns rather than mid-sentence, and carry a short
overlap so a decision made across a boundary is not lost.

Four mechanisms keep the output honest:

**1. Structured output, validated.** Every call goes through
`generate_structured`, which asks for a strict JSON schema derived from a
Pydantic model and validates the response against it. A malformed or
schema-violating reply is retried with the validation error fed back to the
model, up to `LLM_MAX_RETRIES`. If it still fails, the stage fails with
`LLM_INVALID_OUTPUT` and the raw response is logged — it is never partially
persisted.

**2. Evidence handles, not free text.** Transcript lines are presented to the
model with short opaque ids, and the schema requires every decision, risk,
question and action item to cite one. After generation, `_resolve_evidence`
maps each id back to a real `TranscriptSegment`; **an id that does not resolve
causes the item to be dropped.** A fabricated citation therefore removes the
claim rather than decorating it.

**3. Timestamps are recomputed, not trusted.** The `timestamp_seconds` stored on
each item comes from the resolved segment, not from the model's output. Clicking
an action item always seeks the player to a real moment in the audio.

**4. The prompts say so explicitly.** The templates in `apps/api/prompts/`
instruct the model to omit rather than infer, and to mark a decision as
`explicit: false` when it is an interpretation rather than something someone
said. The UI surfaces that flag.

Prompts are version-controlled files (`meeting-general-v1.txt`,
`analysis-reduce-v1.txt`, …) and the version, model, provider and generation
timestamp are stored on `MeetingAnalysis`. When output quality changes, you can
tell whether the prompt, the model or the input changed.

Protocol rendering has a deterministic fallback: `render_protocol_markdown`
builds the document from the structured record directly. The LLM is asked to
produce nicer prose, but if that call fails, times out or returns something
implausibly short, the deterministic version ships. Analysis never fails
because the prose step did.

## LLM provider abstraction

`app/llm/base.py` defines `LLMProvider` with two methods: `generate_text` and
`generate_structured`. `OpenAICompatibleProvider` implements it against the
`/chat/completions` shape, which OpenAI, Azure OpenAI, LM Studio, vLLM, Ollama
and llama.cpp all speak.

Structured output degrades gracefully across that range: it asks for
`response_format: json_schema` first, falls back to `json_object`, and finally
to prompt-only JSON with extraction — because a self-hosted model behind an
OpenAI-compatible shim usually supports none of the above. Token usage is
recorded from the response when the server reports it and estimated otherwise,
so cost tracking works against a local model too.

Adding a provider that is not OpenAI-compatible means implementing the two
methods and adding a branch in `app/llm/factory.py`. Nothing else changes.

## Authentication and authorization

**Sessions.** Auth.js (NextAuth v5) owns the browser session. It supports
email/password, magic links and Google OAuth. The session cookie is encrypted
and HTTP-only.

**API tokens.** The API issues its own JWT. For password and magic-link flows
the token comes back from `/auth/login` or `/auth/magic-link/verify`. For OAuth,
the Next.js server calls `/auth/oauth/exchange` with an `x-internal-secret`
header — a server-to-server call that trades a verified Google identity for an
API token. The browser is not involved and never sees the shared secret.

**The token never reaches client-side JavaScript.** It lives in the encrypted
session cookie. Browser code calls `/api/proxy/<path>`; that Next.js route
handler reads the cookie server-side, attaches the bearer token and streams the
response back. Server components skip the proxy and call the API directly with
the same token.

**Authorization is workspace-scoped and enforced per request.** `MeetingDep`
loads the meeting, then verifies the caller is a member of its workspace, then
checks the role rank (`member` < `admin` < `owner`) against the endpoint's
minimum. There is no "list all meetings" path that is not filtered by
membership.

**Object access is always mediated.** The bucket is private. Media and speaker
samples are reached through short-lived presigned URLs minted only after the
membership check, or streamed through an authenticated endpoint. There is no
URL that grants access without a prior authorization decision.

**Rate limits** are per-user (or per-IP when unauthenticated) sliding windows in
Redis, applied per endpoint scope: 5 magic links per 5 minutes, 10
registrations per 5 minutes, 120 presigns per minute, and so on.

## Scaling

Every component is stateless and horizontally scalable.

**API and web** scale on CPU utilisation behind an HPA. Neither keeps
per-request state; SSE connections are the only long-lived resource, and a
60-second termination grace period lets them drain on rollout.

**Workers** scale on queue depth, which is the only signal that means anything
for a task queue: a GPU pod pegged on the accelerator looks idle on CPU. The
KEDA `ScaledObject`s in
[`infrastructure/kubernetes/base/keda-scaledobjects.yaml`](../infrastructure/kubernetes/base/keda-scaledobjects.yaml)
scale each role from its own Redis list length, and the GPU roles scale to
**zero** — an idle GPU node is the single largest avoidable cost in this system.

**Queue specialisation** is configuration. `QUEUE_TRANSCRIPTION` defaults to
`transcription_cpu` for local development and is set to `transcription_gpu` in
production; the GPU deployment subscribes only to that queue, so no CPU worker
can accidentally pick up a job that would take twenty times as long.

**Models load once per process.** `load_model()` caches on a module-level
singleton behind a lock, and the GPU roles run Celery's `solo` pool so a prefork
child never duplicates several gigabytes of weights. `warm-models.py` runs as an
init container, so a pod finishes downloading before it registers with the
broker and can be handed work.

**Database connections are bounded.** The API uses a pool per replica
(`DB_POOL_SIZE` + `DB_MAX_OVERFLOW`); workers open short-lived sessions through
`session_scope()` and never hold a transaction across a model invocation. A
transcription task that ran an hour inside a transaction would hold a connection
and a row lock for that hour; instead it commits its progress updates and
reopens.

**Reads are paginated and virtualised.** The transcript API is cursor-friendly
(`start_after`) and capped at 500 rows; the UI fetches with
`useInfiniteQuery` and renders with `@tanstack/react-virtual`, so a
twelve-thousand-segment meeting renders as many rows as fit the viewport.

## Failure handling

Errors are a single envelope, everywhere:

```json
{
  "error": {
    "code": "DIARIZATION_FAILED",
    "message": "Speaker separation could not be completed for this recording.",
    "request_id": "0f3c…",
    "details": { "required_stage": "transcription" }
  }
}
```

`code` is a stable enum the frontend can branch on. `message` is safe to show a
user. `request_id` correlates with the structured logs. **Stack traces,
credentials, provider responses and internal paths never appear in it** — those
go to `processing_jobs.internal_error` and the log stream.

`ProcessingError` carries a `retryable` flag. A missing pyannote token is not
retryable and fails immediately with a message that says what to do; a network
timeout is retryable and backs off through `TASK_MAX_RETRIES` before the stage
is marked failed.

## Observability

**Logs** are structured JSON via `structlog`, one event per line, with
`service`, `request_id`, `meeting_id` and `stage` bound into the context.
`LOG_FORMAT=console` gives human-readable output locally.

**Metrics** are exposed at `GET /metrics` in Prometheus format from both the API
and the workers: request counts and latency histograms, `meetings_processed_total`
by result, `stage_failures_total` by stage and error code, stage duration
histograms, LLM token counters, and queue-depth gauges published by the
maintenance worker.

**Traces** are opt-in. Setting `OTEL_ENABLED=true` instruments FastAPI and
SQLAlchemy against `OTEL_EXPORTER_OTLP_ENDPOINT`; the dependencies live in the
`[otel]` extra so a deployment that does not want them does not carry them.

**Errors** go to Sentry when `SENTRY_DSN` is set, with `send_default_pii=False`.

**Cost** is tracked per meeting: `processing_jobs.result_meta` records compute
seconds, device and model per stage, and input/output token counts for analysis.
`GET /meetings/{id}/metrics` returns the lot, which is the hook a billing or
quota layer would attach to.
