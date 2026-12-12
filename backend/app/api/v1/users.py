import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.auth import UserProfileResponse
from app.schemas.user import (
    AvailabilityUpdateRequest,
    UserCreateRequest,
    UserListResponse,
    UserUpdateRequest,
)
from app.services import user_service

router = APIRouter(prefix="/users", tags=["Users"])


@router.get(
    "",
    response_model=UserListResponse,
    dependencies=[Depends(require_roles(UserRole.AGENT, UserRole.TEAM_LEAD, UserRole.ADMIN))],
)
def list_users(
    role: UserRole | None = None,
    is_active: bool | None = None,
    is_available: bool | None = None,
    company_id: uuid.UUID | None = None,
    q: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> UserListResponse:
    """List users for authorized internal support staff."""
    items, total = user_service.list_users(
        db,
        role=role,
        is_active=is_active,
        is_available=is_available,
        company_id=company_id,
        q=q,
        skip=skip,
        limit=limit,
    )
    return UserListResponse(
        items=[UserProfileResponse.model_validate(item) for item in items],
        total=total,
    )


@router.post(
    "",
    response_model=UserProfileResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.ADMIN))],
)
def create_user(
    payload: UserCreateRequest,
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    """Admin-only creation of staff or company-linked customer accounts."""
    user = user_service.create_user(db, payload)
    return UserProfileResponse.model_validate(user)


@router.patch(
    "/me/availability",
    response_model=UserProfileResponse,
)
def update_my_availability(
    payload: AvailabilityUpdateRequest,
    current_user: User = Depends(require_roles(UserRole.AGENT, UserRole.TEAM_LEAD)),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    """Allow an Agent or Team Lead to toggle their own round-robin availability."""
    user = user_service.update_self_availability(
        db, current_user=current_user, is_available=payload.is_available
    )
    return UserProfileResponse.model_validate(user)


@router.patch(
    "/{user_id}",
    response_model=UserProfileResponse,
    dependencies=[Depends(require_roles(UserRole.ADMIN))],
)
def update_user(
    user_id: uuid.UUID,
    payload: UserUpdateRequest,
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    """Admin-only update of user role, company linkage, or active status."""
    user = user_service.update_user(db, user_id=user_id, payload=payload)
    return UserProfileResponse.model_validate(user)
