"""Meeting CRUD, processing control and status streaming."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.deps import (
    CurrentUser,
    DbSession,
    MeetingAccess,
    MeetingDep,
    PaginationDep,
    require_role,
    resolve_workspace,
)
from app.api.rate_limit import rate_limit
from app.core.config import settings
from app.core.errors import ConflictError, NotFoundError, StageNotReadyError
from app.core.logging import get_logger
from app.db.models import ActionItem, Decision, Meeting, ProcessingJob, Speaker
from app.db.session import session_scope
from app.domain.enums import MeetingStatus, ProcessingStage, WorkspaceRole
from app.schemas.common import OkResponse, Page
from app.schemas.meeting import (
    JobOut,
    MediaUrlOut,
    MeetingCreate,
    MeetingListItem,
    MeetingOut,
    MeetingUpdate,
    ProcessingStatusOut,
    ProcessRequest,
    RetryRequest,
)
from app.services import pipeline, retention
from app.services.storage import get_storage

logger = get_logger(__name__)
router = APIRouter(prefix="/meetings", tags=["meetings"])


async def serialize_meeting(session: AsyncSession, meeting: Meeting) -> MeetingOut:
    speaker_count = (
        await session.execute(
            select(func.count(Speaker.id)).where(Speaker.meeting_id == meeting.id)
        )
    ).scalar_one()
    decision_count = (
        await session.execute(
            select(func.count(Decision.id)).where(Decision.meeting_id == meeting.id)
        )
    ).scalar_one()
    action_count = (
        await session.execute(
            select(func.count(ActionItem.id)).where(ActionItem.meeting_id == meeting.id)
        )
    ).scalar_one()
    payload = MeetingOut.model_validate(meeting)
    payload.speaker_count = int(speaker_count)
    payload.decision_count = int(decision_count)
    payload.action_item_count = int(action_count)
    payload.has_recording = bool(meeting.recording_object_key)
    return payload


@router.post("", response_model=MeetingOut, status_code=201)
async def create_meeting(
    request: Request, payload: MeetingCreate, user: CurrentUser, session: DbSession
) -> MeetingOut:
    rate_limit(request, scope="meetings:create", limit=60, window=60, identifier=str(user.id))
    workspace = await resolve_workspace(session, user, payload.workspace_id)
    meeting = Meeting(
        workspace_id=workspace.id,
        created_by=user.id,
        title=payload.title.strip(),
        description=payload.description,
        language=payload.language or workspace.default_language,
        template_key=payload.template_key.value,
        expected_speakers=payload.expected_speakers,
        min_speakers=payload.min_speakers,
        max_speakers=payload.max_speakers,
        status=MeetingStatus.CREATED,
    )
    session.add(meeting)
    await session.commit()
    await session.refresh(meeting)
    logger.info("meeting.created", meeting_id=str(meeting.id), workspace_id=str(workspace.id))
    return await serialize_meeting(session, meeting)


@router.get("", response_model=Page[MeetingListItem])
async def list_meetings(
    user: CurrentUser,
    session: DbSession,
    page: PaginationDep,
    workspace_id: Annotated[uuid.UUID | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    status: Annotated[str | None, Query(max_length=32)] = None,
) -> Page[MeetingListItem]:
    workspace = await resolve_workspace(session, user, workspace_id)
    filters = [Meeting.workspace_id == workspace.id, Meeting.deleted_at.is_(None)]
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(or_(Meeting.title.ilike(pattern), Meeting.description.ilike(pattern)))
    if status:
        filters.append(Meeting.status == status)

    total = (
        await session.execute(select(func.count(Meeting.id)).where(*filters))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                select(Meeting, func.count(Speaker.id))
                .outerjoin(Speaker, Speaker.meeting_id == Meeting.id)
                .where(*filters)
                .group_by(Meeting.id)
                .order_by(Meeting.created_at.desc())
                .limit(page.limit)
                .offset(page.offset)
            )
        )
        .all()
    )
    items = []
    for meeting, speaker_count in rows:
        item = MeetingListItem.model_validate(meeting)
        item.speaker_count = int(speaker_count or 0)
        items.append(item)
    return Page[MeetingListItem](
        items=items,
        total=int(total),
        limit=page.limit,
        offset=page.offset,
        has_more=page.offset + len(items) < int(total),
    )


@router.get("/{meeting_id}", response_model=MeetingOut)
async def get_meeting(access: MeetingDep, session: DbSession) -> MeetingOut:
    return await serialize_meeting(session, access.meeting)


@router.patch("/{meeting_id}", response_model=MeetingOut)
async def update_meeting(
    access: MeetingDep, payload: MeetingUpdate, session: DbSession
) -> MeetingOut:
    meeting = access.meeting
    data = payload.model_dump(exclude_unset=True)
    if "template_key" in data and data["template_key"] is not None:
        data["template_key"] = data["template_key"].value
    for field, value in data.items():
        setattr(meeting, field, value)
    await session.commit()
    await session.refresh(meeting)
    return await serialize_meeting(session, meeting)


@router.delete("/{meeting_id}", response_model=OkResponse)
async def delete_meeting(access: MeetingDep, session: DbSession) -> OkResponse:
    """Soft delete plus immediate removal of all media and artifacts."""
    require_role(access, WorkspaceRole.MEMBER)
    meeting = access.meeting
    meeting_id, workspace_id = meeting.id, meeting.workspace_id
    meeting.deleted_at = datetime.now(timezone.utc)
    meeting.recording_object_key = None
    meeting.normalized_audio_object_key = None
    meeting.recording_deleted_at = datetime.now(timezone.utc)
    await session.commit()
    await run_in_threadpool(retention.purge_meeting_objects, meeting_id, workspace_id)
    logger.info("meeting.deleted", meeting_id=str(meeting_id))
    return OkResponse()


@router.delete("/{meeting_id}/recording", response_model=OkResponse)
async def delete_recording(access: MeetingDep, session: DbSession) -> OkResponse:
    """GDPR: drop the audio but keep the transcript and analysis."""
    meeting = access.meeting

    def _delete(meeting_id: uuid.UUID) -> None:
        with session_scope() as sync_session:
            target = sync_session.get(Meeting, meeting_id)
            if target is not None:
                retention.delete_recording(sync_session, target)

    await run_in_threadpool(_delete, meeting.id)
    await session.refresh(meeting)
    return OkResponse()


@router.post("/{meeting_id}/process", response_model=ProcessingStatusOut)
async def process_meeting(
    request: Request,
    access: MeetingDep,
    session: DbSession,
    user: CurrentUser,
    payload: ProcessRequest | None = None,
) -> ProcessingStatusOut:
    """Start (or return the already running) processing pipeline. Idempotent."""
    rate_limit(request, scope="meetings:process", limit=60, window=60, identifier=str(user.id))
    meeting = access.meeting
    if not meeting.recording_object_key:
        raise StageNotReadyError("Upload a recording before starting processing.")

    options = payload or ProcessRequest()

    def _start(meeting_id: uuid.UUID) -> None:
        with session_scope() as sync_session:
            target = pipeline.get_meeting_for_update(sync_session, meeting_id)
            if options.expected_speakers is not None:
                target.expected_speakers = options.expected_speakers
            if options.min_speakers is not None:
                target.min_speakers = options.min_speakers
            if options.max_speakers is not None:
                target.max_speakers = options.max_speakers
            if options.language is not None:
                target.language = options.language
            if options.template_key is not None:
                target.template_key = options.template_key.value
            pipeline.start_processing(sync_session, target)

    await run_in_threadpool(_start, meeting.id)
    await session.refresh(meeting)
    return await build_status(session, meeting)


@router.post("/{meeting_id}/retry", response_model=ProcessingStatusOut)
async def retry_meeting(
    request: Request,
    access: MeetingDep,
    session: DbSession,
    user: CurrentUser,
    payload: RetryRequest | None = None,
    stage: Annotated[str | None, Query()] = None,
) -> ProcessingStatusOut:
    """Retry one stage (default: the first stage that has not succeeded).

    Retrying diarization or analysis never re-runs transcription.
    """
    rate_limit(request, scope="meetings:retry", limit=30, window=60, identifier=str(user.id))
    requested = stage or (payload.stage if payload else None)
    target_stage: ProcessingStage | None = None
    if requested:
        try:
            target_stage = ProcessingStage(requested)
        except ValueError:
            raise NotFoundError(f"Unknown pipeline stage '{requested}'.")

    def _retry(meeting_id: uuid.UUID) -> None:
        with session_scope() as sync_session:
            target = pipeline.get_meeting_for_update(sync_session, meeting_id)
            if target_stage is None:
                pipeline.resume_from_failure(sync_session, target)
            else:
                pipeline.retry_stage(sync_session, target, target_stage)

    await run_in_threadpool(_retry, access.meeting.id)
    await session.refresh(access.meeting)
    return await build_status(session, access.meeting)


async def build_status(session: AsyncSession, meeting: Meeting) -> ProcessingStatusOut:
    jobs = (
        (
            await session.execute(
                select(ProcessingJob).where(ProcessingJob.meeting_id == meeting.id)
            )
        )
        .scalars()
        .all()
    )
    order = {stage.value: index for index, stage in enumerate(ProcessingStage)}
    jobs = sorted(jobs, key=lambda job: order.get(job.stage, 99))
    elapsed = None
    if meeting.processing_started_at:
        end = meeting.processing_completed_at or datetime.now(timezone.utc)
        elapsed = (end - meeting.processing_started_at).total_seconds()
    return ProcessingStatusOut(
        meeting_id=meeting.id,
        status=meeting.status,
        stage=meeting.processing_stage,
        progress=meeting.processing_progress,
        failure_reason=meeting.failure_reason,
        failure_code=meeting.failure_code,
        diarization_outcome=meeting.diarization_outcome,
        elapsed_seconds=elapsed,
        updated_at=meeting.updated_at,
        jobs=[JobOut.model_validate(job) for job in jobs],
    )


@router.get("/{meeting_id}/processing", response_model=ProcessingStatusOut)
async def processing_status(access: MeetingDep, session: DbSession) -> ProcessingStatusOut:
    return await build_status(session, access.meeting)


@router.get("/{meeting_id}/processing/stream")
async def processing_stream(access: MeetingDep, session: DbSession) -> StreamingResponse:
    """Server-Sent Events stream of pipeline progress.

    The HTTP upload request is never held open for AI work; clients subscribe
    here instead (and may disconnect and come back at any time).
    """
    meeting_id = access.meeting.id

    async def event_source() -> AsyncIterator[bytes]:
        last_payload: str | None = None
        idle_ticks = 0
        try:
            while idle_ticks < 900:  # ~30 minutes of inactivity guard
                meeting = await session.get(Meeting, meeting_id)
                if meeting is None:
                    break
                await session.refresh(meeting)
                status = await build_status(session, meeting)
                payload = status.model_dump_json()
                if payload != last_payload:
                    last_payload = payload
                    idle_ticks = 0
                    yield f"event: status\ndata: {payload}\n\n".encode()
                else:
                    idle_ticks += 1
                    yield b": keep-alive\n\n"
                if meeting.status in {MeetingStatus.COMPLETED, MeetingStatus.FAILED}:
                    yield b"event: done\ndata: {}\n\n"
                    break
                await asyncio.sleep(2)
        except asyncio.CancelledError:  # pragma: no cover - client disconnected
            return

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "cache-control": "no-cache, no-transform",
            "x-accel-buffering": "no",
            "connection": "keep-alive",
        },
    )


@router.get("/{meeting_id}/media", response_model=MediaUrlOut)
async def media_url(access: MeetingDep) -> MediaUrlOut:
    """Short-lived signed URL for the audio player (objects are never public)."""
    meeting = access.meeting
    key = meeting.recording_object_key or meeting.normalized_audio_object_key
    if not key:
        raise NotFoundError("This meeting has no recording.")
    storage = get_storage()
    url = await run_in_threadpool(storage.presign_get, key)
    return MediaUrlOut(url=url, expires_in=settings.presign_download_ttl_seconds)


@router.get("/{meeting_id}/metrics")
async def meeting_metrics(access: MeetingDep) -> dict[str, Any]:
    """Compute/cost accounting for one meeting."""
    meeting = access.meeting
    metrics = dict(meeting.metrics or {})
    metrics.setdefault("duration_seconds", meeting.duration_seconds)
    return {"meeting_id": str(meeting.id), "metrics": metrics}


@router.post("/{meeting_id}/restore", response_model=OkResponse)
async def restore_meeting(
    meeting_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> OkResponse:
    """Undo a soft delete while the data is still within the purge window."""
    meeting = (
        await session.execute(select(Meeting).where(Meeting.id == meeting_id))
    ).scalar_one_or_none()
    if meeting is None:
        raise NotFoundError("Meeting not found.")
    from app.api.deps import get_membership

    await get_membership(session, user, meeting.workspace_id)
    if meeting.deleted_at is None:
        raise ConflictError("This meeting is not deleted.")
    meeting.deleted_at = None
    await session.commit()
    return OkResponse()


__all__ = ["build_status", "router", "serialize_meeting"]
