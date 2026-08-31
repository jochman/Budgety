from __future__ import annotations

from app.llm.base import estimate_tokens
from app.services.chunking import TranscriptLine, build_chunks, short_id_map


def line(index: int, speaker: str, text: str) -> TranscriptLine:
    return TranscriptLine(
        segment_id=f"seg-{index}",
        start=float(index * 10),
        end=float(index * 10 + 9),
        speaker=speaker,
        text=text,
    )


def test_short_meeting_becomes_one_chunk() -> None:
    lines = [line(index, "Alex", "We should ship on Monday.") for index in range(5)]

    chunks = build_chunks(lines, max_tokens=4000)

    assert len(chunks) == 1
    assert chunks[0].speakers == ["Alex"]


def test_long_meeting_is_split_within_budget() -> None:
    lines = [
        line(index, "Alex" if index % 2 == 0 else "John", "Detailed status update. " * 20)
        for index in range(120)
    ]

    chunks = build_chunks(lines, max_tokens=1500, overlap_lines=1)

    assert len(chunks) > 1
    for chunk in chunks:
        # Allow one turn of slack: a single turn is never split unless it alone
        # exceeds the budget.
        assert chunk.token_estimate() <= 1500 + estimate_tokens(lines[0].render())


def test_chunks_prefer_speaker_turn_boundaries() -> None:
    lines = [
        line(0, "Alex", "A" * 400),
        line(1, "Alex", "B" * 400),
        line(2, "John", "C" * 400),
        line(3, "John", "D" * 400),
    ]

    chunks = build_chunks(lines, max_tokens=250, overlap_lines=0)

    speakers_per_chunk = [chunk.speakers for chunk in chunks]
    assert all(len(speakers) == 1 for speakers in speakers_per_chunk)


def test_overlap_carries_context_between_chunks() -> None:
    lines = [line(index, f"S{index}", "text " * 60) for index in range(10)]

    chunks = build_chunks(lines, max_tokens=200, overlap_lines=1)

    assert len(chunks) > 1
    assert chunks[1].lines[0].segment_id == chunks[0].lines[-1].segment_id


def test_segment_ids_survive_the_prompt_rendering() -> None:
    lines = [line(index, "Alex", "hello") for index in range(3)]

    forward, reverse = short_id_map(lines)
    rendered = build_chunks(lines, max_tokens=4000)[0].render(forward)

    assert "s0001" in rendered
    assert reverse["s0001"] == "seg-0"
    assert "00:00" in rendered
