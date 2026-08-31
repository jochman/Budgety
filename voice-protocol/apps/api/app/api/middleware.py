"""HTTP middleware: request ids, structured access logs, metrics, limits."""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import settings
from app.core.errors import ErrorCode
from app.core.logging import get_logger, request_id_ctx
from app.core.metrics import http_request_duration, http_requests_total

logger = get_logger("api.access")

SAFE_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "x-xss-protection": "0",
    "cross-origin-opener-policy": "same-origin",
    "permissions-policy": "camera=(), geolocation=(), microphone=(self)",
}


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        token = request_id_ctx.set(request_id)
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            duration = time.perf_counter() - started
            logger.exception(
                "http.request_failed",
                method=request.method,
                path=request.url.path,
                duration_ms=round(duration * 1000, 2),
            )
            request_id_ctx.reset(token)
            raise

        duration = time.perf_counter() - started
        route = request.scope.get("route")
        path_template = getattr(route, "path", request.url.path)
        http_requests_total.labels(
            method=request.method, path=path_template, status=str(response.status_code)
        ).inc()
        http_request_duration.labels(method=request.method, path=path_template).observe(duration)
        response.headers["x-request-id"] = request_id
        for header, value in SAFE_HEADERS.items():
            response.headers.setdefault(header, value)
        if settings.is_production:
            response.headers.setdefault(
                "strict-transport-security", "max-age=31536000; includeSubDomains"
            )
        if request.url.path not in {"/health/live", "/health/ready", "/metrics"}:
            logger.info(
                "http.request",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                duration_ms=round(duration * 1000, 2),
            )
        request_id_ctx.reset(token)
        return response


class BodySizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject oversized JSON bodies early.

    Recordings never pass through the API — they are uploaded straight to
    object storage — so a small limit is correct here.
    """

    def __init__(self, app, max_bytes: int) -> None:  # noqa: ANN001
        super().__init__(app)
        self.max_bytes = max_bytes

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit() and int(content_length) > self.max_bytes:
            return JSONResponse(
                status_code=413,
                content={
                    "error": {
                        "code": ErrorCode.PAYLOAD_TOO_LARGE,
                        "message": "Request body is too large.",
                        "request_id": getattr(request.state, "request_id", None),
                    }
                },
            )
        return await call_next(request)
