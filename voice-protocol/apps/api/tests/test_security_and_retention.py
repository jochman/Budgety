"""Auth, input hardening, error format and retention behaviour."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient

from app.core.errors import PayloadTooLargeError, UnauthenticatedError, UnsupportedMediaError
from app.core.security import (
    create_access_token,
    decode_token,
    hash_password,
    new_object_key,
    sanitize_filename,
    verify_password,
)
from app.db.models import Meeting, Workspace
from app.db.session import session_scope
from app.domain.enums import RetentionPolicy
from app.domain.media import extension_for, validate_upload_request
from app.services.retention import apply_retention


class TestPasswordsAndTokens:
    def test_password_round_trip(self) -> None:
        digest = hash_password("correct horse battery staple")
        assert digest != "correct horse battery staple"
        assert verify_password("correct horse battery staple", digest)
        assert not verify_password("wrong", digest)
        assert not verify_password("anything", None)

    def test_token_round_trip(self) -> None:
        token = create_access_token("user-1", extra_claims={"email": "a@b.c"})
        claims = decode_token(token)
        assert claims["sub"] == "user-1"
        assert claims["email"] == "a@b.c"

    def test_expired_token_is_rejected(self) -> None:
        token = create_access_token("user-1", ttl_seconds=-10)
        with pytest.raises(UnauthenticatedError):
            decode_token(token)

    def test_tampered_token_is_rejected(self) -> None:
        token = create_access_token("user-1")
        with pytest.raises(UnauthenticatedError):
            decode_token(token[:-3] + "abc")

    def test_magic_link_token_cannot_be_used_as_an_access_token(self) -> None:
        from app.core.security import create_magic_link_token

        token = create_magic_link_token("a@b.c")
        with pytest.raises(UnauthenticatedError):
            decode_token(token)


class TestUploadHardening:
    def test_filenames_are_sanitised(self) -> None:
        assert sanitize_filename("../../etc/passwd") == "passwd"
        assert sanitize_filename("Meeting: BMW 2026.mp3") == "Meeting_ BMW 2026.mp3"
        assert sanitize_filename("") != ""

    def test_object_keys_are_generated_not_derived(self) -> None:
        key_a = new_object_key("workspaces/1/meetings/2/source", "mp3")
        key_b = new_object_key("workspaces/1/meetings/2/source", "mp3")
        assert key_a != key_b
        assert key_a.endswith(".mp3")

    def test_extension_is_resolved_from_mime_when_missing(self) -> None:
        assert extension_for("recording", "audio/mpeg") == "mp3"
        assert extension_for("clip.MP4", None) == "mp4"

    def test_unsupported_types_and_sizes_are_rejected(self) -> None:
        with pytest.raises(UnsupportedMediaError):
            validate_upload_request("virus.exe", "application/x-msdownload", 10, 1024)
        with pytest.raises(PayloadTooLargeError):
            validate_upload_request("a.wav", "audio/wav", 2048, 1024)
        with pytest.raises(UnsupportedMediaError):
            validate_upload_request("a.wav", "audio/wav", 0, 1024)


class TestAuthEndpoints:
    async def test_duplicate_registration_is_rejected(self, client: AsyncClient) -> None:
        payload = {"email": "dup@example.com", "password": "sup3r-secret-pw"}
        first = await client.post("/api/v1/auth/register", json=payload)
        second = await client.post("/api/v1/auth/register", json=payload)
        assert first.status_code == 201
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "CONFLICT"

    async def test_login_error_does_not_reveal_whether_the_account_exists(
        self, client: AsyncClient, account: dict
    ) -> None:
        unknown = await client.post(
            "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "whatever12"}
        )
        wrong = await client.post(
            "/api/v1/auth/login", json={"email": account["email"], "password": "whatever12"}
        )
        assert unknown.status_code == wrong.status_code == 401
        assert unknown.json()["error"]["message"] == wrong.json()["error"]["message"]

    async def test_magic_link_flow(self, client: AsyncClient) -> None:
        issued = await client.post("/api/v1/auth/magic-link", json={"email": "magic@example.com"})
        token = issued.json()["token"]
        assert token

        verified = await client.post("/api/v1/auth/magic-link/verify", json={"token": token})
        assert verified.status_code == 200
        assert verified.json()["user"]["email"] == "magic@example.com"

    async def test_oauth_exchange_requires_the_internal_secret(self, client: AsyncClient) -> None:
        payload = {
            "provider": "google",
            "provider_account_id": "google-123",
            "email": "oauth@example.com",
            "name": "OAuth User",
        }
        rejected = await client.post("/api/v1/auth/oauth/exchange", json=payload)
        assert rejected.status_code == 403

        accepted = await client.post(
            "/api/v1/auth/oauth/exchange",
            json=payload,
            headers={"x-internal-secret": "test-internal-secret"},
        )
        assert accepted.status_code == 200
        assert accepted.json()["workspaces"]

        # Signing in again reuses the same account instead of duplicating it.
        again = await client.post(
            "/api/v1/auth/oauth/exchange",
            json=payload,
            headers={"x-internal-secret": "test-internal-secret"},
        )
        assert again.json()["user"]["id"] == accepted.json()["user"]["id"]

    async def test_session_endpoint_returns_workspaces(
        self, client: AsyncClient, account: dict
    ) -> None:
        response = await client.get("/api/v1/auth/session", headers=account["headers"])
        assert response.status_code == 200
        assert response.json()["workspaces"][0]["role"] == "owner"


class TestErrorContract:
    async def test_validation_errors_use_the_application_error_format(
        self, client: AsyncClient, account: dict
    ) -> None:
        response = await client.post(
            "/api/v1/meetings", json={"title": ""}, headers=account["headers"]
        )
        assert response.status_code == 422
        body = response.json()["error"]
        assert body["code"] == "VALIDATION_ERROR"
        assert body["request_id"]
        assert "fields" in body["details"]

    async def test_responses_carry_security_headers_and_a_request_id(
        self, client: AsyncClient
    ) -> None:
        response = await client.get("/health/live")
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["x-request-id"]

    async def test_oversized_request_bodies_are_rejected(
        self, client: AsyncClient, account: dict
    ) -> None:
        response = await client.post(
            "/api/v1/meetings",
            content=b"x" * 10,
            headers={
                **account["headers"],
                "content-type": "application/json",
                "content-length": str(50 * 1024 * 1024),
            },
        )
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


class TestRetention:
    def _make_meeting(self, workspace_id: uuid.UUID, *, age_days: int, storage: Any) -> uuid.UUID:
        with session_scope() as session:
            meeting = Meeting(
                workspace_id=workspace_id,
                title="Old meeting",
                created_at=datetime.now(UTC) - timedelta(days=age_days),
            )
            session.add(meeting)
            session.flush()
            key = f"workspaces/{workspace_id}/meetings/{meeting.id}/source/a.wav"
            meeting.recording_object_key = key
            storage.put_bytes(key, b"audio")
            return meeting.id

    def test_recording_only_policy_keeps_the_transcript(self, storage: Any) -> None:
        with session_scope() as session:
            workspace = Workspace(
                name="Retention WS",
                slug=f"ret-{uuid.uuid4().hex[:6]}",
                retention_policy=RetentionPolicy.DELETE_RECORDING_AFTER_DAYS,
                retention_days=30,
            )
            session.add(workspace)
            session.flush()
            workspace_id = workspace.id
        meeting_id = self._make_meeting(workspace_id, age_days=60, storage=storage)

        with session_scope() as session:
            report = apply_retention(session, storage=storage)

        assert report.recordings_deleted == 1
        with session_scope() as session:
            meeting = session.get(Meeting, meeting_id)
            assert meeting.recording_object_key is None
            assert meeting.recording_deleted_at is not None
            assert meeting.deleted_at is None
        assert storage.objects == {}

    def test_delete_everything_policy_soft_deletes_the_meeting(self, storage: Any) -> None:
        with session_scope() as session:
            workspace = Workspace(
                name="Strict WS",
                slug=f"strict-{uuid.uuid4().hex[:6]}",
                retention_policy=RetentionPolicy.DELETE_EVERYTHING_AFTER_DAYS,
                retention_days=7,
            )
            session.add(workspace)
            session.flush()
            workspace_id = workspace.id
        meeting_id = self._make_meeting(workspace_id, age_days=30, storage=storage)

        with session_scope() as session:
            report = apply_retention(session, storage=storage)

        assert report.meetings_soft_deleted == 1
        with session_scope() as session:
            meeting = session.get(Meeting, meeting_id)
            assert meeting.deleted_at is not None
        assert storage.objects == {}

    def test_recent_meetings_are_untouched(self, storage: Any) -> None:
        with session_scope() as session:
            workspace = Workspace(
                name="Fresh WS",
                slug=f"fresh-{uuid.uuid4().hex[:6]}",
                retention_policy=RetentionPolicy.DELETE_RECORDING_AFTER_DAYS,
                retention_days=30,
            )
            session.add(workspace)
            session.flush()
            workspace_id = workspace.id
        self._make_meeting(workspace_id, age_days=2, storage=storage)

        with session_scope() as session:
            report = apply_retention(session, storage=storage)

        assert report.recordings_deleted == 0
        assert len(storage.objects) == 1
