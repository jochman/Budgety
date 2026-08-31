# Deployment

Running Voice Protocol somewhere real: images, Kubernetes, GPU capacity,
migrations, scaling, and what to do when something breaks.

- [Images](#images)
- [Prerequisites](#prerequisites)
- [First deploy](#first-deploy)
- [Configuration and secrets](#configuration-and-secrets)
- [GPU capacity](#gpu-capacity)
- [Migrations](#migrations)
- [Scaling](#scaling)
- [Observability](#observability)
- [Runbook](#runbook)
- [Single-machine deployment](#single-machine-deployment)

## Images

Three images, built from the repository root as context:

| Image | Dockerfile | Runs |
| --- | --- | --- |
| `voice-protocol-api` | `infrastructure/docker/api.Dockerfile` | API, media/analysis/maintenance workers, beat, migrations |
| `voice-protocol-worker-ai` | `infrastructure/docker/worker-ai.Dockerfile` | Transcription and diarization |
| `voice-protocol-web` | `infrastructure/docker/web.Dockerfile` | Next.js |

The AI image builds in a CPU and a CUDA variant from the same Dockerfile; the
only difference is which PyTorch wheel index it installs from:

```bash
docker build -f infrastructure/docker/worker-ai.Dockerfile \
  --build-arg TORCH_INDEX_URL=https://download.pytorch.org/whl/cu124 \
  -t voice-protocol/worker-ai:cuda .
```

There is no CUDA base image. The torch wheels vendor their own CUDA and cuDNN
shared objects, and `LD_LIBRARY_PATH` in the runtime stage points CTranslate2
(faster-whisper's backend) at them. The host still needs a driver and the
NVIDIA Container Toolkit.

All three images run as UID 10001, drop every capability, and work with a
read-only root filesystem. Anything that needs to write — ffmpeg scratch space,
the celery beat schedule, the Next.js cache — writes to a mounted `emptyDir`.

`make build-images` builds all three locally. The
[release workflow](../../.github/workflows/voice-protocol-release.yml) publishes
them to GHCR on a `voice-protocol-v*` tag, with SBOM, provenance attestation and
a Trivy scan.

## Prerequisites

| Dependency | Notes |
| --- | --- |
| PostgreSQL 16 | Managed (RDS, Cloud SQL) is strongly preferred |
| Redis 7 | Celery broker **and** result backend. `maxmemory-policy` must be `noeviction` — queued jobs are not a cache |
| S3-compatible storage | Private bucket, CORS configured for your web origin, `ETag` exposed |
| An OpenAI-compatible LLM endpoint | Hosted or self-hosted |
| A Hugging Face token | With the pyannote model terms accepted |
| GPU nodes | Optional but transformative; see below |

[`infrastructure/terraform/`](../infrastructure/terraform/) provisions the AWS
versions of the first three plus the IAM role, and gets the S3 CORS and
lifecycle rules right — those are easy to miss and break direct uploads in ways
that look like application bugs.

## First deploy

```bash
kubectl apply -f infrastructure/kubernetes/base/namespace.yaml

# Secrets are created out of band; secret.example.yaml is a template only.
kubectl -n voice-protocol create secret generic voice-protocol-secrets \
  --from-literal=SECRET_KEY="$(openssl rand -hex 32)" \
  --from-literal=INTERNAL_AUTH_SECRET="$(openssl rand -hex 32)" \
  --from-literal=AUTH_SECRET="$(openssl rand -hex 32)" \
  --from-literal=DATABASE_URL="$(terraform -chdir=infrastructure/terraform output -raw database_url)" \
  --from-literal=REDIS_URL="$(terraform -chdir=infrastructure/terraform output -raw redis_url)" \
  --from-literal=LLM_BASE_URL='https://api.openai.com/v1' \
  --from-literal=LLM_API_KEY='sk-…' \
  --from-literal=HF_TOKEN='hf_…'

# Schema first, then the workloads.
kubectl -n voice-protocol apply -f infrastructure/kubernetes/base/migrate-job.yaml
kubectl -n voice-protocol wait --for=condition=complete job/voice-protocol-migrate --timeout=10m

kubectl apply -k infrastructure/kubernetes/overlays/production
```

Edit `overlays/production/hosts.yaml` first — it holds every hostname
(`NEXTAUTH_URL`, `CORS_ORIGINS`, `TRUSTED_HOSTS`, both Ingresses) in one place.

Verify:

```bash
kubectl -n voice-protocol get pods
kubectl -n voice-protocol exec deploy/voice-protocol-api -- \
  curl -s localhost:8000/health/ready | jq
```

## Configuration and secrets

`voice-protocol-config` (ConfigMap) holds everything non-sensitive;
`voice-protocol-secrets` holds the rest. Every deployment pulls both with
`envFrom`, so there is one place to change a setting.

Three rules worth stating plainly:

**`INTERNAL_AUTH_SECRET` must be byte-identical in the API and the web
deployment.** Google sign-in fails with an opaque 401 if it is not, because the
Next.js server cannot authenticate its token-exchange call.

**Do not use static S3 credentials.** The `voice-protocol-api` service account
is annotated with an IRSA role; leave `S3_ACCESS_KEY` and `S3_SECRET_KEY` empty
and boto3 picks the role up automatically.

**Do not apply `secret.example.yaml`.** It is a template. In production, point
External Secrets Operator or the Secrets Store CSI driver at your secret
manager so nothing sensitive is stored in etcd in plaintext.

Rotating `SECRET_KEY` invalidates every issued API token and outstanding magic
link. Rotating `AUTH_SECRET` signs everyone out. Both are safe operations, just
not silent ones.

## GPU capacity

Transcription and diarization are the only workloads that need a GPU, and they
are scheduled onto a dedicated node group:

```bash
kubectl label  nodes <node> voice-protocol.io/gpu=true
kubectl taint  nodes <node> nvidia.com/gpu=true:NoSchedule
```

The GPU deployments carry the matching `nodeSelector` and toleration. Nothing
else can land there, and they cannot land anywhere else.

**Model weights** live on a `ReadWriteMany` PVC mounted at `/models` and shared
by the replicas, so a scale-up starts warm instead of pulling several gigabytes
from Hugging Face. On EKS that is an EFS access point. If your cluster has no
RWX storage class, drop the PVC and rely on the `warm-models` init container
with node-local storage — you pay the download once per node instead of once
per cluster.

**The init container matters.** `warm-models.py` downloads and loads the model
before the worker container starts, so a pod never registers with the broker,
accepts a job, and *then* makes a user wait ten minutes for a download. It
fails the pod if the weights cannot be fetched, which surfaces a bad
`HF_TOKEN` at rollout instead of mid-pipeline.

**Sizing.** `large-v3` at `float16` needs roughly 10 GB of VRAM; the deployment
requests 8 GiB of system memory and one GPU. For smaller cards use
`WHISPER_MODEL=medium` or `WHISPER_COMPUTE_TYPE=int8_float16`. Both roles run
Celery's `solo` pool: one model per process, because a prefork child would load
a second copy.

**No GPU at all?** Set `QUEUE_TRANSCRIPTION=transcription_cpu` and
`QUEUE_DIARIZATION=diarization_cpu`, deploy the CPU variant of the AI image
with `WHISPER_DEVICE=cpu` and `WHISPER_COMPUTE_TYPE=int8`, and expect roughly
real-time transcription rather than 10–30× faster than real time.

## Migrations

Migrations run as a Job, never from an API replica. `RUN_MIGRATIONS` is `false`
in the deployment for exactly that reason: four replicas rolling out
simultaneously would race each other on `alembic upgrade`.

```bash
kubectl -n voice-protocol delete job voice-protocol-migrate --ignore-not-found
kubectl -n voice-protocol apply -f infrastructure/kubernetes/base/migrate-job.yaml
kubectl -n voice-protocol wait --for=condition=complete job/voice-protocol-migrate --timeout=10m
```

With Helm this becomes a `pre-upgrade` hook. With Argo CD, a `PreSync` hook.

Write migrations to be backwards-compatible with the running version, because
for the duration of a rolling update both versions are live: add a nullable
column, deploy code that writes it, backfill, then make it non-null in a later
release. CI enforces that `upgrade`, `downgrade` and `upgrade` all succeed
against real PostgreSQL, and that the models have not drifted from the
migrations (`alembic check`).

## Scaling

| Component | Signal | Range |
| --- | --- | --- |
| `api` | CPU 70% (HPA) | 3–20 |
| `web` | CPU 70% (HPA) | 2–10 |
| `worker-media` | `media` queue depth (KEDA) | 1–20 |
| `worker-analysis` | `analysis` queue depth (KEDA) | 1–20 |
| `worker-transcription` | `transcription_gpu` depth (KEDA) | **0**–8 |
| `worker-diarization` | `diarization_gpu` depth (KEDA) | **0**–8 |
| `worker-maintenance`, `beat` | — | 1, fixed |

CPU utilisation is the wrong signal for a queue consumer: a GPU worker
saturating its accelerator looks idle on CPU, and an empty queue should release
an expensive node rather than keep it warm. KEDA scales on Redis list length
instead, and lets the GPU roles reach zero.

The GPU `ScaledObject`s use a 900-second cooldown and stabilisation window.
That is deliberate: model load takes minutes and a long transcription takes
much longer, so aggressive scale-down would evict work that is nearly finished.

`beat` must stay at exactly one replica — a second scheduler doubles every
periodic task. Its deployment uses the `Recreate` strategy so that stays true
during a rollout.

Termination grace periods are set to match the work: 60s for the API (SSE
connections drain), 600s for media, 3600s for the GPU roles. With
`task_acks_late`, a killed job returns to the queue rather than disappearing,
but finishing it is far cheaper than repeating it.

## Observability

**Metrics.** Both the API and the workers expose Prometheus metrics on
`/metrics`; the API pods carry the `prometheus.io/scrape` annotations. Worth
alerting on:

| Signal | Why |
| --- | --- |
| `stage_failures_total` by `stage` and `code` | A spike in `DIARIZATION_FAILED` usually means an expired `HF_TOKEN` |
| Queue depth without matching worker replicas | KEDA or the GPU node group is not scaling |
| `meetings_processed_total{result="failed"}` rate | User-visible failure rate |
| Stage duration p95 | Regression after a model or instance-type change |
| LLM token counters | Cost, and a proxy for prompt bloat |

**Logs** are structured JSON with `service`, `request_id`, `meeting_id` and
`stage`. Every API response carries `x-request-id`; to trace one user complaint
end to end, that is the field to search.

**Traces** are opt-in: `OTEL_ENABLED=true` plus `OTEL_EXPORTER_OTLP_ENDPOINT`
instruments FastAPI and SQLAlchemy. The dependencies are in the `[otel]` extra,
so a deployment that does not want them does not carry them.

**Errors** go to Sentry when `SENTRY_DSN` is set, with `send_default_pii=False`.

## Runbook

### Meetings are stuck in `queued`

No worker is consuming the queue. Check that the queue names match:

```bash
kubectl -n voice-protocol exec deploy/voice-protocol-api -- \
  celery -A app.workers.celery_app:celery_app inspect active_queues
```

The most common cause is a `QUEUE_TRANSCRIPTION` in the ConfigMap that does not
match the queue the worker actually subscribes to — the API enqueues to
`transcription_gpu` while a worker listens on `transcription_cpu`, and nothing
errors. Nothing happens either.

### Diarization always fails

Almost always the Hugging Face token. `HF_TOKEN` must be set *and* the account
must have accepted the model's terms on huggingface.co. The stage fails with
`DIARIZATION_FAILED` and a non-retryable error rather than silently returning
one speaker — check `processing_jobs.internal_error` for the underlying
message.

### Uploads fail in the browser but the API looks fine

CORS on the bucket. The browser PUTs directly to storage, so the *bucket* must
allow your web origin and expose `ETag` (multipart completion needs it). Verify
with `aws s3api get-bucket-cors --bucket <name>`; the Terraform module sets it
correctly.

### The processing screen never updates

SSE is being buffered. Confirm the ingress has
`nginx.ingress.kubernetes.io/proxy-buffering: "off"` and a read timeout longer
than the stream. The API already sends `x-accel-buffering: no`, but a proxy in
front of it may not honour that.

### Analysis fails with `LLM_INVALID_OUTPUT`

The model never produced schema-valid JSON across `LLM_MAX_RETRIES` attempts.
Small local models are the usual cause. The raw response is in the worker logs.
Either use a model that supports `response_format: json_schema`, or lower
`LLM_CHUNK_TOKENS` so each request is simpler. Nothing partial is persisted.

### A meeting failed at one stage

Retry that stage alone rather than reprocessing:

```
POST /api/v1/meetings/{id}/retry?stage=diarization
```

Everything before it is already `succeeded` and stays that way. The UI exposes
this as a per-stage button on the processing panel.

### Database connections exhausted

Each API replica holds `DB_POOL_SIZE + DB_MAX_OVERFLOW` connections, and every
worker process holds its own. Multiply by replica count before scaling up.
Reduce the pool, add PgBouncer in transaction mode, or raise
`max_connections` — the Terraform parameter group sets it to 500 for this
reason.

## Single-machine deployment

For a small team or an air-gapped environment, Compose on one reasonably large
box is a legitimate deployment, not just a dev setup:

```bash
cp .env.example .env
# set ENVIRONMENT=production, real secrets, and a real NEXTAUTH_URL
docker compose --profile ai up -d
```

Point `LLM_BASE_URL` at a local Ollama or vLLM instance and no audio, no
transcript and no summary ever leaves the machine. Put a TLS-terminating
reverse proxy in front of `web`, back up the `postgres-data` and `minio-data`
volumes, and you have a complete system. See
[docs/privacy.md](privacy.md#local-only-operation).
