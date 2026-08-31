"""Redis-backed fixed-window rate limiting with a safe in-process fallback."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import Request

from app.core.config import settings
from app.core.errors import RateLimitedError
from app.core.logging import get_logger

logger = get_logger(__name__)

_local_buckets: dict[str, deque[float]] = defaultdict(deque)
_redis_client = None
_redis_failed = False


def _client():
    global _redis_client, _redis_failed
    if _redis_failed:
        return None
    if _redis_client is None:
        try:
            import redis

            _redis_client = redis.Redis.from_url(settings.redis_url, socket_timeout=0.25)
            _redis_client.ping()
        except Exception as exc:  # noqa: BLE001 - degrade, never block traffic
            logger.warning("rate_limit.redis_unavailable", error=str(exc)[:200])
            _redis_failed = True
            return None
    return _redis_client


def _allow(key: str, limit: int, window: int) -> bool:
    client = _client()
    if client is not None:
        try:
            bucket = f"rl:{key}:{int(time.time() // window)}"
            count = client.incr(bucket)
            if count == 1:
                client.expire(bucket, window)
            return int(count) <= limit
        except Exception:  # noqa: BLE001 - fall through to local limiter
            pass
    now = time.time()
    entries = _local_buckets[key]
    while entries and now - entries[0] > window:
        entries.popleft()
    if len(entries) >= limit:
        return False
    entries.append(now)
    return True


def rate_limit(
    request: Request,
    *,
    scope: str,
    limit: int | None = None,
    window: int | None = None,
    identifier: str | None = None,
) -> None:
    if not settings.rate_limit_enabled:
        return
    who = identifier or (request.client.host if request.client else "anonymous")
    if not _allow(
        f"{scope}:{who}",
        limit or settings.rate_limit_requests,
        window or settings.rate_limit_window_seconds,
    ):
        raise RateLimitedError("Too many requests. Please slow down and try again.")


def reset_state() -> None:
    """Test helper."""
    _local_buckets.clear()
