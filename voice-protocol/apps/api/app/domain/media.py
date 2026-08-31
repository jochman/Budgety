"""Accepted upload formats and validation rules."""

from __future__ import annotations

import os

from app.core.errors import PayloadTooLargeError, UnsupportedMediaError

AUDIO_EXTENSIONS = {"wav", "mp3", "m4a", "aac", "flac", "ogg", "oga", "opus"}
VIDEO_EXTENSIONS = {"mp4", "mov", "webm", "mkv", "m4v"}
ALLOWED_EXTENSIONS = AUDIO_EXTENSIONS | VIDEO_EXTENSIONS

ALLOWED_MIME_TYPES = {
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/vnd.wave",
    "audio/mpeg",
    "audio/mp3",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/aac",
    "audio/flac",
    "audio/x-flac",
    "audio/ogg",
    "audio/opus",
    "audio/webm",
    "video/mp4",
    "video/quicktime",
    "video/webm",
    "video/x-matroska",
    "application/octet-stream",
}

EXTENSION_BY_MIME = {
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "m4a",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/aac": "aac",
    "audio/flac": "flac",
    "audio/x-flac": "flac",
    "audio/ogg": "ogg",
    "audio/opus": "opus",
    "audio/webm": "webm",
    "video/mp4": "mp4",
    "video/quicktime": "mov",
    "video/webm": "webm",
    "video/x-matroska": "mkv",
}

# Minimum S3 multipart part size (except the last part).
MIN_MULTIPART_PART_SIZE = 5 * 1024 * 1024
DEFAULT_MULTIPART_PART_SIZE = 32 * 1024 * 1024
MULTIPART_THRESHOLD_BYTES = 64 * 1024 * 1024


def extension_for(filename: str, content_type: str | None) -> str:
    ext = os.path.splitext(filename or "")[1].lower().lstrip(".")
    if ext in ALLOWED_EXTENSIONS:
        return ext
    mapped = EXTENSION_BY_MIME.get((content_type or "").split(";")[0].strip().lower())
    if mapped:
        return mapped
    raise UnsupportedMediaError(
        "This file type is not supported. Upload wav, mp3, m4a, aac, flac, mp4, mov or webm.",
        internal_detail=f"filename={filename!r} content_type={content_type!r}",
    )


def validate_upload_request(
    filename: str, content_type: str | None, size_bytes: int, max_bytes: int
) -> str:
    """Validate extension, MIME type and size; returns the normalised extension."""
    normalized_type = (content_type or "").split(";")[0].strip().lower()
    if normalized_type and normalized_type not in ALLOWED_MIME_TYPES:
        raise UnsupportedMediaError(
            "This media type is not supported.",
            internal_detail=f"content_type={content_type!r}",
        )
    if size_bytes <= 0:
        raise UnsupportedMediaError("The file appears to be empty.")
    if size_bytes > max_bytes:
        raise PayloadTooLargeError(
            f"The recording exceeds the {max_bytes / 1024**3:.1f} GB upload limit.",
            internal_detail=f"size={size_bytes}",
        )
    return extension_for(filename, content_type)
