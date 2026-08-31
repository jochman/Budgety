"""Workspace listing and settings (including retention policy)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession, get_membership, list_user_workspaces
from app.core.errors import ForbiddenError, NotFoundError
from app.domain.enums import ROLE_RANK, WorkspaceRole
from app.schemas.auth import WorkspaceOut
from app.schemas.meeting import WorkspaceSettingsUpdate

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.get("", response_model=list[WorkspaceOut])
async def list_workspaces(user: CurrentUser, session: DbSession) -> list[WorkspaceOut]:
    return [
        WorkspaceOut(id=workspace.id, name=workspace.name, slug=workspace.slug, role=role)
        for workspace, role in await list_user_workspaces(session, user)
    ]


@router.get("/{workspace_id}/settings")
async def get_settings(
    workspace_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> dict[str, object]:
    await get_membership(session, user, workspace_id)
    from app.db.models import Workspace

    workspace = await session.get(Workspace, workspace_id)
    if workspace is None:
        raise NotFoundError("Workspace not found.")
    return {
        "id": str(workspace.id),
        "name": workspace.name,
        "retention_policy": workspace.retention_policy,
        "retention_days": workspace.retention_days,
        "default_template": workspace.default_template,
        "default_language": workspace.default_language,
    }


@router.patch("/{workspace_id}/settings")
async def update_settings(
    workspace_id: uuid.UUID,
    payload: WorkspaceSettingsUpdate,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, object]:
    membership = await get_membership(session, user, workspace_id)
    if ROLE_RANK[WorkspaceRole(membership.role)] < ROLE_RANK[WorkspaceRole.ADMIN]:
        raise ForbiddenError("Only workspace admins can change these settings.")
    from app.db.models import Workspace

    workspace = await session.get(Workspace, workspace_id)
    if workspace is None:
        raise NotFoundError("Workspace not found.")

    data = payload.model_dump(exclude_unset=True)
    if data.get("default_template") is not None:
        data["default_template"] = data["default_template"].value
    for field, value in data.items():
        setattr(workspace, field, value)
    await session.commit()
    return await get_settings(workspace_id, user, session)
