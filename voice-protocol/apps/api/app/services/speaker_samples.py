"""Pick a representative voice sample per speaker.

Preference order: continuous speech from one speaker, 5-15 seconds long, no
overlap with another diarization turn, and with the highest available
transcription confidence.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import settings
from app.domain.timeline import overlap_seconds
from app.services.alignment import AlignedSegment, DiarizationTurn


@dataclass(slots=True)
class SampleWindow:
    speaker: str
    start: float
    end: float
    score: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def choose_sample_windows(
    segments: list[AlignedSegment],
    turns: list[DiarizationTurn],
    *,
    min_seconds: float | None = None,
    max_seconds: float | None = None,
) -> dict[str, SampleWindow]:
    min_len = min_seconds if min_seconds is not None else settings.speaker_sample_min_seconds
    max_len = max_seconds if max_seconds is not None else settings.speaker_sample_max_seconds

    best: dict[str, SampleWindow] = {}
    for segment in segments:
        if not segment.speaker or segment.duration <= 0.4:
            continue
        window = _window_for_segment(segment, turns, min_len, max_len)
        current = best.get(segment.speaker)
        if current is None or window.score > current.score:
            best[segment.speaker] = window

    # Speakers that were diarized but never produced transcript text still need
    # a sample, otherwise their card has no playable audio.
    for turn in turns:
        if turn.speaker in best or turn.duration <= 0.3:
            continue
        end = min(turn.end, turn.start + max_len)
        best[turn.speaker] = SampleWindow(
            speaker=turn.speaker, start=turn.start, end=end, score=turn.duration * 0.1
        )
    return best


def _window_for_segment(
    segment: AlignedSegment,
    turns: list[DiarizationTurn],
    min_len: float,
    max_len: float,
) -> SampleWindow:
    start = segment.start
    end = min(segment.end, start + max_len)
    if end - start < min_len:
        end = min(segment.end, start + min_len)

    overlap_penalty = 0.0
    for turn in turns:
        if turn.speaker == segment.speaker:
            continue
        overlap_penalty += overlap_seconds(start, end, turn.start, turn.end)

    length = end - start
    # Reward getting close to the ideal length, punish cross-talk, add a small
    # confidence bonus and slightly prefer samples that are not the very first
    # seconds of the meeting (greetings are usually noisy).
    ideal = (min_len + max_len) / 2
    length_score = max(0.0, 1.0 - abs(length - ideal) / ideal)
    confidence_score = segment.confidence if segment.confidence is not None else 0.5
    position_bonus = 0.1 if segment.start > 30 else 0.0
    score = (length_score * 2.0) + confidence_score + position_bonus - (overlap_penalty * 1.5)
    return SampleWindow(speaker=segment.speaker or "", start=start, end=end, score=score)
