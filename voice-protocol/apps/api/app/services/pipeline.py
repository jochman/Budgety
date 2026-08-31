"""Pipeline state machine.

The pipeline is a chain of small, independently retryable and idempotent
stages. Each stage persists its own completion state, so a failed diarization
never forces a re-transcription and renaming a speaker never re-runs any AI
model.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ProcessingError, StageNotReadyError
from app.core.logging import get_logger
from app.core.metrics import meetings_processed_total, stage_failures_total
from app.db.models import Meeting, ProcessingJob, TranscriptSegment
from app.domain.enums import (
    ACTIVE_JOB_STATUSES,
    PIPELINE_ORDER,
    STAGE_PROGRESS_WEIGHT,
    STAGE_STATUS,
    DiarizationOutcome,
    JobStatus,
    MeetingStatus,
    ProcessingStage,
)
from app.workers.celery_app import (
    TASK_ALIGN,
    TASK_ANALYZE,
    TASK_DIARIZE,
    TASK_PREPROCESS,
    TASK_TRANSCRIBE,
    enqueue,
)

logger = get_logger(__name__)

STAGE_TASKS: dict[ProcessingStage, str] = {
    ProcessingStage.PREPROCESS: TASK_PREPROCESS,
    ProcessingStage.TRANSCRIPTION: TASK_TRANSCRIBE,
    ProcessingStage.DIARIZATION: TASK_DIARIZE,
    ProcessingStage.ALIGNMENT: TASK_ALIGN,
    ProcessingStage.ANALYSIS: TASK_ANALYZE,
}


def _now() -> datetime:
    return datetime.now(UTC)


def elapsed_seconds(start: datetime | None, end: datetime) -> float | None:
    """Duration in seconds, tolerating naive timestamps from SQLite."""
    if start is None:
        return None
    if start.tzinfo is None:
        start = start.replace(tzinfo=UTC)
    if end.tzinfo is None:
        end = end.replace(tzinfo=UTC)
    return (end - start).total_seconds()


def _stage_index(stage: ProcessingStage) -> int:
    return PIPELINE_ORDER.index(stage)


def overall_progress(stage: ProcessingStage, stage_progress: float) -> float:
    low, high = STAGE_PROGRESS_WEIGHT[stage]
    return round(low + (high - low) * min(max(stage_progress, 0.0), 1.0), 4)


def get_meeting_for_update(session: Session, meeting_id: uuid.UUID) -> Meeting:
    stmt = select(Meeting).where(Meeting.id == meeting_id)
    if session.bind is not None and session.bind.dialect.name != "sqlite":
        stmt = stmt.with_for_update()
    meeting = session.execute(stmt).scalar_one_or_none()
    if meeting is None:
        raise ProcessingError(
            "Meeting not found.", code="NOT_FOUND", internal_detail=str(meeting_id), retryable=False
        )
    return meeting


def get_job(
    session: Session, meeting_id: uuid.UUID, stage: ProcessingStage
) -> ProcessingJob | None:
    return session.execute(
        select(ProcessingJob).where(
            ProcessingJob.meeting_id == meeting_id, ProcessingJob.stage == stage.value
        )
    ).scalar_one_or_none()


def get_or_create_job(
    session: Session, meeting_id: uuid.UUID, stage: ProcessingStage
) -> ProcessingJob:
    job = get_job(session, meeting_id, stage)
    if job is None:
        job = ProcessingJob(meeting_id=meeting_id, stage=stage.value, status=JobStatus.PENDING)
        session.add(job)
        session.flush()
    return job


def list_jobs(session: Session, meeting_id: uuid.UUID) -> list[ProcessingJob]:
    jobs = (
        session.execute(select(ProcessingJob).where(ProcessingJob.meeting_id == meeting_id))
        .scalars()
        .all()
    )
    order = {stage.value: index for index, stage in enumerate(PIPELINE_ORDER)}
    return sorted(jobs, key=lambda job: order.get(job.stage, 99))


def ensure_jobs(session: Session, meeting_id: uuid.UUID) -> list[ProcessingJob]:
    return [get_or_create_job(session, meeting_id, stage) for stage in PIPELINE_ORDER]


def check_prerequisites(session: Session, meeting: Meeting, stage: ProcessingStage) -> None:
    """Refuse to start a stage whose inputs do not exist yet."""
    if stage == ProcessingStage.PREPROCESS and not meeting.recording_object_key:
        raise StageNotReadyError("Upload a recording before processing this meeting.")
    if (
        stage
        in {
            ProcessingStage.TRANSCRIPTION,
            ProcessingStage.DIARIZATION,
        }
        and not meeting.normalized_audio_object_key
    ):
        raise StageNotReadyError(
            "Audio preparation has not completed yet.",
            extra={"required_stage": ProcessingStage.PREPROCESS.value},
        )
    if stage in {ProcessingStage.ALIGNMENT, ProcessingStage.ANALYSIS}:
        transcription = get_job(session, meeting.id, ProcessingStage.TRANSCRIPTION)
        if transcription is None or transcription.status != JobStatus.SUCCEEDED:
            raise StageNotReadyError(
                "Transcription has not completed yet.",
                extra={"required_stage": ProcessingStage.TRANSCRIPTION.value},
            )
    if stage == ProcessingStage.ANALYSIS:
        has_segments = session.execute(
            select(TranscriptSegment.id).where(TranscriptSegment.meeting_id == meeting.id).limit(1)
        ).first()
        if not has_segments:
            raise StageNotReadyError("There is no transcript to analyse yet.")


def enqueue_stage(
    session: Session,
    meeting: Meeting,
    stage: ProcessingStage,
    *,
    reset_downstream: bool = True,
    force: bool = False,
) -> ProcessingJob:
    """Queue one stage, at most once.

    Calling this twice for the same meeting/stage returns the already active job
    instead of creating a duplicate transcription.
    """
    job = get_or_create_job(session, meeting.id, stage)
    if job.status in ACTIVE_JOB_STATUSES and not force:
        logger.info(
            "pipeline.stage_already_active",
            meeting_id=str(meeting.id),
            stage=stage.value,
            status=job.status,
        )
        return job

    if reset_downstream:
        for downstream in PIPELINE_ORDER[_stage_index(stage) :]:
            downstream_job = get_or_create_job(session, meeting.id, downstream)
            downstream_job.status = JobStatus.PENDING
            downstream_job.progress = 0.0
            downstream_job.error = None
            downstream_job.error_code = None
            downstream_job.internal_error = None
            downstream_job.completed_at = None

    job.status = JobStatus.QUEUED
    job.progress = 0.0
    job.error = None
    job.error_code = None
    job.internal_error = None
    job.completed_at = None

    meeting.status = MeetingStatus.QUEUED
    meeting.processing_stage = stage.value
    meeting.failure_reason = None
    meeting.failure_code = None
    meeting.processing_progress = overall_progress(stage, 0.0)
    if meeting.processing_started_at is None or stage == ProcessingStage.PREPROCESS:
        meeting.processing_started_at = _now()
    meeting.processing_completed_at = None
    session.flush()

    task_id = enqueue(STAGE_TASKS[stage], str(meeting.id))
    job.task_id = task_id
    session.flush()
    logger.info(
        "pipeline.stage_enqueued", meeting_id=str(meeting.id), stage=stage.value, task_id=task_id
    )
    return job


def start_processing(session: Session, meeting: Meeting, *, force: bool = False) -> ProcessingJob:
    """Entry point used by ``POST /meetings/{id}/process``."""
    ensure_jobs(session, meeting.id)
    active = next(
        (job for job in list_jobs(session, meeting.id) if job.status in ACTIVE_JOB_STATUSES),
        None,
    )
    if active is not None and not force:
        return active
    check_prerequisites(session, meeting, ProcessingStage.PREPROCESS)
    return enqueue_stage(session, meeting, ProcessingStage.PREPROCESS, force=force)


def retry_stage(session: Session, meeting: Meeting, stage: ProcessingStage) -> ProcessingJob:
    """Retry one stage without redoing the expensive stages before it."""
    ensure_jobs(session, meeting.id)
    check_prerequisites(session, meeting, stage)
    if stage in {ProcessingStage.TRANSCRIPTION, ProcessingStage.DIARIZATION}:
        meeting.diarization_outcome = (
            DiarizationOutcome.NOT_RUN
            if stage == ProcessingStage.DIARIZATION
            else meeting.diarization_outcome
        )
    return enqueue_stage(session, meeting, stage, force=True)


def resume_from_failure(session: Session, meeting: Meeting) -> ProcessingJob:
    """Restart at the first stage that has not succeeded."""
    ensure_jobs(session, meeting.id)
    for stage in PIPELINE_ORDER:
        job = get_job(session, meeting.id, stage)
        if job is None or job.status != JobStatus.SUCCEEDED:
            return retry_stage(session, meeting, stage)
    return retry_stage(session, meeting, ProcessingStage.ANALYSIS)


# --- worker-side transitions ------------------------------------------------
def mark_running(session: Session, meeting_id: uuid.UUID, stage: ProcessingStage) -> ProcessingJob:
    meeting = get_meeting_for_update(session, meeting_id)
    job = get_or_create_job(session, meeting_id, stage)
    job.status = JobStatus.RUNNING
    job.attempts += 1
    job.started_at = _now()
    job.error = None
    job.error_code = None
    meeting.status = STAGE_STATUS[stage]
    meeting.processing_stage = stage.value
    meeting.processing_progress = overall_progress(stage, 0.0)
    session.flush()
    return job


def report_progress(
    session: Session, meeting_id: uuid.UUID, stage: ProcessingStage, progress: float
) -> None:
    job = get_or_create_job(session, meeting_id, stage)
    job.progress = min(max(progress, 0.0), 1.0)
    meeting = session.get(Meeting, meeting_id)
    if meeting is not None:
        meeting.processing_progress = overall_progress(stage, job.progress)
        meeting.processing_stage = stage.value
    session.flush()


def mark_succeeded(
    session: Session,
    meeting_id: uuid.UUID,
    stage: ProcessingStage,
    *,
    result_meta: dict | None = None,
) -> ProcessingJob:
    meeting = get_meeting_for_update(session, meeting_id)
    job = get_or_create_job(session, meeting_id, stage)
    job.status = JobStatus.SUCCEEDED
    job.progress = 1.0
    job.completed_at = _now()
    job.duration_seconds = elapsed_seconds(job.started_at, job.completed_at)
    job.result_meta = result_meta
    job.error = None
    job.error_code = None
    job.internal_error = None
    meeting.processing_progress = overall_progress(stage, 1.0)
    session.flush()
    return job


def mark_failed(
    session: Session,
    meeting_id: uuid.UUID,
    stage: ProcessingStage,
    error: ProcessingError,
    *,
    final: bool,
) -> ProcessingJob:
    meeting = get_meeting_for_update(session, meeting_id)
    job = get_or_create_job(session, meeting_id, stage)
    job.status = JobStatus.FAILED if final else JobStatus.QUEUED
    job.error = error.message
    job.error_code = error.code
    job.internal_error = (error.internal_detail or "")[:8000]
    job.completed_at = _now() if final else None
    if final:
        meeting.status = MeetingStatus.FAILED
        meeting.failure_reason = error.message
        meeting.failure_code = error.code
        meeting.processing_stage = stage.value
        if stage == ProcessingStage.DIARIZATION:
            # A failed diarization is never silently turned into one speaker.
            meeting.diarization_outcome = DiarizationOutcome.FAILED
        meetings_processed_total.labels(result="failed").inc()
    stage_failures_total.labels(stage=stage.value, code=error.code).inc()
    session.flush()
    logger.error(
        "pipeline.stage_failed",
        meeting_id=str(meeting_id),
        stage=stage.value,
        code=error.code,
        final=final,
        error=error.message,
        internal_detail=(error.internal_detail or "")[:1000],
    )
    return job


def advance(session: Session, meeting_id: uuid.UUID, stage: ProcessingStage) -> None:
    """Enqueue the next stage, or finish the pipeline."""
    meeting = get_meeting_for_update(session, meeting_id)
    index = _stage_index(stage)
    if index + 1 < len(PIPELINE_ORDER):
        next_stage = PIPELINE_ORDER[index + 1]
        enqueue_stage(session, meeting, next_stage, reset_downstream=False, force=True)
        return
    complete(session, meeting)


def complete(session: Session, meeting: Meeting) -> None:
    meeting.status = MeetingStatus.COMPLETED
    meeting.processing_progress = 1.0
    meeting.processing_stage = None
    meeting.processing_completed_at = _now()
    meeting.failure_reason = None
    meeting.failure_code = None
    meetings_processed_total.labels(result="completed").inc()
    session.flush()
    logger.info("pipeline.completed", meeting_id=str(meeting.id))
