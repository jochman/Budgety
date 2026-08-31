"""Object storage key layout.

All keys are generated server-side and namespaced by workspace and meeting so
authorization can be enforced on the prefix and one workspace can never reach
another workspace's media.
"""

from __future__ import annotations

import uuid


def recording_prefix(workspace_id: uuid.UUID | str, meeting_id: uuid.UUID | str) -> str:
    return f"workspaces/{workspace_id}/meetings/{meeting_id}"


def recording_key(
    workspace_id: uuid.UUID | str, meeting_id: uuid.UUID | str, extension: str
) -> str:
    return f"{recording_prefix(workspace_id, meeting_id)}/source/{uuid.uuid4()}.{extension}"


def normalized_key(workspace_id: uuid.UUID | str, meeting_id: uuid.UUID | str) -> str:
    return f"{recording_prefix(workspace_id, meeting_id)}/normalized/audio-16k-mono.wav"


def transcript_artifact_key(workspace_id: uuid.UUID | str, meeting_id: uuid.UUID | str) -> str:
    return f"{recording_prefix(workspace_id, meeting_id)}/artifacts/transcript.raw.json"


def diarization_artifact_key(workspace_id: uuid.UUID | str, meeting_id: uuid.UUID | str) -> str:
    return f"{recording_prefix(workspace_id, meeting_id)}/artifacts/diarization.json"


def speaker_sample_key(
    workspace_id: uuid.UUID | str, meeting_id: uuid.UUID | str, speaker_id: uuid.UUID | str
) -> str:
    return f"{recording_prefix(workspace_id, meeting_id)}/samples/{speaker_id}.mp3"


def belongs_to_meeting(
    key: str, workspace_id: uuid.UUID | str, meeting_id: uuid.UUID | str
) -> bool:
    """Guard used before trusting a client-supplied object key."""
    return key.startswith(f"{recording_prefix(workspace_id, meeting_id)}/")
