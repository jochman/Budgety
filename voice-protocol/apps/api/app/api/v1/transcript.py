"""Transcript reading, search and manual correction."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DbSession, MeetingDep, PaginationDep
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.models import Speaker, TranscriptSegment
from app.schemas.meeting import (
    TranscriptPage,
    TranscriptSegmentOut,
    TranscriptSegmentUpdate,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/meetings", tags=["transcript"])


async def _speaker_names(
    session: AsyncSession, meeting_id: uuid.UUID
) -> dict[uuid.UUID, tuple[str, str]]:
    speakers = (
        (await session.execute(select(Speaker).where(Speaker.meeting_id == meeting_id)))
        .scalars()
        .all()
    )
    return {
        speaker.id: (speaker.display_name or speaker.diarization_label, speaker.diarization_label)
        for speaker in speakers
    }


@router.get("/{meeting_id}/transcript", response_model=TranscriptPage)
async def get_transcript(
    access: MeetingDep,
    session: DbSession,
    page: PaginationDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
    speaker_id: Annotated[uuid.UUID | None, Query()] = None,
    start_after: Annotated[float | None, Query(ge=0)] = None,
) -> TranscriptPage:
    """Paginated transcript.

    The full transcript is never loaded by default; the UI pages and virtualises.
    """
    meeting = access.meeting
    filters = [TranscriptSegment.meeting_id == meeting.id]
    if q:
        filters.append(TranscriptSegment.text.ilike(f"%{q.strip()}%"))
    if speaker_id:
        filters.append(TranscriptSegment.speaker_id == speaker_id)
    if start_after is not None:
        filters.append(TranscriptSegment.start_seconds >= start_after)

    total = (
        await session.execute(select(func.count(TranscriptSegment.id)).where(*filters))
    ).scalar_one()
    segments = (
        (
            await session.execute(
                select(TranscriptSegment)
                .where(*filters)
                .order_by(TranscriptSegment.sequence_number)
                .limit(page.limit)
                .offset(page.offset)
            )
        )
        .scalars()
        .all()
    )
    names = await _speaker_names(session, meeting.id)

    items = []
    for segment in segments:
        item = TranscriptSegmentOut.model_validate(segment)
        if segment.speaker_id and segment.speaker_id in names:
            item.speaker_name, item.speaker_label = names[segment.speaker_id]
        items.append(item)

    return TranscriptPage(
        meeting_id=meeting.id,
        items=items,
        total=int(total),
        limit=page.limit,
        offset=page.offset,
        has_more=page.offset + len(items) < int(total),
    )


@router.patch("/{meeting_id}/transcript/{segment_id}", response_model=TranscriptSegmentOut)
async def update_segment(
    access: MeetingDep,
    segment_id: uuid.UUID,
    payload: TranscriptSegmentUpdate,
    session: DbSession,
) -> TranscriptSegmentOut:
    """Manual correction. Edited segments are protected from regeneration."""
    segment = (
        await session.execute(
            select(TranscriptSegment).where(
                TranscriptSegment.id == segment_id,
                TranscriptSegment.meeting_id == access.meeting.id,
            )
        )
    ).scalar_one_or_none()
    if segment is None:
        raise NotFoundError("Transcript segment not found.")

    if payload.text is not None:
        segment.text = payload.text.strip()
        segment.edited_by_user = True
    if payload.speaker_id is not None:
        speaker = (
            await session.execute(
                select(Speaker).where(
                    Speaker.id == payload.speaker_id, Speaker.meeting_id == access.meeting.id
                )
            )
        ).scalar_one_or_none()
        if speaker is None:
            raise NotFoundError("Speaker not found in this meeting.")
        segment.speaker_id = speaker.id
        segment.speaker_overridden = True
        segment.edited_by_user = True

    await session.commit()
    await session.refresh(segment)
    names = await _speaker_names(session, access.meeting.id)
    item = TranscriptSegmentOut.model_validate(segment)
    if segment.speaker_id and segment.speaker_id in names:
        item.speaker_name, item.speaker_label = names[segment.speaker_id]
    return item
