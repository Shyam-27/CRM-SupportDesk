from datetime import datetime
import uuid

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, joinedload

from app.models.enums import (
    NotificationType,
    TicketCategory,
    TicketPriority,
    TicketStatus,
    UserRole,
)
from app.models.notification import Notification
from app.models.sla_policy import SLAPolicy
from app.models.sla_tracking import SLATracking
from app.models.ticket import Ticket
from app.models.ticket_assignment import TicketAssignment
from app.models.ticket_comment import TicketComment
from app.models.ticket_history import TicketHistory
from app.models.user import User


def next_ticket_number(db: Session) -> str:
    """Generate a unique human-readable ticket number from PostgreSQL sequence."""
    while True:
        seq_val = db.execute(text("SELECT nextval('ticket_number_seq')")).scalar_one()
        candidate = f"TCK-{int(seq_val):04d}"
        exists = db.scalar(select(Ticket.id).where(Ticket.ticket_number == candidate))
        if exists is None:
            return candidate


def list_tickets(
    db: Session,
    *,
    company_id: uuid.UUID | None = None,
    status: TicketStatus | None = None,
    priority: TicketPriority | None = None,
    category: TicketCategory | None = None,
    assigned_to_id: uuid.UUID | None = None,
    unassigned: bool | None = None,
    sla_breached: bool | None = None,
    q: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[Ticket], int]:
    """List tickets with filters and mandatory customer tenant scoping."""
    stmt = (
        select(Ticket)
        .options(
            joinedload(Ticket.company),
            joinedload(Ticket.contact),
            joinedload(Ticket.assigned_to),
            joinedload(Ticket.sla_tracking),
        )
    )
    count_stmt = select(func.count(Ticket.id))

    filters = []
    if company_id is not None:
        filters.append(Ticket.company_id == company_id)
    if status is not None:
        filters.append(Ticket.status == status)
    if priority is not None:
        filters.append(Ticket.priority == priority)
    if category is not None:
        filters.append(Ticket.category == category)
    if assigned_to_id is not None:
        filters.append(Ticket.assigned_to_id == assigned_to_id)
    if unassigned is True:
        filters.append(Ticket.assigned_to_id.is_(None))
    elif unassigned is False:
        filters.append(Ticket.assigned_to_id.is_not(None))
    if sla_breached is not None:
        stmt = stmt.join(SLATracking, SLATracking.ticket_id == Ticket.id)
        count_stmt = count_stmt.join(SLATracking, SLATracking.ticket_id == Ticket.id)
        if sla_breached:
            filters.append(
                or_(
                    SLATracking.first_response_breached.is_(True),
                    SLATracking.resolution_breached.is_(True),
                )
            )
        else:
            filters.append(
                SLATracking.first_response_breached.is_(False)
                & SLATracking.resolution_breached.is_(False)
            )
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                Ticket.ticket_number.ilike(pattern),
                Ticket.title.ilike(pattern),
                Ticket.description.ilike(pattern),
            )
        )

    if filters:
        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

    total = db.scalar(count_stmt) or 0
    items = list(
        db.scalars(
            stmt.order_by(Ticket.created_at.desc()).offset(skip).limit(limit)
        ).unique().all()
    )
    return items, total


def get_ticket_by_id(
    db: Session,
    ticket_id: uuid.UUID,
    *,
    scoped_company_id: uuid.UUID | None = None,
    with_details: bool = False,
) -> Ticket | None:
    """Fetch a single ticket enforcing tenant scope in SQL."""
    stmt = select(Ticket).where(Ticket.id == ticket_id)
    if scoped_company_id is not None:
        stmt = stmt.where(Ticket.company_id == scoped_company_id)

    options = [
        joinedload(Ticket.company),
        joinedload(Ticket.contact),
        joinedload(Ticket.assigned_to),
        joinedload(Ticket.sla_tracking),
    ]
    if with_details:
        options.extend(
            [
                joinedload(Ticket.comments).joinedload(TicketComment.author),
                joinedload(Ticket.history).joinedload(TicketHistory.actor),
                joinedload(Ticket.attachments),
            ]
        )
    stmt = stmt.options(*options)
    return db.scalars(stmt).unique().first()


def get_ticket_by_id_for_update(
    db: Session,
    ticket_id: uuid.UUID,
    *,
    scoped_company_id: uuid.UUID | None = None,
) -> Ticket | None:
    """Lock a ticket row with SELECT ... FOR UPDATE to serialize concurrent writes."""
    stmt = select(Ticket).where(Ticket.id == ticket_id).with_for_update()
    if scoped_company_id is not None:
        stmt = stmt.where(Ticket.company_id == scoped_company_id)
    return db.scalar(stmt)


def get_active_sla_policy(
    db: Session, priority: TicketPriority
) -> SLAPolicy | None:
    return db.scalar(
        select(SLAPolicy).where(
            SLAPolicy.priority == priority,
            SLAPolicy.is_active.is_(True),
        )
    )


def get_next_round_robin_agent_for_update(db: Session) -> User | None:
    """Select and lock the next eligible active+available agent ordered by fairness."""
    return db.scalar(
        select(User)
        .where(
            User.role == UserRole.AGENT,
            User.is_active.is_(True),
            User.is_available.is_(True),
        )
        .order_by(User.last_assigned_at.asc().nulls_first(), User.id.asc())
        .limit(1)
        .with_for_update()
    )


def deactivate_active_assignments(
    db: Session, *, ticket_id: uuid.UUID, unassigned_at: datetime
) -> None:
    """Mark any existing active assignment row inactive before activating a new one."""
    db.execute(
        update(TicketAssignment)
        .where(
            TicketAssignment.ticket_id == ticket_id,
            TicketAssignment.is_active.is_(True),
        )
        .values(is_active=False, unassigned_at=unassigned_at)
    )
    db.flush()


def list_ticket_comments(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    include_internal: bool,
) -> list[TicketComment]:
    stmt = (
        select(TicketComment)
        .options(joinedload(TicketComment.author))
        .where(TicketComment.ticket_id == ticket_id)
    )
    if not include_internal:
        stmt = stmt.where(TicketComment.is_internal.is_(False))
    return list(db.scalars(stmt.order_by(TicketComment.created_at.asc())).all())


def list_ticket_history(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    include_internal_events: bool,
) -> list[TicketHistory]:
    stmt = (
        select(TicketHistory)
        .options(joinedload(TicketHistory.actor))
        .where(TicketHistory.ticket_id == ticket_id)
    )
    if not include_internal_events:
        stmt = stmt.where(TicketHistory.event_type != "internal_note_added")
    return list(db.scalars(stmt.order_by(TicketHistory.created_at.asc())).all())


def list_active_team_leads(db: Session) -> list[User]:
    return list(
        db.scalars(
            select(User).where(
                User.role == UserRole.TEAM_LEAD,
                User.is_active.is_(True),
            )
        ).all()
    )


def create_notification_idempotent(
    db: Session,
    *,
    user_id: uuid.UUID,
    ticket_id: uuid.UUID,
    notification_type: NotificationType,
    title: str,
    message: str,
    idempotency_key: str,
) -> None:
    """Insert notification idempotently using PostgreSQL ON CONFLICT DO NOTHING."""
    stmt = (
        pg_insert(Notification)
        .values(
            user_id=user_id,
            ticket_id=ticket_id,
            notification_type=notification_type,
            title=title,
            message=message,
            is_read=False,
            idempotency_key=idempotency_key,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )
    db.execute(stmt)
