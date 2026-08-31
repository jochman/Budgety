"""Test fixtures.

The suite never touches PostgreSQL, S3, Redis, Whisper, pyannote or an LLM:
storage is an in-memory fake, Celery dispatch is recorded instead of executed
and AI models are replaced by deterministic doubles.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path
from typing import Any

import pytest

TMP_DB = Path(tempfile.gettempdir()) / f"voice-protocol-test-{uuid.uuid4().hex}.db"

os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": f"sqlite+aiosqlite:///{TMP_DB}",
        "REDIS_URL": "redis://localhost:6379/15",
        "SECRET_KEY": "test-secret-key",
        "INTERNAL_AUTH_SECRET": "test-internal-secret",
        "RATE_LIMIT_ENABLED": "false",
        "LOG_LEVEL": "WARNING",
        "S3_BUCKET": "test-bucket",
        "PROMPTS_DIR": str(Path(__file__).resolve().parents[1] / "prompts"),
    }
)

from httpx import ASGITransport, AsyncClient  # noqa: E402

from app.db.base import Base  # noqa: E402
from app.db.session import get_sync_engine, session_scope  # noqa: E402
from app.main import app  # noqa: E402
from app.services import storage as storage_module  # noqa: E402


class FakeStorage:
    """In-memory stand-in for S3 with the same surface the app uses."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.content_types: dict[str, str] = {}
        self.multipart: dict[str, list[tuple[int, bytes]]] = {}

    # writes
    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        self.objects[key] = data
        self.content_types[key] = content_type

    def upload_file(self, path: str, key: str, content_type: str | None = None) -> None:
        self.objects[key] = Path(path).read_bytes()
        self.content_types[key] = content_type or "application/octet-stream"

    def delete(self, key: str | None) -> None:
        if key:
            self.objects.pop(key, None)

    def delete_prefix(self, prefix: str) -> int:
        keys = [key for key in self.objects if key.startswith(prefix)]
        for key in keys:
            del self.objects[key]
        return len(keys)

    # reads
    def head(self, key: str) -> Any:
        from app.core.errors import NotFoundError
        from app.services.storage import ObjectInfo

        if key not in self.objects:
            raise NotFoundError("Uploaded file was not found in storage.")
        return ObjectInfo(
            key=key,
            size=len(self.objects[key]),
            content_type=self.content_types.get(key, "application/octet-stream"),
            etag="fake-etag",
        )

    def exists(self, key: str | None) -> bool:
        return bool(key) and key in self.objects

    def iter_object(self, key: str, chunk_size: int = 1024):
        yield self.objects[key]

    def get_range(self, key: str, start: int, end: int) -> tuple[bytes, int]:
        data = self.objects[key]
        return data[start : end + 1], len(data)

    def download_to_path(self, key: str, destination: str) -> str:
        Path(destination).write_bytes(self.objects[key])
        return destination

    def download_to_temp(self, key: str, suffix: str = "") -> str:
        handle, path = tempfile.mkstemp(suffix=suffix or ".bin")
        os.close(handle)
        return self.download_to_path(key, path)

    # presigning / multipart
    def presign_put(self, key: str, content_type: str, expires_in: int | None = None) -> str:
        return f"https://fake-s3.local/{key}?signature=put"

    def presign_get(
        self, key: str, expires_in: int | None = None, *, filename: str | None = None
    ) -> str:
        return f"https://fake-s3.local/{key}?signature=get"

    def create_multipart_upload(self, key: str, content_type: str) -> str:
        upload_id = uuid.uuid4().hex
        self.multipart[upload_id] = []
        return upload_id

    def presign_upload_part(
        self, key: str, upload_id: str, part_number: int, expires_in: int | None = None
    ) -> str:
        return f"https://fake-s3.local/{key}?uploadId={upload_id}&part={part_number}"

    def complete_multipart_upload(self, key: str, upload_id: str, parts: list[dict]) -> None:
        self.objects.setdefault(key, b"multipart-object")

    def abort_multipart_upload(self, key: str, upload_id: str) -> None:
        self.multipart.pop(upload_id, None)

    def ensure_bucket(self) -> None:
        return None


@pytest.fixture(scope="session", autouse=True)
def _create_schema() -> Any:
    engine = get_sync_engine()
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    engine.dispose()
    if TMP_DB.exists():
        TMP_DB.unlink()


@pytest.fixture(autouse=True)
def _clean_tables(_create_schema: Any) -> Any:
    yield
    engine = get_sync_engine()
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.exec_driver_sql(f'DELETE FROM "{table.name}"')


@pytest.fixture
def storage() -> Any:
    fake = FakeStorage()
    storage_module.set_storage_override(fake)  # type: ignore[arg-type]
    yield fake
    storage_module.set_storage_override(None)


@pytest.fixture
def dispatched(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, tuple, dict]]:
    """Record Celery dispatches instead of sending them to a broker."""
    calls: list[tuple[str, tuple, dict]] = []

    def fake_enqueue(task_name: str, *args: Any, **kwargs: Any) -> str:
        calls.append((task_name, args, kwargs))
        return f"task-{len(calls)}"

    from app.services import pipeline

    monkeypatch.setattr(pipeline, "enqueue", fake_enqueue)
    return calls


@pytest.fixture
async def client() -> Any:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client


@pytest.fixture
async def user_factory(client: AsyncClient) -> Any:
    async def factory(email: str | None = None, password: str = "sup3r-secret-pw") -> dict:
        address = email or f"user-{uuid.uuid4().hex[:8]}@example.com"
        response = await client.post(
            "/api/v1/auth/register",
            json={"email": address, "password": password, "name": address.split("@")[0]},
        )
        assert response.status_code == 201, response.text
        payload = response.json()
        return {
            "email": address,
            "password": password,
            "token": payload["access_token"],
            "headers": {"authorization": f"Bearer {payload['access_token']}"},
            "user": payload["user"],
            "workspace": payload["workspaces"][0],
        }

    return factory


@pytest.fixture
async def account(user_factory: Any) -> dict:
    return await user_factory()


@pytest.fixture
async def meeting(client: AsyncClient, account: dict) -> dict:
    response = await client.post(
        "/api/v1/meetings",
        json={"title": "BMW Integration Meeting", "language": "en"},
        headers=account["headers"],
    )
    assert response.status_code == 201, response.text
    return response.json()


def seed_transcript(
    meeting_id: str, *, speakers: list[str], lines: list[tuple[str, float, float, str]]
) -> dict[str, str]:
    """Insert speakers and transcript segments directly (bypassing the AI stages)."""
    import uuid as uuid_module

    from app.db.models import Speaker, TranscriptSegment

    ids: dict[str, str] = {}
    with session_scope() as session:
        for index, label in enumerate(speakers):
            speaker = Speaker(
                meeting_id=uuid_module.UUID(meeting_id),
                diarization_label=label,
                color_index=index,
                speaking_seconds=60.0,
                segment_count=1,
                sample_start=index * 10.0,
                sample_end=index * 10.0 + 8.0,
            )
            session.add(speaker)
            session.flush()
            ids[label] = str(speaker.id)
        for sequence, (label, start, end, text) in enumerate(lines):
            session.add(
                TranscriptSegment(
                    meeting_id=uuid_module.UUID(meeting_id),
                    speaker_id=uuid_module.UUID(ids[label]),
                    sequence_number=sequence,
                    start_seconds=start,
                    end_seconds=end,
                    text=text,
                    confidence=0.9,
                )
            )
    return ids
