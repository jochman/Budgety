"""SQLAlchemy 2.0 ORM models for Voice Protocol."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, UUIDType
from app.domain.enums import (
    ActionItemStatus,
    DiarizationOutcome,
    JobStatus,
    MeetingStatus,
    ProtocolTemplateKey,
    RetentionPolicy,
    WorkspaceRole,
)


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String(200))
    avatar_url: Mapped[str | None] = mapped_column(String(1000))
    password_hash: Mapped[str | None] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    accounts: Mapped[list[AuthAccount]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    memberships: Mapped[list[WorkspaceMember]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class AuthAccount(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Federated identity. Adding SAML/OIDC SSO later means new provider rows."""

    __tablename__ = "auth_accounts"
    __table_args__ = (UniqueConstraint("provider", "provider_account_id", name="provider_account"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_account_id: Mapped[str] = mapped_column(String(255), nullable=False)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType)

    user: Mapped[User] = relationship(back_populates="accounts")


class Workspace(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workspaces"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(200), unique=True, index=True, nullable=False)
    retention_policy: Mapped[str] = mapped_column(
        String(50), default=RetentionPolicy.KEEP_FOREVER, nullable=False
    )
    retention_days: Mapped[int | None] = mapped_column(Integer)
    default_language: Mapped[str | None] = mapped_column(String(16))
    default_template: Mapped[str] = mapped_column(
        String(50), default=ProtocolTemplateKey.GENERAL, nullable=False
    )

    members: Mapped[list[WorkspaceMember]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )
    meetings: Mapped[list[Meeting]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )


class WorkspaceMember(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workspace_members"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="workspace_user"),
        Index("ix_workspace_members_user_workspace", "user_id", "workspace_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(20), default=WorkspaceRole.MEMBER, nullable=False)

    workspace: Mapped[Workspace] = relationship(back_populates="members")
    user: Mapped[User] = relationship(back_populates="memberships")


class Meeting(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "meetings"
    __table_args__ = (
        Index("ix_meetings_workspace_created", "workspace_id", "created_at"),
        Index("ix_meetings_workspace_status", "workspace_id", "status"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("users.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(32), default=MeetingStatus.CREATED, nullable=False, index=True
    )
    language: Mapped[str | None] = mapped_column(String(16))
    detected_language: Mapped[str | None] = mapped_column(String(16))
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    recording_filename: Mapped[str | None] = mapped_column(String(300))
    recording_object_key: Mapped[str | None] = mapped_column(String(500))
    recording_content_type: Mapped[str | None] = mapped_column(String(120))
    recording_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    normalized_audio_object_key: Mapped[str | None] = mapped_column(String(500))
    processing_progress: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    processing_stage: Mapped[str | None] = mapped_column(String(32))
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    failure_code: Mapped[str | None] = mapped_column(String(64))
    expected_speakers: Mapped[int | None] = mapped_column(Integer)
    min_speakers: Mapped[int | None] = mapped_column(Integer)
    max_speakers: Mapped[int | None] = mapped_column(Integer)
    diarization_outcome: Mapped[str] = mapped_column(
        String(20), default=DiarizationOutcome.NOT_RUN, nullable=False
    )
    template_key: Mapped[str] = mapped_column(
        String(50), default=ProtocolTemplateKey.GENERAL, nullable=False
    )
    recording_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONType)

    workspace: Mapped[Workspace] = relationship(back_populates="meetings")
    speakers: Mapped[list[Speaker]] = relationship(
        back_populates="meeting", cascade="all, delete-orphan"
    )
    segments: Mapped[list[TranscriptSegment]] = relationship(
        back_populates="meeting", cascade="all, delete-orphan"
    )
    analysis: Mapped[MeetingAnalysis | None] = relationship(
        back_populates="meeting", cascade="all, delete-orphan", uselist=False
    )
    jobs: Mapped[list[ProcessingJob]] = relationship(
        back_populates="meeting", cascade="all, delete-orphan"
    )
    decisions: Mapped[list[Decision]] = relationship(
        back_populates="meeting", cascade="all, delete-orphan"
    )
    action_items: Mapped[list[ActionItem]] = relationship(
        back_populates="meeting", cascade="all, delete-orphan"
    )
    risks: Mapped[list[Risk]] = relationship(
        back_populates="meeting", cascade="all, delete-orphan"
    )
    open_questions: Mapped[list[OpenQuestion]] = relationship(
        back_populates="meeting", cascade="all, delete-orphan"
    )


class Speaker(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "speakers"
    __table_args__ = (
        UniqueConstraint("meeting_id", "diarization_label", name="meeting_label"),
        Index("ix_speakers_meeting", "meeting_id"),
    )

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False
    )
    diarization_label: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(200))
    color_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sample_start: Mapped[float | None] = mapped_column(Float)
    sample_end: Mapped[float | None] = mapped_column(Float)
    sample_object_key: Mapped[str | None] = mapped_column(String(500))
    speaking_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    segment_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    meeting: Mapped[Meeting] = relationship(back_populates="speakers")
    segments: Mapped[list[TranscriptSegment]] = relationship(back_populates="speaker")

    @property
    def resolved_name(self) -> str:
        return self.display_name or self.diarization_label


class TranscriptSegment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "transcript_segments"
    __table_args__ = (
        UniqueConstraint("meeting_id", "sequence_number", name="meeting_sequence"),
        Index("ix_transcript_segments_meeting_start", "meeting_id", "start_seconds"),
        Index("ix_transcript_segments_speaker", "speaker_id"),
    )

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False
    )
    speaker_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("speakers.id", ondelete="SET NULL")
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    start_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    end_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    confidence: Mapped[float | None] = mapped_column(Float)
    words: Mapped[list[Any] | None] = mapped_column(JSONType)
    edited_by_user: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    speaker_overridden: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    meeting: Mapped[Meeting] = relationship(back_populates="segments")
    speaker: Mapped[Speaker | None] = relationship(back_populates="segments")


class MeetingAnalysis(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "meeting_analyses"

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("meetings.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    summary: Mapped[str | None] = mapped_column(Text)
    executive_summary: Mapped[str | None] = mapped_column(Text)
    protocol_markdown: Mapped[str | None] = mapped_column(Text)
    topics: Mapped[list[Any] | None] = mapped_column(JSONType)
    next_steps: Mapped[list[Any] | None] = mapped_column(JSONType)
    participants: Mapped[list[Any] | None] = mapped_column(JSONType)
    template_key: Mapped[str] = mapped_column(String(50), nullable=False)
    template_fields: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    model_name: Mapped[str | None] = mapped_column(String(200))
    provider: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str | None] = mapped_column(String(50))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    generation_seconds: Mapped[float | None] = mapped_column(Float)

    meeting: Mapped[Meeting] = relationship(back_populates="analysis")


class Decision(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "decisions"
    __table_args__ = (Index("ix_decisions_meeting", "meeting_id"),)

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp_seconds: Mapped[float | None] = mapped_column(Float)
    transcript_segment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("transcript_segments.id", ondelete="SET NULL")
    )
    evidence_segment_ids: Mapped[list[Any] | None] = mapped_column(JSONType)
    confidence: Mapped[float | None] = mapped_column(Float)
    is_explicit: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    meeting: Mapped[Meeting] = relationship(back_populates="decisions")


class ActionItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "action_items"
    __table_args__ = (
        Index("ix_action_items_meeting", "meeting_id"),
        Index("ix_action_items_status", "meeting_id", "status"),
    )

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False
    )
    owner_speaker_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("speakers.id", ondelete="SET NULL")
    )
    owner_text: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date)
    due_date_text: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default=ActionItemStatus.OPEN, nullable=False)
    timestamp_seconds: Mapped[float | None] = mapped_column(Float)
    transcript_segment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("transcript_segments.id", ondelete="SET NULL")
    )
    evidence_segment_ids: Mapped[list[Any] | None] = mapped_column(JSONType)
    is_explicit: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    edited_by_user: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    external_ref: Mapped[dict[str, Any] | None] = mapped_column(JSONType)

    meeting: Mapped[Meeting] = relationship(back_populates="action_items")
    owner_speaker: Mapped[Speaker | None] = relationship()


class Risk(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "risks"
    __table_args__ = (Index("ix_risks_meeting", "meeting_id"),)

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp_seconds: Mapped[float | None] = mapped_column(Float)
    transcript_segment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("transcript_segments.id", ondelete="SET NULL")
    )
    evidence_segment_ids: Mapped[list[Any] | None] = mapped_column(JSONType)
    severity: Mapped[str | None] = mapped_column(String(20))

    meeting: Mapped[Meeting] = relationship(back_populates="risks")


class OpenQuestion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "open_questions"
    __table_args__ = (Index("ix_open_questions_meeting", "meeting_id"),)

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp_seconds: Mapped[float | None] = mapped_column(Float)
    transcript_segment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("transcript_segments.id", ondelete="SET NULL")
    )
    evidence_segment_ids: Mapped[list[Any] | None] = mapped_column(JSONType)

    meeting: Mapped[Meeting] = relationship(back_populates="open_questions")


class ProcessingJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (
        UniqueConstraint("meeting_id", "stage", name="meeting_stage"),
        Index("ix_processing_jobs_meeting_stage", "meeting_id", "stage"),
        Index("ix_processing_jobs_status", "status"),
    )

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False
    )
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=JobStatus.PENDING, nullable=False)
    progress: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    task_id: Mapped[str | None] = mapped_column(String(120))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(String(64))
    internal_error: Mapped[str | None] = mapped_column(Text)
    result_meta: Mapped[dict[str, Any] | None] = mapped_column(JSONType)

    meeting: Mapped[Meeting] = relationship(back_populates="jobs")


__all__ = [
    "ActionItem",
    "AuthAccount",
    "Base",
    "Decision",
    "Meeting",
    "MeetingAnalysis",
    "OpenQuestion",
    "ProcessingJob",
    "Risk",
    "Speaker",
    "TranscriptSegment",
    "User",
    "Workspace",
    "WorkspaceMember",
]
