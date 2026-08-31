from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.domain.enums import ActionItemStatus, ProtocolTemplateKey
from app.schemas.common import APIModel


class MeetingCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    workspace_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=5000)
    language: str | None = Field(default=None, max_length=16)
    template_key: ProtocolTemplateKey = ProtocolTemplateKey.GENERAL
    expected_speakers: int | None = Field(default=None, ge=1, le=50)
    min_speakers: int | None = Field(default=None, ge=1, le=50)
    max_speakers: int | None = Field(default=None, ge=1, le=50)

    @model_validator(mode="after")
    def _check_speaker_bounds(self) -> MeetingCreate:
        if self.min_speakers and self.max_speakers and self.min_speakers > self.max_speakers:
            raise ValueError("min_speakers cannot be greater than max_speakers")
        return self


class MeetingUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    language: str | None = Field(default=None, max_length=16)
    template_key: ProtocolTemplateKey | None = None
    expected_speakers: int | None = Field(default=None, ge=1, le=50)
    min_speakers: int | None = Field(default=None, ge=1, le=50)
    max_speakers: int | None = Field(default=None, ge=1, le=50)


class MeetingOut(APIModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    created_by: uuid.UUID | None = None
    title: str
    description: str | None = None
    status: str
    language: str | None = None
    detected_language: str | None = None
    duration_seconds: float | None = None
    recording_filename: str | None = None
    has_recording: bool = False
    processing_progress: float = 0.0
    processing_stage: str | None = None
    failure_reason: str | None = None
    failure_code: str | None = None
    template_key: str
    expected_speakers: int | None = None
    diarization_outcome: str
    speaker_count: int = 0
    decision_count: int = 0
    action_item_count: int = 0
    created_at: datetime
    updated_at: datetime


class MeetingListItem(APIModel):
    id: uuid.UUID
    title: str
    status: str
    duration_seconds: float | None = None
    processing_progress: float = 0.0
    processing_stage: str | None = None
    language: str | None = None
    speaker_count: int = 0
    created_at: datetime


class ProcessRequest(BaseModel):
    expected_speakers: int | None = Field(default=None, ge=1, le=50)
    min_speakers: int | None = Field(default=None, ge=1, le=50)
    max_speakers: int | None = Field(default=None, ge=1, le=50)
    language: str | None = Field(default=None, max_length=16)
    template_key: ProtocolTemplateKey | None = None


class JobOut(APIModel):
    stage: str
    status: str
    progress: float
    attempts: int
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_seconds: float | None = None
    error: str | None = None
    error_code: str | None = None


class ProcessingStatusOut(APIModel):
    meeting_id: uuid.UUID
    status: str
    stage: str | None = None
    progress: float
    failure_reason: str | None = None
    failure_code: str | None = None
    diarization_outcome: str
    elapsed_seconds: float | None = None
    updated_at: datetime
    jobs: list[JobOut]


class SpeakerOut(APIModel):
    id: uuid.UUID
    meeting_id: uuid.UUID
    diarization_label: str
    display_name: str | None = None
    resolved_name: str
    color_index: int
    sample_start: float | None = None
    sample_end: float | None = None
    speaking_seconds: float
    segment_count: int


class SpeakerRename(BaseModel):
    display_name: str | None = Field(default=None, max_length=200)


class SpeakerBulkItem(BaseModel):
    id: uuid.UUID
    display_name: str | None = Field(default=None, max_length=200)


class SpeakerBulkRename(BaseModel):
    speakers: list[SpeakerBulkItem] = Field(min_length=1, max_length=100)
    reanalyze: bool = False


class TranscriptSegmentOut(APIModel):
    id: uuid.UUID
    speaker_id: uuid.UUID | None = None
    speaker_name: str | None = None
    speaker_label: str | None = None
    sequence_number: int
    start_seconds: float
    end_seconds: float
    text: str
    confidence: float | None = None
    edited_by_user: bool = False
    speaker_overridden: bool = False


class TranscriptSegmentUpdate(BaseModel):
    text: str | None = Field(default=None, max_length=20000)
    speaker_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _at_least_one(self) -> TranscriptSegmentUpdate:
        if self.text is None and self.speaker_id is None:
            raise ValueError("Provide text and/or speaker_id")
        return self


class TranscriptPage(APIModel):
    meeting_id: uuid.UUID
    items: list[TranscriptSegmentOut]
    total: int
    limit: int
    offset: int
    has_more: bool


class DecisionOut(APIModel):
    id: uuid.UUID
    text: str
    timestamp_seconds: float | None = None
    transcript_segment_id: uuid.UUID | None = None
    evidence_segment_ids: list[str] | None = None
    is_explicit: bool = True
    confidence: float | None = None


class ActionItemOut(APIModel):
    id: uuid.UUID
    owner_speaker_id: uuid.UUID | None = None
    owner_name: str | None = None
    owner_text: str | None = None
    description: str
    due_date: date | None = None
    due_date_text: str | None = None
    status: str
    timestamp_seconds: float | None = None
    transcript_segment_id: uuid.UUID | None = None
    evidence_segment_ids: list[str] | None = None
    is_explicit: bool = True
    external_ref: dict[str, Any] | None = None


class ActionItemUpdate(BaseModel):
    description: str | None = Field(default=None, max_length=5000)
    owner_speaker_id: uuid.UUID | None = None
    owner_text: str | None = Field(default=None, max_length=200)
    due_date: date | None = None
    due_date_text: str | None = Field(default=None, max_length=200)
    status: ActionItemStatus | None = None


class ActionItemCreate(BaseModel):
    description: str = Field(min_length=1, max_length=5000)
    owner_speaker_id: uuid.UUID | None = None
    owner_text: str | None = Field(default=None, max_length=200)
    due_date: date | None = None
    status: ActionItemStatus = ActionItemStatus.OPEN
    timestamp_seconds: float | None = None


class RiskOut(APIModel):
    id: uuid.UUID
    text: str
    timestamp_seconds: float | None = None
    transcript_segment_id: uuid.UUID | None = None
    severity: str | None = None


class OpenQuestionOut(APIModel):
    id: uuid.UUID
    text: str
    timestamp_seconds: float | None = None
    transcript_segment_id: uuid.UUID | None = None


class AnalysisOut(APIModel):
    meeting_id: uuid.UUID
    summary: str | None = None
    executive_summary: str | None = None
    protocol_markdown: str | None = None
    topics: list[dict[str, Any]] | None = None
    next_steps: list[str] | None = None
    participants: list[dict[str, Any]] | None = None
    template_key: str
    template_fields: dict[str, Any] | None = None
    generated_at: datetime | None = None
    model_name: str | None = None
    provider: str | None = None
    prompt_version: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    decisions: list[DecisionOut] = []
    action_items: list[ActionItemOut] = []
    risks: list[RiskOut] = []
    open_questions: list[OpenQuestionOut] = []


class ReanalyzeRequest(BaseModel):
    template_key: ProtocolTemplateKey | None = None


class RetryRequest(BaseModel):
    stage: Literal["preprocess", "transcription", "diarization", "alignment", "analysis"] | None = (
        None
    )


class MediaUrlOut(BaseModel):
    url: str
    expires_in: int


class WorkspaceSettingsUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    retention_policy: (
        Literal["keep_forever", "delete_recording_after_days", "delete_everything_after_days"]
        | None
    ) = None
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    default_template: ProtocolTemplateKey | None = None
