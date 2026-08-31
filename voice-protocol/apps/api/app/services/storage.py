"""S3-compatible object storage (AWS S3 in production, MinIO locally)."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings
from app.core.errors import NotFoundError, StorageError
from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass(slots=True)
class ObjectInfo:
    key: str
    size: int
    content_type: str | None
    etag: str | None


class StorageService:
    """Thin, testable wrapper around the S3 API surface the app needs."""

    def __init__(self, bucket: str | None = None) -> None:
        self.bucket = bucket or settings.s3_bucket

    @property
    def client(self) -> Any:
        return _build_client(settings.s3_endpoint)

    @property
    def presign_client(self) -> Any:
        """Client bound to the browser-reachable endpoint for signed URLs."""
        return _build_client(settings.s3_public_endpoint or settings.s3_endpoint)

    # --- bucket -----------------------------------------------------------
    def ensure_bucket(self) -> None:
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except ClientError:
            try:
                self.client.create_bucket(Bucket=self.bucket)
                logger.info("storage.bucket_created", bucket=self.bucket)
            except ClientError as exc:  # pragma: no cover - depends on backend
                raise StorageError(
                    "Storage is unavailable.", internal_detail=f"create_bucket: {exc}"
                )

    # --- uploads ----------------------------------------------------------
    def presign_put(self, key: str, content_type: str, expires_in: int | None = None) -> str:
        return self.presign_client.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=expires_in or settings.presign_upload_ttl_seconds,
        )

    def create_multipart_upload(self, key: str, content_type: str) -> str:
        response = self.client.create_multipart_upload(
            Bucket=self.bucket, Key=key, ContentType=content_type
        )
        return response["UploadId"]

    def presign_upload_part(
        self, key: str, upload_id: str, part_number: int, expires_in: int | None = None
    ) -> str:
        return self.presign_client.generate_presigned_url(
            "upload_part",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "UploadId": upload_id,
                "PartNumber": part_number,
            },
            ExpiresIn=expires_in or settings.presign_upload_ttl_seconds,
        )

    def complete_multipart_upload(
        self, key: str, upload_id: str, parts: list[dict[str, Any]]
    ) -> None:
        try:
            self.client.complete_multipart_upload(
                Bucket=self.bucket,
                Key=key,
                UploadId=upload_id,
                MultipartUpload={
                    "Parts": [
                        {"ETag": part["etag"], "PartNumber": part["part_number"]} for part in parts
                    ]
                },
            )
        except ClientError as exc:
            raise StorageError(
                "Upload could not be completed.", internal_detail=f"complete_multipart: {exc}"
            )

    def abort_multipart_upload(self, key: str, upload_id: str) -> None:
        try:
            self.client.abort_multipart_upload(Bucket=self.bucket, Key=key, UploadId=upload_id)
        except ClientError:  # pragma: no cover - best effort cleanup
            logger.warning("storage.abort_multipart_failed", key=key)

    # --- reads ------------------------------------------------------------
    def head(self, key: str) -> ObjectInfo:
        try:
            response = self.client.head_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code in {"404", "NoSuchKey", "NotFound"}:
                raise NotFoundError(
                    "Uploaded file was not found in storage.",
                    internal_detail=f"head_object miss: {key}",
                )
            raise StorageError("Storage is unavailable.", internal_detail=f"head_object: {exc}")
        return ObjectInfo(
            key=key,
            size=int(response.get("ContentLength", 0)),
            content_type=response.get("ContentType"),
            etag=response.get("ETag"),
        )

    def exists(self, key: str | None) -> bool:
        if not key:
            return False
        try:
            self.head(key)
            return True
        except (NotFoundError, StorageError):
            return False

    def presign_get(
        self, key: str, expires_in: int | None = None, *, filename: str | None = None
    ) -> str:
        params: dict[str, Any] = {"Bucket": self.bucket, "Key": key}
        if filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
        return self.presign_client.generate_presigned_url(
            "get_object",
            Params=params,
            ExpiresIn=expires_in or settings.presign_download_ttl_seconds,
        )

    def get_range(self, key: str, start: int, end: int) -> tuple[bytes, int]:
        """Return the requested byte range plus the object's total size."""
        try:
            response = self.client.get_object(
                Bucket=self.bucket, Key=key, Range=f"bytes={start}-{end}"
            )
        except ClientError as exc:
            raise StorageError("Storage is unavailable.", internal_detail=f"get_object: {exc}")
        content_range = response.get("ContentRange", "")
        total = int(content_range.split("/")[-1]) if "/" in content_range else 0
        return response["Body"].read(), total

    def iter_object(self, key: str, chunk_size: int = 1024 * 512) -> Iterator[bytes]:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            raise StorageError("Storage is unavailable.", internal_detail=f"get_object: {exc}")
        body = response["Body"]
        while chunk := body.read(chunk_size):
            yield chunk

    def download_to_path(self, key: str, destination: str) -> str:
        try:
            self.client.download_file(self.bucket, key, destination)
        except (ClientError, BotoCoreError) as exc:
            raise StorageError("Storage is unavailable.", internal_detail=f"download: {exc}")
        return destination

    def download_to_temp(self, key: str, suffix: str = "") -> str:
        fd, path = tempfile.mkstemp(suffix=suffix or os.path.splitext(key)[1])
        os.close(fd)
        return self.download_to_path(key, path)

    # --- writes -----------------------------------------------------------
    def upload_file(self, path: str, key: str, content_type: str | None = None) -> None:
        extra = {"ContentType": content_type} if content_type else None
        try:
            self.client.upload_file(path, self.bucket, key, ExtraArgs=extra)
        except (ClientError, BotoCoreError) as exc:
            raise StorageError("Storage is unavailable.", internal_detail=f"upload: {exc}")

    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        try:
            self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)
        except (ClientError, BotoCoreError) as exc:
            raise StorageError("Storage is unavailable.", internal_detail=f"put_object: {exc}")

    def delete(self, key: str | None) -> None:
        if not key:
            return
        try:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        except ClientError:  # pragma: no cover - deletion is best effort
            logger.warning("storage.delete_failed", key=key)

    def delete_prefix(self, prefix: str) -> int:
        paginator = self.client.get_paginator("list_objects_v2")
        deleted = 0
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            keys = [{"Key": item["Key"]} for item in page.get("Contents", [])]
            if keys:
                self.client.delete_objects(Bucket=self.bucket, Delete={"Objects": keys})
                deleted += len(keys)
        return deleted


@lru_cache
def _build_client(endpoint: str | None) -> Any:
    return boto3.client(
        "s3",
        endpoint_url=endpoint or None,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        region_name=settings.s3_region,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path" if settings.s3_use_path_style else "auto"},
            retries={"max_attempts": 3, "mode": "standard"},
        ),
    )


_default_storage: StorageService | None = None
_storage_override: StorageService | None = None


def get_storage() -> StorageService:
    """Process-wide storage accessor (overridable in tests)."""
    global _default_storage
    if _storage_override is not None:
        return _storage_override
    if _default_storage is None:
        _default_storage = StorageService()
    return _default_storage


def set_storage_override(service: StorageService | None) -> None:
    global _storage_override
    _storage_override = service
