"""Hierarchical, evidence-linked meeting analysis.

Transcript → chunks → chunk summaries → merged structured record → protocol.
Every generated item is re-checked against the transcript: evidence ids that do
not exist are dropped and timestamps are recomputed from real segments so the
UI can always seek the audio to a real moment.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime

from app.core.config import settings
from app.core.logging import get_logger
from app.domain.timeline import format_duration, format_timestamp
from app.llm.base import LLMProvider, LLMUsage, estimate_tokens
from app.llm.prompts import (
    CHUNK_PROMPT,
    PROTOCOL_PROMPT,
    REDUCE_PROMPT,
    load_prompt,
    template_prompt_name,
)
from app.llm.schemas import (
    ActionItemOutput,
    ChunkSummary,
    EvidenceItem,
    MeetingAnalysisOutput,
    ParticipantOutput,
)
from app.services.chunking import Chunk, TranscriptLine, build_chunks, short_id_map
from app.services.protocol import render_protocol_markdown

logger = get_logger(__name__)

SYSTEM_PROMPT = (
    "You are Voice Protocol, a meeting analyst. You are precise, terse and never "
    "invent information. You always answer with valid JSON when a JSON schema is requested."
)


@dataclass(slots=True)
class SpeakerRef:
    speaker_id: str
    name: str
    label: str
    speaking_seconds: float = 0.0


@dataclass(slots=True)
class AnalysisRequest:
    meeting_id: str
    title: str
    language: str
    duration_seconds: float | None
    template_key: str
    lines: list[TranscriptLine]
    speakers: list[SpeakerRef] = field(default_factory=list)
    meeting_date: datetime | None = None


@dataclass(slots=True)
class AnalysisResult:
    output: MeetingAnalysisOutput
    protocol_markdown: str
    usage: LLMUsage
    model: str
    provider: str
    prompt_version: str
    chunk_count: int
    duration_seconds: float


async def analyze_meeting(request: AnalysisRequest, provider: LLMProvider) -> AnalysisResult:
    started = time.perf_counter()
    forward_ids, reverse_ids = short_id_map(request.lines)
    chunks = build_chunks(request.lines, max_tokens=settings.llm_chunk_tokens)
    usage = LLMUsage()

    chunk_prompt = load_prompt(CHUNK_PROMPT)
    template_prompt = load_prompt(template_prompt_name(request.template_key))
    reduce_prompt = load_prompt(REDUCE_PROMPT)

    speakers_block = _render_speakers(request.speakers)
    chunk_summaries: list[ChunkSummary] = []

    for chunk in chunks:
        user_prompt = chunk_prompt.render(
            language=request.language or "the language spoken in the transcript",
            title=request.title,
            chunk_index=chunk.index + 1,
            chunk_total=len(chunks),
            chunk_start=format_timestamp(chunk.start),
            chunk_end=format_timestamp(chunk.end),
            speakers=speakers_block,
            transcript=chunk.render(forward_ids),
        )
        result = await provider.generate_structured(
            system=SYSTEM_PROMPT,
            user=user_prompt,
            schema=ChunkSummary,
            schema_name="chunk_summary",
        )
        usage = usage + result.usage
        summary = result.data
        assert isinstance(summary, ChunkSummary)
        chunk_summaries.append(summary)

    merged = await _reduce(
        request=request,
        chunks=chunks,
        chunk_summaries=chunk_summaries,
        provider=provider,
        reduce_prompt_body=reduce_prompt.render(
            language=request.language or "the language spoken in the transcript",
            title=request.title,
            duration=format_duration(request.duration_seconds),
            speakers=speakers_block,
            template_instructions=template_prompt.body,
            chunks=_render_chunk_summaries(chunk_summaries, chunks),
        ),
        usage_acc=usage,
    )
    merged_output, usage = merged

    _resolve_evidence(merged_output, request, reverse_ids)
    _assign_participants(merged_output, request)

    protocol_markdown = await _render_protocol(merged_output, request, provider)

    return AnalysisResult(
        output=merged_output,
        protocol_markdown=protocol_markdown,
        usage=usage,
        model=getattr(provider, "model", settings.llm_model),
        provider=getattr(provider, "name", "unknown"),
        prompt_version=f"{reduce_prompt.version}+{template_prompt.name}",
        chunk_count=len(chunks),
        duration_seconds=time.perf_counter() - started,
    )


async def _reduce(
    *,
    request: AnalysisRequest,
    chunks: list[Chunk],
    chunk_summaries: list[ChunkSummary],
    provider: LLMProvider,
    reduce_prompt_body: str,
    usage_acc: LLMUsage,
) -> tuple[MeetingAnalysisOutput, LLMUsage]:
    if not chunk_summaries:
        return (
            MeetingAnalysisOutput(
                title=request.title,
                summary="",
                executive_summary="",
            ),
            usage_acc,
        )

    result = await provider.generate_structured(
        system=SYSTEM_PROMPT,
        user=reduce_prompt_body,
        schema=MeetingAnalysisOutput,
        schema_name="meeting_analysis",
    )
    output = result.data
    assert isinstance(output, MeetingAnalysisOutput)
    if not output.title:
        output.title = request.title
    return output, usage_acc + result.usage


async def _render_protocol(
    output: MeetingAnalysisOutput, request: AnalysisRequest, provider: LLMProvider
) -> str:
    deterministic = render_protocol_markdown(
        output,
        title=request.title,
        meeting_date=request.meeting_date,
        duration_seconds=request.duration_seconds,
        participants=[speaker.name for speaker in request.speakers],
    )
    prompt = load_prompt(PROTOCOL_PROMPT)
    record = output.model_dump(mode="json", exclude={"template_fields"})
    if estimate_tokens(json.dumps(record)) > settings.llm_context_tokens // 2:
        return deterministic
    try:
        rendered = await provider.generate_text(
            system=SYSTEM_PROMPT,
            user=prompt.render(
                language=request.language or "the language spoken in the transcript",
                title=output.title or request.title,
                date=(request.meeting_date or datetime.utcnow()).strftime("%Y-%m-%d"),
                duration=format_duration(request.duration_seconds),
                participants=", ".join(speaker.name for speaker in request.speakers) or "unknown",
                record=json.dumps(record, ensure_ascii=False, indent=2),
            ),
        )
    except Exception as exc:  # noqa: BLE001 - prose rendering is best effort
        logger.warning("analysis.protocol_render_failed", error=str(exc)[:300])
        return deterministic
    text = rendered.text.strip()
    return text if len(text) > 200 else deterministic


def _render_speakers(speakers: list[SpeakerRef]) -> str:
    if not speakers:
        return "- (speakers unknown)"
    return "\n".join(
        f"- {speaker.name} (id: {speaker.speaker_id}, diarization label: {speaker.label},"
        f" speaking time: {format_duration(speaker.speaking_seconds)})"
        for speaker in speakers
    )


def _render_chunk_summaries(summaries: list[ChunkSummary], chunks: list[Chunk]) -> str:
    blocks: list[str] = []
    for index, summary in enumerate(summaries):
        chunk = chunks[index] if index < len(chunks) else None
        window = (
            f"{format_timestamp(chunk.start)} - {format_timestamp(chunk.end)}" if chunk else "?"
        )
        blocks.append(
            f"### Chunk {index + 1} ({window})\n"
            + json.dumps(summary.model_dump(mode="json"), ensure_ascii=False)
        )
    return "\n\n".join(blocks)


def _resolve_evidence(
    output: MeetingAnalysisOutput,
    request: AnalysisRequest,
    reverse_ids: dict[str, str],
) -> None:
    """Map model-provided handles back to real segments; drop what does not exist."""
    by_id = {line.segment_id: line for line in request.lines}

    def resolve(item: EvidenceItem | ActionItemOutput) -> None:
        resolved: list[str] = []
        for raw in item.evidence_segment_ids:
            candidate = reverse_ids.get(raw, raw)
            if candidate in by_id and candidate not in resolved:
                resolved.append(candidate)
        item.evidence_segment_ids = resolved
        if resolved:
            item.timestamp_seconds = min(by_id[segment_id].start for segment_id in resolved)
        elif item.timestamp_seconds is not None:
            # No evidence: keep a timestamp only if it lands inside a real segment.
            match = _segment_at(request.lines, item.timestamp_seconds)
            if match is None:
                item.timestamp_seconds = None
            else:
                item.evidence_segment_ids = [match.segment_id]
                item.timestamp_seconds = match.start

    for collection in (
        output.decisions,
        output.risks,
        output.open_questions,
        output.action_items,
    ):
        for item in collection:
            resolve(item)

    for topic in output.topics:
        topic.timestamps = [
            value for value in topic.timestamps if _segment_at(request.lines, value) is not None
        ]


def _segment_at(lines: list[TranscriptLine], timestamp: float) -> TranscriptLine | None:
    for line in lines:
        if line.start <= timestamp <= line.end:
            return line
    # Tolerate a small drift so a timestamp between two segments still resolves.
    closest = min(lines, key=lambda line: abs(line.start - timestamp), default=None)
    if closest and abs(closest.start - timestamp) <= 5.0:
        return closest
    return None


def _assign_participants(output: MeetingAnalysisOutput, request: AnalysisRequest) -> None:
    """Force participants and action-item owners onto real speakers."""
    by_id = {speaker.speaker_id: speaker for speaker in request.speakers}
    by_name = {speaker.name.strip().lower(): speaker for speaker in request.speakers}

    output.participants = [
        ParticipantOutput(speaker_id=speaker.speaker_id, name=speaker.name)
        for speaker in request.speakers
    ] or output.participants

    for item in output.action_items:
        speaker = None
        if item.owner_speaker_id and item.owner_speaker_id in by_id:
            speaker = by_id[item.owner_speaker_id]
        elif item.owner_name:
            speaker = by_name.get(item.owner_name.strip().lower())
        if speaker is not None:
            item.owner_speaker_id = speaker.speaker_id
            item.owner_name = speaker.name
        else:
            item.owner_speaker_id = None
            # Keep free-text owners (e.g. "the vendor") but never fabricate one.
            item.owner_name = (item.owner_name or "").strip() or None
