from datetime import datetime
import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.refresh_token import RefreshToken
from app.models.user import User


def get_user_by_email(db: Session, email: str) -> User | None:
    """Fetch user by normalized lowercase email."""
    return db.scalar(select(User).where(User.email == email.strip().lower()))


def get_user_by_id(db: Session, user_id: uuid.UUID) -> User | None:
    """Fetch user by primary key."""
    return db.scalar(select(User).where(User.id == user_id))


def get_user_by_id_for_update(db: Session, user_id: uuid.UUID) -> User | None:
    """Fetch user with PostgreSQL row lock to serialize token-version mutations."""
    return db.scalar(select(User).where(User.id == user_id).with_for_update())


def create_refresh_token_record(
    db: Session,
    *,
    user_id: uuid.UUID,
    jti: uuid.UUID,
    token_hash: str,
    expires_at: datetime,
) -> RefreshToken:
    """Persist a hashed refresh token record."""
    record = RefreshToken(
        user_id=user_id,
        jti=jti,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    db.add(record)
    db.flush()
    return record


def get_refresh_token_by_jti_for_update(
    db: Session, jti: uuid.UUID
) -> RefreshToken | None:
    """Fetch refresh token with FOR UPDATE lock to prevent concurrent rotation races."""
    return db.scalar(
        select(RefreshToken).where(RefreshToken.jti == jti).with_for_update()
    )


def revoke_all_user_refresh_tokens(
    db: Session, *, user_id: uuid.UUID, revoked_at: datetime
) -> None:
    """Revoke every active refresh token belonging to a user."""
    db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=revoked_at)
    )
