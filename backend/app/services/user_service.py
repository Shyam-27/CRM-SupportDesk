from datetime import datetime, timezone
import uuid

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppException
from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.user import User
from app.repositories import (
    auth_repository,
    company_repository,
    contact_repository,
    user_repository,
)
from app.schemas.user import UserCreateRequest, UserUpdateRequest


def _validate_company_and_contact(
    db: Session,
    *,
    role: UserRole,
    company_id: uuid.UUID | None,
    contact_id: uuid.UUID | None,
) -> None:
    if role == UserRole.CUSTOMER:
        if company_id is None:
            raise AppException(
                code="INVALID_ROLE_COMPANY",
                message="Customer accounts must be assigned to a company.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        company = company_repository.get_company_by_id(db, company_id)
        if company is None:
            raise AppException(
                code="COMPANY_NOT_FOUND",
                message="Referenced company does not exist.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if contact_id is not None:
            contact = contact_repository.get_contact_by_id(
                db, contact_id, scoped_company_id=company_id
            )
            if contact is None:
                raise AppException(
                    code="INVALID_CONTACT_COMPANY",
                    message="Referenced contact does not belong to the specified company.",
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
    else:
        if company_id is not None or contact_id is not None:
            raise AppException(
                code="INVALID_ROLE_COMPANY",
                message="Staff accounts cannot be assigned to a customer company or contact.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )


def list_users(
    db: Session,
    *,
    role: UserRole | None = None,
    is_active: bool | None = None,
    is_available: bool | None = None,
    company_id: uuid.UUID | None = None,
    q: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[User], int]:
    return user_repository.list_users(
        db,
        role=role,
        is_active=is_active,
        is_available=is_available,
        company_id=company_id,
        q=q,
        skip=skip,
        limit=limit,
    )


def create_user(db: Session, payload: UserCreateRequest) -> User:
    if user_repository.get_user_by_email(db, payload.email) is not None:
        raise AppException(
            code="EMAIL_ALREADY_EXISTS",
            message="A user with this email already exists.",
            status_code=status.HTTP_409_CONFLICT,
        )

    _validate_company_and_contact(
        db,
        role=payload.role,
        company_id=payload.company_id,
        contact_id=payload.contact_id,
    )

    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
        company_id=payload.company_id,
        contact_id=payload.contact_id,
        is_active=payload.is_active,
        is_available=payload.is_available,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppException(
            code="USER_CONFLICT",
            message="User could not be created due to a uniqueness or constraint conflict.",
            status_code=status.HTTP_409_CONFLICT,
        ) from exc
    db.refresh(user)
    return user


def update_user(
    db: Session, *, user_id: uuid.UUID, payload: UserUpdateRequest
) -> User:
    user = auth_repository.get_user_by_id_for_update(db, user_id)
    if user is None:
        raise AppException(
            code="USER_NOT_FOUND",
            message="User not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    fields_set = payload.model_fields_set
    new_role = payload.role if "role" in fields_set and payload.role is not None else user.role
    new_company_id = (
        payload.company_id if "company_id" in fields_set else user.company_id
    )
    new_contact_id = (
        payload.contact_id if "contact_id" in fields_set else user.contact_id
    )
    if new_role != UserRole.CUSTOMER and "role" in fields_set:
        if "company_id" not in fields_set:
            new_company_id = None
        if "contact_id" not in fields_set:
            new_contact_id = None

    _validate_company_and_contact(
        db,
        role=new_role,
        company_id=new_company_id,
        contact_id=new_contact_id,
    )

    revoke_sessions = False
    if new_role != user.role or new_company_id != user.company_id:
        revoke_sessions = True
    if "is_active" in fields_set and payload.is_active is False and user.is_active:
        revoke_sessions = True
    if "password" in fields_set and payload.password is not None:
        user.password_hash = hash_password(payload.password)
        revoke_sessions = True

    if "full_name" in fields_set and payload.full_name is not None:
        user.full_name = payload.full_name
    user.role = new_role
    user.company_id = new_company_id
    user.contact_id = new_contact_id
    if "is_active" in fields_set and payload.is_active is not None:
        user.is_active = payload.is_active
    if "is_available" in fields_set and payload.is_available is not None:
        user.is_available = payload.is_available

    if revoke_sessions:
        now = datetime.now(timezone.utc)
        auth_repository.revoke_all_user_refresh_tokens(
            db, user_id=user.id, revoked_at=now
        )
        user.token_version += 1

    db.commit()
    db.refresh(user)
    return user


def update_self_availability(
    db: Session, *, current_user: User, is_available: bool
) -> User:
    user = auth_repository.get_user_by_id_for_update(db, current_user.id)
    if user is None:
        raise AppException(
            code="USER_NOT_FOUND",
            message="User not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    user.is_available = is_available
    db.commit()
    db.refresh(user)
    return user
