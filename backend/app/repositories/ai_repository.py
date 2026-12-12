import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.ai_analysis import AIAnalysis
from app.models.enums import TicketStatus
from app.models.ticket import Ticket
from app.models.ticket_comment import TicketComment
from app.services.ai.base import AIClassificationResult


def get_ticket_for_ai(db: Session, ticket_id: uuid.UUID) -> Ticket | None:
    """Fetch ticket with company and contact metadata for AI context construction."""
    stmt = (
        select(Ticket)
        .options(joinedload(Ticket.company), joinedload(Ticket.contact))
        .where(Ticket.id == ticket_id)
    )
    return db.scalar(stmt)


def get_public_comments(db: Session, ticket_id: uuid.UUID) -> list[TicketComment]:
    """Fetch strictly non-internal comments for a ticket (internal notes excluded)."""
    stmt = (
        select(TicketComment)
        .options(joinedload(TicketComment.author))
        .where(
            TicketComment.ticket_id == ticket_id,
            TicketComment.is_internal.is_(False),
        )
        .order_by(TicketComment.created_at.asc())
    )
    return list(db.scalars(stmt).all())


def get_same_company_resolved_tickets(
    db: Session,
    *,
    company_id: uuid.UUID,
    exclude_ticket_id: uuid.UUID,
    limit: int = 3,
) -> list[tuple[Ticket, str | None]]:
    """Fetch previously resolved tickets strictly within the same company, without internal notes."""
    stmt = (
        select(Ticket)
        .where(
            Ticket.company_id == company_id,
            Ticket.id != exclude_ticket_id,
            Ticket.status.in_((TicketStatus.RESOLVED, TicketStatus.CLOSED)),
        )
        .order_by(Ticket.resolved_at.desc().nulls_last(), Ticket.updated_at.desc())
        .limit(limit)
    )
    resolved_tickets = list(db.scalars(stmt).all())
    results: list[tuple[Ticket, str | None]] = []
    for item in resolved_tickets:
        last_public_reply = db.scalar(
            select(TicketComment.body)
            .where(
                TicketComment.ticket_id == item.id,
                TicketComment.is_internal.is_(False),
            )
            .order_by(TicketComment.created_at.desc())
            .limit(1)
        )
        results.append((item, last_public_reply))
    return results


def create_analysis(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    result: AIClassificationResult,
) -> AIAnalysis:
    """Persist an AI analysis or reply suggestion record in ai_analyses."""
    record = AIAnalysis(
        ticket_id=ticket_id,
        suggested_category=result.suggested_category.value,
        suggested_priority=result.suggested_priority.value,
        sentiment=result.sentiment,
        is_urgent_flagged=result.is_urgent_flagged,
        suggested_reply=result.suggested_reply,
        confidence=result.confidence,
        provider_used=result.provider_used,
        model_name=result.model_name,
        is_fallback=result.is_fallback,
        reasoning=result.reasoning,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def list_analyses_for_ticket(
    db: Session,
    ticket_id: uuid.UUID,
    *,
    skip: int = 0,
    limit: int = 20,
) -> tuple[list[AIAnalysis], int]:
    """Return persisted AI analyses for a ticket ordered newest first."""
    count_stmt = select(func.count(AIAnalysis.id)).where(
        AIAnalysis.ticket_id == ticket_id
    )
    total = int(db.scalar(count_stmt) or 0)
    stmt = (
        select(AIAnalysis)
        .where(AIAnalysis.ticket_id == ticket_id)
        .order_by(AIAnalysis.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    return list(db.scalars(stmt).all()), total
