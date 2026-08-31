# syntax=docker/dockerfile:1.7
#
# Transcription (faster-whisper) and diarization (pyannote.audio) workers.
#
# One Dockerfile builds both the CPU and the GPU variant; the difference is the
# PyTorch wheel index:
#
#   CPU:  --build-arg TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu
#   CUDA: --build-arg TORCH_INDEX_URL=https://download.pytorch.org/whl/cu124
#
# The CUDA variant needs no CUDA base image: the torch wheels vendor their own
# CUDA and cuDNN shared objects, and LD_LIBRARY_PATH below points CTranslate2
# (faster-whisper's runtime) at them. The host still needs a recent driver and
# the NVIDIA container toolkit.
#
# Build context is the repository root:
#   docker build -f infrastructure/docker/worker-ai.Dockerfile -t voice-protocol/worker-ai .

ARG PYTHON_VERSION=3.12

# --- builder ---------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS builder

ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build

COPY apps/api/pyproject.toml ./pyproject.toml
RUN mkdir -p app && touch app/__init__.py

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Torch first and from its own index, so the generic dependency resolution below
# does not pull the default (CUDA) build over a deliberately chosen CPU one.
RUN pip install --upgrade pip setuptools wheel \
    && pip install --index-url "${TORCH_INDEX_URL}" torch torchaudio

# As in api.Dockerfile: dependencies only, application code is copied in.
RUN pip install ".[ai]" && pip uninstall -y voice-protocol-api

# --- runtime ---------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    PATH="/opt/venv/bin:$PATH" \
    HF_HOME=/models/huggingface \
    TORCH_HOME=/models/torch \
    OMP_NUM_THREADS=4

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libsndfile1 tini \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 app

COPY --from=builder /opt/venv /opt/venv

# CTranslate2 dlopen()s libcudnn/libcublas by soname; the torch wheels ship them
# under site-packages/nvidia. Harmless on the CPU build, where the tree is absent.
ENV LD_LIBRARY_PATH=/opt/venv/lib/python3.12/site-packages/nvidia/cudnn/lib:/opt/venv/lib/python3.12/site-packages/nvidia/cublas/lib:/opt/venv/lib/python3.12/site-packages/nvidia/cuda_runtime/lib

# Model weights are large and slow to download. Mount a persistent volume (or a
# ReadWriteMany PVC shared by the replicas) here to survive restarts.
RUN mkdir -p /models/huggingface /models/torch /models/whisper && chown -R app:app /models
VOLUME ["/models"]

WORKDIR /app
COPY --chown=app:app apps/api/ /app/
COPY --chown=app:app infrastructure/docker/entrypoint-worker.sh /usr/local/bin/entrypoint-worker.sh
COPY --chown=app:app infrastructure/docker/warm-models.py /usr/local/bin/warm-models.py
RUN chmod +x /usr/local/bin/entrypoint-worker.sh

USER app

# Celery workers answer a broker ping; there is no port to probe.
HEALTHCHECK --interval=60s --timeout=20s --start-period=300s --retries=3 \
    CMD celery -A app.workers.celery_app:celery_app inspect ping -d "${WORKER_ROLE:-all}@$(hostname)" || exit 1

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["/usr/local/bin/entrypoint-worker.sh"]
