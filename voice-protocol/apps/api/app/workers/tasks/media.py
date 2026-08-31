"""Media stage tasks: FFmpeg preprocessing and transcript/diarization alignment.

Both run on CPU workers; they are the only stages that touch raw media files.
"""

from __future__ import annotations

import json
import os
import uuid
from typing import Any

from sqlalchemy import delete, select

from app.core.errors import ErrorCode, ProcessingError
from app.core.logging import get_logger
from app.core.metrics import recording_duration_seconds
from app.db.models import Meeting, Speaker, TranscriptSegment
from app.db.session import session_scope
from app.domain import keys
from app.domain.enums import DiarizationOutcome, ProcessingStage
from app.services import media as media_service
from app.services.alignment import (
    AlignedSegment,
    DiarizationTurn,
    RawSegment,
    Word,
    align_segments,
    ordered_speaker_labels,
    speaker_statistics,
)
from app.services.speaker_samples import choose_sample_windows
from app.services.storage import get_storage
from app.workers.celery_app import TASK_ALIGN, TASK_PREPROCESS, celery_app
from app.workers.tasks.base import stage_execution

logger = get_logger(__name__)


@celery_app.task(name=TASK_PREPROCESS, bind=True, max_retries=5)
def preprocess(self: Any, meeting_id: str, force: bool = False) -> None:
    with stage_execution(self, meeting_id, ProcessingStage.PREPROCESS) as ctx:
        storage = get_storage()
        with session_scope() as session:
            meeting = session.get(Meeting, ctx.meeting_id)
            if meeting is None:
                raise ProcessingError(
                    "Meeting not found.", code=ErrorCode.NOT_FOUND, retryable=False
                )
            workspace_id = meeting.workspace_id
            source_key = meeting.recording_object_key
            normalized_key = meeting.normalized_audio_object_key
            existing_duration = meeting.duration_seconds

        if not source_key:
            raise ProcessingError(
                "No recording is attached to this meeting.",
                code=ErrorCode.UPLOAD_INCOMPLETE,
                retryable=False,
            )

        target_key = keys.normalized_key(workspace_id, ctx.meeting_id)
        if not force and normalized_key and existing_duration and storage.exists(normalized_key):
            logger.info("preprocess.skipped_existing", key=normalized_key)
            ctx.result_meta = {"skipped": True, "normalized_key": normalized_key}
            return

        source_path = storage.download_to_temp(source_key)
        normalized_path = None
        try:
            normalized_path, info = media_service.normalize_to_wav(source_path)
            storage.upload_file(normalized_path, target_key, content_type="audio/wav")
            duration = info.duration_seconds
        finally:
            _cleanup(source_path, normalized_path)

        with session_scope() as session:
            meeting = session.get(Meeting, ctx.meeting_id)
            if meeting is not None:
                meeting.normalized_audio_object_key = target_key
                if duration:
                    meeting.duration_seconds = duration
        if duration:
            recording_duration_seconds.observe(duration)
        ctx.result_meta = {"normalized_key": target_key, "duration_seconds": duration}


@celery_app.task(name=TASK_ALIGN, bind=True, max_retries=3)
def align(self: Any, meeting_id: str, force: bool = False) -> None:
    """Combine transcription timestamps with diarization turns."""
    with stage_execution(self, meeting_id, ProcessingStage.ALIGNMENT) as ctx:
        storage = get_storage()
        with session_scope() as session:
            meeting = session.get(Meeting, ctx.meeting_id)
            if meeting is None:
                raise ProcessingError(
                    "Meeting not found.", code=ErrorCode.NOT_FOUND, retryable=False
                )
            workspace_id = meeting.workspace_id
            normalized_key = meeting.normalized_audio_object_key
            diarization_ok = meeting.diarization_outcome == DiarizationOutcome.SUCCEEDED
            # Names already assigned by a user survive re-alignment.
            existing_names = {
                speaker.diarization_label: speaker.display_name
                for speaker in session.execute(
                    select(Speaker).where(Speaker.meeting_id == ctx.meeting_id)
                )
                .scalars()
                .all()
            }

        raw_segments = _load_raw_segments(
            storage, keys.transcript_artifact_key(workspace_id, ctx.meeting_id)
        )
        turns = (
            _load_turns(storage, keys.diarization_artifact_key(workspace_id, ctx.meeting_id))
            if diarization_ok
            else []
        )
        aligned = align_segments(raw_segments, turns)
        labels = ordered_speaker_labels(aligned, turns)
        stats = speaker_statistics(aligned)
        samples = choose_sample_windows(aligned, turns)

        with session_scope() as session:
            speaker_ids = _sync_speakers(
                session, ctx.meeting_id, labels, existing_names, stats, samples
            )
            _replace_segments(session, ctx.meeting_id, aligned, speaker_ids)

        clip_count = 0
        if normalized_key:
            clip_count = _render_speaker_samples(
                storage, workspace_id, ctx.meeting_id, normalized_key
            )

        ctx.result_meta = {
            "segments": len(aligned),
            "speakers": len(labels),
            "samples_rendered": clip_count,
            "diarization_used": diarization_ok,
        }


def _cleanup(*paths: str | None) -> None:
    for path in paths:
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:  # pragma: no cover - best effort
                logger.warning("media.temp_cleanup_failed", path=path)


def _load_raw_segments(storage: Any, key: str) -> list[RawSegment]:
    try:
        payload = json.loads(b"".join(storage.iter_object(key)).decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ProcessingError(
            "The transcript could not be loaded for alignment.",
            code=ErrorCode.ALIGNMENT_FAILED,
            internal_detail=f"missing transcript artifact {key}: {exc}",
            retryable=False,
        )
    segments: list[RawSegment] = []
    for item in payload.get("segments", []):
        segments.append(
            RawSegment(
                start=float(item["start"]),
                end=float(item["end"]),
                text=str(item.get("text", "")),
                confidence=item.get("confidence"),
                words=[
                    Word(
                        start=float(word["start"]),
                        end=float(word["end"]),
                        text=str(word.get("text", "")),
                        probability=word.get("probability"),
                    )
                    for word in item.get("words", [])
                ],
            )
        )
    return segments


def _load_turns(storage: Any, key: str) -> list[DiarizationTurn]:
    try:
        payload = json.loads(b"".join(storage.iter_object(key)).decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ProcessingError(
            "Speaker information could not be loaded for alignment.",
            code=ErrorCode.ALIGNMENT_FAILED,
            internal_detail=f"missing diarization artifact {key}: {exc}",
            retryable=False,
        )
    return [
        DiarizationTurn(
            start=float(turn["start"]), end=float(turn["end"]), speaker=str(turn["speaker"])
        )
        for turn in payload.get("turns", [])
    ]


def _sync_speakers(
    session: Any,
    meeting_id: uuid.UUID,
    labels: list[str],
    existing_names: dict[str, str | None],
    stats: dict[str, dict[str, float]],
    samples: dict[str, Any],
) -> dict[str, uuid.UUID]:
    existing = {
        speaker.diarization_label: speaker
        for speaker in session.execute(select(Speaker).where(Speaker.meeting_id == meeting_id))
        .scalars()
        .all()
    }
    speaker_ids: dict[str, uuid.UUID] = {}
    for index, label in enumerate(labels):
        speaker = existing.get(label)
        if speaker is None:
            speaker = Speaker(meeting_id=meeting_id, diarization_label=label)
            session.add(speaker)
        speaker.color_index = index % 8
        speaker.display_name = existing_names.get(label) or speaker.display_name
        entry = stats.get(label, {})
        speaker.speaking_seconds = float(entry.get("seconds", 0.0))
        speaker.segment_count = int(entry.get("segments", 0))
        window = samples.get(label)
        if window is not None:
            speaker.sample_start = window.start
            speaker.sample_end = window.end
        session.flush()
        speaker_ids[label] = speaker.id

    for label, speaker in existing.items():
        if label not in speaker_ids:
            session.delete(speaker)
    session.flush()
    return speaker_ids


def _replace_segments(
    session: Any,
    meeting_id: uuid.UUID,
    aligned: list[AlignedSegment],
    speaker_ids: dict[str, uuid.UUID],
) -> None:
    session.execute(delete(TranscriptSegment).where(TranscriptSegment.meeting_id == meeting_id))
    session.flush()
    rows = [
        {
            "id": uuid.uuid4(),
            "meeting_id": meeting_id,
            "speaker_id": speaker_ids.get(segment.speaker) if segment.speaker else None,
            "sequence_number": index,
            "start_seconds": segment.start,
            "end_seconds": segment.end,
            "text": segment.text,
            "confidence": segment.confidence,
            "words": [word.as_dict() for word in segment.words] or None,
            "edited_by_user": False,
            "speaker_overridden": False,
        }
        for index, segment in enumerate(aligned)
    ]
    for start in range(0, len(rows), 500):
        session.bulk_insert_mappings(TranscriptSegment, rows[start : start + 500])
    session.flush()


def _render_speaker_samples(
    storage: Any, workspace_id: uuid.UUID, meeting_id: uuid.UUID, normalized_key: str
) -> int:
    """Cut a short voice sample per speaker so the naming UI can play them."""
    with session_scope() as session:
        speakers = (
            session.execute(select(Speaker).where(Speaker.meeting_id == meeting_id))
            .scalars()
            .all()
        )
        windows = [
            (speaker.id, speaker.sample_start, speaker.sample_end)
            for speaker in speakers
            if speaker.sample_start is not None and speaker.sample_end is not None
        ]
    if not windows:
        return 0

    audio_path = storage.download_to_temp(normalized_key, suffix=".wav")
    rendered: dict[uuid.UUID, str] = {}
    try:
        for speaker_id, start, end in windows:
            clip_path = None
            try:
                clip_path = media_service.extract_clip(audio_path, start, end)
                key = keys.speaker_sample_key(workspace_id, meeting_id, speaker_id)
                storage.upload_file(clip_path, key, content_type="audio/mpeg")
                rendered[speaker_id] = key
            except ProcessingError as exc:
                logger.warning(
                    "alignment.sample_failed",
                    speaker_id=str(speaker_id),
                    error=exc.internal_detail or exc.message,
                )
            finally:
                _cleanup(clip_path)
    finally:
        _cleanup(audio_path)

    if rendered:
        with session_scope() as session:
            for speaker_id, key in rendered.items():
                speaker = session.get(Speaker, speaker_id)
                if speaker is not None:
                    speaker.sample_object_key = key
    return len(rendered)
