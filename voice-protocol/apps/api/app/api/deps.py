"""Request dependencies: authentication and workspace/meeting authorization.

Authorization is always checked against workspace membership. A resource id is
never treated as a capability, even though ids are UUIDs.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Path, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import ForbiddenError, NotFoundError, UnauthenticatedError
from app.core.logging import meeting_id_ctx
from app.core.security import decode_token
from app.db.models import Meeting, User, Workspace, WorkspaceMember
from app.db.session import get_db
from app.domain.enums import ROLE_RANK, WorkspaceRole

DbSession = Annotated[AsyncSession, Depends(get_db)]


@dataclass(slots=True)
class MeetingAccess:
    meeting: Meeting
    role: WorkspaceRole


def _bearer_token(request: Request) -> str:
    header = request.headers.get("authorization") or ""
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise UnauthenticatedError("Authentication required.")
    return token.strip()


async def get_current_user(request: Request, session: DbSession) -> User:
    payload = decode_token(_bearer_token(request))
    try:
        user_id = uuid.UUID(str(payload.get("sub")))
    except (TypeError, ValueError):
        raise UnauthenticatedError("Invalid credentials.", internal_detail="sub is not a uuid")
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise UnauthenticatedError("Invalid credentials.", internal_detail="user missing/inactive")
    request.state.user_id = str(user.id)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_membership(
    session: AsyncSession, user: User, workspace_id: uuid.UUID
) -> WorkspaceMember:
    membership = (
        await session.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if membership is None:
        # Do not disclose whether the workspace exists.
        raise NotFoundError("Workspace not found.")
    return membership


async def list_user_workspaces(session: AsyncSession, user: User) -> list[tuple[Workspace, str]]:
    rows = (
        await session.execute(
            select(Workspace, WorkspaceMember.role)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id == user.id)
            .order_by(Workspace.created_at)
        )
    ).all()
    return [(row[0], row[1]) for row in rows]


async def resolve_workspace(
    session: AsyncSession, user: User, workspace_id: uuid.UUID | None
) -> Workspace:
    if workspace_id is not None:
        await get_membership(session, user, workspace_id)
        workspace = await session.get(Workspace, workspace_id)
        if workspace is None:
            raise NotFoundError("Workspace not found.")
        return workspace
    workspaces = await list_user_workspaces(session, user)
    if not workspaces:
        raise NotFoundError("You do not have a workspace yet.")
    return workspaces[0][0]


async def get_meeting_access(
    session: DbSession,
    user: CurrentUser,
    meeting_id: Annotated[uuid.UUID, Path()],
) -> MeetingAccess:
    meeting = (
        await session.execute(
            select(Meeting)
            .where(Meeting.id == meeting_id, Meeting.deleted_at.is_(None))
            .options(selectinload(Meeting.speakers))
        )
    ).scalar_one_or_none()
    if meeting is None:
        raise NotFoundError("Meeting not found.")
    membership = await get_membership(session, user, meeting.workspace_id)
    meeting_id_ctx.set(str(meeting.id))
    return MeetingAccess(meeting=meeting, role=WorkspaceRole(membership.role))


MeetingDep = Annotated[MeetingAccess, Depends(get_meeting_access)]


def require_role(access: MeetingAccess, minimum: WorkspaceRole) -> None:
    if ROLE_RANK[access.role] < ROLE_RANK[minimum]:
        raise ForbiddenError("You do not have permission to perform this action.")


@dataclass(slots=True)
class Pagination:
    limit: int
    offset: int


def pagination(
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Pagination:
    return Pagination(limit=limit, offset=offset)


PaginationDep = Annotated[Pagination, Depends(pagination)]
