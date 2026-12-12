import uuid

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.notification import Notification


def list_user_notifications(
    db: Session,
    *,
    user_id: uuid.UUID,
    unread_only: bool = False,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[Notification], int, int]:
    """Fetch notifications strictly scoped to user_id along with total and unread counts."""
    base_filters = [Notification.user_id == user_id]
    unread_count = (
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )

    filters = list(base_filters)
    if unread_only:
        filters.append(Notification.is_read.is_(False))

    total = db.scalar(select(func.count(Notification.id)).where(*filters)) or 0
    items = list(
        db.scalars(
            select(Notification)
            .where(*filters)
            .order_by(Notification.created_at.desc())
            .offset(skip)
            .limit(limit)
        ).all()
    )
    return items, total, unread_count


def get_user_notification_by_id(
    db: Session,
    *,
    notification_id: uuid.UUID,
    user_id: uuid.UUID,
) -> Notification | None:
    """Fetch a single notification only if owned by user_id."""
    return db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
    )


def mark_all_user_notifications_read(db: Session, *, user_id: uuid.UUID) -> int:
    result = db.execute(
        update(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True)
    )
    return int(result.rowcount or 0)
