"""Full pipeline run with the AI models replaced by deterministic doubles.

Proves the stages hand over correctly, are idempotent and persist everything
the UI needs, without downloading a single model in CI.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from app.core.errors import ErrorCode, ProcessingError
from app.db.models import (
    ActionItem,
    Meeting,
    MeetingAnalysis,
    Speaker,
    TranscriptSegment,
    Workspace,
)
from app.db.session import session_scope
from app.domain import keys
from app.domain.enums import DiarizationOutcome, JobStatus, MeetingStatus, ProcessingStage
from app.llm.base import LLMProvider, LLMUsage, StructuredResult, TextResult
from app.llm.factory import set_provider_override
from app.llm.schemas import ChunkSummary
from app.services import pipeline
from app.services.alignment import DiarizationTurn, RawSegment, Word
from app.workers.tasks import analysis as analysis_task
from app.workers.tasks import diarization as diarization_task
from app.workers.tasks import media as media_task
from app.workers.tasks import transcription as transcription_task


@pytest.fixture
def meeting_id(storage: Any) -> uuid.UUID:
    with session_scope() as session:
        workspace = Workspace(name="Acme", slug=f"acme-{uuid.uuid4().hex[:6]}")
        session.add(workspace)
        session.flush()
        meeting = Meeting(
            workspace_id=workspace.id,
            title="BMW Integration Meeting",
            language="en",
            template_key="engineering",
            status=MeetingStatus.UPLOADED,
            recording_object_key=f"workspaces/{workspace.id}/meetings/seed/source/raw.m4a",
        )
        session.add(meeting)
        session.flush()
        pipeline.ensure_jobs(session, meeting.id)
        storage.put_bytes(meeting.recording_object_key, b"raw-audio-bytes")
        return meeting.id


@pytest.fixture
def fake_media(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import media as media_service

    def fake_normalize(source_path: str, destination_path: str | None = None) -> tuple[str, Any]:
        path = destination_path or source_path + ".wav"
        Path(path).write_bytes(b"RIFFfake-wav-data")
        return path, media_service.MediaInfo(
            duration_seconds=3600.0,
            sample_rate=16000,
            channels=1,
            codec="pcm_s16le",
            has_audio=True,
        )

    def fake_clip(
        source: str, start: float, end: float, destination: str | None = None, **_: Any
    ) -> str:
        path = destination or f"/tmp/clip-{uuid.uuid4().hex}.mp3"
        Path(path).write_bytes(b"ID3fake-mp3")
        return path

    monkeypatch.setattr(media_task.media_service, "normalize_to_wav", fake_normalize)
    monkeypatch.setattr(media_task.media_service, "extract_clip", fake_clip)


@pytest.fixture
def fake_transcription(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ai import transcription as engine

    def fake_transcribe(audio_path: str, **kwargs: Any) -> Any:
        progress = kwargs.get("progress")
        if progress:
            progress(0.5)
        return engine.TranscriptionResult(
            segments=[
                RawSegment(
                    start=134.0,
                    end=141.0,
                    text="We should move the validation to Monday.",
                    confidence=0.93,
                    words=[
                        Word(
                            start=134.0,
                            end=140.9,
                            text="We should move the validation to Monday.",
                            probability=0.93,
                        )
                    ],
                ),
                RawSegment(
                    start=141.5,
                    end=148.0,
                    text="I can prepare the software package tomorrow.",
                    confidence=0.91,
                    words=[
                        Word(
                            start=141.5,
                            end=147.9,
                            text="I can prepare the software package tomorrow.",
                            probability=0.91,
                        )
                    ],
                ),
            ],
            language="en",
            language_probability=0.99,
            duration_seconds=3600.0,
            model="fake-whisper",
            device="cpu",
            compute_type="int8",
            compute_seconds=1.5,
        )

    monkeypatch.setattr(engine, "transcribe", fake_transcribe)


@pytest.fixture
def fake_diarization(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ai import diarization as engine

    def fake_diarize(audio_path: str, **kwargs: Any) -> Any:
        return engine.DiarizationResult(
            turns=[
                DiarizationTurn(start=133.0, end=141.2, speaker="A"),
                DiarizationTurn(start=141.3, end=149.0, speaker="B"),
            ],
            speaker_count=2,
            model="fake-pyannote",
            device="cpu",
            compute_seconds=2.0,
        )

    monkeypatch.setattr(engine, "diarize", fake_diarize)


class ScriptedProvider(LLMProvider):
    name = "scripted"
    model = "scripted-model"

    def __init__(self) -> None:
        self.seen_prompts: list[str] = []

    async def generate_structured(
        self, *, system: str, user: str, schema: type, **_: Any
    ) -> StructuredResult:
        self.seen_prompts.append(user)
        if schema is ChunkSummary:
            payload: dict[str, Any] = {"summary": "Discussed validation timing."}
        else:
            payload = {
                "title": "BMW Integration Meeting",
                "summary": "The team agreed on the validation plan.",
                "executive_summary": "Validation moves to Monday.",
                "decisions": [
                    {
                        "text": "Move validation to Monday",
                        "evidence_segment_ids": ["s0001"],
                        "is_explicit": True,
                    }
                ],
                "action_items": [
                    {
                        "description": "Prepare the software package",
                        "owner_name": "John",
                        "due_date_text": "tomorrow",
                        "evidence_segment_ids": ["s0002"],
                    }
                ],
                "risks": [],
                "open_questions": [],
                "next_steps": ["Run the integration test"],
                "template_fields": {"software_version": "5.10.2"},
            }
        return StructuredResult(
            data=schema.model_validate(payload),
            usage=LLMUsage(input_tokens=800, output_tokens=200),
            model=self.model,
            provider=self.name,
        )

    async def generate_text(self, *, system: str, user: str, **_: Any) -> TextResult:
        return TextResult(text="", usage=LLMUsage(), model=self.model, provider=self.name)


@pytest.fixture
def scripted_llm() -> Any:
    provider = ScriptedProvider()
    set_provider_override(lambda: provider)
    yield provider
    set_provider_override(None)


def run_stage(task: Any, meeting_id: uuid.UUID, **kwargs: Any) -> None:
    result = task.apply(args=[str(meeting_id)], kwargs=kwargs)
    if result.failed():  # pragma: no cover - surfaces unexpected task errors
        raise result.result


def job_status(meeting_id: uuid.UUID, stage: ProcessingStage) -> str:
    with session_scope() as session:
        job = pipeline.get_job(session, meeting_id, stage)
        return job.status if job else "missing"


def test_full_pipeline_produces_a_named_evidence_linked_record(
    meeting_id: uuid.UUID,
    storage: Any,
    dispatched: list,
    fake_media: None,
    fake_transcription: None,
    fake_diarization: None,
    scripted_llm: ScriptedProvider,
) -> None:
    run_stage(media_task.preprocess, meeting_id)
    run_stage(transcription_task.transcribe, meeting_id)
    run_stage(diarization_task.diarize, meeting_id)
    run_stage(media_task.align, meeting_id)
    run_stage(analysis_task.analyze, meeting_id)

    with session_scope() as session:
        meeting = session.get(Meeting, meeting_id)
        assert meeting.status == MeetingStatus.COMPLETED
        assert meeting.detected_language == "en"
        assert meeting.duration_seconds == 3600.0
        assert meeting.diarization_outcome == DiarizationOutcome.SUCCEEDED

        speakers = session.query(Speaker).filter_by(meeting_id=meeting_id).all()
        assert sorted(speaker.diarization_label for speaker in speakers) == [
            "SPEAKER_00",
            "SPEAKER_01",
        ]
        assert all(speaker.sample_object_key for speaker in speakers)
        assert all(speaker.speaking_seconds > 0 for speaker in speakers)

        segments = (
            session.query(TranscriptSegment)
            .filter_by(meeting_id=meeting_id)
            .order_by(TranscriptSegment.sequence_number)
            .all()
        )
        assert len(segments) == 2
        assert segments[0].speaker_id != segments[1].speaker_id

        analysis = session.query(MeetingAnalysis).filter_by(meeting_id=meeting_id).one()
        assert analysis.model_name == "scripted-model"
        assert analysis.prompt_version
        assert analysis.protocol_markdown.startswith("# ")
        assert analysis.template_fields == {"software_version": "5.10.2"}

        decision = meeting.decisions[0]
        assert decision.transcript_segment_id == segments[0].id
        assert decision.timestamp_seconds == segments[0].start_seconds

        action = meeting.action_items[0]
        assert action.transcript_segment_id == segments[1].id
        assert action.due_date_text == "tomorrow"

    # Speaker sample clips were rendered into object storage.
    sample_keys = [key for key in storage.objects if "/samples/" in key]
    assert len(sample_keys) == 2


def test_preprocess_is_idempotent(
    meeting_id: uuid.UUID, storage: Any, dispatched: list, fake_media: None
) -> None:
    run_stage(media_task.preprocess, meeting_id)
    with session_scope() as session:
        job = pipeline.get_job(session, meeting_id, ProcessingStage.PREPROCESS)
        assert job.result_meta["normalized_key"]

    run_stage(media_task.preprocess, meeting_id)

    with session_scope() as session:
        job = pipeline.get_job(session, meeting_id, ProcessingStage.PREPROCESS)
        assert job.result_meta.get("skipped") is True
        assert job.attempts == 2


def test_transcription_persists_an_artifact_before_downstream_stages(
    meeting_id: uuid.UUID,
    storage: Any,
    dispatched: list,
    fake_media: None,
    fake_transcription: None,
) -> None:
    run_stage(media_task.preprocess, meeting_id)
    run_stage(transcription_task.transcribe, meeting_id)

    with session_scope() as session:
        meeting = session.get(Meeting, meeting_id)
        artifact_key = keys.transcript_artifact_key(meeting.workspace_id, meeting_id)
    payload = json.loads(storage.objects[artifact_key])
    assert payload["language"] == "en"
    assert len(payload["segments"]) == 2
    assert payload["segments"][0]["words"]

    # The transcript is already readable before diarization has run.
    with session_scope() as session:
        segments = session.query(TranscriptSegment).filter_by(meeting_id=meeting_id).all()
        assert len(segments) == 2
        assert all(segment.speaker_id is None for segment in segments)


def test_diarization_failure_does_not_produce_a_single_speaker(
    meeting_id: uuid.UUID,
    storage: Any,
    dispatched: list,
    fake_media: None,
    fake_transcription: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.ai import diarization as engine

    def failing_diarize(audio_path: str, **kwargs: Any) -> Any:
        raise ProcessingError(
            "Speaker detection failed for this recording.",
            code=ErrorCode.DIARIZATION_FAILED,
            internal_detail="RuntimeError: CUDA out of memory",
            retryable=False,
        )

    monkeypatch.setattr(engine, "diarize", failing_diarize)

    run_stage(media_task.preprocess, meeting_id)
    run_stage(transcription_task.transcribe, meeting_id)
    run_stage(diarization_task.diarize, meeting_id)

    with session_scope() as session:
        meeting = session.get(Meeting, meeting_id)
        assert meeting.status == MeetingStatus.FAILED
        assert meeting.failure_code == ErrorCode.DIARIZATION_FAILED
        assert meeting.diarization_outcome == DiarizationOutcome.FAILED
        assert session.query(Speaker).filter_by(meeting_id=meeting_id).count() == 0
    assert job_status(meeting_id, ProcessingStage.DIARIZATION) == JobStatus.FAILED
    # Transcription stays usable, so only diarization needs retrying.
    assert job_status(meeting_id, ProcessingStage.TRANSCRIPTION) == JobStatus.SUCCEEDED


def test_diarization_constraints_are_passed_through(
    meeting_id: uuid.UUID,
    storage: Any,
    dispatched: list,
    fake_media: None,
    fake_transcription: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.ai import diarization as engine

    captured: dict[str, Any] = {}

    def capturing_diarize(audio_path: str, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return engine.DiarizationResult(
            turns=[DiarizationTurn(start=0.0, end=10.0, speaker="A")],
            speaker_count=1,
            model="fake",
            device="cpu",
            compute_seconds=0.1,
        )

    monkeypatch.setattr(engine, "diarize", capturing_diarize)
    with session_scope() as session:
        meeting = session.get(Meeting, meeting_id)
        meeting.expected_speakers = 3

    run_stage(media_task.preprocess, meeting_id)
    run_stage(transcription_task.transcribe, meeting_id)
    run_stage(diarization_task.diarize, meeting_id)

    assert captured["num_speakers"] == 3


def test_reanalysis_after_renaming_reuses_transcript_and_keeps_manual_edits(
    meeting_id: uuid.UUID,
    storage: Any,
    dispatched: list,
    fake_media: None,
    fake_transcription: None,
    fake_diarization: None,
    scripted_llm: ScriptedProvider,
) -> None:
    run_stage(media_task.preprocess, meeting_id)
    run_stage(transcription_task.transcribe, meeting_id)
    run_stage(diarization_task.diarize, meeting_id)
    run_stage(media_task.align, meeting_id)
    run_stage(analysis_task.analyze, meeting_id)

    with session_scope() as session:
        speakers = session.query(Speaker).filter_by(meeting_id=meeting_id).all()
        for speaker in speakers:
            speaker.display_name = "Alex" if speaker.diarization_label == "SPEAKER_00" else "John"
        session.add(
            ActionItem(
                meeting_id=meeting_id,
                description="Manually added by the project lead",
                edited_by_user=True,
            )
        )
    scripted_llm.seen_prompts.clear()

    run_stage(analysis_task.analyze, meeting_id, force=True)

    # No media, ASR or diarization work happened again.
    assert job_status(meeting_id, ProcessingStage.TRANSCRIPTION) == JobStatus.SUCCEEDED
    assert "Alex" in scripted_llm.seen_prompts[0]
    assert "John" in scripted_llm.seen_prompts[0]
    with session_scope() as session:
        descriptions = {
            item.description
            for item in session.query(ActionItem).filter_by(meeting_id=meeting_id).all()
        }
        assert "Manually added by the project lead" in descriptions
        assert "Prepare the software package" in descriptions
        analysis = session.query(MeetingAnalysis).filter_by(meeting_id=meeting_id).one()
        assert "Alex" in json.dumps(analysis.participants)


def test_alignment_preserves_names_when_rerun(
    meeting_id: uuid.UUID,
    storage: Any,
    dispatched: list,
    fake_media: None,
    fake_transcription: None,
    fake_diarization: None,
) -> None:
    run_stage(media_task.preprocess, meeting_id)
    run_stage(transcription_task.transcribe, meeting_id)
    run_stage(diarization_task.diarize, meeting_id)
    run_stage(media_task.align, meeting_id)

    with session_scope() as session:
        speaker = (
            session.query(Speaker)
            .filter_by(meeting_id=meeting_id, diarization_label="SPEAKER_00")
            .one()
        )
        speaker.display_name = "Alex"

    run_stage(media_task.align, meeting_id, force=True)

    with session_scope() as session:
        speaker = (
            session.query(Speaker)
            .filter_by(meeting_id=meeting_id, diarization_label="SPEAKER_00")
            .one()
        )
        assert speaker.display_name == "Alex"
