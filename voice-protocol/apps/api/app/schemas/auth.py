from __future__ import annotations

import uuid

from pydantic import BaseModel, EmailStr, Field

from app.schemas.common import APIModel


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    name: str | None = Field(default=None, max_length=200)
    workspace_name: str | None = Field(default=None, max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class MagicLinkRequest(BaseModel):
    email: EmailStr


class MagicLinkIssued(BaseModel):
    sent: bool = True
    # Only populated outside production so local development does not need SMTP.
    token: str | None = None


class MagicLinkVerify(BaseModel):
    token: str


class OAuthExchangeRequest(BaseModel):
    """Server-to-server exchange performed by the Next.js auth backend."""

    provider: str = Field(max_length=50)
    provider_account_id: str = Field(max_length=255)
    email: EmailStr
    name: str | None = None
    avatar_url: str | None = None


class UserOut(APIModel):
    id: uuid.UUID
    email: str
    name: str | None = None
    avatar_url: str | None = None


class WorkspaceOut(APIModel):
    id: uuid.UUID
    name: str
    slug: str
    role: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut
    workspaces: list[WorkspaceOut] = []


class SessionResponse(BaseModel):
    user: UserOut
    workspaces: list[WorkspaceOut]
