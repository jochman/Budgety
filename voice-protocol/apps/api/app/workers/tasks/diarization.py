"""Diarization stage (pyannote.audio).

Failures are recorded as failures. The pipeline never falls back to "one
speaker", which would be indistinguishable from a genuine single-speaker
recording.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

from app.core.errors import ErrorCode, ProcessingError
from app.core.logging import get_logger
from app.db.models import Meeting
from app.db.session import session_scope
from app.domain import keys
from app.domain.enums import DiarizationOutcome, ProcessingStage
from app.services.storage import get_storage
from app.workers.celery_app import TASK_DIARIZE, celery_app
from app.workers.tasks.base import stage_execution

logger = get_logger(__name__)


@celery_app.task(name=TASK_DIARIZE, bind=True, max_retries=3)
def diarize(self: Any, meeting_id: str, force: bool = False) -> None:
    from app.ai import diarization as engine

    with stage_execution(self, meeting_id, ProcessingStage.DIARIZATION) as ctx:
        storage = get_storage()
        with session_scope() as session:
            meeting = session.get(Meeting, ctx.meeting_id)
            if meeting is None:
                raise ProcessingError(
                    "Meeting not found.", code=ErrorCode.NOT_FOUND, retryable=False
                )
            workspace_id = meeting.workspace_id
            normalized_key = meeting.normalized_audio_object_key
            expected = meeting.expected_speakers
            min_speakers = meeting.min_speakers
            max_speakers = meeting.max_speakers

        if not normalized_key:
            raise ProcessingError(
                "Audio preparation has not completed yet.",
                code=ErrorCode.STAGE_NOT_READY,
                retryable=False,
            )

        artifact_key = keys.diarization_artifact_key(workspace_id, ctx.meeting_id)
        if not force and storage.exists(artifact_key):
            logger.info("diarization.skipped_existing", key=artifact_key)
            with session_scope() as session:
                meeting = session.get(Meeting, ctx.meeting_id)
                if meeting is not None:
                    meeting.diarization_outcome = DiarizationOutcome.SUCCEEDED
            ctx.result_meta = {"skipped": True, "artifact_key": artifact_key}
            return

        audio_path = storage.download_to_temp(normalized_key, suffix=".wav")
        started = time.perf_counter()
        try:
            result = engine.diarize(
                audio_path,
                num_speakers=expected,
                min_speakers=min_speakers,
                max_speakers=max_speakers,
            )
        finally:
            if os.path.exists(audio_path):
                try:
                    os.remove(audio_path)
                except OSError:  # pragma: no cover
                    logger.warning("diarization.temp_cleanup_failed")

        turns = engine.normalize_labels(result.turns)
        payload = {
            "model": result.model,
            "device": result.device,
            "speaker_count": result.speaker_count,
            "constraints": {
                "num_speakers": expected,
                "min_speakers": min_speakers,
                "max_speakers": max_speakers,
            },
            "turns": [
                {"start": round(turn.start, 3), "end": round(turn.end, 3), "speaker": turn.speaker}
                for turn in turns
            ],
        }
        storage.put_bytes(
            artifact_key,
            json.dumps(payload).encode("utf-8"),
            content_type="application/json",
        )

        with session_scope() as session:
            meeting = session.get(Meeting, ctx.meeting_id)
            if meeting is not None:
                meeting.diarization_outcome = DiarizationOutcome.SUCCEEDED
                metrics = dict(meeting.metrics or {})
                metrics["diarization_seconds"] = round(time.perf_counter() - started, 2)
                metrics["diarization_model"] = result.model
                metrics["diarization_device"] = result.device
                metrics["speaker_count"] = result.speaker_count
                meeting.metrics = metrics

        ctx.result_meta = {
            "artifact_key": artifact_key,
            "speaker_count": result.speaker_count,
            "turns": len(turns),
            "compute_seconds": round(result.compute_seconds, 2),
        }
