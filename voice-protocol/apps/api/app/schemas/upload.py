from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class PresignRequest(BaseModel):
    meeting_id: uuid.UUID
    filename: str = Field(min_length=1, max_length=400)
    content_type: str | None = Field(default=None, max_length=200)
    size_bytes: int = Field(gt=0)
    multipart: bool | None = None


class PresignedPart(BaseModel):
    part_number: int
    url: str


class PresignResponse(BaseModel):
    object_key: str
    upload_id: str | None = None
    multipart: bool
    part_size: int | None = None
    url: str | None = None
    parts: list[PresignedPart] = []
    expires_in: int
    headers: dict[str, str] = {}


class CompletedPart(BaseModel):
    part_number: int = Field(ge=1, le=10000)
    etag: str


class UploadCompleteRequest(BaseModel):
    object_key: str = Field(min_length=1, max_length=500)
    upload_id: str | None = None
    parts: list[CompletedPart] = []
    filename: str | None = Field(default=None, max_length=400)
    content_type: str | None = Field(default=None, max_length=200)
    start_processing: bool = True


class UploadAbortRequest(BaseModel):
    object_key: str
    upload_id: str
