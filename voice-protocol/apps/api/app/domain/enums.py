"""Domain enumerations shared by API, workers and schemas."""

from __future__ import annotations

from enum import StrEnum


class MeetingStatus(StrEnum):
    CREATED = "created"
    UPLOADED = "uploaded"
    QUEUED = "queued"
    PREPROCESSING = "preprocessing"
    TRANSCRIBING = "transcribing"
    DIARIZING = "diarizing"
    ALIGNING = "aligning"
    ANALYZING = "analyzing"
    COMPLETED = "completed"
    FAILED = "failed"


TERMINAL_STATUSES = {MeetingStatus.COMPLETED, MeetingStatus.FAILED}


class ProcessingStage(StrEnum):
    PREPROCESS = "preprocess"
    TRANSCRIPTION = "transcription"
    DIARIZATION = "diarization"
    ALIGNMENT = "alignment"
    ANALYSIS = "analysis"


PIPELINE_ORDER: tuple[ProcessingStage, ...] = (
    ProcessingStage.PREPROCESS,
    ProcessingStage.TRANSCRIPTION,
    ProcessingStage.DIARIZATION,
    ProcessingStage.ALIGNMENT,
    ProcessingStage.ANALYSIS,
)

STAGE_STATUS: dict[ProcessingStage, MeetingStatus] = {
    ProcessingStage.PREPROCESS: MeetingStatus.PREPROCESSING,
    ProcessingStage.TRANSCRIPTION: MeetingStatus.TRANSCRIBING,
    ProcessingStage.DIARIZATION: MeetingStatus.DIARIZING,
    ProcessingStage.ALIGNMENT: MeetingStatus.ALIGNING,
    ProcessingStage.ANALYSIS: MeetingStatus.ANALYZING,
}

# Share of the overall progress bar owned by each stage.
STAGE_PROGRESS_WEIGHT: dict[ProcessingStage, tuple[float, float]] = {
    ProcessingStage.PREPROCESS: (0.0, 0.10),
    ProcessingStage.TRANSCRIPTION: (0.10, 0.55),
    ProcessingStage.DIARIZATION: (0.55, 0.80),
    ProcessingStage.ALIGNMENT: (0.80, 0.85),
    ProcessingStage.ANALYSIS: (0.85, 1.0),
}


class JobStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


# "Active" means the broker already owns the job. PENDING jobs exist as
# placeholders for stages that have not been scheduled yet.
ACTIVE_JOB_STATUSES = {JobStatus.QUEUED, JobStatus.RUNNING}


class ActionItemStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    CANCELLED = "cancelled"


class WorkspaceRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


ROLE_RANK = {WorkspaceRole.MEMBER: 0, WorkspaceRole.ADMIN: 1, WorkspaceRole.OWNER: 2}


class RetentionPolicy(StrEnum):
    KEEP_FOREVER = "keep_forever"
    DELETE_RECORDING_AFTER_DAYS = "delete_recording_after_days"
    DELETE_EVERYTHING_AFTER_DAYS = "delete_everything_after_days"


class ProtocolTemplateKey(StrEnum):
    GENERAL = "general"
    ENGINEERING = "engineering"
    PROJECT_MANAGEMENT = "project_management"
    CUSTOMER = "customer"


class DiarizationOutcome(StrEnum):
    """Distinguishes a genuine single-speaker meeting from a failed pipeline."""

    SUCCEEDED = "succeeded"
    FAILED = "failed"
    NOT_RUN = "not_run"
