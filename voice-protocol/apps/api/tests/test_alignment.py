"""Alignment is the piece that decides who said what, so it is tested closely."""

from __future__ import annotations

from app.domain.timeline import format_duration, format_timestamp, parse_timestamp
from app.services.alignment import (
    DiarizationTurn,
    RawSegment,
    Word,
    align_segments,
    ordered_speaker_labels,
    speaker_for_interval,
    speaker_statistics,
)
from app.services.speaker_samples import choose_sample_windows


def turn(start: float, end: float, speaker: str) -> DiarizationTurn:
    return DiarizationTurn(start=start, end=end, speaker=speaker)


def words(spec: list[tuple[str, float, float]]) -> list[Word]:
    return [Word(start=start, end=end, text=text, probability=0.9) for text, start, end in spec]


class TestSpeakerForInterval:
    def test_picks_greatest_overlap(self) -> None:
        turns = [turn(0, 10, "SPEAKER_00"), turn(9, 20, "SPEAKER_01")]
        assert speaker_for_interval(8.0, 15.0, turns) == "SPEAKER_01"
        assert speaker_for_interval(0.0, 9.5, turns) == "SPEAKER_00"

    def test_uses_nearest_turn_when_no_overlap(self) -> None:
        turns = [turn(0, 5, "SPEAKER_00"), turn(10, 20, "SPEAKER_01")]
        assert speaker_for_interval(5.4, 5.4, turns) == "SPEAKER_00"

    def test_returns_none_when_far_away(self) -> None:
        turns = [turn(0, 5, "SPEAKER_00")]
        assert speaker_for_interval(60.0, 61.0, turns) is None

    def test_returns_none_without_turns(self) -> None:
        assert speaker_for_interval(0.0, 1.0, []) is None


class TestAlignSegments:
    def test_splits_a_segment_that_spans_a_handover(self) -> None:
        """A Whisper block covering two speakers must not be given to one of them."""
        segments = [
            RawSegment(
                start=0.0,
                end=6.0,
                text="We should move the validation to Monday I can prepare the package",
                confidence=0.8,
                words=words(
                    [
                        ("We", 0.0, 0.3),
                        ("should", 0.3, 0.7),
                        ("move", 0.7, 1.1),
                        ("the", 1.1, 1.3),
                        ("validation", 1.3, 2.0),
                        ("to", 2.0, 2.2),
                        ("Monday", 2.2, 2.9),
                        ("I", 3.4, 3.6),
                        ("can", 3.6, 3.9),
                        ("prepare", 3.9, 4.5),
                        ("the", 4.5, 4.7),
                        ("package", 4.7, 5.4),
                    ]
                ),
            )
        ]
        turns = [turn(0.0, 3.0, "SPEAKER_00"), turn(3.2, 6.0, "SPEAKER_01")]

        aligned = align_segments(segments, turns)

        assert [item.speaker for item in aligned] == ["SPEAKER_00", "SPEAKER_01"]
        assert aligned[0].text.startswith("We should move")
        assert aligned[1].text == "I can prepare the package"
        assert aligned[0].end <= aligned[1].start

    def test_falls_back_to_segment_overlap_without_words(self) -> None:
        segments = [
            RawSegment(start=0.0, end=4.0, text="Hello everyone", confidence=0.7),
            RawSegment(start=4.5, end=9.0, text="Thanks for joining", confidence=0.7),
        ]
        turns = [turn(0.0, 4.2, "SPEAKER_00"), turn(4.3, 9.0, "SPEAKER_01")]

        aligned = align_segments(segments, turns)

        assert [item.speaker for item in aligned] == ["SPEAKER_00", "SPEAKER_01"]

    def test_merges_adjacent_same_speaker_segments(self) -> None:
        segments = [
            RawSegment(start=0.0, end=2.0, text="First part."),
            RawSegment(start=2.3, end=4.0, text="Second part."),
        ]
        turns = [turn(0.0, 4.0, "SPEAKER_00")]

        aligned = align_segments(segments, turns)

        assert len(aligned) == 1
        assert aligned[0].text == "First part. Second part."

    def test_keeps_segments_without_diarization_unassigned(self) -> None:
        segments = [RawSegment(start=0.0, end=3.0, text="Solo recording")]

        aligned = align_segments(segments, [])

        assert len(aligned) == 1
        assert aligned[0].speaker is None

    def test_single_speaker_meeting_is_represented_as_one_speaker(self) -> None:
        segments = [RawSegment(start=0.0, end=30.0, text="A monologue")]
        turns = [turn(0.0, 30.0, "SPEAKER_00")]

        aligned = align_segments(segments, turns)

        assert {item.speaker for item in aligned} == {"SPEAKER_00"}

    def test_statistics_and_ordering(self) -> None:
        segments = [
            RawSegment(start=0.0, end=5.0, text="one"),
            RawSegment(start=6.0, end=9.0, text="two"),
        ]
        turns = [turn(0.0, 5.0, "SPEAKER_01"), turn(6.0, 9.0, "SPEAKER_00")]

        aligned = align_segments(segments, turns)
        stats = speaker_statistics(aligned)

        assert stats["SPEAKER_01"]["seconds"] == 5.0
        assert stats["SPEAKER_00"]["segments"] == 1
        assert ordered_speaker_labels(aligned, turns) == ["SPEAKER_01", "SPEAKER_00"]


class TestSampleWindows:
    def test_prefers_clean_speech_of_a_reasonable_length(self) -> None:
        segments = align_segments(
            [
                RawSegment(start=0.0, end=1.0, text="hi", confidence=0.4),
                RawSegment(
                    start=40.0, end=52.0, text="a longer clean explanation", confidence=0.95
                ),
            ],
            [turn(0.0, 1.0, "SPEAKER_00"), turn(40.0, 52.0, "SPEAKER_00")],
        )

        windows = choose_sample_windows(
            segments, [turn(0.0, 1.0, "SPEAKER_00"), turn(40.0, 52.0, "SPEAKER_00")]
        )

        window = windows["SPEAKER_00"]
        assert window.start >= 40.0
        assert 5.0 <= window.duration <= 15.0

    def test_every_diarized_speaker_gets_a_window(self) -> None:
        turns = [turn(0.0, 12.0, "SPEAKER_00"), turn(12.5, 30.0, "SPEAKER_01")]
        segments = align_segments([RawSegment(start=0.0, end=12.0, text="only one talks")], turns)

        windows = choose_sample_windows(segments, turns)

        assert set(windows) == {"SPEAKER_00", "SPEAKER_01"}


class TestTimelineHelpers:
    def test_formats_timestamps(self) -> None:
        assert format_timestamp(1421.3) == "23:41"
        assert format_timestamp(3661) == "01:01:01"
        assert format_timestamp(None) == "--:--"

    def test_formats_durations(self) -> None:
        assert format_duration(1122) == "18m 42s"
        assert format_duration(3840) == "1h 04m"
        assert format_duration(0) == "0s"

    def test_parses_timestamps(self) -> None:
        assert parse_timestamp("23:41") == 1421.0
        assert parse_timestamp("01:01:01") == 3661.0
