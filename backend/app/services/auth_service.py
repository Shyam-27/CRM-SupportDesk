from datetime import datetime, timezone
import logging
import uuid

from fastapi import status
from sqlalchemy.orm import Session

from app.core.exceptions import AppException
from app.core.security import (
    TokenValidationError,
    constant_time_token_hash_matches,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.user import User
from app.repositories import auth_repository
from app.schemas.auth import AuthTokenResponse, UserProfileResponse
from app.services.rate_limiter import LoginRateLimiter

logger = logging.getLogger(__name__)

# Pre-computed dummy Argon2id hash to equalize timing when email does not exist
_DUMMY_PASSWORD_HASH = hash_password("supportdesk-dummy-constant-time-check")


def _unauthorized(
    code: str = "INVALID_CREDENTIALS",
    message: str = "Invalid email or password.",
) -> AppException:
    return AppException(
        code=code,
        message=message,
        status_code=status.HTTP_401_UNAUTHORIZED,
        headers={"WWW-Authenticate": "Bearer"},
    )


def login_user(
    db: Session,
    *,
    email: str,
    password: str,
    client_ip: str,
    rate_limiter: LoginRateLimiter | None = None,
) -> tuple[AuthTokenResponse, str, datetime]:
    """Authenticate user credentials, enforce rate limit, and issue rotated session tokens."""
    limiter = rate_limiter or LoginRateLimiter()
    normalized_email = email.strip().lower()

    limiter.check_limit(client_ip=client_ip, normalized_email=normalized_email)

    user = auth_repository.get_user_by_email(db, normalized_email)
    if user is None:
        verify_password(password, _DUMMY_PASSWORD_HASH)
        limiter.record_failure(client_ip=client_ip, normalized_email=normalized_email)
        raise _unauthorized()

    if not verify_password(password, user.password_hash) or not user.is_active:
        limiter.record_failure(client_ip=client_ip, normalized_email=normalized_email)
        raise _unauthorized()

    limiter.reset(client_ip=client_ip, normalized_email=normalized_email)

    access_token, expires_in = create_access_token(
        user_id=user.id,
        token_version=user.token_version,
    )
    refresh_token, jti, refresh_expires_at = create_refresh_token(
        user_id=user.id,
        token_version=user.token_version,
    )
    auth_repository.create_refresh_token_record(
        db,
        user_id=user.id,
        jti=jti,
        token_hash=hash_token(refresh_token),
        expires_at=refresh_expires_at,
    )
    db.commit()

    response = AuthTokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=UserProfileResponse.model_validate(user),
    )
    return response, refresh_token, refresh_expires_at


def refresh_user_session(
    db: Session,
    *,
    raw_refresh_token: str | None,
) -> tuple[AuthTokenResponse, str, datetime]:
    """Validate and atomically rotate a refresh token, revoking family on reuse."""
    if not raw_refresh_token:
        raise _unauthorized("MISSING_REFRESH_TOKEN", "Refresh token cookie is required.")

    try:
        payload = decode_token(raw_refresh_token, expected_type="refresh")
    except TokenValidationError as exc:
        raise _unauthorized("INVALID_REFRESH_TOKEN", str(exc)) from exc

    user_id = uuid.UUID(str(payload["sub"]))
    jti = uuid.UUID(str(payload["jti"]))
    token_version = int(payload["tv"])
    now = datetime.now(timezone.utc)

    # Lock user first, then refresh_token row consistently to prevent concurrent rotation & deadlocks
    user = auth_repository.get_user_by_id_for_update(db, user_id)
    token_record = auth_repository.get_refresh_token_by_jti_for_update(db, jti)

    if (
        user is None
        or token_record is None
        or token_record.user_id != user.id
        or not constant_time_token_hash_matches(raw_refresh_token, token_record.token_hash)
    ):
        db.rollback()
        raise _unauthorized("INVALID_REFRESH_TOKEN", "Invalid refresh token.")

    if token_record.revoked_at is not None:
        # Reuse detected: revoke entire active refresh family and bump token_version
        logger.warning(
            "Refresh token reuse detected for user_id=%s jti=%s; revoking active sessions.",
            user.id,
            jti,
        )
        auth_repository.revoke_all_user_refresh_tokens(
            db, user_id=user.id, revoked_at=now
        )
        user.token_version += 1
        db.commit()
        raise _unauthorized(
            "REFRESH_TOKEN_REUSED",
            "Refresh token reuse detected. All active sessions have been revoked.",
        )

    if (
        not user.is_active
        or user.token_version != token_version
        or token_record.expires_at <= now
    ):
        token_record.revoked_at = now
        db.commit()
        raise _unauthorized("INVALID_REFRESH_TOKEN", "Refresh session is no longer valid.")

    new_access_token, expires_in = create_access_token(
        user_id=user.id,
        token_version=user.token_version,
    )
    new_refresh_token, new_jti, new_expires_at = create_refresh_token(
        user_id=user.id,
        token_version=user.token_version,
    )

    token_record.revoked_at = now
    token_record.replaced_by_jti = new_jti

    auth_repository.create_refresh_token_record(
        db,
        user_id=user.id,
        jti=new_jti,
        token_hash=hash_token(new_refresh_token),
        expires_at=new_expires_at,
    )
    db.commit()

    response = AuthTokenResponse(
        access_token=new_access_token,
        expires_in=expires_in,
        user=UserProfileResponse.model_validate(user),
    )
    return response, new_refresh_token, new_expires_at


def logout_user(db: Session, *, user: User) -> None:
    """Revoke all active refresh tokens and invalidate existing access tokens via token_version."""
    now = datetime.now(timezone.utc)
    locked_user = auth_repository.get_user_by_id_for_update(db, user.id)
    if locked_user is not None:
        auth_repository.revoke_all_user_refresh_tokens(
            db, user_id=locked_user.id, revoked_at=now
        )
        locked_user.token_version += 1
        db.commit()
