"""Application error taxonomy and the single wire format for failures."""

from __future__ import annotations

from typing import Any


class ErrorCode:
    VALIDATION_ERROR = "VALIDATION_ERROR"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    RATE_LIMITED = "RATE_LIMITED"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    UNSUPPORTED_MEDIA = "UNSUPPORTED_MEDIA"
    UPLOAD_INCOMPLETE = "UPLOAD_INCOMPLETE"
    STORAGE_ERROR = "STORAGE_ERROR"
    PREPROCESSING_FAILED = "PREPROCESSING_FAILED"
    TRANSCRIPTION_FAILED = "TRANSCRIPTION_FAILED"
    DIARIZATION_FAILED = "DIARIZATION_FAILED"
    ALIGNMENT_FAILED = "ALIGNMENT_FAILED"
    ANALYSIS_FAILED = "ANALYSIS_FAILED"
    LLM_INVALID_OUTPUT = "LLM_INVALID_OUTPUT"
    STAGE_NOT_READY = "STAGE_NOT_READY"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AppError(Exception):
    """Base error carrying a user-safe message plus internal detail.

    ``message`` is returned to the client; ``internal_detail`` is only logged so
    stack traces, storage keys and provider payloads never leak.
    """

    status_code = 400
    code = ErrorCode.VALIDATION_ERROR

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        internal_detail: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.internal_detail = internal_detail
        self.extra = extra or {}

    def to_payload(self, request_id: str | None = None) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if request_id:
            error["request_id"] = request_id
        if self.extra:
            error["details"] = self.extra
        return {"error": error}


class NotFoundError(AppError):
    status_code = 404
    code = ErrorCode.NOT_FOUND


class ForbiddenError(AppError):
    status_code = 403
    code = ErrorCode.FORBIDDEN


class UnauthenticatedError(AppError):
    status_code = 401
    code = ErrorCode.UNAUTHENTICATED


class ConflictError(AppError):
    status_code = 409
    code = ErrorCode.CONFLICT


class RateLimitedError(AppError):
    status_code = 429
    code = ErrorCode.RATE_LIMITED


class PayloadTooLargeError(AppError):
    status_code = 413
    code = ErrorCode.PAYLOAD_TOO_LARGE


class UnsupportedMediaError(AppError):
    status_code = 415
    code = ErrorCode.UNSUPPORTED_MEDIA


class StageNotReadyError(AppError):
    status_code = 409
    code = ErrorCode.STAGE_NOT_READY


class StorageError(AppError):
    status_code = 502
    code = ErrorCode.STORAGE_ERROR


class ProcessingError(AppError):
    """Raised inside workers; the code identifies the failed pipeline stage."""

    status_code = 500
    code = ErrorCode.INTERNAL_ERROR

    def __init__(
        self,
        message: str,
        *,
        code: str,
        internal_detail: str | None = None,
        retryable: bool = True,
    ) -> None:
        super().__init__(message, code=code, internal_detail=internal_detail)
        self.retryable = retryable


class LLMOutputError(AppError):
    status_code = 502
    code = ErrorCode.LLM_INVALID_OUTPUT
