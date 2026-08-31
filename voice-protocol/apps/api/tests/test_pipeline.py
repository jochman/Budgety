"""Processing state machine: transitions, idempotency and stage-specific retry."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from app.core.errors import ProcessingError, StageNotReadyError
from app.db.models import Meeting, TranscriptSegment, User, Workspace, WorkspaceMember
from app.db.session import session_scope
from app.domain.enums import (
    DiarizationOutcome,
    JobStatus,
    MeetingStatus,
    ProcessingStage,
    WorkspaceRole,
)
from app.services import pipeline
from app.workers.celery_app import TASK_ANALYZE, TASK_DIARIZE, TASK_PREPROCESS


@pytest.fixture
def seeded_meeting() -> uuid.UUID:
    with session_scope() as session:
        user = User(email=f"{uuid.uuid4().hex[:8]}@example.com", name="Owner")
        session.add(user)
        session.flush()
        workspace = Workspace(name="WS", slug=f"ws-{uuid.uuid4().hex[:8]}")
        session.add(workspace)
        session.flush()
        session.add(
            WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=WorkspaceRole.OWNER)
        )
        meeting = Meeting(
            workspace_id=workspace.id,
            created_by=user.id,
            title="Weekly Engineering Review",
            status=MeetingStatus.UPLOADED,
            recording_object_key=f"workspaces/{workspace.id}/meetings/x/source/a.wav",
        )
        session.add(meeting)
        session.flush()
        return meeting.id


def start(meeting_id: uuid.UUID) -> Any:
    with session_scope() as session:
        meeting = pipeline.get_meeting_for_update(session, meeting_id)
        return pipeline.start_processing(session, meeting)


def test_process_enqueues_only_the_first_stage(seeded_meeting: uuid.UUID, dispatched: list) -> None:
    start(seeded_meeting)

    assert [call[0] for call in dispatched] == [TASK_PREPROCESS]
    with session_scope() as session:
        meeting = session.get(Meeting, seeded_meeting)
        assert meeting.status == MeetingStatus.QUEUED
        assert meeting.processing_stage == ProcessingStage.PREPROCESS
        jobs = {job.stage: job.status for job in pipeline.list_jobs(session, seeded_meeting)}
        assert jobs[ProcessingStage.PREPROCESS] == JobStatus.QUEUED
        assert jobs[ProcessingStage.ANALYSIS] == JobStatus.PENDING


def test_process_is_idempotent(seeded_meeting: uuid.UUID, dispatched: list) -> None:
    """Requesting processing twice must not create a second transcription."""
    start(seeded_meeting)
    start(seeded_meeting)

    assert len(dispatched) == 1


def test_stage_completion_advances_to_the_next_stage(
    seeded_meeting: uuid.UUID, dispatched: list
) -> None:
    start(seeded_meeting)
    with session_scope() as session:
        pipeline.mark_running(session, seeded_meeting, ProcessingStage.PREPROCESS)
        pipeline.mark_succeeded(session, seeded_meeting, ProcessingStage.PREPROCESS)
        pipeline.advance(session, seeded_meeting, ProcessingStage.PREPROCESS)

    assert [call[0] for call in dispatched][-1] == "transcription.run"


def test_pipeline_completes_after_the_last_stage(
    seeded_meeting: uuid.UUID, dispatched: list
) -> None:
    start(seeded_meeting)
    with session_scope() as session:
        for stage in ProcessingStage:
            pipeline.mark_running(session, seeded_meeting, stage)
            pipeline.mark_succeeded(session, seeded_meeting, stage)
            pipeline.advance(session, seeded_meeting, stage)

    with session_scope() as session:
        meeting = session.get(Meeting, seeded_meeting)
        assert meeting.status == MeetingStatus.COMPLETED
        assert meeting.processing_progress == 1.0
        assert meeting.processing_completed_at is not None


def test_progress_is_reported_within_the_stage_weight(
    seeded_meeting: uuid.UUID, dispatched: list
) -> None:
    start(seeded_meeting)
    with session_scope() as session:
        pipeline.mark_running(session, seeded_meeting, ProcessingStage.TRANSCRIPTION)
        pipeline.report_progress(session, seeded_meeting, ProcessingStage.TRANSCRIPTION, 0.5)

    with session_scope() as session:
        meeting = session.get(Meeting, seeded_meeting)
        assert 0.30 < meeting.processing_progress < 0.35


def test_diarization_failure_is_recorded_and_never_becomes_one_speaker(
    seeded_meeting: uuid.UUID, dispatched: list
) -> None:
    start(seeded_meeting)
    error = ProcessingError(
        "Speaker detection failed for this recording.",
        code="DIARIZATION_FAILED",
        internal_detail="pyannote raised RuntimeError: cuda oom",
    )

    with session_scope() as session:
        pipeline.mark_running(session, seeded_meeting, ProcessingStage.DIARIZATION)
        pipeline.mark_failed(
            session, seeded_meeting, ProcessingStage.DIARIZATION, error, final=True
        )

    with session_scope() as session:
        meeting = session.get(Meeting, seeded_meeting)
        job = pipeline.get_job(session, seeded_meeting, ProcessingStage.DIARIZATION)
        assert meeting.status == MeetingStatus.FAILED
        assert meeting.failure_code == "DIARIZATION_FAILED"
        assert meeting.diarization_outcome == DiarizationOutcome.FAILED
        assert job.status == JobStatus.FAILED
        # The user-facing message never carries the internal detail.
        assert "cuda oom" not in (job.error or "")
        assert "cuda oom" in (job.internal_error or "")


def test_retrying_diarization_does_not_re_run_transcription(
    seeded_meeting: uuid.UUID, dispatched: list
) -> None:
    with session_scope() as session:
        meeting = session.get(Meeting, seeded_meeting)
        meeting.normalized_audio_object_key = (
            "workspaces/x/meetings/y/normalized/audio-16k-mono.wav"
        )
        pipeline.ensure_jobs(session, seeded_meeting)
        for stage in (ProcessingStage.PREPROCESS, ProcessingStage.TRANSCRIPTION):
            pipeline.mark_running(session, seeded_meeting, stage)
            pipeline.mark_succeeded(session, seeded_meeting, stage)
    dispatched.clear()

    with session_scope() as session:
        meeting = session.get(Meeting, seeded_meeting)
        pipeline.retry_stage(session, meeting, ProcessingStage.DIARIZATION)

    assert [call[0] for call in dispatched] == [TASK_DIARIZE]
    with session_scope() as session:
        jobs = {job.stage: job.status for job in pipeline.list_jobs(session, seeded_meeting)}
        assert jobs[ProcessingStage.TRANSCRIPTION] == JobStatus.SUCCEEDED
        assert jobs[ProcessingStage.DIARIZATION] == JobStatus.QUEUED


def test_analysis_retry_requires_a_transcript(seeded_meeting: uuid.UUID, dispatched: list) -> None:
    with session_scope() as session:
        meeting = session.get(Meeting, seeded_meeting)
        meeting.normalized_audio_object_key = "workspaces/x/meetings/y/normalized/a.wav"
        with pytest.raises(StageNotReadyError):
            pipeline.retry_stage(session, meeting, ProcessingStage.ANALYSIS)


def test_analysis_retry_reuses_transcript_and_diarization(
    seeded_meeting: uuid.UUID, dispatched: list
) -> None:
    with session_scope() as session:
        meeting = session.get(Meeting, seeded_meeting)
        meeting.normalized_audio_object_key = "workspaces/x/meetings/y/normalized/a.wav"
        pipeline.ensure_jobs(session, seeded_meeting)
        for stage in (
            ProcessingStage.PREPROCESS,
            ProcessingStage.TRANSCRIPTION,
            ProcessingStage.DIARIZATION,
            ProcessingStage.ALIGNMENT,
        ):
            pipeline.mark_running(session, seeded_meeting, stage)
            pipeline.mark_succeeded(session, seeded_meeting, stage)
        session.add(
            TranscriptSegment(
                meeting_id=seeded_meeting,
                sequence_number=0,
                start_seconds=0.0,
                end_seconds=5.0,
                text="Hello",
            )
        )
    dispatched.clear()

    with session_scope() as session:
        meeting = session.get(Meeting, seeded_meeting)
        pipeline.retry_stage(session, meeting, ProcessingStage.ANALYSIS)

    assert [call[0] for call in dispatched] == [TASK_ANALYZE]
    with session_scope() as session:
        jobs = {job.stage: job.status for job in pipeline.list_jobs(session, seeded_meeting)}
        assert jobs[ProcessingStage.TRANSCRIPTION] == JobStatus.SUCCEEDED
        assert jobs[ProcessingStage.DIARIZATION] == JobStatus.SUCCEEDED


def test_resume_restarts_at_the_first_incomplete_stage(
    seeded_meeting: uuid.UUID, dispatched: list
) -> None:
    with session_scope() as session:
        meeting = session.get(Meeting, seeded_meeting)
        meeting.normalized_audio_object_key = "workspaces/x/meetings/y/normalized/a.wav"
        pipeline.ensure_jobs(session, seeded_meeting)
        pipeline.mark_running(session, seeded_meeting, ProcessingStage.PREPROCESS)
        pipeline.mark_succeeded(session, seeded_meeting, ProcessingStage.PREPROCESS)
    dispatched.clear()

    with session_scope() as session:
        meeting = session.get(Meeting, seeded_meeting)
        pipeline.resume_from_failure(session, meeting)

    assert [call[0] for call in dispatched] == ["transcription.run"]


def test_processing_requires_a_recording(dispatched: list) -> None:
    with session_scope() as session:
        workspace = Workspace(name="WS", slug=f"ws-{uuid.uuid4().hex[:8]}")
        session.add(workspace)
        session.flush()
        meeting = Meeting(workspace_id=workspace.id, title="No upload yet")
        session.add(meeting)
        session.flush()
        with pytest.raises(StageNotReadyError):
            pipeline.start_processing(session, meeting)
