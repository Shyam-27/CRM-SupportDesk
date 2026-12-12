import uuid

from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppException
from app.core.security import TokenValidationError, decode_token
from app.db.session import get_db
from app.models.user import User
from app.repositories import auth_repository

bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized(message: str = "Authentication required.") -> AppException:
    return AppException(
        code="UNAUTHORIZED",
        message=message,
        status_code=status.HTTP_401_UNAUTHORIZED,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Validate Bearer access JWT, active user status, and token_version."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("Missing or invalid authorization header.")

    try:
        payload = decode_token(credentials.credentials, expected_type="access")
    except TokenValidationError as exc:
        raise _unauthorized(str(exc)) from exc

    user_id = uuid.UUID(str(payload["sub"]))
    token_version = int(payload["tv"])

    user = auth_repository.get_user_by_id(db, user_id)
    if user is None or not user.is_active or user.token_version != token_version:
        raise _unauthorized("Session is invalid or has been revoked.")

    return user


def verify_csrf_origin(request: Request) -> None:
    """Enforce trusted Origin validation on cookie-authenticated state-changing endpoints."""
    settings = get_settings()
    origin = request.headers.get("origin")
    if not origin:
        raise AppException(
            code="CSRF_ORIGIN_REQUIRED",
            message="Missing Origin header for cookie-authenticated request.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    normalized_origin = origin.rstrip("/")
    allowed_origins = {item.rstrip("/") for item in settings.BACKEND_CORS_ORIGINS}
    if normalized_origin not in allowed_origins:
        raise AppException(
            code="CSRF_ORIGIN_INVALID",
            message="Untrusted request origin.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
