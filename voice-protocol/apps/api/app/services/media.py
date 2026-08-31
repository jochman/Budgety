"""FFmpeg based media inspection, normalisation and sample extraction."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass

from app.core.config import settings
from app.core.errors import ErrorCode, ProcessingError
from app.core.logging import get_logger

logger = get_logger(__name__)

FFMPEG_TIMEOUT_SECONDS = 60 * 60 * 6


@dataclass(slots=True)
class MediaInfo:
    duration_seconds: float | None
    sample_rate: int | None
    channels: int | None
    codec: str | None
    has_audio: bool
    format_name: str | None = None


def _run(
    command: list[str], *, timeout: int = FFMPEG_TIMEOUT_SECONDS
) -> subprocess.CompletedProcess:
    logger.debug("media.command", command=" ".join(command[:6]) + " ...")
    try:
        return subprocess.run(  # noqa: S603 - command list is built internally
            command,
            check=True,
            capture_output=True,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise ProcessingError(
            "Media processing is not available on this worker.",
            code=ErrorCode.PREPROCESSING_FAILED,
            internal_detail=f"binary missing: {exc}",
            retryable=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ProcessingError(
            "Media processing timed out.",
            code=ErrorCode.PREPROCESSING_FAILED,
            internal_detail=f"timeout after {exc.timeout}s",
        )
    except subprocess.CalledProcessError as exc:
        stderr = (exc.stderr or b"").decode("utf-8", "ignore")[-4000:]
        raise ProcessingError(
            "The recording could not be processed. It may be corrupt or unsupported.",
            code=ErrorCode.PREPROCESSING_FAILED,
            internal_detail=f"ffmpeg exit {exc.returncode}: {stderr}",
            retryable=False,
        )


def probe(path: str) -> MediaInfo:
    result = _run(
        [
            settings.ffprobe_binary,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            path,
        ],
        timeout=300,
    )
    payload = json.loads(result.stdout.decode("utf-8", "ignore") or "{}")
    streams = payload.get("streams", [])
    audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
    format_info = payload.get("format", {})
    duration = format_info.get("duration") or (audio or {}).get("duration")
    return MediaInfo(
        duration_seconds=float(duration) if duration else None,
        sample_rate=int(audio["sample_rate"]) if audio and audio.get("sample_rate") else None,
        channels=int(audio["channels"]) if audio and audio.get("channels") else None,
        codec=(audio or {}).get("codec_name"),
        has_audio=audio is not None,
        format_name=format_info.get("format_name"),
    )


def normalize_to_wav(
    source_path: str, destination_path: str | None = None
) -> tuple[str, MediaInfo]:
    """Downmix to mono 16 kHz PCM WAV, the format both AI stages expect."""
    info = probe(source_path)
    if not info.has_audio:
        raise ProcessingError(
            "The uploaded file does not contain an audio track.",
            code=ErrorCode.PREPROCESSING_FAILED,
            retryable=False,
        )
    if destination_path is None:
        fd, destination_path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)

    _run(
        [
            settings.ffmpeg_binary,
            "-y",
            "-hide_banner",
            "-nostdin",
            "-i",
            source_path,
            "-vn",
            "-sn",
            "-dn",
            "-ac",
            str(settings.normalized_channels),
            "-ar",
            str(settings.normalized_sample_rate),
            "-acodec",
            "pcm_s16le",
            "-f",
            "wav",
            destination_path,
        ]
    )
    normalized_info = probe(destination_path)
    return destination_path, normalized_info


def extract_clip(
    source_path: str,
    start_seconds: float,
    end_seconds: float,
    destination_path: str | None = None,
    *,
    output_format: str = "mp3",
) -> str:
    """Cut a short clip (used for speaker voice samples)."""
    start = max(0.0, float(start_seconds))
    duration = max(0.5, float(end_seconds) - start)
    if destination_path is None:
        fd, destination_path = tempfile.mkstemp(suffix=f".{output_format}")
        os.close(fd)
    codec = ["-codec:a", "libmp3lame", "-b:a", "96k"] if output_format == "mp3" else []
    _run(
        [
            settings.ffmpeg_binary,
            "-y",
            "-hide_banner",
            "-nostdin",
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{duration:.3f}",
            "-i",
            source_path,
            "-vn",
            "-ac",
            "1",
            *codec,
            destination_path,
        ],
        timeout=600,
    )
    return destination_path
