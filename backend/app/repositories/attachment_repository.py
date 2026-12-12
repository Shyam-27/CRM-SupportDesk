import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ticket_attachment import TicketAttachment


def list_ticket_attachments(
    db: Session, *, ticket_id: uuid.UUID
) -> list[TicketAttachment]:
    return list(
        db.scalars(
            select(TicketAttachment)
            .where(TicketAttachment.ticket_id == ticket_id)
            .order_by(TicketAttachment.created_at.asc())
        ).all()
    )


def get_ticket_attachment(
    db: Session, *, ticket_id: uuid.UUID, attachment_id: uuid.UUID
) -> TicketAttachment | None:
    return db.scalar(
        select(TicketAttachment).where(
            TicketAttachment.id == attachment_id,
            TicketAttachment.ticket_id == ticket_id,
        )
    )
