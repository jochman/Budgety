#!/usr/bin/env bash
# API entrypoint. Runs Gunicorn with Uvicorn workers in production and a
# single reloading Uvicorn process everywhere else.
set -euo pipefail

HOST="${API_HOST:-0.0.0.0}"
PORT="${API_PORT:-8000}"
WORKERS="${API_WORKERS:-2}"
TIMEOUT="${API_TIMEOUT:-120}"

# Migrations are opt-in: a Kubernetes deployment runs them as a Job instead, so
# that N replicas do not race each other on rollout.
if [[ "${RUN_MIGRATIONS:-false}" == "true" ]]; then
  echo "[entrypoint] applying database migrations"
  alembic upgrade head
fi

if [[ "${ENVIRONMENT:-local}" == "local" && "${API_RELOAD:-true}" == "true" ]]; then
  echo "[entrypoint] starting uvicorn with autoreload on ${HOST}:${PORT}"
  exec uvicorn app.main:app --host "${HOST}" --port "${PORT}" --reload --reload-dir /app/app
fi

echo "[entrypoint] starting gunicorn with ${WORKERS} uvicorn workers on ${HOST}:${PORT}"
exec gunicorn app.main:app \
  --worker-class uvicorn.workers.UvicornWorker \
  --workers "${WORKERS}" \
  --bind "${HOST}:${PORT}" \
  --timeout "${TIMEOUT}" \
  --graceful-timeout 30 \
  --keep-alive 75 \
  --access-logfile - \
  --error-logfile - \
  --log-level "$(echo "${LOG_LEVEL:-info}" | tr '[:upper:]' '[:lower:]')"
