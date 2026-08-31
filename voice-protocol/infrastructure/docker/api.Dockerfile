# syntax=docker/dockerfile:1.7
#
# API server and CPU-only workers (media preprocessing, alignment, analysis,
# maintenance). Deliberately excludes torch/whisper/pyannote: those live in
# worker-ai.Dockerfile so this image stays a few hundred MB instead of several GB.
#
# Build context is the repository root:
#   docker build -f infrastructure/docker/api.Dockerfile -t voice-protocol/api .

ARG PYTHON_VERSION=3.12

# --- builder ---------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build

# Only the dependency metadata, so this layer survives source-only changes.
COPY apps/api/pyproject.toml ./pyproject.toml
RUN mkdir -p app && touch app/__init__.py

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# The venv carries dependencies only. Application code is copied into /app
# instead of installed, because prompts/, alembic/ and the migration env
# resolve paths relative to the repository layout.
RUN pip install --upgrade pip setuptools wheel \
    && pip install . \
    && pip uninstall -y voice-protocol-api

# --- runtime ---------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    PATH="/opt/venv/bin:$PATH"

# ffmpeg/ffprobe back the media worker; curl backs the container healthcheck;
# tini reaps the children uvicorn and celery fork.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg curl tini \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 app

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY --chown=app:app apps/api/ /app/
COPY --chown=app:app infrastructure/docker/entrypoint-api.sh /usr/local/bin/entrypoint-api.sh
COPY --chown=app:app infrastructure/docker/entrypoint-worker.sh /usr/local/bin/entrypoint-worker.sh
RUN chmod +x /usr/local/bin/entrypoint-api.sh /usr/local/bin/entrypoint-worker.sh

USER app
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
    CMD curl -fsS http://127.0.0.1:8000/health/live || exit 1

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["/usr/local/bin/entrypoint-api.sh"]
