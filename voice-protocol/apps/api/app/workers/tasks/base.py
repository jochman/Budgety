"""Shared execution wrapper for pipeline stages.

Responsibilities: state transitions, structured logging, metrics, bounded
retries and (on success) enqueueing the next stage. Database sessions are only
opened around short bookkeeping transactions, never around AI work.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import structlog

from app.core.config import settings
from app.core.errors import AppError, ProcessingError
from app.core.logging import get_logger
from app.core.metrics import track_stage
from app.db.session import session_scope
from app.domain.enums import ProcessingStage
from app.services import pipeline

logger = get_logger(__name__)


def run_async(coro: Any) -> Any:
    """Run a coroutine from synchronous worker code.

    Celery workers have no event loop, but the same task can be executed
    eagerly from async code (local development, tests), where ``asyncio.run``
    would explode. In that case the coroutine runs on its own loop in a thread.
    """
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(asyncio.run, coro).result()


@dataclass(slots=True)
class StageContext:
    meeting_id: uuid.UUID
    stage: ProcessingStage
    attempt: int
    result_meta: dict[str, Any] = field(default_factory=dict)
    advance: bool = True

    def progress(self, ratio: float) -> None:
        with session_scope() as session:
            pipeline.report_progress(session, self.meeting_id, self.stage, ratio)


@contextmanager
def stage_execution(task: Any, meeting_id: str, stage: ProcessingStage) -> Iterator[StageContext]:
    meeting_uuid = uuid.UUID(str(meeting_id))
    structlog.contextvars.bind_contextvars(
        meeting_id=str(meeting_uuid), stage=stage.value, task_id=getattr(task.request, "id", None)
    )
    with session_scope() as session:
        job = pipeline.mark_running(session, meeting_uuid, stage)
        attempt = job.attempts

    context = StageContext(meeting_id=meeting_uuid, stage=stage, attempt=attempt)
    logger.info("stage.started", attempt=attempt)
    try:
        with track_stage(stage.value):
            yield context
    except ProcessingError as exc:
        _handle_failure(task, context, exc)
        return
    except AppError as exc:
        _handle_failure(
            task,
            context,
            ProcessingError(
                exc.message, code=exc.code, internal_detail=exc.internal_detail, retryable=False
            ),
        )
        return
    except Exception as exc:  # noqa: BLE001 - anything unexpected is still a stage failure
        _handle_failure(
            task,
            context,
            ProcessingError(
                "Processing failed unexpectedly.",
                code=f"{stage.value.upper()}_FAILED",
                internal_detail=f"{type(exc).__name__}: {exc}",
            ),
        )
        return
    finally:
        structlog.contextvars.unbind_contextvars("meeting_id", "stage", "task_id")

    with session_scope() as session:
        pipeline.mark_succeeded(session, meeting_uuid, stage, result_meta=context.result_meta)
        if context.advance:
            pipeline.advance(session, meeting_uuid, stage)
    logger.info("stage.completed", **{k: v for k, v in context.result_meta.items() if k != "error"})


def _handle_failure(task: Any, context: StageContext, error: ProcessingError) -> None:
    max_retries = settings.task_max_retries
    can_retry = error.retryable and context.attempt < max_retries
    with session_scope() as session:
        pipeline.mark_failed(session, context.meeting_id, context.stage, error, final=not can_retry)
    if can_retry:
        countdown = settings.task_retry_backoff_seconds * (2 ** (context.attempt - 1))
        logger.warning("stage.retrying", attempt=context.attempt, countdown=countdown)
        raise task.retry(countdown=countdown, exc=error, max_retries=max_retries)
