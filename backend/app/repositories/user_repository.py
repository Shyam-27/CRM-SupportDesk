import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.enums import UserRole
from app.models.user import User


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
    """Return filtered users and total count."""
    filters = []
    if role is not None:
        filters.append(User.role == role)
    if is_active is not None:
        filters.append(User.is_active == is_active)
    if is_available is not None:
        filters.append(User.is_available == is_available)
    if company_id is not None:
        filters.append(User.company_id == company_id)
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(User.full_name.ilike(pattern), User.email.ilike(pattern))
        )

    base_stmt = select(User).where(*filters)
    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    items = list(
        db.scalars(
            base_stmt.order_by(User.created_at.desc()).offset(skip).limit(limit)
        ).all()
    )
    return items, total


def get_user_by_id(db: Session, user_id: uuid.UUID) -> User | None:
    return db.scalar(select(User).where(User.id == user_id))


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))
