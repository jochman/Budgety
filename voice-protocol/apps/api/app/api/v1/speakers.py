"""Speaker listing, post-production renaming and voice-sample streaming.

Renaming never re-runs FFmpeg, Whisper or pyannote. Only the derived LLM
outputs are regenerated, and only when the user asks for it.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request, Response
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, DbSession, MeetingDep
from app.api.rate_limit import rate_limit
from app.api.v1.meetings import build_status
from app.core.errors import NotFoundError, StageNotReadyError
from app.core.logging import get_logger
from app.db.models import Meeting, Speaker
from app.db.session import session_scope
from app.domain.enums import ProcessingStage
from app.schemas.meeting import (
    ProcessingStatusOut,
    SpeakerBulkRename,
    SpeakerOut,
    SpeakerRename,
)
from app.services import pipeline
from app.services.storage import get_storage

logger = get_logger(__name__)
router = APIRouter(prefix="/meetings", tags=["speakers"])

SAMPLE_CHUNK = 256 * 1024


@router.get("/{meeting_id}/speakers", response_model=list[SpeakerOut])
async def list_speakers(access: MeetingDep, session: DbSession) -> list[SpeakerOut]:
    speakers = (
        (
            await session.execute(
                select(Speaker)
                .where(Speaker.meeting_id == access.meeting.id)
                .order_by(Speaker.color_index, Speaker.diarization_label)
            )
        )
        .scalars()
        .all()
    )
    return [
        SpeakerOut(
            id=speaker.id,
            meeting_id=speaker.meeting_id,
            diarization_label=speaker.diarization_label,
            display_name=speaker.display_name,
            resolved_name=speaker.display_name or speaker.diarization_label,
            color_index=speaker.color_index,
            sample_start=speaker.sample_start,
            sample_end=speaker.sample_end,
            speaking_seconds=speaker.speaking_seconds,
            segment_count=speaker.segment_count,
        )
        for speaker in speakers
    ]


@router.patch("/{meeting_id}/speakers/{speaker_id}", response_model=SpeakerOut)
async def rename_speaker(
    access: MeetingDep, speaker_id: uuid.UUID, payload: SpeakerRename, session: DbSession
) -> SpeakerOut:
    speaker = (
        await session.execute(
            select(Speaker).where(
                Speaker.id == speaker_id, Speaker.meeting_id == access.meeting.id
            )
        )
    ).scalar_one_or_none()
    if speaker is None:
        raise NotFoundError("Speaker not found.")
    name = (payload.display_name or "").strip()
    speaker.display_name = name or None
    await session.commit()
    await session.refresh(speaker)
    logger.info(
        "speaker.renamed",
        meeting_id=str(access.meeting.id),
        speaker_id=str(speaker.id),
        named=bool(speaker.display_name),
    )
    return SpeakerOut(
        id=speaker.id,
        meeting_id=speaker.meeting_id,
        diarization_label=speaker.diarization_label,
        display_name=speaker.display_name,
        resolved_name=speaker.display_name or speaker.diarization_label,
        color_index=speaker.color_index,
        sample_start=speaker.sample_start,
        sample_end=speaker.sample_end,
        speaking_seconds=speaker.speaking_seconds,
        segment_count=speaker.segment_count,
    )


@router.patch("/{meeting_id}/speakers", response_model=list[SpeakerOut])
async def bulk_rename_speakers(
    request: Request,
    access: MeetingDep,
    payload: SpeakerBulkRename,
    user: CurrentUser,
    session: DbSession,
) -> list[SpeakerOut]:
    """Apply several names at once, optionally triggering a re-analysis."""
    rate_limit(request, scope="speakers:bulk", limit=60, window=60, identifier=str(user.id))
    speakers = {
        speaker.id: speaker
        for speaker in (
            await session.execute(select(Speaker).where(Speaker.meeting_id == access.meeting.id))
        )
        .scalars()
        .all()
    }
    for item in payload.speakers:
        speaker = speakers.get(item.id)
        if speaker is None:
            raise NotFoundError("Speaker not found in this meeting.")
        name = (item.display_name or "").strip()
        speaker.display_name = name or None
    await session.commit()

    if payload.reanalyze:
        await _queue_reanalysis(access.meeting.id)

    return await list_speakers(access, session)


async def _queue_reanalysis(meeting_id: uuid.UUID) -> None:
    def _enqueue() -> None:
        with session_scope() as sync_session:
            meeting = pipeline.get_meeting_for_update(sync_session, meeting_id)
            pipeline.retry_stage(sync_session, meeting, ProcessingStage.ANALYSIS)

    await run_in_threadpool(_enqueue)


@router.get("/{meeting_id}/speakers/{speaker_id}/sample")
async def stream_speaker_sample(
    access: MeetingDep, speaker_id: uuid.UUID, request: Request, session: DbSession
) -> Response:
    """Authenticated, byte-range capable voice sample stream."""
    speaker = (
        await session.execute(
            select(Speaker).where(
                Speaker.id == speaker_id, Speaker.meeting_id == access.meeting.id
            )
        )
    ).scalar_one_or_none()
    if speaker is None:
        raise NotFoundError("Speaker not found.")
    if not speaker.sample_object_key:
        raise StageNotReadyError("A voice sample is not available for this speaker yet.")

    storage = get_storage()
    info = await run_in_threadpool(storage.head, speaker.sample_object_key)
    total = info.size
    range_header = request.headers.get("range")

    if not range_header:
        data, _ = await run_in_threadpool(
            storage.get_range, speaker.sample_object_key, 0, max(total - 1, 0)
        )
        return Response(
            content=data,
            media_type="audio/mpeg",
            headers={
                "accept-ranges": "bytes",
                "content-length": str(len(data)),
                "cache-control": "private, max-age=300",
            },
        )

    start, end = _parse_range(range_header, total)
    data, _ = await run_in_threadpool(storage.get_range, speaker.sample_object_key, start, end)
    return Response(
        status_code=206,
        content=data,
        media_type="audio/mpeg",
        headers={
            "accept-ranges": "bytes",
            "content-range": f"bytes {start}-{end}/{total}",
            "content-length": str(len(data)),
            "cache-control": "private, max-age=300",
        },
    )


def _parse_range(header: str, total: int) -> tuple[int, int]:
    try:
        raw = header.split("=", 1)[1]
        start_raw, _, end_raw = raw.partition("-")
        start = int(start_raw) if start_raw else 0
        end = int(end_raw) if end_raw else min(total - 1, start + SAMPLE_CHUNK - 1)
    except (IndexError, ValueError):
        return 0, max(total - 1, 0)
    start = max(0, min(start, max(total - 1, 0)))
    end = max(start, min(end, max(total - 1, 0)))
    return start, end


@router.post("/{meeting_id}/reanalyze", response_model=ProcessingStatusOut)
async def reanalyze(
    request: Request, access: MeetingDep, user: CurrentUser, session: DbSession
) -> ProcessingStatusOut:
    """Regenerate only the derived outputs using the current speaker names."""
    rate_limit(request, scope="meetings:reanalyze", limit=30, window=60, identifier=str(user.id))
    await _queue_reanalysis(access.meeting.id)
    meeting = await session.get(Meeting, access.meeting.id)
    if meeting is None:
        raise NotFoundError("Meeting not found.")
    await session.refresh(meeting)
    logger.info("meeting.reanalyze_requested", meeting_id=str(meeting.id))
    return await build_status(session, meeting)
