"""Transcription stage (faster-whisper).

Runs on the transcription queue, which deployments can pin to GPU nodes. The
raw result is persisted as an immutable artifact before anything downstream
runs, so diarization or analysis can be retried without transcribing again.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from typing import Any

from sqlalchemy import delete

from app.core.errors import ErrorCode, ProcessingError
from app.core.logging import get_logger
from app.db.models import Meeting, TranscriptSegment
from app.db.session import session_scope
from app.domain import keys
from app.domain.enums import ProcessingStage
from app.services.storage import get_storage
from app.workers.celery_app import TASK_TRANSCRIBE, celery_app
from app.workers.tasks.base import stage_execution

logger = get_logger(__name__)


@celery_app.task(name=TASK_TRANSCRIBE, bind=True, max_retries=3)
def transcribe(self: Any, meeting_id: str, force: bool = False) -> None:
    from app.ai import transcription as engine

    with stage_execution(self, meeting_id, ProcessingStage.TRANSCRIPTION) as ctx:
        storage = get_storage()
        with session_scope() as session:
            meeting = session.get(Meeting, ctx.meeting_id)
            if meeting is None:
                raise ProcessingError(
                    "Meeting not found.", code=ErrorCode.NOT_FOUND, retryable=False
                )
            workspace_id = meeting.workspace_id
            normalized_key = meeting.normalized_audio_object_key
            language = meeting.language
            duration = meeting.duration_seconds

        if not normalized_key:
            raise ProcessingError(
                "Audio preparation has not completed yet.",
                code=ErrorCode.STAGE_NOT_READY,
                retryable=False,
            )

        artifact_key = keys.transcript_artifact_key(workspace_id, ctx.meeting_id)
        if not force and storage.exists(artifact_key):
            logger.info("transcription.skipped_existing", key=artifact_key)
            ctx.result_meta = {"skipped": True, "artifact_key": artifact_key}
            return

        audio_path = storage.download_to_temp(normalized_key, suffix=".wav")
        started = time.perf_counter()
        try:
            result = engine.transcribe(
                audio_path,
                language=language,
                progress=_throttled_progress(ctx),
                total_duration=duration,
            )
        finally:
            if os.path.exists(audio_path):
                try:
                    os.remove(audio_path)
                except OSError:  # pragma: no cover
                    logger.warning("transcription.temp_cleanup_failed")

        payload = {
            "model": result.model,
            "device": result.device,
            "compute_type": result.compute_type,
            "language": result.language,
            "language_probability": result.language_probability,
            "duration_seconds": result.duration_seconds,
            "segments": [
                {
                    "start": round(segment.start, 3),
                    "end": round(segment.end, 3),
                    "text": segment.text,
                    "confidence": segment.confidence,
                    "words": [word.as_dict() for word in segment.words],
                }
                for segment in result.segments
            ],
        }
        storage.put_bytes(
            artifact_key,
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            content_type="application/json",
        )

        # Make the transcript visible immediately; alignment refines speakers.
        with session_scope() as session:
            session.execute(
                delete(TranscriptSegment).where(TranscriptSegment.meeting_id == ctx.meeting_id)
            )
            rows = [
                {
                    "id": uuid.uuid4(),
                    "meeting_id": ctx.meeting_id,
                    "speaker_id": None,
                    "sequence_number": index,
                    "start_seconds": segment.start,
                    "end_seconds": segment.end,
                    "text": segment.text,
                    "confidence": segment.confidence,
                    "words": [word.as_dict() for word in segment.words] or None,
                    "edited_by_user": False,
                    "speaker_overridden": False,
                }
                for index, segment in enumerate(result.segments)
            ]
            for start in range(0, len(rows), 500):
                session.bulk_insert_mappings(TranscriptSegment, rows[start : start + 500])

            meeting = session.get(Meeting, ctx.meeting_id)
            if meeting is not None:
                meeting.detected_language = result.language
                if result.duration_seconds:
                    meeting.duration_seconds = result.duration_seconds
                metrics = dict(meeting.metrics or {})
                metrics["transcription_seconds"] = round(time.perf_counter() - started, 2)
                metrics["transcription_model"] = result.model
                metrics["transcription_device"] = result.device
                meeting.metrics = metrics

        ctx.result_meta = {
            "artifact_key": artifact_key,
            "segments": len(result.segments),
            "language": result.language,
            "compute_seconds": round(result.compute_seconds, 2),
        }


def _throttled_progress(ctx: Any):
    state = {"last": 0.0}

    def report(ratio: float) -> None:
        if ratio - state["last"] < 0.05:
            return
        state["last"] = ratio
        ctx.progress(ratio)

    return report
