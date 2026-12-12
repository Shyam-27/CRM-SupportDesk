import uuid

from fastapi import status
from sqlalchemy.orm import Session

from app.core.exceptions import AppException
from app.models.notification import Notification
from app.repositories import notification_repository


def list_notifications(
    db: Session,
    *,
    user_id: uuid.UUID,
    unread_only: bool = False,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[Notification], int, int]:
    return notification_repository.list_user_notifications(
        db,
        user_id=user_id,
        unread_only=unread_only,
        skip=skip,
        limit=limit,
    )


def mark_notification_read(
    db: Session,
    *,
    notification_id: uuid.UUID,
    user_id: uuid.UUID,
) -> Notification:
    notification = notification_repository.get_user_notification_by_id(
        db,
        notification_id=notification_id,
        user_id=user_id,
    )
    if notification is None:
        raise AppException(
            code="NOTIFICATION_NOT_FOUND",
            message="Notification not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if not notification.is_read:
        notification.is_read = True
        db.commit()
        db.refresh(notification)
    return notification


def mark_all_read(db: Session, *, user_id: uuid.UUID) -> int:
    updated = notification_repository.mark_all_user_notifications_read(
        db, user_id=user_id
    )
    db.commit()
    return updated
