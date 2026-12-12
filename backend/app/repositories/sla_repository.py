from datetime import datetime
import uuid

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.orm import Session, joinedload

from app.models.enums import TicketPriority, TicketStatus
from app.models.sla_policy import SLAPolicy
from app.models.sla_tracking import SLATracking
from app.models.ticket import Ticket


def list_sla_policies(db: Session) -> list[SLAPolicy]:
    priority_order = case(
        (SLAPolicy.priority == TicketPriority.URGENT, 1),
        (SLAPolicy.priority == TicketPriority.HIGH, 2),
        (SLAPolicy.priority == TicketPriority.MEDIUM, 3),
        else_=4,
    )
    return list(db.scalars(select(SLAPolicy).order_by(priority_order)).all())


def get_policy_by_priority(
    db: Session, priority: TicketPriority
) -> SLAPolicy | None:
    return db.scalar(select(SLAPolicy).where(SLAPolicy.priority == priority))


def get_ticket_sla(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    scoped_company_id: uuid.UUID | None = None,
) -> SLATracking | None:
    stmt = (
        select(SLATracking)
        .join(Ticket, Ticket.id == SLATracking.ticket_id)
        .options(joinedload(SLATracking.ticket))
        .where(SLATracking.ticket_id == ticket_id)
    )
    if scoped_company_id is not None:
        stmt = stmt.where(Ticket.company_id == scoped_company_id)
    return db.scalar(stmt)


def list_sla_breaches(
    db: Session,
    *,
    breach_type: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[SLATracking], int]:
    stmt = (
        select(SLATracking)
        .join(Ticket, Ticket.id == SLATracking.ticket_id)
        .options(joinedload(SLATracking.ticket))
    )
    count_stmt = select(func.count(SLATracking.id)).join(
        Ticket, Ticket.id == SLATracking.ticket_id
    )

    if breach_type == "first_response":
        condition = SLATracking.first_response_breached.is_(True)
    elif breach_type == "resolution":
        condition = SLATracking.resolution_breached.is_(True)
    else:
        condition = or_(
            SLATracking.first_response_breached.is_(True),
            SLATracking.resolution_breached.is_(True),
        )

    stmt = stmt.where(condition)
    count_stmt = count_stmt.where(condition)

    total = db.scalar(count_stmt) or 0
    items = list(
        db.scalars(
            stmt.order_by(SLATracking.escalated_at.desc().nulls_last(), SLATracking.updated_at.desc())
            .offset(skip)
            .limit(limit)
        ).all()
    )
    return items, total


def find_due_first_response_tracking_ids(
    db: Session, *, now: datetime
) -> list[uuid.UUID]:
    return list(
        db.scalars(
            select(SLATracking.id)
            .join(Ticket, Ticket.id == SLATracking.ticket_id)
            .where(
                SLATracking.is_paused.is_(False),
                SLATracking.first_responded_at.is_(None),
                SLATracking.first_response_breached.is_(False),
                SLATracking.first_response_due_at < now,
                Ticket.status.notin_([TicketStatus.RESOLVED, TicketStatus.CLOSED]),
            )
        ).all()
    )


def find_due_resolution_tracking_ids(
    db: Session, *, now: datetime
) -> list[uuid.UUID]:
    return list(
        db.scalars(
            select(SLATracking.id)
            .join(Ticket, Ticket.id == SLATracking.ticket_id)
            .where(
                SLATracking.is_paused.is_(False),
                SLATracking.resolved_at.is_(None),
                SLATracking.resolution_breached.is_(False),
                SLATracking.resolution_due_at < now,
                Ticket.status.notin_([TicketStatus.RESOLVED, TicketStatus.CLOSED]),
            )
        ).all()
    )


def mark_first_response_breached_atomic(
    db: Session, *, sla_tracking_id: uuid.UUID, now: datetime
) -> uuid.UUID | None:
    """Atomically flip first_response_breached from FALSE to TRUE; returns ticket_id once."""
    return db.scalar(
        update(SLATracking)
        .where(
            SLATracking.id == sla_tracking_id,
            SLATracking.first_response_breached.is_(False),
            SLATracking.is_paused.is_(False),
            SLATracking.first_responded_at.is_(None),
        )
        .values(
            first_response_breached=True,
            escalated_at=func.coalesce(SLATracking.escalated_at, now),
        )
        .returning(SLATracking.ticket_id)
    )


def mark_resolution_breached_atomic(
    db: Session, *, sla_tracking_id: uuid.UUID, now: datetime
) -> uuid.UUID | None:
    """Atomically flip resolution_breached from FALSE to TRUE; returns ticket_id once."""
    return db.scalar(
        update(SLATracking)
        .where(
            SLATracking.id == sla_tracking_id,
            SLATracking.resolution_breached.is_(False),
            SLATracking.is_paused.is_(False),
            SLATracking.resolved_at.is_(None),
        )
        .values(
            resolution_breached=True,
            escalated_at=func.coalesce(SLATracking.escalated_at, now),
        )
        .returning(SLATracking.ticket_id)
    )
