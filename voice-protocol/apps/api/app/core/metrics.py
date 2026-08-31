"""Prometheus metrics used by both the API and the workers."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, multiprocess

from app.core.config import settings

REGISTRY = CollectorRegistry()

http_requests_total = Counter(
    "vp_http_requests_total",
    "HTTP requests handled by the API",
    ["method", "path", "status"],
    registry=REGISTRY,
)
http_request_duration = Histogram(
    "vp_http_request_duration_seconds",
    "HTTP request duration",
    ["method", "path"],
    registry=REGISTRY,
)
meetings_processed_total = Counter(
    "vp_meetings_processed_total",
    "Meetings that reached a terminal pipeline state",
    ["result"],
    registry=REGISTRY,
)
stage_duration_seconds = Histogram(
    "vp_pipeline_stage_duration_seconds",
    "Duration of a pipeline stage",
    ["stage"],
    buckets=(1, 5, 15, 30, 60, 120, 300, 600, 1800, 3600, 7200),
    registry=REGISTRY,
)
stage_failures_total = Counter(
    "vp_pipeline_stage_failures_total",
    "Pipeline stage failures",
    ["stage", "code"],
    registry=REGISTRY,
)
recording_duration_seconds = Histogram(
    "vp_recording_duration_seconds",
    "Duration of processed recordings",
    buckets=(60, 300, 900, 1800, 3600, 7200, 14400),
    registry=REGISTRY,
)
llm_tokens_total = Counter(
    "vp_llm_tokens_total",
    "LLM token usage",
    ["model", "direction"],
    registry=REGISTRY,
)
llm_requests_total = Counter(
    "vp_llm_requests_total",
    "LLM requests",
    ["model", "outcome"],
    registry=REGISTRY,
)
queue_depth = Gauge(
    "vp_queue_depth",
    "Pending tasks per Celery queue",
    ["queue"],
    registry=REGISTRY,
)
gpu_utilization = Gauge(
    "vp_gpu_utilization_percent",
    "GPU utilization reported by AI workers",
    ["device"],
    registry=REGISTRY,
)


@contextmanager
def track_stage(stage: str) -> Iterator[None]:
    started = time.perf_counter()
    try:
        yield
    finally:
        stage_duration_seconds.labels(stage=stage).observe(time.perf_counter() - started)


def render_metrics() -> tuple[bytes, str]:
    from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

    registry = REGISTRY
    import os

    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
    if not settings.metrics_enabled:
        return b"", CONTENT_TYPE_LATEST
    return generate_latest(registry), CONTENT_TYPE_LATEST
