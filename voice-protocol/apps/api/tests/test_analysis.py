"""Structured LLM output handling and hallucination controls."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.core.errors import LLMOutputError
from app.llm.base import LLMProvider, LLMUsage, StructuredResult, TextResult
from app.llm.openai_compatible import OpenAICompatibleProvider
from app.llm.schemas import ChunkSummary, MeetingAnalysisOutput
from app.services.analysis import AnalysisRequest, SpeakerRef, analyze_meeting
from app.services.chunking import TranscriptLine
from app.services.protocol import render_protocol_markdown


class ScriptedProvider(LLMProvider):
    """Returns canned structured payloads, mimicking a well-behaved model."""

    name = "scripted"
    model = "scripted-model"

    def __init__(self, chunk_payload: dict[str, Any], final_payload: dict[str, Any]) -> None:
        self.chunk_payload = chunk_payload
        self.final_payload = final_payload
        self.prompts: list[str] = []

    async def generate_structured(
        self, *, system: str, user: str, schema: type, schema_name: str = "response", **_: Any
    ) -> StructuredResult:
        self.prompts.append(user)
        payload = self.chunk_payload if schema is ChunkSummary else self.final_payload
        return StructuredResult(
            data=schema.model_validate(payload),
            usage=LLMUsage(input_tokens=100, output_tokens=50),
            model=self.model,
            provider=self.name,
        )

    async def generate_text(self, *, system: str, user: str, **_: Any) -> TextResult:
        return TextResult(text="", usage=LLMUsage(), model=self.model, provider=self.name)


def build_request() -> AnalysisRequest:
    lines = [
        TranscriptLine(
            segment_id="11111111-1111-1111-1111-111111111111",
            start=1400.0,
            end=1425.0,
            speaker="Alex",
            text="We will use software release 5.10.2 for the integration test.",
        ),
        TranscriptLine(
            segment_id="22222222-2222-2222-2222-222222222222",
            start=1870.0,
            end=1880.0,
            speaker="John",
            text="I can prepare the software package tomorrow.",
        ),
    ]
    return AnalysisRequest(
        meeting_id="meeting-1",
        title="BMW Integration Meeting",
        language="en",
        duration_seconds=3600,
        template_key="engineering",
        lines=lines,
        speakers=[
            SpeakerRef(
                speaker_id="spk-alex", name="Alex", label="SPEAKER_00", speaking_seconds=900
            ),
            SpeakerRef(
                speaker_id="spk-john", name="John", label="SPEAKER_01", speaking_seconds=600
            ),
        ],
    )


async def test_evidence_is_resolved_back_to_real_segments() -> None:
    request = build_request()
    provider = ScriptedProvider(
        chunk_payload={"summary": "chunk", "decisions": [], "action_items": []},
        final_payload={
            "title": "BMW Integration Meeting",
            "summary": "Integration status.",
            "executive_summary": "Release 5.10.2 was chosen.",
            "decisions": [
                {
                    "text": "Use software release 5.10.2",
                    "timestamp_seconds": 999.0,
                    "evidence_segment_ids": ["s0001"],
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
        },
    )

    result = await analyze_meeting(request, provider)

    decision = result.output.decisions[0]
    assert decision.evidence_segment_ids == ["11111111-1111-1111-1111-111111111111"]
    # The bogus timestamp from the model is replaced by the real segment start.
    assert decision.timestamp_seconds == 1400.0
    action = result.output.action_items[0]
    assert action.owner_speaker_id == "spk-john"
    assert action.timestamp_seconds == 1870.0


async def test_invented_evidence_is_dropped_and_no_timestamp_is_fabricated() -> None:
    request = build_request()
    provider = ScriptedProvider(
        chunk_payload={"summary": "chunk"},
        final_payload={
            "title": "T",
            "summary": "s",
            "executive_summary": "e",
            "decisions": [
                {
                    "text": "Budget approved",
                    "timestamp_seconds": 9999.0,
                    "evidence_segment_ids": ["does-not-exist"],
                }
            ],
            "risks": [{"text": "Vague risk", "evidence_segment_ids": []}],
        },
    )

    result = await analyze_meeting(request, provider)

    decision = result.output.decisions[0]
    assert decision.evidence_segment_ids == []
    assert decision.timestamp_seconds is None
    assert result.output.risks[0].timestamp_seconds is None


async def test_unknown_owner_is_not_attached_to_a_speaker() -> None:
    request = build_request()
    provider = ScriptedProvider(
        chunk_payload={"summary": "chunk"},
        final_payload={
            "title": "T",
            "summary": "s",
            "executive_summary": "e",
            "action_items": [
                {
                    "description": "Chase the vendor",
                    "owner_name": "Somebody Else",
                    "evidence_segment_ids": ["s0001"],
                }
            ],
        },
    )

    result = await analyze_meeting(request, provider)

    action = result.output.action_items[0]
    assert action.owner_speaker_id is None
    assert action.owner_name == "Somebody Else"


async def test_participants_use_current_display_names() -> None:
    request = build_request()
    provider = ScriptedProvider(
        chunk_payload={"summary": "chunk"},
        final_payload={
            "title": "T",
            "summary": "s",
            "executive_summary": "e",
            "participants": [{"speaker_id": "x", "name": "SPEAKER_00"}],
        },
    )

    result = await analyze_meeting(request, provider)

    assert [p.name for p in result.output.participants] == ["Alex", "John"]


async def test_prompt_includes_short_ids_and_speaker_names() -> None:
    request = build_request()
    provider = ScriptedProvider(chunk_payload={"summary": "c"}, final_payload={"title": "t"})

    await analyze_meeting(request, provider)

    chunk_prompt = provider.prompts[0]
    assert "s0001" in chunk_prompt
    assert "Alex" in chunk_prompt
    assert "do not invent" in chunk_prompt.lower() or "Never invent" in chunk_prompt


def test_protocol_renderer_keeps_timestamps_and_sources() -> None:
    output = MeetingAnalysisOutput.model_validate(
        {
            "title": "BMW Integration Meeting",
            "summary": "Summary text",
            "executive_summary": "Exec summary",
            "decisions": [{"text": "Use release 5.10.2", "timestamp_seconds": 1421.0}],
            "action_items": [
                {
                    "description": "Prepare package",
                    "owner_name": "John",
                    "due_date_text": "tomorrow",
                    "timestamp_seconds": 1874.0,
                }
            ],
        }
    )

    markdown = render_protocol_markdown(
        output, title="BMW Integration Meeting", duration_seconds=3600
    )

    assert "## Decisions" in markdown
    assert "23:41" in markdown
    assert "| John | Prepare package | tomorrow | 31:14 |" in markdown


class TestOpenAICompatibleProvider:
    async def test_retries_with_schema_correction(self) -> None:
        calls: list[dict[str, Any]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            calls.append(body)
            if len(calls) == 1:
                content = "not json at all"
            else:
                content = json.dumps({"summary": "recovered"})
            return httpx.Response(
                200, json={"choices": [{"message": {"content": content}}], "usage": {}}
            )

        provider = OpenAICompatibleProvider(
            client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
            base_url="http://llm.local/v1",
            model="test-model",
            max_retries=3,
        )

        result = await provider.generate_structured(
            system="s", user="u", schema=ChunkSummary, schema_name="chunk_summary"
        )

        assert isinstance(result.data, ChunkSummary)
        assert result.data.summary == "recovered"
        assert result.attempts == 2
        # The retry tells the model exactly what was wrong.
        assert "did not satisfy the required JSON schema" in calls[1]["messages"][-1]["content"]

    async def test_gives_up_after_max_retries(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "still not json"}}]}
            )

        provider = OpenAICompatibleProvider(
            client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
            model="test-model",
            max_retries=2,
        )

        with pytest.raises(LLMOutputError):
            await provider.generate_structured(system="s", user="u", schema=ChunkSummary)

    async def test_extracts_json_from_a_fenced_block(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            content = 'Here you go:\n```json\n{"summary": "fenced"}\n```'
            return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

        provider = OpenAICompatibleProvider(
            client=httpx.AsyncClient(transport=httpx.MockTransport(handler)), model="m"
        )

        result = await provider.generate_structured(system="s", user="u", schema=ChunkSummary)

        assert result.data.summary == "fenced"  # type: ignore[union-attr]

    async def test_falls_back_when_server_rejects_json_schema(self) -> None:
        seen_modes: list[str | None] = []

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            mode = (body.get("response_format") or {}).get("type")
            seen_modes.append(mode)
            if mode == "json_schema":
                return httpx.Response(400, json={"error": "response_format not supported"})
            return httpx.Response(
                200, json={"choices": [{"message": {"content": '{"summary": "ok"}'}}]}
            )

        provider = OpenAICompatibleProvider(
            client=httpx.AsyncClient(transport=httpx.MockTransport(handler)), model="m"
        )

        result = await provider.generate_structured(system="s", user="u", schema=ChunkSummary)

        assert seen_modes[0] == "json_schema"
        assert result.data.summary == "ok"  # type: ignore[union-attr]
