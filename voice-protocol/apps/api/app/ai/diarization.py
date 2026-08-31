"""pyannote.audio speaker diarization.

A diarization failure is always reported as a failure. It is never converted
into "one speaker", because that would silently corrupt the meeting record.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

from app.core.config import settings
from app.core.errors import ErrorCode, ProcessingError
from app.core.logging import get_logger
from app.services.alignment import DiarizationTurn

logger = get_logger(__name__)

_pipeline_lock = threading.Lock()
_pipeline: Any = None
_pipeline_key: tuple[str, str] | None = None


@dataclass(slots=True)
class DiarizationResult:
    turns: list[DiarizationTurn]
    speaker_count: int
    model: str
    device: str
    compute_seconds: float


def load_pipeline(force: bool = False) -> Any:
    global _pipeline, _pipeline_key
    from app.ai.devices import resolve_torch_device

    device = resolve_torch_device(settings.diarization_device)
    key = (settings.diarization_model, device)
    with _pipeline_lock:
        if _pipeline is not None and _pipeline_key == key and not force:
            return _pipeline
        try:
            import torch
            from pyannote.audio import Pipeline
        except ImportError as exc:  # pragma: no cover - AI extras missing
            raise ProcessingError(
                "Speaker detection is not available on this worker.",
                code=ErrorCode.DIARIZATION_FAILED,
                internal_detail=f"pyannote import failed: {exc}",
                retryable=False,
            )
        if not settings.hf_token:
            raise ProcessingError(
                "Speaker detection is not configured. Contact your administrator.",
                code=ErrorCode.DIARIZATION_FAILED,
                internal_detail="HF_TOKEN missing; pyannote models are gated",
                retryable=False,
            )
        started = time.perf_counter()
        try:
            pipeline = Pipeline.from_pretrained(
                settings.diarization_model, use_auth_token=settings.hf_token
            )
            if pipeline is None:
                raise RuntimeError("Pipeline.from_pretrained returned None (model access denied?)")
            pipeline.to(torch.device(device))
        except Exception as exc:  # noqa: BLE001
            raise ProcessingError(
                "Speaker detection could not be initialised.",
                code=ErrorCode.DIARIZATION_FAILED,
                internal_detail=f"{type(exc).__name__}: {exc}",
                retryable=False,
            )
        _pipeline = pipeline
        _pipeline_key = key
        logger.info(
            "diarization.model_loaded",
            model=settings.diarization_model,
            device=device,
            load_seconds=round(time.perf_counter() - started, 2),
        )
        return _pipeline


def warm_up() -> None:
    try:
        load_pipeline()
    except ProcessingError as exc:  # pragma: no cover - depends on deployment
        logger.warning("diarization.warmup_failed", error=exc.internal_detail or exc.message)


def diarize(
    audio_path: str,
    *,
    num_speakers: int | None = None,
    min_speakers: int | None = None,
    max_speakers: int | None = None,
) -> DiarizationResult:
    pipeline = load_pipeline()
    from app.ai.devices import resolve_torch_device

    device = resolve_torch_device(settings.diarization_device)
    kwargs: dict[str, int] = {}
    if num_speakers:
        kwargs["num_speakers"] = int(num_speakers)
    else:
        if min_speakers:
            kwargs["min_speakers"] = int(min_speakers)
        if max_speakers:
            kwargs["max_speakers"] = int(max_speakers)

    started = time.perf_counter()
    try:
        annotation = pipeline(audio_path, **kwargs)
    except Exception as exc:  # noqa: BLE001
        raise ProcessingError(
            "Speaker detection failed for this recording.",
            code=ErrorCode.DIARIZATION_FAILED,
            internal_detail=f"{type(exc).__name__}: {exc}",
        )

    turns = [
        DiarizationTurn(start=float(segment.start), end=float(segment.end), speaker=str(label))
        for segment, _, label in annotation.itertracks(yield_label=True)
        if float(segment.end) > float(segment.start)
    ]
    turns.sort(key=lambda turn: (turn.start, turn.end))

    if not turns:
        raise ProcessingError(
            "Speaker detection did not return any speech.",
            code=ErrorCode.DIARIZATION_FAILED,
            internal_detail="pyannote returned zero tracks",
        )

    speakers = {turn.speaker for turn in turns}
    return DiarizationResult(
        turns=turns,
        speaker_count=len(speakers),
        model=settings.diarization_model,
        device=device,
        compute_seconds=time.perf_counter() - started,
    )


def normalize_labels(turns: list[DiarizationTurn]) -> list[DiarizationTurn]:
    """Rewrite backend-specific labels to stable ``SPEAKER_00`` handles."""
    mapping: dict[str, str] = {}
    for turn in sorted(turns, key=lambda item: item.start):
        if turn.speaker not in mapping:
            mapping[turn.speaker] = f"SPEAKER_{len(mapping):02d}"
    return [
        DiarizationTurn(start=turn.start, end=turn.end, speaker=mapping[turn.speaker])
        for turn in turns
    ]
