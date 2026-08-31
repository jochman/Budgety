"""Authentication endpoints.

The browser talks to Auth.js (NextAuth) in the Next.js app; Auth.js talks to
these endpoints server-side. Google OAuth is verified by Auth.js and exchanged
here using a shared internal secret that never reaches the client.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Header, Request

from app.api.deps import CurrentUser, DbSession, list_user_workspaces
from app.api.rate_limit import rate_limit
from app.core.config import settings
from app.core.errors import ForbiddenError, UnauthenticatedError
from app.core.logging import get_logger
from app.core.security import create_access_token, create_magic_link_token, decode_token, verify_password
from app.db.models import User
from app.schemas.auth import (
    LoginRequest,
    MagicLinkIssued,
    MagicLinkRequest,
    MagicLinkVerify,
    OAuthExchangeRequest,
    RegisterRequest,
    SessionResponse,
    TokenResponse,
    UserOut,
    WorkspaceOut,
)
from app.services import accounts

logger = get_logger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


async def _token_response(session, user: User) -> TokenResponse:  # noqa: ANN001
    workspaces = await list_user_workspaces(session, user)
    return TokenResponse(
        access_token=create_access_token(str(user.id), extra_claims={"email": user.email}),
        expires_in=settings.access_token_ttl_seconds,
        user=UserOut.model_validate(user),
        workspaces=[
            WorkspaceOut(id=workspace.id, name=workspace.name, slug=workspace.slug, role=role)
            for workspace, role in workspaces
        ],
    )


@router.post("/register", response_model=TokenResponse, status_code=201)
async def register(request: Request, payload: RegisterRequest, session: DbSession) -> TokenResponse:
    rate_limit(request, scope="auth:register", limit=10, window=300)
    user, _ = await accounts.register_user(
        session,
        email=payload.email,
        password=payload.password,
        name=payload.name,
        workspace_name=payload.workspace_name,
    )
    await session.commit()
    logger.info("auth.registered", user_id=str(user.id))
    return await _token_response(session, user)


@router.post("/login", response_model=TokenResponse)
async def login(request: Request, payload: LoginRequest, session: DbSession) -> TokenResponse:
    rate_limit(request, scope="auth:login", limit=20, window=300)
    user = await accounts.get_user_by_email(session, payload.email)
    if user is None or not verify_password(payload.password, user.password_hash):
        # Identical message for unknown user and wrong password.
        raise UnauthenticatedError("Invalid email or password.")
    if not user.is_active:
        raise ForbiddenError("This account has been deactivated.")
    user.last_login_at = datetime.now(timezone.utc)
    await session.commit()
    return await _token_response(session, user)


@router.post("/magic-link", response_model=MagicLinkIssued)
async def request_magic_link(
    request: Request, payload: MagicLinkRequest, session: DbSession
) -> MagicLinkIssued:
    rate_limit(request, scope="auth:magic", limit=5, window=300)
    user = await accounts.get_user_by_email(session, payload.email)
    if user is None:
        user, _ = await accounts.register_user(
            session, email=payload.email, password=None, name=None
        )
        await session.commit()
    token = create_magic_link_token(user.email)
    logger.info("auth.magic_link_issued", user_id=str(user.id))
    # In production the token is emailed; it is never returned over the API.
    return MagicLinkIssued(sent=True, token=None if settings.is_production else token)


@router.post("/magic-link/verify", response_model=TokenResponse)
async def verify_magic_link(
    request: Request, payload: MagicLinkVerify, session: DbSession
) -> TokenResponse:
    rate_limit(request, scope="auth:magic-verify", limit=20, window=300)
    claims = decode_token(payload.token, expected_type="magic")
    user = await accounts.get_user_by_email(session, str(claims.get("sub")))
    if user is None:
        raise UnauthenticatedError("This sign-in link is no longer valid.")
    user.last_login_at = datetime.now(timezone.utc)
    await session.commit()
    return await _token_response(session, user)


@router.post("/oauth/exchange", response_model=TokenResponse)
async def oauth_exchange(
    request: Request,
    payload: OAuthExchangeRequest,
    session: DbSession,
    x_internal_secret: str | None = Header(default=None, alias="x-internal-secret"),
) -> TokenResponse:
    """Server-to-server: trusted OAuth identity → API access token."""
    from app.core.security import verify_internal_secret

    if not verify_internal_secret(x_internal_secret):
        raise ForbiddenError(
            "This endpoint is not available.", internal_detail="internal secret mismatch"
        )
    rate_limit(request, scope="auth:oauth", limit=60, window=60)
    user = await accounts.ensure_oauth_user(
        session,
        provider=payload.provider,
        provider_account_id=payload.provider_account_id,
        email=payload.email,
        name=payload.name,
        avatar_url=payload.avatar_url,
    )
    await accounts.ensure_workspace_for_user(session, user)
    await session.commit()
    return await _token_response(session, user)


@router.get("/session", response_model=SessionResponse)
async def current_session(user: CurrentUser, session: DbSession) -> SessionResponse:
    workspaces = await list_user_workspaces(session, user)
    return SessionResponse(
        user=UserOut.model_validate(user),
        workspaces=[
            WorkspaceOut(id=workspace.id, name=workspace.name, slug=workspace.slug, role=role)
            for workspace, role in workspaces
        ],
    )
