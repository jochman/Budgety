"""Housekeeping tasks: retention sweeps and queue-depth metrics."""

from __future__ import annotations

from typing import Any

import redis

from app.core.config import settings
from app.core.logging import get_logger
from app.core.metrics import gpu_utilization, queue_depth
from app.db.session import session_scope
from app.services.retention import apply_retention
from app.workers.celery_app import (
    ALL_QUEUES,
    TASK_QUEUE_DEPTH,
    TASK_RETENTION_SWEEP,
    celery_app,
)

logger = get_logger(__name__)


@celery_app.task(name=TASK_RETENTION_SWEEP)
def retention_sweep() -> dict[str, int]:
    with session_scope() as session:
        report = apply_retention(session)
    return {
        "recordings_deleted": report.recordings_deleted,
        "meetings_soft_deleted": report.meetings_soft_deleted,
        "meetings_purged": report.meetings_purged,
    }


@celery_app.task(name=TASK_QUEUE_DEPTH)
def publish_queue_depth() -> dict[str, int]:
    """Expose pending task counts so autoscalers can react to backlog."""
    depths: dict[str, int] = {}
    client: Any = None
    try:
        client = redis.Redis.from_url(settings.broker_url)
        for queue in ALL_QUEUES:
            try:
                depths[queue] = int(client.llen(queue))
                queue_depth.labels(queue=queue).set(depths[queue])
            except Exception:  # noqa: BLE001 - a missing queue is simply empty
                depths[queue] = 0
    except Exception as exc:  # noqa: BLE001 - metrics must never break the worker
        logger.warning("maintenance.queue_depth_failed", error=str(exc)[:200])
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass

    from app.ai.devices import gpu_utilization as read_gpu

    for device, value in read_gpu().items():
        gpu_utilization.labels(device=device).set(value)
    return depths
