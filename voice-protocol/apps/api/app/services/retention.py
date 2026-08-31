"""Configurable data retention and GDPR-style deletion.

Recordings and transcripts are business-sensitive, so retention is enforced by
a worker rather than left to manual clean-up.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models import Meeting, Workspace
from app.domain import keys
from app.domain.enums import RetentionPolicy
from app.services.storage import StorageService, get_storage

logger = get_logger(__name__)

PURGE_SOFT_DELETED_AFTER_DAYS = 30


@dataclass(slots=True)
class RetentionReport:
    recordings_deleted: int = 0
    meetings_soft_deleted: int = 0
    meetings_purged: int = 0


def delete_recording(
    session: Session, meeting: Meeting, storage: StorageService | None = None
) -> None:
    """Remove media but keep the transcript and analysis."""
    store = storage or get_storage()
    store.delete(meeting.recording_object_key)
    store.delete(meeting.normalized_audio_object_key)
    meeting.recording_object_key = None
    meeting.normalized_audio_object_key = None
    meeting.recording_deleted_at = datetime.now(timezone.utc)
    session.flush()


def purge_meeting_objects(
    meeting_id: uuid.UUID,
    workspace_id: uuid.UUID,
    storage: StorageService | None = None,
) -> int:
    store = storage or get_storage()
    return store.delete_prefix(keys.recording_prefix(workspace_id, meeting_id) + "/")


def soft_delete_meeting(
    session: Session, meeting: Meeting, storage: StorageService | None = None
) -> None:
    purge_meeting_objects(meeting.id, meeting.workspace_id, storage)
    meeting.recording_object_key = None
    meeting.normalized_audio_object_key = None
    meeting.recording_deleted_at = datetime.now(timezone.utc)
    meeting.deleted_at = datetime.now(timezone.utc)
    session.flush()


def apply_retention(
    session: Session, *, now: datetime | None = None, storage: StorageService | None = None
) -> RetentionReport:
    moment = now or datetime.now(timezone.utc)
    store = storage or get_storage()
    report = RetentionReport()

    workspaces = session.execute(select(Workspace)).scalars().all()
    for workspace in workspaces:
        policy = workspace.retention_policy
        days = workspace.retention_days
        if policy == RetentionPolicy.KEEP_FOREVER or not days:
            continue
        cutoff = moment - timedelta(days=days)
        meetings = (
            session.execute(
                select(Meeting).where(
                    Meeting.workspace_id == workspace.id,
                    Meeting.created_at < cutoff,
                    Meeting.deleted_at.is_(None),
                )
            )
            .scalars()
            .all()
        )
        for meeting in meetings:
            if policy == RetentionPolicy.DELETE_RECORDING_AFTER_DAYS:
                if meeting.recording_object_key or meeting.normalized_audio_object_key:
                    delete_recording(session, meeting, store)
                    report.recordings_deleted += 1
            elif policy == RetentionPolicy.DELETE_EVERYTHING_AFTER_DAYS:
                soft_delete_meeting(session, meeting, store)
                report.meetings_soft_deleted += 1

    purge_cutoff = moment - timedelta(days=PURGE_SOFT_DELETED_AFTER_DAYS)
    stale = (
        session.execute(
            select(Meeting).where(
                Meeting.deleted_at.is_not(None), Meeting.deleted_at < purge_cutoff
            )
        )
        .scalars()
        .all()
    )
    for meeting in stale:
        purge_meeting_objects(meeting.id, meeting.workspace_id, store)
        session.delete(meeting)
        report.meetings_purged += 1

    session.flush()
    logger.info(
        "retention.sweep",
        recordings_deleted=report.recordings_deleted,
        meetings_soft_deleted=report.meetings_soft_deleted,
        meetings_purged=report.meetings_purged,
    )
    return report
