"""Loading analysis input from the database and persisting the result.

Kept separate from ``services.analysis`` (pure orchestration) so the LLM layer
never sees ORM objects and the persistence rules — like preserving
user-edited action items — live in one place.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import ErrorCode, ProcessingError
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
from app.domain.enums import ActionItemStatus
from app.services.analysis import AnalysisRequest, AnalysisResult, SpeakerRef
from app.services.chunking import TranscriptLine


def build_request(session: Session, meeting: Meeting) -> AnalysisRequest:
    """Snapshot everything the analysis needs, using current speaker names."""
    speakers = (
        session.execute(
            select(Speaker).where(Speaker.meeting_id == meeting.id).order_by(Speaker.color_index)
        )
        .scalars()
        .all()
    )
    speaker_refs = [
        SpeakerRef(
            speaker_id=str(speaker.id),
            name=speaker.display_name or speaker.diarization_label,
            label=speaker.diarization_label,
            speaking_seconds=speaker.speaking_seconds,
        )
        for speaker in speakers
    ]
    names = {speaker.id: speaker.display_name or speaker.diarization_label for speaker in speakers}

    segments = (
        session.execute(
            select(TranscriptSegment)
            .where(TranscriptSegment.meeting_id == meeting.id)
            .order_by(TranscriptSegment.sequence_number)
        )
        .scalars()
        .all()
    )
    if not segments:
        raise ProcessingError(
            "There is no transcript to analyse yet.",
            code=ErrorCode.STAGE_NOT_READY,
            retryable=False,
        )

    lines = [
        TranscriptLine(
            segment_id=str(segment.id),
            start=segment.start_seconds,
            end=segment.end_seconds,
            speaker=(
                names.get(segment.speaker_id, "Unknown speaker")
                if segment.speaker_id
                else "Unknown speaker"
            ),
            text=segment.text.strip(),
        )
        for segment in segments
        if segment.text.strip()
    ]

    return AnalysisRequest(
        meeting_id=str(meeting.id),
        title=meeting.title,
        language=meeting.language or meeting.detected_language or "",
        duration_seconds=meeting.duration_seconds,
        template_key=meeting.template_key,
        lines=lines,
        speakers=speaker_refs,
        meeting_date=meeting.created_at,
    )


def persist(session: Session, meeting: Meeting, result: AnalysisResult) -> MeetingAnalysis:
    output = result.output
    analysis = session.execute(
        select(MeetingAnalysis).where(MeetingAnalysis.meeting_id == meeting.id)
    ).scalar_one_or_none()
    if analysis is None:
        analysis = MeetingAnalysis(meeting_id=meeting.id, template_key=meeting.template_key)
        session.add(analysis)

    analysis.summary = output.summary
    analysis.executive_summary = output.executive_summary
    analysis.protocol_markdown = result.protocol_markdown
    analysis.topics = [topic.model_dump(mode="json") for topic in output.topics]
    analysis.next_steps = list(output.next_steps)
    analysis.participants = [item.model_dump(mode="json") for item in output.participants]
    analysis.template_key = meeting.template_key
    analysis.template_fields = output.template_fields or None
    analysis.generated_at = datetime.now(UTC)
    analysis.model_name = result.model
    analysis.provider = result.provider
    analysis.prompt_version = result.prompt_version
    analysis.input_tokens = result.usage.input_tokens
    analysis.output_tokens = result.usage.output_tokens
    analysis.generation_seconds = round(result.duration_seconds, 2)

    valid_segments = {
        str(segment_id)
        for segment_id in session.execute(
            select(TranscriptSegment.id).where(TranscriptSegment.meeting_id == meeting.id)
        )
        .scalars()
        .all()
    }
    speaker_ids = {
        str(speaker_id)
        for speaker_id in session.execute(
            select(Speaker.id).where(Speaker.meeting_id == meeting.id)
        )
        .scalars()
        .all()
    }

    def evidence(ids: list[str]) -> tuple[list[str], uuid.UUID | None]:
        kept = [item for item in ids if item in valid_segments]
        primary = uuid.UUID(kept[0]) if kept else None
        return kept, primary

    session.execute(delete(Decision).where(Decision.meeting_id == meeting.id))
    session.execute(delete(Risk).where(Risk.meeting_id == meeting.id))
    session.execute(delete(OpenQuestion).where(OpenQuestion.meeting_id == meeting.id))
    # Anything a user touched by hand is never thrown away by a regeneration.
    session.execute(
        delete(ActionItem).where(
            ActionItem.meeting_id == meeting.id, ActionItem.edited_by_user.is_(False)
        )
    )
    session.flush()

    for decision in output.decisions:
        ids, primary = evidence(decision.evidence_segment_ids)
        session.add(
            Decision(
                meeting_id=meeting.id,
                text=decision.text,
                timestamp_seconds=decision.timestamp_seconds,
                transcript_segment_id=primary,
                evidence_segment_ids=ids or None,
                confidence=decision.confidence,
                is_explicit=decision.is_explicit,
            )
        )

    for risk in output.risks:
        ids, primary = evidence(risk.evidence_segment_ids)
        session.add(
            Risk(
                meeting_id=meeting.id,
                text=risk.text,
                timestamp_seconds=risk.timestamp_seconds,
                transcript_segment_id=primary,
                evidence_segment_ids=ids or None,
                severity=risk.severity,
            )
        )

    for question in output.open_questions:
        ids, primary = evidence(question.evidence_segment_ids)
        session.add(
            OpenQuestion(
                meeting_id=meeting.id,
                text=question.text,
                timestamp_seconds=question.timestamp_seconds,
                transcript_segment_id=primary,
                evidence_segment_ids=ids or None,
            )
        )

    for action in output.action_items:
        ids, primary = evidence(action.evidence_segment_ids)
        owner_id = (
            uuid.UUID(action.owner_speaker_id)
            if action.owner_speaker_id and action.owner_speaker_id in speaker_ids
            else None
        )
        session.add(
            ActionItem(
                meeting_id=meeting.id,
                owner_speaker_id=owner_id,
                owner_text=None if owner_id else action.owner_name,
                description=action.description,
                due_date=action.due_date,
                due_date_text=action.due_date_text,
                status=ActionItemStatus.OPEN,
                timestamp_seconds=action.timestamp_seconds,
                transcript_segment_id=primary,
                evidence_segment_ids=ids or None,
                is_explicit=action.is_explicit,
            )
        )

    metrics = dict(meeting.metrics or {})
    metrics["analysis_seconds"] = round(result.duration_seconds, 2)
    metrics["analysis_input_tokens"] = result.usage.input_tokens
    metrics["analysis_output_tokens"] = result.usage.output_tokens
    metrics["analysis_chunks"] = result.chunk_count
    meeting.metrics = metrics
    session.flush()
    return analysis
