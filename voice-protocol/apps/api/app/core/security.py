"""Password hashing, JWT issuing/verification and filename sanitisation."""

from __future__ import annotations

import hmac
import re
import secrets
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from app.core.config import settings
from app.core.errors import UnauthenticatedError

ALGORITHM = "HS256"
_MAX_BCRYPT_BYTES = 72


def hash_password(password: str) -> str:
    payload = password.encode("utf-8")[:_MAX_BCRYPT_BYTES]
    return bcrypt.hashpw(payload, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(
            password.encode("utf-8")[:_MAX_BCRYPT_BYTES], password_hash.encode("utf-8")
        )
    except ValueError:
        return False


def create_access_token(
    subject: str,
    *,
    extra_claims: dict[str, Any] | None = None,
    ttl_seconds: int | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    ttl = ttl_seconds if ttl_seconds is not None else settings.access_token_ttl_seconds
    payload: dict[str, Any] = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
        "jti": uuid.uuid4().hex,
        "typ": "access",
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def decode_token(token: str, *, expected_type: str = "access") -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise UnauthenticatedError("Session expired. Please sign in again.")
    except jwt.PyJWTError as exc:
        raise UnauthenticatedError(
            "Invalid credentials.", internal_detail=f"jwt decode failed: {exc}"
        )
    if payload.get("typ") != expected_type:
        raise UnauthenticatedError("Invalid credentials.", internal_detail="unexpected token type")
    return payload


def create_magic_link_token(email: str) -> str:
    return create_access_token(
        email,
        extra_claims={"typ": "magic"},
        ttl_seconds=settings.magic_link_ttl_seconds,
    )


def verify_internal_secret(provided: str | None) -> bool:
    if not provided:
        return False
    return hmac.compare_digest(provided, settings.internal_auth_secret)


_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9._ -]+")


def sanitize_filename(filename: str, *, max_length: int = 180) -> str:
    """Return a filename safe for headers and disk without trusting the client."""
    name = unicodedata.normalize("NFKD", filename or "").encode("ascii", "ignore").decode()
    name = name.replace("\\", "/").split("/")[-1].strip()
    name = _UNSAFE_CHARS.sub("_", name).strip(" ._")
    if not name:
        name = f"recording-{secrets.token_hex(4)}"
    return name[:max_length]


def new_object_key(prefix: str, extension: str) -> str:
    """Object keys are always generated; the client filename is never used."""
    ext = extension.lower().lstrip(".")
    ext = re.sub(r"[^a-z0-9]", "", ext)[:8] or "bin"
    return f"{prefix.strip('/')}/{uuid.uuid4()}.{ext}"
