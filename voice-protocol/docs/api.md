# API reference

Base URL: `/api/v1`. Interactive docs are served at `/docs` and the OpenAPI
document at `/openapi.json`; this page covers the conventions that the
generated schema does not explain.

- [Authentication](#authentication)
- [Errors](#errors)
- [Pagination](#pagination)
- [Rate limits](#rate-limits)
- [Endpoints](#endpoints)
- [Processing status stream](#processing-status-stream)
- [Streaming and downloads](#streaming-and-downloads)
- [A complete flow](#a-complete-flow)

## Authentication

All endpoints except `/health/*`, `/metrics` and the unauthenticated auth
routes require:

```
Authorization: Bearer <token>
```

Tokens are JWTs signed with `SECRET_KEY` and expire after
`ACCESS_TOKEN_TTL_SECONDS` (12 hours by default). Obtain one from
`POST /auth/register`, `POST /auth/login` or `POST /auth/magic-link/verify`.

`POST /auth/oauth/exchange` is a server-to-server route: it requires an
`x-internal-secret` header matching `INTERNAL_AUTH_SECRET` and trades a verified
OAuth identity for an API token. The browser must never call it.

Authorization is workspace-scoped. Every meeting route resolves the meeting,
checks that the caller is a member of its workspace, and compares their role
(`member` < `admin` < `owner`) against the route's minimum. A meeting in a
workspace you do not belong to returns `404`, not `403` — its existence is not
disclosed.

## Errors

Every error response, at every status code, has this shape:

```json
{
  "error": {
    "code": "STAGE_NOT_READY",
    "message": "Transcription has not completed yet.",
    "request_id": "3f9a1c2b8d7e4f60",
    "details": { "required_stage": "transcription" }
  }
}
```

`request_id` and `details` are present only when they apply. `message` is safe
to display to an end user; stack traces, provider responses and internal state
never appear here.

| Code | Status | Meaning |
| --- | --- | --- |
| `VALIDATION_ERROR` | 422 | Request body or query failed validation. `details.fields` lists `{field, issue}` |
| `UNAUTHENTICATED` | 401 | Missing, malformed or expired token |
| `FORBIDDEN` | 403 | Authenticated but the role is insufficient |
| `NOT_FOUND` | 404 | No such resource, or not visible to this caller |
| `CONFLICT` | 409 | Duplicate email, or a state transition that is not allowed |
| `RATE_LIMITED` | 429 | Scope limit exceeded |
| `PAYLOAD_TOO_LARGE` | 413 | Body exceeds `MAX_REQUEST_BODY_BYTES` |
| `UNSUPPORTED_MEDIA` | 415 | File extension or content type is not an accepted format |
| `UPLOAD_INCOMPLETE` | 409 | The object is missing or truncated in storage |
| `STORAGE_ERROR` | 502 | Object storage failed |
| `PREPROCESSING_FAILED` | 500 | FFmpeg could not decode or normalize the media |
| `TRANSCRIPTION_FAILED` | 500 | faster-whisper failed |
| `DIARIZATION_FAILED` | 500 | pyannote failed — distinct from "one speaker found" |
| `ALIGNMENT_FAILED` | 500 | Transcript and diarization could not be combined |
| `ANALYSIS_FAILED` | 500 | The analysis stage failed |
| `LLM_INVALID_OUTPUT` | 502 | The model never produced schema-valid JSON |
| `STAGE_NOT_READY` | 409 | A prerequisite stage has not succeeded. `details.required_stage` names it |
| `INTERNAL_ERROR` | 500 | Unhandled; correlate with `request_id` in the logs |

Every response, success or failure, carries an `x-request-id` header. Send your
own to have it propagated into the logs.

## Pagination

List endpoints take `limit` (1–500, default 100) and `offset` (default 0), and
return:

```json
{ "items": [], "total": 0, "limit": 100, "offset": 0, "has_more": false }
```

The transcript endpoint returns the same envelope plus `meeting_id`, and
additionally accepts `start_after` (seconds) for cursor-style paging through a
long meeting without a growing offset.

## Rate limits

Sliding windows in Redis, keyed by user id when authenticated and by client IP
otherwise. Exceeding one returns `429` / `RATE_LIMITED`.

| Scope | Limit |
| --- | --- |
| `auth:register` | 10 / 5 min |
| `auth:login` | 20 / 5 min |
| `auth:magic` | 5 / 5 min |
| `auth:magic-verify` | 20 / 5 min |
| `auth:oauth` | 60 / min |
| `meetings:create` | 60 / min |
| `meetings:process` | 60 / min |
| `meetings:retry` | 30 / min |
| `meetings:reanalyze` | 30 / min |
| `uploads:presign` | 120 / min |
| `uploads:complete` | 120 / min |
| `speakers:bulk` | 60 / min |

Disable entirely with `RATE_LIMIT_ENABLED=false` (test environments only).

## Endpoints

### System — no version prefix

| Method | Path | Returns |
| --- | --- | --- |
| `GET` | `/health/live` | `200` always, while the process is up |
| `GET` | `/health/ready` | `200` when PostgreSQL and Redis both answer, `503` with per-check detail otherwise |
| `GET` | `/metrics` | Prometheus text format |

Liveness deliberately does not check dependencies: a database blip should not
restart every API pod.

### Auth

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| `POST` | `/auth/register` | `RegisterRequest` | `201` `TokenResponse` — creates the user and their first workspace |
| `POST` | `/auth/login` | `LoginRequest` | `TokenResponse` |
| `POST` | `/auth/magic-link` | `MagicLinkRequest` | `MagicLinkIssued` |
| `POST` | `/auth/magic-link/verify` | `MagicLinkVerify` | `TokenResponse` |
| `POST` | `/auth/oauth/exchange` | `OAuthExchangeRequest` | `TokenResponse` — requires `x-internal-secret` |
| `GET` | `/auth/session` | — | `SessionResponse` — user plus workspace memberships |

### Workspaces

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| `GET` | `/workspaces` | — | `WorkspaceOut[]` |
| `GET` | `/workspaces/{workspace_id}/settings` | — | Name, default template, default language, retention policy and days |
| `PATCH` | `/workspaces/{workspace_id}/settings` | `WorkspaceSettingsUpdate` | Same — requires `admin` |

### Meetings

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| `POST` | `/meetings` | `MeetingCreate` | `201` `MeetingOut` |
| `GET` | `/meetings` | — | `Page[MeetingListItem]`; filters `workspace_id`, `q`, `status` |
| `GET` | `/meetings/{id}` | — | `MeetingOut` |
| `PATCH` | `/meetings/{id}` | `MeetingUpdate` | `MeetingOut` |
| `DELETE` | `/meetings/{id}` | — | `OkResponse` — soft delete, purges media |
| `POST` | `/meetings/{id}/restore` | — | `OkResponse` — undoes a soft delete |
| `DELETE` | `/meetings/{id}/recording` | — | `OkResponse` — drops the audio, keeps transcript and analysis |
| `POST` | `/meetings/{id}/process` | `ProcessRequest` (optional) | `ProcessingStatusOut` |
| `POST` | `/meetings/{id}/retry` | `RetryRequest` (optional), or `?stage=` | `ProcessingStatusOut` |
| `GET` | `/meetings/{id}/processing` | — | `ProcessingStatusOut` |
| `GET` | `/meetings/{id}/processing/stream` | — | `text/event-stream` |
| `GET` | `/meetings/{id}/media` | — | `MediaUrlOut` — presigned URL and `expires_in` |
| `GET` | `/meetings/{id}/metrics` | — | Per-stage compute seconds, device, model, token usage |

`POST /process` is idempotent: if a stage is already `queued` or `running` it
returns that job rather than starting a second one.

`POST /retry` without a stage resumes at the first stage that has not
succeeded. With `?stage=diarization` it re-runs that stage and everything after
it, and nothing before it.

### Uploads

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| `POST` | `/uploads/presign` | `PresignRequest` | `PresignResponse` — one PUT URL, or N part URLs plus an `upload_id` |
| `POST` | `/uploads/abort` | `UploadAbortRequest` | `OkResponse` |
| `POST` | `/meetings/{id}/upload-complete` | `UploadCompleteRequest` | `MeetingOut` — verifies the object, optionally starts processing |
| `GET` | `/meetings/{id}/upload-status` | — | `ProcessingStatusOut` |

### Transcript

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| `GET` | `/meetings/{id}/transcript` | — | `TranscriptPage`; filters `q`, `speaker_id`, `start_after` |
| `PATCH` | `/meetings/{id}/transcript/{segment_id}` | `TranscriptSegmentUpdate` | `TranscriptSegmentOut` |

Editing a segment sets `is_edited` and preserves `original_text`. Search (`q`)
is server-side; the client highlights the matches it gets back.

### Speakers

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| `GET` | `/meetings/{id}/speakers` | — | `SpeakerOut[]` |
| `PATCH` | `/meetings/{id}/speakers/{speaker_id}` | `SpeakerRename` | `SpeakerOut` |
| `PATCH` | `/meetings/{id}/speakers` | `SpeakerBulkRename` | `SpeakerOut[]` |
| `GET` | `/meetings/{id}/speakers/{speaker_id}/sample` | — | `audio/mpeg`, Range-capable |
| `POST` | `/meetings/{id}/reanalyze` | — | `ProcessingStatusOut` |

`SpeakerBulkRename` takes `{ "speakers": [{ "id": "...", "display_name": "Alex" }], "reanalyze": true }`.
With `reanalyze`, only the analysis stage is enqueued — transcription and
diarization are not re-run and cannot be, by construction.

### Analysis

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| `GET` | `/meetings/{id}/analysis` | — | `AnalysisOut` — summary, protocol, topics, participants, decisions, risks, questions, next steps |
| `GET` | `/meetings/{id}/decisions` | — | `DecisionOut[]` |
| `GET` | `/meetings/{id}/action-items` | — | `ActionItemOut[]` |
| `POST` | `/meetings/{id}/action-items` | `ActionItemCreate` | `201` `ActionItemOut` |
| `PATCH` | `/meetings/{id}/action-items/{item_id}` | `ActionItemUpdate` | `ActionItemOut` |
| `DELETE` | `/meetings/{id}/action-items/{item_id}` | — | `OkResponse` |

`GET /analysis` returns `404` / `NOT_FOUND` before the analysis stage has
succeeded. That is the expected state for a meeting still processing, not an
error to surface as one.

Every decision, risk, question and action item carries
`transcript_segment_id`, `evidence_quote` and `timestamp_seconds` — see
[hallucination control](architecture.md#analysis-and-hallucination-control) for
why those are trustworthy.

### Exports

| Method | Path | Query | Returns |
| --- | --- | --- | --- |
| `GET` | `/meetings/{id}/export` | `format`, `include_transcript`, `include_timestamps` | File download |

`format` is `markdown` (default), `json`, `docx` or `pdf`. Responses carry
`content-disposition: attachment` with a sanitised filename and
`cache-control: private, no-store`.

## Processing status stream

```
GET /api/v1/meetings/{id}/processing/stream
Accept: text/event-stream
```

Response headers: `cache-control: no-cache, no-transform`,
`x-accel-buffering: no`, `connection: keep-alive`. The `x-accel-buffering`
header matters — an nginx ingress will otherwise hold every event until the
stream closes.

Events:

| Event | Payload |
| --- | --- |
| `status` | The same JSON as `GET /processing` — emitted only when something changed |
| *(comment)* | `: keep-alive`, roughly every 2 seconds while nothing changes |
| `done` | `{}`, then the stream closes; sent when the meeting reaches `completed` or `failed` |

The stream self-terminates after about 30 minutes without a change. Clients
should also poll `GET /processing` at a low frequency as a fallback; the
frontend does exactly this.

`ProcessingStatusOut` looks like:

```json
{
  "meeting_id": "…",
  "status": "transcribing",
  "stage": "transcription",
  "progress": 0.34,
  "failure_reason": null,
  "failure_code": null,
  "diarization_outcome": "not_run",
  "elapsed_seconds": 74.2,
  "updated_at": "2026-08-31T10:14:07Z",
  "jobs": [
    {
      "stage": "preprocess",
      "status": "succeeded",
      "progress": 1.0,
      "attempts": 1,
      "started_at": "2026-08-31T10:12:53Z",
      "completed_at": "2026-08-31T10:13:05Z",
      "duration_seconds": 12.4,
      "error": null,
      "error_code": null
    }
  ]
}
```

## Streaming and downloads

**Speaker samples** (`GET /meetings/{id}/speakers/{speaker_id}/sample`) support
HTTP Range. Without a `range` header the response is `200` with
`accept-ranges: bytes` and `content-length`; with one it is `206` with
`content-range: bytes {start}-{end}/{total}`. Both set
`cache-control: private, max-age=300`. Authorization is checked on every
request — these are not public URLs.

**Meeting media** is *not* streamed through the API. `GET /meetings/{id}/media`
returns a short-lived presigned URL (`PRESIGN_DOWNLOAD_TTL_SECONDS`, 10 minutes
by default) that the browser's `<audio>` element fetches directly from object
storage. Range requests, seeking and buffering are then the storage layer's
problem rather than a Python process's.

**Exports** are generated on request and returned in full; they are small
enough that streaming would add complexity without benefit.

## A complete flow

```bash
BASE=http://localhost:8000/api/v1

TOKEN=$(curl -sX POST $BASE/auth/login \
  -H 'content-type: application/json' \
  -d '{"email":"dev@voice-protocol.local","password":"devpassword123"}' \
  | jq -r .access_token)

AUTH="authorization: Bearer $TOKEN"
WS=$(curl -s $BASE/workspaces -H "$AUTH" | jq -r '.[0].id')

# 1. create the meeting
MEETING=$(curl -sX POST $BASE/meetings -H "$AUTH" \
  -H 'content-type: application/json' \
  -d "{\"workspace_id\":\"$WS\",\"title\":\"Weekly sync\",\"template_key\":\"general\"}" \
  | jq -r .id)

# 2. presign, then upload straight to storage
PRESIGN=$(curl -sX POST $BASE/uploads/presign -H "$AUTH" \
  -H 'content-type: application/json' \
  -d "{\"meeting_id\":\"$MEETING\",\"filename\":\"sync.m4a\",\"content_type\":\"audio/mp4\",\"size_bytes\":18400000}")

curl -s -X PUT --upload-file sync.m4a \
  -H 'content-type: audio/mp4' \
  "$(echo "$PRESIGN" | jq -r .url)"

# 3. confirm and start the pipeline
curl -sX POST $BASE/meetings/$MEETING/upload-complete -H "$AUTH" \
  -H 'content-type: application/json' \
  -d "{\"object_key\":\"$(echo "$PRESIGN" | jq -r .object_key)\",\"start_processing\":true}"

# 4. watch it run
curl -sN $BASE/meetings/$MEETING/processing/stream -H "$AUTH"

# 5. name the speakers, regenerating only the analysis
SPEAKER=$(curl -s $BASE/meetings/$MEETING/speakers -H "$AUTH" | jq -r '.[0].id')
curl -sX PATCH $BASE/meetings/$MEETING/speakers -H "$AUTH" \
  -H 'content-type: application/json' \
  -d "{\"speakers\":[{\"id\":\"$SPEAKER\",\"display_name\":\"Alex\"}],\"reanalyze\":true}"

# 6. export
curl -s "$BASE/meetings/$MEETING/export?format=docx&include_transcript=true" \
  -H "$AUTH" -o protocol.docx
```
