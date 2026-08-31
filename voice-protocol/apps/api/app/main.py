"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.middleware import BodySizeLimitMiddleware, RequestContextMiddleware
from app.api.v1.router import api_router
from app.api.v1.system import system_router
from app.core.config import settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import configure_logging, get_logger

logger = get_logger(__name__)


def _init_sentry() -> None:
    if not settings.sentry_dsn:
        return
    try:  # pragma: no cover - exercised in deployments
        import sentry_sdk

        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.environment,
            traces_sample_rate=settings.sentry_traces_sample_rate,
            send_default_pii=False,
        )
        logger.info("sentry.initialised")
    except Exception as exc:  # noqa: BLE001
        logger.warning("sentry.init_failed", error=str(exc)[:200])


def _init_otel(app: FastAPI) -> None:
    if not settings.otel_enabled:
        return
    try:  # pragma: no cover - optional dependency
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(app)
        logger.info("otel.instrumented")
    except Exception as exc:  # noqa: BLE001
        logger.warning("otel.init_failed", error=str(exc)[:200])


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging("api")
    logger.info("api.starting", environment=settings.environment)
    yield
    logger.info("api.stopping")


def create_app() -> FastAPI:
    configure_logging("api")
    _init_sentry()

    app = FastAPI(
        title="Voice Protocol API",
        version="1.0.0",
        description=("Meeting transcription, speaker diarization and structured meeting analysis."),
        docs_url="/docs",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_body_bytes)
    if settings.trusted_hosts and settings.trusted_hosts != ["*"]:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["x-request-id", "content-range", "accept-ranges"],
    )

    app.include_router(system_router)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    _register_exception_handlers(app)
    _init_otel(app)
    return app


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        log = logger.warning if exc.status_code < 500 else logger.error
        log(
            "app.error",
            code=exc.code,
            status=exc.status_code,
            message=exc.message,
            internal_detail=exc.internal_detail,
            path=request.url.path,
        )
        return JSONResponse(status_code=exc.status_code, content=exc.to_payload(request_id))

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        fields = [
            {
                "field": ".".join(str(part) for part in error.get("loc", [])[1:]),
                "issue": error.get("msg"),
            }
            for error in exc.errors()[:10]
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": ErrorCode.VALIDATION_ERROR,
                    "message": "The request could not be validated.",
                    "request_id": request_id,
                    "details": {"fields": fields},
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        code = {
            401: ErrorCode.UNAUTHENTICATED,
            403: ErrorCode.FORBIDDEN,
            404: ErrorCode.NOT_FOUND,
            405: ErrorCode.VALIDATION_ERROR,
            409: ErrorCode.CONFLICT,
            429: ErrorCode.RATE_LIMITED,
        }.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": code, "message": message, "request_id": request_id}},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        logger.exception("app.unhandled_exception", path=request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": ErrorCode.INTERNAL_ERROR,
                    "message": "Something went wrong. The incident has been logged.",
                    "request_id": request_id,
                }
            },
        )


app = create_app()
