"""LLM analysis stage.

This is the only stage that runs when a user renames speakers: it reuses the
existing speaker-labelled transcript and regenerates the derived outputs.
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.core.errors import ErrorCode, ProcessingError
from app.core.logging import get_logger
from app.db.models import Meeting
from app.db.session import session_scope
from app.domain.enums import ProcessingStage
from app.llm.factory import get_llm_provider
from app.services import analysis_store
from app.services.analysis import analyze_meeting
from app.workers.celery_app import TASK_ANALYZE, celery_app
from app.workers.tasks.base import stage_execution

logger = get_logger(__name__)


@celery_app.task(name=TASK_ANALYZE, bind=True, max_retries=3)
def analyze(self: Any, meeting_id: str, force: bool = False) -> None:
    with stage_execution(self, meeting_id, ProcessingStage.ANALYSIS) as ctx:
        with session_scope() as session:
            meeting = session.get(Meeting, ctx.meeting_id)
            if meeting is None:
                raise ProcessingError(
                    "Meeting not found.", code=ErrorCode.NOT_FOUND, retryable=False
                )
            request = analysis_store.build_request(session, meeting)

        ctx.progress(0.1)
        provider = get_llm_provider()
        try:
            result = asyncio.run(analyze_meeting(request, provider))
        finally:
            close = getattr(provider, "aclose", None)
            if close is not None:
                try:
                    asyncio.run(close())
                except Exception:  # noqa: BLE001 - closing must not mask failures
                    logger.debug("analysis.provider_close_failed")
        ctx.progress(0.9)

        with session_scope() as session:
            meeting = session.get(Meeting, ctx.meeting_id)
            if meeting is None:
                raise ProcessingError(
                    "Meeting not found.", code=ErrorCode.NOT_FOUND, retryable=False
                )
            analysis_store.persist(session, meeting, result)

        ctx.result_meta = {
            "chunks": result.chunk_count,
            "input_tokens": result.usage.input_tokens,
            "output_tokens": result.usage.output_tokens,
            "model": result.model,
            "provider": result.provider,
            "decisions": len(result.output.decisions),
            "action_items": len(result.output.action_items),
        }
