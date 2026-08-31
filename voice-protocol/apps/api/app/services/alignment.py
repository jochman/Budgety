"""Transcript ↔ diarization alignment.

Pure functions only: no database, no models, no I/O. This is the piece that
decides *who said what*, so it is unit tested in isolation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.domain.timeline import overlap_seconds

# A word may sit slightly outside its diarization turn because Whisper and
# pyannote use different frame boundaries.
NEAREST_TURN_TOLERANCE = 1.0
MERGE_GAP_SECONDS = 0.75
MERGE_MAX_DURATION = 45.0


@dataclass(slots=True)
class DiarizationTurn:
    start: float
    end: float
    speaker: str

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass(slots=True)
class Word:
    start: float
    end: float
    text: str
    probability: float | None = None
    speaker: str | None = None

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "start": round(self.start, 3),
            "end": round(self.end, 3),
            "text": self.text,
        }
        if self.probability is not None:
            payload["probability"] = round(self.probability, 4)
        if self.speaker:
            payload["speaker"] = self.speaker
        return payload


@dataclass(slots=True)
class RawSegment:
    start: float
    end: float
    text: str
    confidence: float | None = None
    words: list[Word] = field(default_factory=list)


@dataclass(slots=True)
class AlignedSegment:
    start: float
    end: float
    text: str
    speaker: str | None
    confidence: float | None = None
    words: list[Word] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


def speaker_for_interval(
    start: float,
    end: float,
    turns: list[DiarizationTurn],
    *,
    tolerance: float = NEAREST_TURN_TOLERANCE,
) -> str | None:
    """Speaker whose diarization turns overlap the interval the most.

    Falls back to the nearest turn within ``tolerance`` for zero-length or
    boundary intervals; returns ``None`` when nothing is close enough.
    """
    if not turns:
        return None

    totals: dict[str, float] = {}
    for turn in turns:
        overlap = overlap_seconds(start, end, turn.start, turn.end)
        if overlap > 0:
            totals[turn.speaker] = totals.get(turn.speaker, 0.0) + overlap

    if totals:
        return max(totals.items(), key=lambda item: (item[1], -_first_start(turns, item[0])))[0]

    midpoint = (start + end) / 2 if end > start else start
    best: tuple[float, str] | None = None
    for turn in turns:
        if turn.start <= midpoint <= turn.end:
            distance = 0.0
        else:
            distance = min(abs(turn.start - midpoint), abs(turn.end - midpoint))
        if distance <= tolerance and (best is None or distance < best[0]):
            best = (distance, turn.speaker)
    return best[1] if best else None


def _first_start(turns: list[DiarizationTurn], speaker: str) -> float:
    return min((turn.start for turn in turns if turn.speaker == speaker), default=0.0)


def align_segments(
    segments: list[RawSegment],
    turns: list[DiarizationTurn],
    *,
    merge_gap: float = MERGE_GAP_SECONDS,
    merge_max_duration: float = MERGE_MAX_DURATION,
) -> list[AlignedSegment]:
    """Assign speakers to transcript segments using overlap-based matching.

    When word timestamps exist the assignment happens per word and the segment
    is split at speaker changes, so a long Whisper block spanning a hand-over is
    never attributed wholesale to one speaker.
    """
    aligned: list[AlignedSegment] = []
    ordered_turns = sorted(turns, key=lambda turn: (turn.start, turn.end))

    for segment in sorted(segments, key=lambda item: (item.start, item.end)):
        text = segment.text.strip()
        if not text and not segment.words:
            continue
        if segment.words:
            aligned.extend(_split_segment_by_words(segment, ordered_turns))
        else:
            speaker = speaker_for_interval(segment.start, segment.end, ordered_turns)
            aligned.append(
                AlignedSegment(
                    start=segment.start,
                    end=segment.end,
                    text=text,
                    speaker=speaker,
                    confidence=segment.confidence,
                )
            )

    return _merge_adjacent(aligned, merge_gap=merge_gap, merge_max_duration=merge_max_duration)


def _split_segment_by_words(
    segment: RawSegment, turns: list[DiarizationTurn]
) -> list[AlignedSegment]:
    words = [word for word in segment.words if word.text.strip()]
    if not words:
        speaker = speaker_for_interval(segment.start, segment.end, turns)
        return [
            AlignedSegment(
                start=segment.start,
                end=segment.end,
                text=segment.text.strip(),
                speaker=speaker,
                confidence=segment.confidence,
            )
        ]

    for word in words:
        end = word.end if word.end > word.start else word.start + 0.01
        word.speaker = speaker_for_interval(word.start, end, turns)

    # A single unassigned word between two words of the same speaker belongs to
    # that speaker; this avoids fragmenting on filler words.
    for index in range(1, len(words) - 1):
        if words[index].speaker is None and words[index - 1].speaker == words[index + 1].speaker:
            words[index].speaker = words[index - 1].speaker

    runs: list[AlignedSegment] = []
    current: list[Word] = []
    current_speaker: str | None = words[0].speaker

    def flush() -> None:
        if not current:
            return
        runs.append(
            AlignedSegment(
                start=current[0].start,
                end=max(word.end for word in current),
                text=" ".join(word.text.strip() for word in current).strip(),
                speaker=current_speaker,
                confidence=_mean_probability(current, segment.confidence),
                words=list(current),
            )
        )

    for word in words:
        if word.speaker != current_speaker and current:
            flush()
            current = []
            current_speaker = word.speaker
        current.append(word)
    flush()
    return [run for run in runs if run.text]


def _mean_probability(words: list[Word], fallback: float | None) -> float | None:
    values = [word.probability for word in words if word.probability is not None]
    if not values:
        return fallback
    return sum(values) / len(values)


def _merge_adjacent(
    segments: list[AlignedSegment], *, merge_gap: float, merge_max_duration: float
) -> list[AlignedSegment]:
    merged: list[AlignedSegment] = []
    for segment in segments:
        if not merged:
            merged.append(segment)
            continue
        previous = merged[-1]
        same_speaker = previous.speaker == segment.speaker
        gap = segment.start - previous.end
        combined = segment.end - previous.start
        if same_speaker and gap <= merge_gap and combined <= merge_max_duration:
            previous.end = max(previous.end, segment.end)
            previous.text = f"{previous.text} {segment.text}".strip()
            previous.words = [*previous.words, *segment.words]
            confidences = [
                value for value in (previous.confidence, segment.confidence) if value is not None
            ]
            previous.confidence = sum(confidences) / len(confidences) if confidences else None
        else:
            merged.append(segment)
    return merged


def speaker_statistics(segments: list[AlignedSegment]) -> dict[str, dict[str, float]]:
    """Speaking time and segment counts per speaker label."""
    stats: dict[str, dict[str, float]] = {}
    for segment in segments:
        if not segment.speaker:
            continue
        entry = stats.setdefault(segment.speaker, {"seconds": 0.0, "segments": 0.0})
        entry["seconds"] += segment.duration
        entry["segments"] += 1
    return stats


def ordered_speaker_labels(
    segments: list[AlignedSegment], turns: list[DiarizationTurn]
) -> list[str]:
    """Speaker labels ordered by first appearance, so colours stay stable."""
    seen: list[str] = []
    for item in sorted(
        [*[(seg.start, seg.speaker) for seg in segments], *[(t.start, t.speaker) for t in turns]],
        key=lambda pair: pair[0],
    ):
        label = item[1]
        if label and label not in seen:
            seen.append(label)
    return seen
