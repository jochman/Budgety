"""User, workspace and membership provisioning."""

from __future__ import annotations

import re
import secrets
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError
from app.core.security import hash_password
from app.db.models import AuthAccount, User, Workspace, WorkspaceMember
from app.domain.enums import WorkspaceRole

_SLUG_CLEAN = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    slug = _SLUG_CLEAN.sub("-", value.strip().lower()).strip("-")
    return slug[:60] or "workspace"


async def unique_slug(session: AsyncSession, base: str) -> str:
    slug = slugify(base)
    exists = (
        await session.execute(select(Workspace.id).where(Workspace.slug == slug))
    ).scalar_one_or_none()
    if exists is None:
        return slug
    return f"{slug}-{secrets.token_hex(3)}"


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    return (
        await session.execute(select(User).where(func.lower(User.email) == email.strip().lower()))
    ).scalar_one_or_none()


async def create_workspace(
    session: AsyncSession, *, name: str, owner: User, role: WorkspaceRole = WorkspaceRole.OWNER
) -> Workspace:
    workspace = Workspace(name=name, slug=await unique_slug(session, name))
    session.add(workspace)
    await session.flush()
    session.add(WorkspaceMember(workspace_id=workspace.id, user_id=owner.id, role=role))
    await session.flush()
    return workspace


async def register_user(
    session: AsyncSession,
    *,
    email: str,
    password: str | None,
    name: str | None,
    workspace_name: str | None = None,
    avatar_url: str | None = None,
) -> tuple[User, Workspace]:
    existing = await get_user_by_email(session, email)
    if existing is not None:
        raise ConflictError("An account with this email already exists.")
    user = User(
        email=email.strip().lower(),
        name=name or email.split("@")[0],
        avatar_url=avatar_url,
        password_hash=hash_password(password) if password else None,
    )
    session.add(user)
    await session.flush()
    workspace = await create_workspace(
        session, name=workspace_name or f"{user.name}'s workspace", owner=user
    )
    return user, workspace


async def ensure_oauth_user(
    session: AsyncSession,
    *,
    provider: str,
    provider_account_id: str,
    email: str,
    name: str | None,
    avatar_url: str | None,
) -> User:
    """Link a federated identity, creating the user and workspace on first use."""
    account = (
        await session.execute(
            select(AuthAccount).where(
                AuthAccount.provider == provider,
                AuthAccount.provider_account_id == provider_account_id,
            )
        )
    ).scalar_one_or_none()
    if account is not None:
        user = await session.get(User, account.user_id)
        if user is not None:
            if avatar_url and not user.avatar_url:
                user.avatar_url = avatar_url
            user.last_login_at = datetime.now(timezone.utc)
            await session.flush()
            return user

    user = await get_user_by_email(session, email)
    if user is None:
        user, _ = await register_user(
            session,
            email=email,
            password=None,
            name=name,
            avatar_url=avatar_url,
        )
    session.add(
        AuthAccount(
            user_id=user.id,
            provider=provider,
            provider_account_id=provider_account_id,
            metadata_json={"email": email},
        )
    )
    user.last_login_at = datetime.now(timezone.utc)
    await session.flush()
    return user


async def ensure_workspace_for_user(session: AsyncSession, user: User) -> Workspace:
    membership = (
        await session.execute(
            select(WorkspaceMember).where(WorkspaceMember.user_id == user.id).limit(1)
        )
    ).scalar_one_or_none()
    if membership is not None:
        workspace = await session.get(Workspace, membership.workspace_id)
        if workspace is not None:
            return workspace
    return await create_workspace(
        session, name=f"{user.name or 'Personal'} workspace", owner=user
    )
