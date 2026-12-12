from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, verify_csrf_origin
from app.core.config import get_settings
from app.core.exceptions import AppException, error_payload
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    AuthTokenResponse,
    LoginRequest,
    LogoutResponse,
    UserProfileResponse,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path=f"{settings.API_V1_PREFIX}/auth",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        path=f"{settings.API_V1_PREFIX}/auth",
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
    )


@router.post("/login", response_model=AuthTokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Authenticate credentials, set HttpOnly refresh cookie, and return short-lived access JWT."""
    client_ip = request.client.host if request.client else "unknown"
    token_response, refresh_token, _ = auth_service.login_user(
        db,
        email=payload.email,
        password=payload.password,
        client_ip=client_ip,
    )
    _set_refresh_cookie(response, refresh_token)
    return token_response


@router.post(
    "/refresh",
    response_model=AuthTokenResponse,
    dependencies=[Depends(verify_csrf_origin)],
)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthTokenResponse | JSONResponse:
    """Rotate HttpOnly refresh token and issue a fresh access JWT."""
    settings = get_settings()
    raw_refresh_token = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    try:
        token_response, new_refresh_token, _ = auth_service.refresh_user_session(
            db,
            raw_refresh_token=raw_refresh_token,
        )
    except AppException as exc:
        err_response = JSONResponse(
            status_code=exc.status_code,
            content=error_payload(exc.code, exc.message, exc.details),
            headers=exc.headers,
        )
        _clear_refresh_cookie(err_response)
        return err_response

    _set_refresh_cookie(response, new_refresh_token)
    return token_response


@router.post(
    "/logout",
    response_model=LogoutResponse,
    dependencies=[Depends(verify_csrf_origin)],
)
def logout(
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Revoke active refresh tokens, increment token_version, and clear refresh cookie."""
    auth_service.logout_user(db, user=current_user)
    _clear_refresh_cookie(response)
    return LogoutResponse()


@router.get("/me", response_model=UserProfileResponse)
def me(current_user: User = Depends(get_current_user)) -> UserProfileResponse:
    """Return authenticated user's server-verified profile."""
    return UserProfileResponse.model_validate(current_user)
