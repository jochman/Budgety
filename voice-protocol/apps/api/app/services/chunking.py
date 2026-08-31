"""Transcript chunking for hierarchical (map/reduce) summarisation.

A three-hour meeting never goes into a single prompt. It is split into
token-budgeted chunks that prefer to break on speaker turns, and every line
keeps its transcript segment id so evidence links survive the reduction.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.timeline import format_timestamp
from app.llm.base import estimate_tokens


@dataclass(slots=True)
class TranscriptLine:
    segment_id: str
    start: float
    end: float
    speaker: str
    text: str

    def render(self, *, short_id: str | None = None) -> str:
        marker = short_id or self.segment_id
        return f"[{marker} @ {format_timestamp(self.start)}] {self.speaker}: {self.text}"


@dataclass(slots=True)
class Chunk:
    index: int
    lines: list[TranscriptLine] = field(default_factory=list)

    @property
    def start(self) -> float:
        return self.lines[0].start if self.lines else 0.0

    @property
    def end(self) -> float:
        return self.lines[-1].end if self.lines else 0.0

    @property
    def speakers(self) -> list[str]:
        seen: list[str] = []
        for line in self.lines:
            if line.speaker not in seen:
                seen.append(line.speaker)
        return seen

    def render(self, id_map: dict[str, str] | None = None) -> str:
        return "\n".join(
            line.render(short_id=(id_map or {}).get(line.segment_id)) for line in self.lines
        )

    def token_estimate(self) -> int:
        return estimate_tokens(self.render())


def build_chunks(
    lines: list[TranscriptLine],
    *,
    max_tokens: int,
    overlap_lines: int = 2,
) -> list[Chunk]:
    """Split transcript lines into chunks of at most ``max_tokens``.

    Consecutive lines from the same speaker are treated as one turn and kept
    together whenever the budget allows. A small overlap carries context across
    the boundary so the model does not lose the thread mid-discussion.
    """
    if not lines:
        return []
    budget = max(100, max_tokens)
    chunks: list[Chunk] = []
    current: list[TranscriptLine] = []
    current_tokens = 0

    for turn in _group_turns(lines):
        turn_tokens = sum(estimate_tokens(line.render()) for line in turn)
        if current and current_tokens + turn_tokens > budget:
            chunks.append(Chunk(index=len(chunks), lines=current))
            tail = current[-overlap_lines:] if overlap_lines > 0 else []
            current = list(tail)
            current_tokens = sum(estimate_tokens(line.render()) for line in current)
        if turn_tokens > budget:
            # A single monologue longer than the budget is split line by line.
            for line in turn:
                line_tokens = estimate_tokens(line.render())
                if current and current_tokens + line_tokens > budget:
                    chunks.append(Chunk(index=len(chunks), lines=current))
                    current = []
                    current_tokens = 0
                current.append(line)
                current_tokens += line_tokens
            continue
        current.extend(turn)
        current_tokens += turn_tokens

    if current:
        chunks.append(Chunk(index=len(chunks), lines=current))
    return chunks


def _group_turns(lines: list[TranscriptLine]) -> list[list[TranscriptLine]]:
    turns: list[list[TranscriptLine]] = []
    for line in lines:
        if turns and turns[-1][-1].speaker == line.speaker:
            turns[-1].append(line)
        else:
            turns.append([line])
    return turns


def short_id_map(lines: list[TranscriptLine]) -> tuple[dict[str, str], dict[str, str]]:
    """Compact ids for the prompt plus the reverse lookup used to resolve them.

    Full UUIDs waste a lot of tokens across thousands of lines, so the prompt
    uses ``s0001`` style handles.
    """
    forward: dict[str, str] = {}
    reverse: dict[str, str] = {}
    for index, line in enumerate(lines, start=1):
        short = f"s{index:04d}"
        forward[line.segment_id] = short
        reverse[short] = line.segment_id
    return forward, reverse
