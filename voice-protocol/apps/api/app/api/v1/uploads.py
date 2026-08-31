"""Direct-to-object-storage uploads.

Large recordings never stream through the API. The client asks for a presigned
URL (single PUT or multipart), uploads straight to S3/MinIO, then calls
``upload-complete`` which validates the object and queues processing.
"""

from __future__ import annotations

import math
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, DbSession, MeetingDep, get_membership
from app.api.rate_limit import rate_limit
from app.api.v1.meetings import build_status, serialize_meeting
from app.core.config import settings
from app.core.errors import ForbiddenError, NotFoundError, UnsupportedMediaError
from app.core.logging import get_logger
from app.core.security import sanitize_filename
from app.db.models import Meeting
from app.db.session import session_scope
from app.domain import keys
from app.domain.enums import MeetingStatus
from app.domain.media import (
    DEFAULT_MULTIPART_PART_SIZE,
    MULTIPART_THRESHOLD_BYTES,
    validate_upload_request,
)
from app.schemas.common import OkResponse
from app.schemas.meeting import MeetingOut, ProcessingStatusOut
from app.schemas.upload import (
    PresignedPart,
    PresignRequest,
    PresignResponse,
    UploadAbortRequest,
    UploadCompleteRequest,
)
from app.services import pipeline
from app.services.storage import get_storage

logger = get_logger(__name__)
router = APIRouter(prefix="/uploads", tags=["uploads"])


@router.post("/presign", response_model=PresignResponse)
async def presign_upload(
    request: Request, payload: PresignRequest, user: CurrentUser, session: DbSession
) -> PresignResponse:
    rate_limit(request, scope="uploads:presign", limit=120, window=60, identifier=str(user.id))
    meeting = (
        await session.execute(
            select(Meeting).where(Meeting.id == payload.meeting_id, Meeting.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if meeting is None:
        raise NotFoundError("Meeting not found.")
    await get_membership(session, user, meeting.workspace_id)

    safe_name = sanitize_filename(payload.filename)
    extension = validate_upload_request(
        safe_name, payload.content_type, payload.size_bytes, settings.max_upload_size_bytes
    )
    content_type = payload.content_type or "application/octet-stream"
    object_key = keys.recording_key(meeting.workspace_id, meeting.id, extension)
    storage = get_storage()

    use_multipart = (
        payload.multipart
        if payload.multipart is not None
        else payload.size_bytes > MULTIPART_THRESHOLD_BYTES
    )

    if not use_multipart:
        url = await run_in_threadpool(storage.presign_put, object_key, content_type)
        return PresignResponse(
            object_key=object_key,
            multipart=False,
            url=url,
            expires_in=settings.presign_upload_ttl_seconds,
            headers={"content-type": content_type},
        )

    part_size = DEFAULT_MULTIPART_PART_SIZE
    part_count = max(1, math.ceil(payload.size_bytes / part_size))
    if part_count > 10000:
        part_size = math.ceil(payload.size_bytes / 10000)
        part_count = math.ceil(payload.size_bytes / part_size)

    upload_id = await run_in_threadpool(
        storage.create_multipart_upload, object_key, content_type
    )
    parts = [
        PresignedPart(
            part_number=number,
            url=await run_in_threadpool(
                storage.presign_upload_part, object_key, upload_id, number
            ),
        )
        for number in range(1, part_count + 1)
    ]
    logger.info(
        "upload.presigned_multipart",
        meeting_id=str(meeting.id),
        parts=part_count,
        size_bytes=payload.size_bytes,
    )
    return PresignResponse(
        object_key=object_key,
        upload_id=upload_id,
        multipart=True,
        part_size=part_size,
        parts=parts,
        expires_in=settings.presign_upload_ttl_seconds,
        headers={},
    )


@router.post("/abort", response_model=OkResponse)
async def abort_upload(payload: UploadAbortRequest, user: CurrentUser, session: DbSession) -> OkResponse:
    meeting_id = _meeting_id_from_key(payload.object_key)
    if meeting_id is None:
        raise ForbiddenError("This upload cannot be aborted.")
    meeting = await session.get(Meeting, meeting_id)
    if meeting is None:
        raise NotFoundError("Meeting not found.")
    await get_membership(session, user, meeting.workspace_id)
    storage = get_storage()
    await run_in_threadpool(storage.abort_multipart_upload, payload.object_key, payload.upload_id)
    return OkResponse()


def _meeting_id_from_key(object_key: str) -> uuid.UUID | None:
    parts = object_key.split("/")
    if len(parts) < 4 or parts[0] != "workspaces" or parts[2] != "meetings":
        return None
    try:
        return uuid.UUID(parts[3])
    except ValueError:
        return None


upload_router = APIRouter(prefix="/meetings", tags=["uploads"])


@upload_router.post("/{meeting_id}/upload-complete", response_model=MeetingOut)
async def upload_complete(
    request: Request,
    access: MeetingDep,
    payload: UploadCompleteRequest,
    user: CurrentUser,
    session: DbSession,
) -> MeetingOut:
    """Validate the uploaded object and (optionally) queue processing."""
    rate_limit(request, scope="uploads:complete", limit=120, window=60, identifier=str(user.id))
    meeting = access.meeting
    if not keys.belongs_to_meeting(payload.object_key, meeting.workspace_id, meeting.id):
        raise ForbiddenError(
            "This object does not belong to the meeting.",
            internal_detail=f"key={payload.object_key}",
        )

    storage = get_storage()
    if payload.upload_id:
        await run_in_threadpool(
            storage.complete_multipart_upload,
            payload.object_key,
            payload.upload_id,
            [part.model_dump() for part in payload.parts],
        )

    info = await run_in_threadpool(storage.head, payload.object_key)
    if info.size <= 0:
        raise UnsupportedMediaError("The uploaded file is empty.")
    if info.size > settings.max_upload_size_bytes:
        raise UnsupportedMediaError("The uploaded file exceeds the size limit.")

    meeting.recording_object_key = payload.object_key
    meeting.recording_filename = (
        sanitize_filename(payload.filename) if payload.filename else meeting.recording_filename
    )
    meeting.recording_content_type = payload.content_type or info.content_type
    meeting.recording_size_bytes = info.size
    meeting.recording_deleted_at = None
    if meeting.status in {MeetingStatus.CREATED, MeetingStatus.FAILED}:
        meeting.status = MeetingStatus.UPLOADED
    await session.commit()
    await session.refresh(meeting)

    if payload.start_processing:
        def _start(meeting_id: uuid.UUID) -> None:
            with session_scope() as sync_session:
                target = pipeline.get_meeting_for_update(sync_session, meeting_id)
                pipeline.start_processing(sync_session, target)

        await run_in_threadpool(_start, meeting.id)
        await session.refresh(meeting)

    logger.info(
        "upload.completed",
        meeting_id=str(meeting.id),
        size_bytes=info.size,
        queued=payload.start_processing,
    )
    return await serialize_meeting(session, meeting)


@upload_router.get("/{meeting_id}/upload-status", response_model=ProcessingStatusOut)
async def upload_status(
    access: MeetingDep,
    session: DbSession,
    _: Annotated[str | None, Query(alias="cache")] = None,
) -> ProcessingStatusOut:
    return await build_status(session, access.meeting)
