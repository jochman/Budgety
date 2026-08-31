"""Runtime device detection.

CUDA is never assumed: Apple Silicon (MPS) and plain CPU are first-class local
development targets. The selected device is logged once per worker process.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class DeviceProfile:
    device: str
    compute_type: str
    detail: str


@lru_cache
def _torch():  # pragma: no cover - import cost only in AI workers
    try:
        import torch

        return torch
    except Exception:  # noqa: BLE001
        return None


def has_cuda() -> bool:
    torch = _torch()
    return bool(torch and torch.cuda.is_available())


def has_mps() -> bool:
    torch = _torch()
    return bool(
        torch
        and getattr(torch.backends, "mps", None) is not None
        and torch.backends.mps.is_available()
    )


@lru_cache
def resolve_whisper_profile(requested_device: str, requested_compute: str) -> DeviceProfile:
    """Pick a faster-whisper device/compute pair that actually exists here.

    faster-whisper (CTranslate2) has no MPS backend, so Apple Silicon runs an
    optimised int8 CPU pipeline instead of silently failing.
    """
    device = requested_device.lower()
    if device in {"auto", ""}:
        device = "cuda" if has_cuda() else "cpu"
    if device == "mps":
        device = "cpu"
        detail = "MPS is not supported by CTranslate2; using int8 CPU"
    elif device == "cuda" and not has_cuda():
        device = "cpu"
        detail = "CUDA requested but unavailable; using CPU"
    else:
        detail = f"device={device}"

    compute = requested_compute.lower()
    if compute in {"auto", ""}:
        compute = "float16" if device == "cuda" else "int8"

    profile = DeviceProfile(device=device, compute_type=compute, detail=detail)
    logger.info(
        "ai.device_selected",
        component="transcription",
        device=profile.device,
        compute_type=profile.compute_type,
        detail=profile.detail,
    )
    return profile


@lru_cache
def resolve_torch_device(requested: str) -> str:
    """Device string for pyannote (``cuda`` / ``mps`` / ``cpu``)."""
    device = requested.lower()
    if device in {"auto", ""}:
        if has_cuda():
            device = "cuda"
        elif has_mps():
            device = "mps"
        else:
            device = "cpu"
    elif device == "cuda" and not has_cuda():
        device = "cpu"
    elif device == "mps" and not has_mps():
        device = "cpu"
    logger.info("ai.device_selected", component="diarization", device=device)
    return device


def gpu_utilization() -> dict[str, float]:  # pragma: no cover - hardware dependent
    torch = _torch()
    if not torch or not torch.cuda.is_available():
        return {}
    stats: dict[str, float] = {}
    for index in range(torch.cuda.device_count()):
        try:
            free, total = torch.cuda.mem_get_info(index)
            stats[f"cuda:{index}"] = round((1 - free / total) * 100, 2)
        except Exception:  # noqa: BLE001
            continue
    return stats
