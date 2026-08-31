"""End-to-end API flow: create, upload, process, transcript, speakers, export."""

from __future__ import annotations

import json
import uuid
from typing import Any

from httpx import AsyncClient

from app.db.models import Meeting, MeetingAnalysis, Speaker
from app.db.session import session_scope
from app.domain.enums import DiarizationOutcome, MeetingStatus, ProcessingStage
from app.services import pipeline
from app.workers.celery_app import TASK_ANALYZE, TASK_PREPROCESS
from tests.conftest import seed_transcript

TRANSCRIPT = [
    ("SPEAKER_00", 134.0, 141.0, "We should move the validation to Monday."),
    ("SPEAKER_01", 141.5, 148.0, "I can prepare the software package tomorrow."),
    ("SPEAKER_00", 149.0, 155.0, "Then we use software release 5.10.2."),
]


async def test_create_and_list_meetings(client: AsyncClient, account: dict) -> None:
    created = await client.post(
        "/api/v1/meetings",
        json={"title": "Weekly Engineering Review", "template_key": "engineering"},
        headers=account["headers"],
    )
    assert created.status_code == 201
    assert created.json()["status"] == MeetingStatus.CREATED
    assert created.json()["template_key"] == "engineering"

    listed = await client.get("/api/v1/meetings", headers=account["headers"])
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 1
    assert body["items"][0]["title"] == "Weekly Engineering Review"


async def test_meetings_are_isolated_between_workspaces(
    client: AsyncClient, account: dict, user_factory: Any, meeting: dict
) -> None:
    intruder = await user_factory()

    response = await client.get(f"/api/v1/meetings/{meeting['id']}", headers=intruder["headers"])
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"

    listed = await client.get("/api/v1/meetings", headers=intruder["headers"])
    assert listed.json()["total"] == 0


async def test_unauthenticated_requests_are_rejected(client: AsyncClient, meeting: dict) -> None:
    response = await client.get(f"/api/v1/meetings/{meeting['id']}")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


async def test_presign_rejects_unsupported_media(
    client: AsyncClient, account: dict, meeting: dict, storage: Any
) -> None:
    response = await client.post(
        "/api/v1/uploads/presign",
        json={
            "meeting_id": meeting["id"],
            "filename": "notes.txt",
            "content_type": "text/plain",
            "size_bytes": 1024,
        },
        headers=account["headers"],
    )
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_MEDIA"


async def test_upload_flow_queues_only_the_first_stage(
    client: AsyncClient, account: dict, meeting: dict, storage: Any, dispatched: list
) -> None:
    presign = await client.post(
        "/api/v1/uploads/presign",
        json={
            "meeting_id": meeting["id"],
            "filename": "board room recording.m4a",
            "content_type": "audio/m4a",
            "size_bytes": 42_000_000,
        },
        headers=account["headers"],
    )
    assert presign.status_code == 200
    payload = presign.json()
    assert payload["multipart"] is False
    assert payload["object_key"].startswith(f"workspaces/{account['workspace']['id']}/meetings/")
    # The client filename is never used as the object key.
    assert "board room" not in payload["object_key"]

    storage.put_bytes(payload["object_key"], b"fake-audio-bytes")
    complete = await client.post(
        f"/api/v1/meetings/{meeting['id']}/upload-complete",
        json={
            "object_key": payload["object_key"],
            "filename": "board room recording.m4a",
            "content_type": "audio/m4a",
        },
        headers=account["headers"],
    )
    assert complete.status_code == 200
    assert complete.json()["status"] == MeetingStatus.QUEUED
    assert [call[0] for call in dispatched] == [TASK_PREPROCESS]

    status = await client.get(
        f"/api/v1/meetings/{meeting['id']}/processing", headers=account["headers"]
    )
    body = status.json()
    assert body["status"] == MeetingStatus.QUEUED
    assert {job["stage"] for job in body["jobs"]} == {stage.value for stage in ProcessingStage}


async def test_large_upload_uses_multipart(
    client: AsyncClient, account: dict, meeting: dict, storage: Any
) -> None:
    response = await client.post(
        "/api/v1/uploads/presign",
        json={
            "meeting_id": meeting["id"],
            "filename": "long-meeting.mp4",
            "content_type": "video/mp4",
            "size_bytes": 3 * 1024**3,
        },
        headers=account["headers"],
    )
    payload = response.json()
    assert payload["multipart"] is True
    assert payload["upload_id"]
    assert len(payload["parts"]) == 96
    assert payload["parts"][0]["part_number"] == 1


async def test_upload_complete_rejects_a_foreign_object_key(
    client: AsyncClient, account: dict, meeting: dict, storage: Any
) -> None:
    foreign_key = f"workspaces/{uuid.uuid4()}/meetings/{uuid.uuid4()}/source/a.wav"
    storage.put_bytes(foreign_key, b"someone-elses-audio")

    response = await client.post(
        f"/api/v1/meetings/{meeting['id']}/upload-complete",
        json={"object_key": foreign_key},
        headers=account["headers"],
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


async def test_transcript_paging_search_and_editing(
    client: AsyncClient, account: dict, meeting: dict
) -> None:
    seed_transcript(meeting["id"], speakers=["SPEAKER_00", "SPEAKER_01"], lines=TRANSCRIPT)

    page = await client.get(
        f"/api/v1/meetings/{meeting['id']}/transcript?limit=2", headers=account["headers"]
    )
    body = page.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2
    assert body["has_more"] is True
    assert body["items"][0]["speaker_label"] == "SPEAKER_00"

    search = await client.get(
        f"/api/v1/meetings/{meeting['id']}/transcript?q=software package",
        headers=account["headers"],
    )
    assert search.json()["total"] == 1

    segment_id = body["items"][0]["id"]
    edited = await client.patch(
        f"/api/v1/meetings/{meeting['id']}/transcript/{segment_id}",
        json={"text": "We should move the validation to Tuesday."},
        headers=account["headers"],
    )
    assert edited.status_code == 200
    assert edited.json()["edited_by_user"] is True
    assert edited.json()["text"].endswith("Tuesday.")


async def test_segment_speaker_can_be_reassigned(
    client: AsyncClient, account: dict, meeting: dict
) -> None:
    ids = seed_transcript(meeting["id"], speakers=["SPEAKER_00", "SPEAKER_01"], lines=TRANSCRIPT)
    page = await client.get(
        f"/api/v1/meetings/{meeting['id']}/transcript", headers=account["headers"]
    )
    segment_id = page.json()["items"][0]["id"]

    response = await client.patch(
        f"/api/v1/meetings/{meeting['id']}/transcript/{segment_id}",
        json={"speaker_id": ids["SPEAKER_01"]},
        headers=account["headers"],
    )

    assert response.status_code == 200
    assert response.json()["speaker_id"] == ids["SPEAKER_01"]
    assert response.json()["speaker_overridden"] is True


async def test_renaming_speakers_only_reruns_analysis(
    client: AsyncClient, account: dict, meeting: dict, dispatched: list
) -> None:
    """The acceptance criterion: rename after analysis, regenerate without ASR."""
    ids = seed_transcript(meeting["id"], speakers=["SPEAKER_00", "SPEAKER_01"], lines=TRANSCRIPT)
    with session_scope() as session:
        target = session.get(Meeting, uuid.UUID(meeting["id"]))
        target.normalized_audio_object_key = "workspaces/x/meetings/y/normalized/audio.wav"
        target.diarization_outcome = DiarizationOutcome.SUCCEEDED
        pipeline.ensure_jobs(session, target.id)
        for stage in ProcessingStage:
            pipeline.mark_running(session, target.id, stage)
            pipeline.mark_succeeded(session, target.id, stage)
        pipeline.complete(session, target)
    dispatched.clear()

    response = await client.patch(
        f"/api/v1/meetings/{meeting['id']}/speakers",
        json={
            "speakers": [
                {"id": ids["SPEAKER_00"], "display_name": "Alex"},
                {"id": ids["SPEAKER_01"], "display_name": "John"},
            ],
            "reanalyze": True,
        },
        headers=account["headers"],
    )

    assert response.status_code == 200
    assert sorted(item["resolved_name"] for item in response.json()) == ["Alex", "John"]
    assert [call[0] for call in dispatched] == [TASK_ANALYZE]

    transcript = await client.get(
        f"/api/v1/meetings/{meeting['id']}/transcript", headers=account["headers"]
    )
    assert transcript.json()["items"][0]["speaker_name"] == "Alex"


async def test_single_speaker_rename(client: AsyncClient, account: dict, meeting: dict) -> None:
    ids = seed_transcript(meeting["id"], speakers=["SPEAKER_00"], lines=TRANSCRIPT[:1])

    response = await client.patch(
        f"/api/v1/meetings/{meeting['id']}/speakers/{ids['SPEAKER_00']}",
        json={"display_name": "Sarah"},
        headers=account["headers"],
    )

    assert response.status_code == 200
    assert response.json()["display_name"] == "Sarah"


async def test_speaker_sample_supports_range_requests(
    client: AsyncClient, account: dict, meeting: dict, storage: Any
) -> None:
    ids = seed_transcript(meeting["id"], speakers=["SPEAKER_00"], lines=TRANSCRIPT[:1])
    key = f"workspaces/{account['workspace']['id']}/meetings/{meeting['id']}/samples/{ids['SPEAKER_00']}.mp3"
    storage.put_bytes(key, b"0123456789", "audio/mpeg")
    with session_scope() as session:
        speaker = session.get(Speaker, uuid.UUID(ids["SPEAKER_00"]))
        speaker.sample_object_key = key

    full = await client.get(
        f"/api/v1/meetings/{meeting['id']}/speakers/{ids['SPEAKER_00']}/sample",
        headers=account["headers"],
    )
    assert full.status_code == 200
    assert full.headers["accept-ranges"] == "bytes"
    assert full.content == b"0123456789"

    partial = await client.get(
        f"/api/v1/meetings/{meeting['id']}/speakers/{ids['SPEAKER_00']}/sample",
        headers={**account["headers"], "range": "bytes=2-5"},
    )
    assert partial.status_code == 206
    assert partial.content == b"2345"
    assert partial.headers["content-range"] == "bytes 2-5/10"


async def test_sample_is_not_available_to_other_workspaces(
    client: AsyncClient, account: dict, user_factory: Any, meeting: dict, storage: Any
) -> None:
    ids = seed_transcript(meeting["id"], speakers=["SPEAKER_00"], lines=TRANSCRIPT[:1])
    intruder = await user_factory()

    response = await client.get(
        f"/api/v1/meetings/{meeting['id']}/speakers/{ids['SPEAKER_00']}/sample",
        headers=intruder["headers"],
    )

    assert response.status_code == 404


async def test_retry_endpoint_targets_a_single_stage(
    client: AsyncClient, account: dict, meeting: dict, dispatched: list
) -> None:
    seed_transcript(meeting["id"], speakers=["SPEAKER_00", "SPEAKER_01"], lines=TRANSCRIPT)
    with session_scope() as session:
        target = session.get(Meeting, uuid.UUID(meeting["id"]))
        target.normalized_audio_object_key = "workspaces/x/meetings/y/normalized/audio.wav"
        pipeline.ensure_jobs(session, target.id)
        for stage in (ProcessingStage.PREPROCESS, ProcessingStage.TRANSCRIPTION):
            pipeline.mark_running(session, target.id, stage)
            pipeline.mark_succeeded(session, target.id, stage)
    dispatched.clear()

    response = await client.post(
        f"/api/v1/meetings/{meeting['id']}/retry?stage=diarization", headers=account["headers"]
    )

    assert response.status_code == 200
    assert [call[0] for call in dispatched] == ["diarization.run"]


async def test_retry_rejects_an_unknown_stage(
    client: AsyncClient, account: dict, meeting: dict, dispatched: list
) -> None:
    response = await client.post(
        f"/api/v1/meetings/{meeting['id']}/retry?stage=teleportation", headers=account["headers"]
    )
    assert response.status_code == 404


async def test_analysis_and_action_item_editing(
    client: AsyncClient, account: dict, meeting: dict
) -> None:
    ids = seed_transcript(meeting["id"], speakers=["SPEAKER_00", "SPEAKER_01"], lines=TRANSCRIPT)
    with session_scope() as session:
        from app.db.models import ActionItem, Decision

        meeting_uuid = uuid.UUID(meeting["id"])
        session.add(
            MeetingAnalysis(
                meeting_id=meeting_uuid,
                summary="We agreed on release 5.10.2.",
                executive_summary="Release chosen.",
                protocol_markdown="# Protocol",
                template_key="general",
                model_name="test-model",
                provider="scripted",
                prompt_version="v1",
            )
        )
        session.add(
            Decision(
                meeting_id=meeting_uuid,
                text="Use software release 5.10.2",
                timestamp_seconds=149.0,
            )
        )
        session.add(
            ActionItem(
                meeting_id=meeting_uuid,
                description="Prepare the software package",
                owner_speaker_id=uuid.UUID(ids["SPEAKER_01"]),
                timestamp_seconds=141.5,
            )
        )

    analysis = await client.get(
        f"/api/v1/meetings/{meeting['id']}/analysis", headers=account["headers"]
    )
    body = analysis.json()
    assert body["summary"].startswith("We agreed")
    assert body["decisions"][0]["timestamp_seconds"] == 149.0
    item = body["action_items"][0]
    assert item["owner_name"] == "SPEAKER_01"

    updated = await client.patch(
        f"/api/v1/meetings/{meeting['id']}/action-items/{item['id']}",
        json={"status": "in_progress", "due_date": "2026-09-05", "owner_text": "Vendor"},
        headers=account["headers"],
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "in_progress"
    assert updated.json()["due_date"] == "2026-09-05"


async def test_exports_contain_the_meeting_record(
    client: AsyncClient, account: dict, meeting: dict
) -> None:
    ids = seed_transcript(meeting["id"], speakers=["SPEAKER_00", "SPEAKER_01"], lines=TRANSCRIPT)
    with session_scope() as session:
        from app.db.models import ActionItem, Decision

        meeting_uuid = uuid.UUID(meeting["id"])
        speaker = session.get(Speaker, uuid.UUID(ids["SPEAKER_00"]))
        speaker.display_name = "Alex"
        session.add(
            MeetingAnalysis(
                meeting_id=meeting_uuid,
                summary="Summary body",
                executive_summary="Exec body",
                template_key="general",
            )
        )
        session.add(
            Decision(meeting_id=meeting_uuid, text="Use release 5.10.2", timestamp_seconds=149.0)
        )
        session.add(
            ActionItem(
                meeting_id=meeting_uuid,
                description="Prepare package",
                owner_speaker_id=uuid.UUID(ids["SPEAKER_01"]),
                timestamp_seconds=141.5,
            )
        )

    markdown = await client.get(
        f"/api/v1/meetings/{meeting['id']}/export?format=markdown&include_transcript=true",
        headers=account["headers"],
    )
    assert markdown.status_code == 200
    text = markdown.text
    assert "## Decisions" in text
    assert "02:29" in text
    assert "Alex" in text
    assert "attachment;" in markdown.headers["content-disposition"]

    as_json = await client.get(
        f"/api/v1/meetings/{meeting['id']}/export?format=json", headers=account["headers"]
    )
    payload = json.loads(as_json.text)
    assert payload["decisions"][0]["text"] == "Use release 5.10.2"
    assert payload["meeting"]["title"] == meeting["title"]

    docx = await client.get(
        f"/api/v1/meetings/{meeting['id']}/export?format=docx", headers=account["headers"]
    )
    assert docx.status_code == 200
    assert docx.content[:2] == b"PK"

    pdf = await client.get(
        f"/api/v1/meetings/{meeting['id']}/export?format=pdf", headers=account["headers"]
    )
    assert pdf.status_code == 200
    assert pdf.content[:4] == b"%PDF"


async def test_media_url_is_signed_and_short_lived(
    client: AsyncClient, account: dict, meeting: dict, storage: Any
) -> None:
    with session_scope() as session:
        target = session.get(Meeting, uuid.UUID(meeting["id"]))
        target.recording_object_key = (
            f"workspaces/{account['workspace']['id']}/meetings/{meeting['id']}/source/a.wav"
        )

    response = await client.get(
        f"/api/v1/meetings/{meeting['id']}/media", headers=account["headers"]
    )

    assert response.status_code == 200
    assert response.json()["url"].startswith("https://fake-s3.local/")
    assert response.json()["expires_in"] > 0


async def test_delete_meeting_removes_media_and_hides_it(
    client: AsyncClient, account: dict, meeting: dict, storage: Any
) -> None:
    key = f"workspaces/{account['workspace']['id']}/meetings/{meeting['id']}/source/a.wav"
    storage.put_bytes(key, b"audio")
    with session_scope() as session:
        target = session.get(Meeting, uuid.UUID(meeting["id"]))
        target.recording_object_key = key

    response = await client.delete(f"/api/v1/meetings/{meeting['id']}", headers=account["headers"])

    assert response.status_code == 200
    assert storage.objects == {}
    listed = await client.get("/api/v1/meetings", headers=account["headers"])
    assert listed.json()["total"] == 0


async def test_delete_recording_keeps_transcript(
    client: AsyncClient, account: dict, meeting: dict, storage: Any
) -> None:
    seed_transcript(meeting["id"], speakers=["SPEAKER_00"], lines=TRANSCRIPT[:1])
    key = f"workspaces/{account['workspace']['id']}/meetings/{meeting['id']}/source/a.wav"
    storage.put_bytes(key, b"audio")
    with session_scope() as session:
        target = session.get(Meeting, uuid.UUID(meeting["id"]))
        target.recording_object_key = key

    response = await client.delete(
        f"/api/v1/meetings/{meeting['id']}/recording", headers=account["headers"]
    )

    assert response.status_code == 200
    assert storage.objects == {}
    transcript = await client.get(
        f"/api/v1/meetings/{meeting['id']}/transcript", headers=account["headers"]
    )
    assert transcript.json()["total"] == 1


async def test_health_and_metrics_endpoints(client: AsyncClient) -> None:
    live = await client.get("/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "ok"

    metrics = await client.get("/metrics")
    assert metrics.status_code == 200
    assert b"vp_http_requests_total" in metrics.content
