"""Liveness, readiness and metrics endpoints (outside the versioned API)."""

from __future__ import annotations

from fastapi import APIRouter, Response
from sqlalchemy import text

from app.core.config import settings
from app.core.logging import get_logger
from app.core.metrics import render_metrics
from app.db.session import get_async_engine

logger = get_logger(__name__)
system_router = APIRouter(tags=["system"])


@system_router.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "ok", "service": settings.service_name}


@system_router.get("/health/ready")
async def ready(response: Response) -> dict[str, object]:
    """Verify the dependencies the API cannot serve traffic without."""
    checks: dict[str, str] = {}
    healthy = True

    try:
        engine = get_async_engine()
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001
        healthy = False
        checks["database"] = "unavailable"
        logger.warning("health.database_unavailable", error=str(exc)[:200])

    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(settings.redis_url, socket_timeout=1)
        await client.ping()
        await client.aclose()
        checks["redis"] = "ok"
    except Exception as exc:  # noqa: BLE001
        healthy = False
        checks["redis"] = "unavailable"
        logger.warning("health.redis_unavailable", error=str(exc)[:200])

    if not healthy:
        response.status_code = 503
    return {"status": "ok" if healthy else "degraded", "checks": checks}


@system_router.get("/metrics")
async def metrics() -> Response:
    payload, content_type = render_metrics()
    return Response(content=payload, media_type=content_type)
