"""Export endpoints (Markdown, JSON, DOCX, PDF)."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.deps import DbSession, MeetingDep
from app.core.security import sanitize_filename
from app.db.models import (
    ActionItem,
    Decision,
    Meeting,
    MeetingAnalysis,
    OpenQuestion,
    Risk,
    Speaker,
    TranscriptSegment,
)
from app.services.exports import (
    ExportItem,
    ExportOptions,
    ExportSegment,
    ExportSpeaker,
    MeetingExport,
    to_docx,
    to_json,
    to_markdown,
    to_pdf,
)

router = APIRouter(prefix="/meetings", tags=["exports"])

MEDIA_TYPES = {
    "markdown": "text/markdown; charset=utf-8",
    "json": "application/json",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
}
EXTENSIONS = {"markdown": "md", "json": "json", "docx": "docx", "pdf": "pdf"}


async def build_export(
    session: AsyncSession, meeting: Meeting, *, include_transcript: bool
) -> MeetingExport:
    speakers = (
        (
            await session.execute(
                select(Speaker)
                .where(Speaker.meeting_id == meeting.id)
                .order_by(Speaker.color_index)
            )
        )
        .scalars()
        .all()
    )
    names: dict[uuid.UUID, str] = {
        speaker.id: speaker.display_name or speaker.diarization_label for speaker in speakers
    }
    analysis = (
        await session.execute(
            select(MeetingAnalysis).where(MeetingAnalysis.meeting_id == meeting.id)
        )
    ).scalar_one_or_none()
    decisions = (
        (await session.execute(select(Decision).where(Decision.meeting_id == meeting.id)))
        .scalars()
        .all()
    )
    actions = (
        (await session.execute(select(ActionItem).where(ActionItem.meeting_id == meeting.id)))
        .scalars()
        .all()
    )
    risks = (
        (await session.execute(select(Risk).where(Risk.meeting_id == meeting.id))).scalars().all()
    )
    questions = (
        (await session.execute(select(OpenQuestion).where(OpenQuestion.meeting_id == meeting.id)))
        .scalars()
        .all()
    )

    transcript: list[ExportSegment] = []
    if include_transcript:
        segments = (
            (
                await session.execute(
                    select(TranscriptSegment)
                    .where(TranscriptSegment.meeting_id == meeting.id)
                    .order_by(TranscriptSegment.sequence_number)
                )
            )
            .scalars()
            .all()
        )
        transcript = [
            ExportSegment(
                speaker=(
                    names.get(segment.speaker_id, "Unknown speaker")
                    if segment.speaker_id
                    else "Unknown speaker"
                ),
                start_seconds=segment.start_seconds,
                text=segment.text,
            )
            for segment in segments
        ]

    return MeetingExport(
        title=meeting.title,
        created_at=meeting.created_at,
        duration_seconds=meeting.duration_seconds,
        language=meeting.language or meeting.detected_language,
        status=meeting.status,
        participants=[
            ExportSpeaker(
                name=speaker.display_name or speaker.diarization_label,
                label=speaker.diarization_label,
                speaking_seconds=speaker.speaking_seconds,
            )
            for speaker in speakers
        ],
        summary=analysis.summary if analysis else None,
        executive_summary=analysis.executive_summary if analysis else None,
        protocol_markdown=analysis.protocol_markdown if analysis else None,
        next_steps=list(analysis.next_steps or []) if analysis else [],
        decisions=[
            ExportItem(text=item.text, timestamp_seconds=item.timestamp_seconds)
            for item in decisions
        ],
        action_items=[
            ExportItem(
                text=item.description,
                timestamp_seconds=item.timestamp_seconds,
                extra={
                    "owner": names.get(item.owner_speaker_id)
                    if item.owner_speaker_id
                    else item.owner_text,
                    "due": item.due_date.isoformat() if item.due_date else item.due_date_text,
                    "status": item.status,
                },
            )
            for item in actions
        ],
        risks=[
            ExportItem(text=item.text, timestamp_seconds=item.timestamp_seconds) for item in risks
        ],
        open_questions=[
            ExportItem(text=item.text, timestamp_seconds=item.timestamp_seconds)
            for item in questions
        ],
        transcript=transcript,
        generated_with={
            "model": analysis.model_name if analysis else None,
            "provider": analysis.provider if analysis else None,
            "prompt_version": analysis.prompt_version if analysis else None,
            "generated_at": analysis.generated_at.isoformat()
            if analysis and analysis.generated_at
            else None,
        },
    )


@router.get("/{meeting_id}/export")
async def export_meeting(
    access: MeetingDep,
    session: DbSession,
    format: Annotated[Literal["markdown", "json", "docx", "pdf"], Query()] = "markdown",
    include_transcript: Annotated[bool, Query()] = False,
    include_timestamps: Annotated[bool, Query()] = True,
) -> Response:
    data = await build_export(session, access.meeting, include_transcript=include_transcript)
    options = ExportOptions(
        include_transcript=include_transcript, include_timestamps=include_timestamps
    )

    if format == "markdown":
        content: bytes = to_markdown(data, options).encode("utf-8")
    elif format == "json":
        content = to_json(data, options).encode("utf-8")
    elif format == "docx":
        content = await run_in_threadpool(to_docx, data, options)
    else:
        content = await run_in_threadpool(to_pdf, data, options)

    filename = sanitize_filename(f"{access.meeting.title}.{EXTENSIONS[format]}")
    return Response(
        content=content,
        media_type=MEDIA_TYPES[format],
        headers={
            "content-disposition": f'attachment; filename="{filename}"',
            "cache-control": "private, no-store",
        },
    )
