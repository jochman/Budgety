"""faster-whisper transcription.

The model is loaded once per worker process and reused for every job. Heavy
imports happen inside the loader so the API image never needs them.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from app.core.config import settings
from app.core.errors import ErrorCode, ProcessingError
from app.core.logging import get_logger
from app.services.alignment import RawSegment, Word

logger = get_logger(__name__)

_model_lock = threading.Lock()
_model: Any = None
_model_key: tuple[str, str, str] | None = None


@dataclass(slots=True)
class TranscriptionResult:
    segments: list[RawSegment]
    language: str | None
    language_probability: float | None
    duration_seconds: float | None
    model: str
    device: str
    compute_type: str
    compute_seconds: float


def load_model(force: bool = False) -> Any:
    """Load (and cache) the Whisper model for this process."""
    global _model, _model_key
    from app.ai.devices import resolve_whisper_profile

    profile = resolve_whisper_profile(settings.whisper_device, settings.whisper_compute_type)
    key = (settings.whisper_model, profile.device, profile.compute_type)
    with _model_lock:
        if _model is not None and _model_key == key and not force:
            return _model
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:  # pragma: no cover - AI extras missing
            raise ProcessingError(
                "Transcription is not available on this worker.",
                code=ErrorCode.TRANSCRIPTION_FAILED,
                internal_detail=f"faster-whisper import failed: {exc}",
                retryable=False,
            )
        started = time.perf_counter()
        _model = WhisperModel(
            settings.whisper_model,
            device=profile.device,
            compute_type=profile.compute_type,
            download_root=settings.whisper_download_root,
        )
        _model_key = key
        logger.info(
            "transcription.model_loaded",
            model=settings.whisper_model,
            device=profile.device,
            compute_type=profile.compute_type,
            load_seconds=round(time.perf_counter() - started, 2),
        )
        return _model


def warm_up() -> None:
    """Called on worker startup so the first meeting is not slowed by a load."""
    try:
        load_model()
    except ProcessingError as exc:  # pragma: no cover - depends on deployment
        logger.warning("transcription.warmup_failed", error=exc.internal_detail or exc.message)


def transcribe(
    audio_path: str,
    *,
    language: str | None = None,
    progress: Callable[[float], None] | None = None,
    total_duration: float | None = None,
) -> TranscriptionResult:
    """Transcribe an audio file into timestamped (optionally word-level) segments."""
    model = load_model()
    from app.ai.devices import resolve_whisper_profile

    profile = resolve_whisper_profile(settings.whisper_device, settings.whisper_compute_type)
    started = time.perf_counter()

    vad_parameters = (
        {"min_silence_duration_ms": settings.whisper_vad_min_silence_ms}
        if settings.whisper_vad_filter
        else None
    )
    try:
        segment_iter, info = model.transcribe(
            audio_path,
            language=language or settings.whisper_language,
            beam_size=settings.whisper_beam_size,
            vad_filter=settings.whisper_vad_filter,
            vad_parameters=vad_parameters,
            word_timestamps=settings.whisper_word_timestamps,
        )
    except Exception as exc:  # noqa: BLE001
        raise ProcessingError(
            "Transcription failed for this recording.",
            code=ErrorCode.TRANSCRIPTION_FAILED,
            internal_detail=f"{type(exc).__name__}: {exc}",
        )

    duration = getattr(info, "duration", None) or total_duration
    segments = list(_iter_segments(segment_iter, duration, progress))

    return TranscriptionResult(
        segments=segments,
        language=getattr(info, "language", None),
        language_probability=getattr(info, "language_probability", None),
        duration_seconds=duration,
        model=settings.whisper_model,
        device=profile.device,
        compute_type=profile.compute_type,
        compute_seconds=time.perf_counter() - started,
    )


def _iter_segments(
    segment_iter: Any,
    duration: float | None,
    progress: Callable[[float], None] | None,
) -> Iterator[RawSegment]:
    """Stream segments so a three-hour meeting is never materialised twice."""
    last_report = 0.0
    for segment in segment_iter:
        words = [
            Word(
                start=float(word.start),
                end=float(word.end),
                text=str(word.word),
                probability=float(getattr(word, "probability", 0.0) or 0.0),
            )
            for word in (getattr(segment, "words", None) or [])
            if word.start is not None and word.end is not None
        ]
        confidence = getattr(segment, "avg_logprob", None)
        yield RawSegment(
            start=float(segment.start),
            end=float(segment.end),
            text=str(segment.text).strip(),
            confidence=_logprob_to_confidence(confidence),
            words=words,
        )
        if progress and duration:
            ratio = min(0.99, float(segment.end) / duration)
            if ratio - last_report >= 0.02:
                last_report = ratio
                progress(ratio)


def _logprob_to_confidence(avg_logprob: float | None) -> float | None:
    if avg_logprob is None:
        return None
    import math

    return round(min(1.0, max(0.0, math.exp(avg_logprob))), 4)
