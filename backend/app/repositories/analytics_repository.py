from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.enums import TicketCategory, TicketPriority, TicketStatus, UserRole
from app.models.sla_tracking import SLATracking
from app.models.ticket import Ticket
from app.models.user import User

OPEN_STATUSES = (
    TicketStatus.NEW,
    TicketStatus.OPEN,
    TicketStatus.IN_PROGRESS,
    TicketStatus.WAITING_ON_CUSTOMER,
)


def get_ticket_summary_aggregates(
    db: Session, *, company_id: uuid.UUID | None
) -> dict[str, float | int | None]:
    """Compute top-level ticket counts and average resolution hours directly in SQL."""
    filters = []
    if company_id is not None:
        filters.append(Ticket.company_id == company_id)

    avg_hours_expr = func.avg(
        case(
            (
                Ticket.resolved_at.is_not(None),
                func.extract("epoch", Ticket.resolved_at - Ticket.created_at) / 3600.0,
            ),
            else_=None,
        )
    )

    stmt = select(
        func.count(Ticket.id).label("total_tickets"),
        func.coalesce(
            func.sum(case((Ticket.status.in_(OPEN_STATUSES), 1), else_=0)),
            0,
        ).label("open_tickets"),
        func.coalesce(
            func.sum(case((Ticket.status == TicketStatus.RESOLVED, 1), else_=0)),
            0,
        ).label("resolved_tickets"),
        func.coalesce(
            func.sum(case((Ticket.status == TicketStatus.CLOSED, 1), else_=0)),
            0,
        ).label("closed_tickets"),
        avg_hours_expr.label("avg_resolution_hours"),
    )
    if filters:
        stmt = stmt.where(*filters)

    row = db.execute(stmt).mappings().one()
    avg_hours = row["avg_resolution_hours"]
    return {
        "total_tickets": int(row["total_tickets"] or 0),
        "open_tickets": int(row["open_tickets"] or 0),
        "resolved_tickets": int(row["resolved_tickets"] or 0),
        "closed_tickets": int(row["closed_tickets"] or 0),
        "avg_resolution_hours": round(float(avg_hours), 2) if avg_hours is not None else None,
    }


def get_status_counts(
    db: Session, *, company_id: uuid.UUID | None
) -> dict[TicketStatus, int]:
    """Compute SQL GROUP BY counts per ticket status."""
    stmt = select(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status)
    if company_id is not None:
        stmt = stmt.where(Ticket.company_id == company_id)
    rows = db.execute(stmt).all()
    return {status_val: int(cnt) for status_val, cnt in rows}


def get_priority_counts(
    db: Session, *, company_id: uuid.UUID | None
) -> dict[TicketPriority, tuple[int, int]]:
    """Compute SQL GROUP BY total and open ticket counts per priority."""
    stmt = select(
        Ticket.priority,
        func.count(Ticket.id),
        func.coalesce(
            func.sum(case((Ticket.status.in_(OPEN_STATUSES), 1), else_=0)),
            0,
        ),
    ).group_by(Ticket.priority)
    if company_id is not None:
        stmt = stmt.where(Ticket.company_id == company_id)
    rows = db.execute(stmt).all()
    return {prio: (int(total), int(open_cnt)) for prio, total, open_cnt in rows}


def get_category_counts(
    db: Session, *, company_id: uuid.UUID | None
) -> dict[TicketCategory, int]:
    """Compute SQL GROUP BY ticket counts per category."""
    stmt = select(Ticket.category, func.count(Ticket.id)).group_by(Ticket.category)
    if company_id is not None:
        stmt = stmt.where(Ticket.company_id == company_id)
    rows = db.execute(stmt).all()
    return {cat: int(cnt) for cat, cnt in rows}


def get_sla_aggregates(
    db: Session, *, company_id: uuid.UUID | None
) -> dict[str, float | int]:
    """Compute SLA compliance percentage and breach counts in SQL."""
    stmt = select(
        func.count(SLATracking.id).label("total_tracked"),
        func.coalesce(
            func.sum(
                case(
                    (
                        SLATracking.first_response_breached.is_(False)
                        & SLATracking.resolution_breached.is_(False),
                        1,
                    ),
                    else_=0,
                )
            ),
            0,
        ).label("compliant_count"),
        func.coalesce(
            func.sum(
                case((SLATracking.first_response_breached.is_(True), 1), else_=0)
            ),
            0,
        ).label("first_response_breaches"),
        func.coalesce(
            func.sum(
                case((SLATracking.resolution_breached.is_(True), 1), else_=0)
            ),
            0,
        ).label("resolution_breaches"),
    ).join(Ticket, Ticket.id == SLATracking.ticket_id)

    if company_id is not None:
        stmt = stmt.where(Ticket.company_id == company_id)

    row = db.execute(stmt).mappings().one()
    total_tracked = int(row["total_tracked"] or 0)
    compliant = int(row["compliant_count"] or 0)
    compliance_pct = (
        round((compliant / total_tracked) * 100.0, 1) if total_tracked > 0 else 100.0
    )
    return {
        "sla_compliance_percentage": compliance_pct,
        "first_response_breaches": int(row["first_response_breaches"] or 0),
        "resolution_breaches": int(row["resolution_breaches"] or 0),
    }


def get_agent_workload(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    only_user_id: uuid.UUID | None = None,
) -> list[dict]:
    """Compute per-agent open, resolved, and breached ticket counts directly in SQL."""
    join_ticket_cond = Ticket.assigned_to_id == User.id
    if company_id is not None:
        join_ticket_cond = join_ticket_cond & (Ticket.company_id == company_id)

    stmt = (
        select(
            User.id.label("user_id"),
            User.full_name,
            User.role,
            User.is_active,
            User.is_available,
            func.coalesce(
                func.sum(case((Ticket.status.in_(OPEN_STATUSES), 1), else_=0)),
                0,
            ).label("open_tickets"),
            func.coalesce(
                func.sum(case((Ticket.status == TicketStatus.RESOLVED, 1), else_=0)),
                0,
            ).label("resolved_tickets"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            Ticket.status.in_(OPEN_STATUSES)
                            & or_(
                                SLATracking.first_response_breached.is_(True),
                                SLATracking.resolution_breached.is_(True),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("breached_tickets"),
        )
        .outerjoin(Ticket, join_ticket_cond)
        .outerjoin(SLATracking, SLATracking.ticket_id == Ticket.id)
        .where(User.role.in_((UserRole.AGENT, UserRole.TEAM_LEAD)))
        .group_by(User.id, User.full_name, User.role, User.is_active, User.is_available)
        .order_by(User.full_name.asc())
    )
    if only_user_id is not None:
        stmt = stmt.where(User.id == only_user_id)

    rows = db.execute(stmt).mappings().all()
    return [
        {
            "user_id": row["user_id"],
            "full_name": row["full_name"],
            "role": row["role"],
            "is_active": bool(row["is_active"]),
            "is_available": bool(row["is_available"]),
            "open_tickets": int(row["open_tickets"] or 0),
            "resolved_tickets": int(row["resolved_tickets"] or 0),
            "breached_tickets": int(row["breached_tickets"] or 0),
        }
        for row in rows
    ]


def get_ticket_trends(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    days: int = 14,
) -> list[dict[str, str | int]]:
    """Aggregate created and resolved ticket counts per UTC day over the last N days."""
    today = datetime.now(timezone.utc).date()
    start_date = today - timedelta(days=days - 1)
    start_dt = datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc)

    created_bucket = func.date_trunc("day", Ticket.created_at).label("day_bucket")
    created_stmt = (
        select(created_bucket, func.count(Ticket.id))
        .where(Ticket.created_at >= start_dt)
        .group_by(created_bucket)
    )
    if company_id is not None:
        created_stmt = created_stmt.where(Ticket.company_id == company_id)

    created_map = {
        row[0].date().isoformat(): int(row[1])
        for row in db.execute(created_stmt).all()
        if row[0] is not None
    }

    resolved_bucket = func.date_trunc("day", Ticket.resolved_at).label("day_bucket")
    resolved_stmt = (
        select(resolved_bucket, func.count(Ticket.id))
        .where(Ticket.resolved_at.is_not(None), Ticket.resolved_at >= start_dt)
        .group_by(resolved_bucket)
    )
    if company_id is not None:
        resolved_stmt = resolved_stmt.where(Ticket.company_id == company_id)

    resolved_map = {
        row[0].date().isoformat(): int(row[1])
        for row in db.execute(resolved_stmt).all()
        if row[0] is not None
    }

    trend: list[dict[str, str | int]] = []
    for offset in range(days):
        day_str = (start_date + timedelta(days=offset)).isoformat()
        trend.append(
            {
                "date": day_str,
                "created_count": created_map.get(day_str, 0),
                "resolved_count": resolved_map.get(day_str, 0),
            }
        )
    return trend


def get_recent_tickets(
    db: Session, *, company_id: uuid.UUID | None, limit: int = 5
) -> list[Ticket]:
    """Fetch top N most recently updated tickets within scope."""
    stmt = (
        select(Ticket)
        .options(
            joinedload(Ticket.company),
            joinedload(Ticket.contact),
            joinedload(Ticket.assigned_to),
            joinedload(Ticket.sla_tracking),
        )
        .order_by(Ticket.updated_at.desc())
        .limit(limit)
    )
    if company_id is not None:
        stmt = stmt.where(Ticket.company_id == company_id)
    return list(db.scalars(stmt).all())
