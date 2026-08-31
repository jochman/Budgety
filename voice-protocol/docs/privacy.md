# Privacy and data protection

Meeting recordings are among the most sensitive data an organisation holds:
every participant's voice, everything they said, and often things they would
not have written down. This document describes what Voice Protocol stores,
where it goes, how long it stays, and how to get rid of it.

It is written to help you meet GDPR obligations. It is not legal advice, and
deploying this software does not by itself make you compliant — you still need
a lawful basis, participant notice, and in most jurisdictions consent to record.

- [What is stored](#what-is-stored)
- [Where data goes](#where-data-goes)
- [Retention](#retention)
- [Deletion](#deletion)
- [Export and portability](#export-and-portability)
- [Access control](#access-control)
- [Local-only operation](#local-only-operation)
- [Operational recommendations](#operational-recommendations)

## What is stored

| Category | Data | Location |
| --- | --- | --- |
| Account | Email, display name, bcrypt password hash, avatar URL, OAuth provider account id | PostgreSQL |
| Recording | The original uploaded file | Object storage |
| Derived audio | 16 kHz mono normalized WAV, 5–15s speaker samples (MP3) | Object storage |
| Transcript | Segment text, word-level timings, confidence, manual edits and the pre-edit original | PostgreSQL |
| Speakers | Diarization label, the display name a user typed, speaking statistics | PostgreSQL |
| Analysis | Summary, protocol, decisions, risks, questions, action items, evidence quotes | PostgreSQL |
| Operational | Prompt version, model name, provider, token counts, compute seconds, stage errors | PostgreSQL |
| Logs | Structured events with request/meeting/stage ids — **not** transcript content | Log backend |

Under GDPR, a voice recording is personal data and — depending on how it is
used — potentially biometric data. Diarization produces speaker embeddings
internally, but Voice Protocol **does not persist them**: they exist only inside
the diarization task and are discarded when it finishes. There is no
cross-meeting voiceprint, and no way to identify a speaker in one meeting from
another. Speaker identity comes from a human typing a name, never from
automated recognition.

## Where data goes

Inside your infrastructure: PostgreSQL, Redis and object storage. Nothing else,
with two exceptions:

**The LLM endpoint.** The analysis stage sends transcript text to whatever
`LLM_BASE_URL` points at. With OpenAI or Azure OpenAI, transcript content leaves
your infrastructure and their terms and data-processing agreement apply. With a
self-hosted model (Ollama, vLLM, LM Studio), it does not leave at all.

**Hugging Face, once.** The diarization worker downloads model weights on first
use. No audio is sent; only weights are fetched. In an air-gapped deployment,
pre-populate the `/models` volume and the workers never make the request.

Speech recognition and diarization always run locally on your own workers.
There is no hosted ASR path.

Audio never passes through the API or the frontend: the browser uploads
directly to object storage with a presigned URL and plays back the same way. It
travels between the user and your bucket, and between your bucket and your
workers.

## Retention

Retention is a per-workspace setting, configured in the UI under workspace
settings and enforced by a background sweep (`RETENTION_SWEEP_INTERVAL_SECONDS`,
hourly by default).

| Policy | Effect |
| --- | --- |
| `keep_forever` | Nothing is deleted automatically (the default) |
| `delete_recording_after_days` | After N days: the original recording and the normalized audio are deleted; transcript, speakers and analysis remain |
| `delete_everything_after_days` | After N days: the meeting is soft-deleted and all its objects are purged |

`delete_recording_after_days` is usually the right default. The audio is the
largest and most sensitive artefact, and the transcript remains useful long
after the recording stops being appropriate to keep.

Soft-deleted meetings are hard-deleted — row and all children removed by
cascade — after a further 30 days (`PURGE_SOFT_DELETED_AFTER_DAYS`). That window
exists so an accidental deletion is recoverable via
`POST /meetings/{id}/restore`; after it, the data is gone.

Set a workspace default at deploy time with
`DEFAULT_RETENTION_RECORDING_DAYS` / `DEFAULT_RETENTION_EVERYTHING_DAYS`.

## Deletion

| Action | Endpoint | Effect |
| --- | --- | --- |
| Delete the recording, keep the notes | `DELETE /meetings/{id}/recording` | Original and normalized audio removed from storage immediately; transcript and analysis kept |
| Delete the meeting | `DELETE /meetings/{id}` | Soft delete; every object under the meeting's prefix purged immediately; database rows removed after 30 days |
| Restore | `POST /meetings/{id}/restore` | Undoes a soft delete. The audio does not come back — it was purged |

Both deletion paths remove objects from storage synchronously rather than
marking them and hoping a sweep catches up. If versioning is enabled on the
bucket, the S3 lifecycle rule in the Terraform module expires noncurrent
versions after 30 days; shorten that if your policy requires faster erasure.

**Erasure requests.** To satisfy an Article 17 request for a specific
individual, delete the meetings they participated in — the transcript is a joint
record and cannot be partially anonymised in a meaningful way. Removing a
speaker's *name* is trivial (rename them back to a label), but their voice is in
the recording and their words are in the transcript, so only deletion actually
erases them.

**Deleting a user account** is not exposed as an endpoint, because the correct
behaviour depends on your policy: their meetings are workspace data that other
members may still need. Handle it explicitly — reassign or delete their
meetings, then remove the `users` row.

## Export and portability

Any meeting can be exported at any time:

```
GET /api/v1/meetings/{id}/export?format=json&include_transcript=true
```

`json` is the machine-readable form and contains everything: meeting metadata,
speakers, the full transcript with timings and word-level data, the analysis,
and every decision, risk, question and action item with its evidence links.
`markdown`, `docx` and `pdf` are the human-readable forms.

That covers Article 20 portability for the meeting record. For the account
itself, the `users`, `workspaces` and `workspace_members` rows are small and
straightforward to dump.

## Access control

- Every meeting belongs to a workspace; every request is checked against the
  caller's membership and role. A meeting in a workspace you do not belong to
  returns `404` — its existence is not disclosed.
- The object storage bucket is private, with public access blocked at the
  bucket level. Objects are reached only through presigned URLs minted after an
  authorization check, valid for 10 minutes by default, or through
  authenticated streaming endpoints.
- Object keys are server-generated UUIDs. A key cannot be guessed from a
  meeting title or a filename, and a leaked URL expires.
- The API token never reaches client-side JavaScript. It is held in an
  encrypted, HTTP-only session cookie and attached by a server-side proxy.
- Passwords are bcrypt-hashed. Magic links are single-use and expire after
  `MAGIC_LINK_TTL_SECONDS` (15 minutes).
- Security headers (`x-content-type-options`, `x-frame-options: DENY`,
  `referrer-policy`, `permissions-policy`, HSTS in production) are set on every
  response.
- Rate limits apply to authentication and to the expensive endpoints.

## Local-only operation

Voice Protocol can run with no external network dependency at all, which for
many organisations is the only acceptable configuration for meeting audio.

1. Run the stack on your own hardware — Compose on one machine is enough
   (see [deployment.md](deployment.md#single-machine-deployment)).
2. Use MinIO for storage instead of S3.
3. Keep transcription and diarization where they already are: local. Whisper and
   pyannote always run on your workers.
4. Point `LLM_BASE_URL` at a local Ollama, vLLM or LM Studio instance.
5. Pre-populate the `/models` volume (`make warm-models`) so nothing needs
   Hugging Face at runtime.
6. Leave `SENTRY_DSN` and `OTEL_EXPORTER_OTLP_ENDPOINT` unset.

In that configuration no audio, no transcript and no summary crosses a network
boundary you do not control.

## Operational recommendations

**Encrypt at rest.** Enable encryption on the bucket (the Terraform module
does), on RDS (likewise), and on ElastiCache. Redis holds task arguments —
meeting ids, not content — but there is no reason to leave it unencrypted.

**Keep transcript content out of logs.** The application does not log it. If
you add logging, keep it that way: log the `meeting_id`, not the text.

**Set a retention policy on day one.** `keep_forever` is the default because
silently deleting a customer's data would be worse, but it is rarely the right
production answer.

**Restrict who can reach the LLM endpoint.** If it is hosted, that egress path
carries transcript content; treat it as a data-processing boundary and document
it in your processing register.

**Record consent outside this system.** Voice Protocol stores no consent flag.
Whether participants agreed to be recorded is a question it cannot answer, and
it should not pretend otherwise.
