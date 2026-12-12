from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from typing import Any, Literal
import uuid

import jwt
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import get_settings

password_hasher = PasswordHash((Argon2Hasher(),))


class TokenValidationError(Exception):
    """Raised when a JWT fails signature, expiry, type, or claims validation."""


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return password_hasher.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    if not plain_password or not hashed_password:
        return False
    try:
        return password_hasher.verify(plain_password, hashed_password)
    except UnknownHashError:
        return False


def hash_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest for storing high-entropy refresh tokens."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def constant_time_token_hash_matches(raw_token: str, expected_hash: str) -> bool:
    """Compare raw token's SHA-256 digest against stored hash in constant time."""
    actual_hash = hash_token(raw_token)
    return hmac.compare_digest(actual_hash, expected_hash)


def create_access_token(
    *,
    user_id: uuid.UUID,
    token_version: int,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Create a short-lived access JWT with minimal identity claims."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    delta = expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    expires_at = now + delta

    payload = {
        "sub": str(user_id),
        "type": "access",
        "tv": token_version,
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    encoded = jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    return encoded, max(1, int(delta.total_seconds()))


def create_refresh_token(
    *,
    user_id: uuid.UUID,
    token_version: int,
    jti: uuid.UUID | None = None,
    expires_delta: timedelta | None = None,
) -> tuple[str, uuid.UUID, datetime]:
    """Create a refresh JWT with a unique JTI for database-backed rotation."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    token_jti = jti or uuid.uuid4()
    delta = expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    expires_at = now + delta

    payload = {
        "sub": str(user_id),
        "type": "refresh",
        "tv": token_version,
        "jti": str(token_jti),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    encoded = jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    return encoded, token_jti, expires_at


def decode_token(
    token: str,
    *,
    expected_type: Literal["access", "refresh"],
) -> dict[str, Any]:
    """Decode and validate JWT signature, expiration, type, and required claims."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["exp", "iat", "sub", "type", "tv", "jti"]},
        )
    except InvalidTokenError as exc:
        raise TokenValidationError("Invalid or expired token.") from exc

    if payload.get("type") != expected_type:
        raise TokenValidationError("Unexpected token type.")

    if not isinstance(payload.get("tv"), int):
        raise TokenValidationError("Invalid token version claim.")

    try:
        uuid.UUID(str(payload["sub"]))
        uuid.UUID(str(payload["jti"]))
    except (KeyError, ValueError) as exc:
        raise TokenValidationError("Malformed identity claims.") from exc

    return payload
