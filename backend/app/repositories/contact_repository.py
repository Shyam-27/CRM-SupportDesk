import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.contact import Contact
from app.models.ticket import Ticket


def list_contacts(
    db: Session,
    *,
    company_id: uuid.UUID | None = None,
    is_active: bool | None = None,
    q: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[Contact], int]:
    """List contacts with mandatory company filter for tenant-scoped callers."""
    filters = []
    if company_id is not None:
        filters.append(Contact.company_id == company_id)
    if is_active is not None:
        filters.append(Contact.is_active == is_active)
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                Contact.full_name.ilike(pattern),
                Contact.email.ilike(pattern),
                Contact.job_title.ilike(pattern),
            )
        )

    base_stmt = select(Contact).where(*filters)
    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    items = list(
        db.scalars(
            base_stmt.order_by(Contact.full_name.asc()).offset(skip).limit(limit)
        ).all()
    )
    return items, total


def get_contact_by_id(
    db: Session,
    contact_id: uuid.UUID,
    *,
    scoped_company_id: uuid.UUID | None = None,
) -> Contact | None:
    """Fetch contact by ID enforcing customer company scope in SQL."""
    stmt = select(Contact).where(Contact.id == contact_id)
    if scoped_company_id is not None:
        stmt = stmt.where(Contact.company_id == scoped_company_id)
    return db.scalar(stmt)


def get_contact_by_company_and_email(
    db: Session,
    *,
    company_id: uuid.UUID,
    email: str,
) -> Contact | None:
    return db.scalar(
        select(Contact).where(
            Contact.company_id == company_id,
            Contact.email == email.strip().lower(),
        )
    )


def list_contact_tickets(
    db: Session,
    *,
    contact_id: uuid.UUID,
    company_id: uuid.UUID,
) -> list[Ticket]:
    """Fetch read-only ticket history belonging strictly to contact and company."""
    return list(
        db.scalars(
            select(Ticket)
            .where(
                Ticket.contact_id == contact_id,
                Ticket.company_id == company_id,
            )
            .order_by(Ticket.created_at.desc())
        ).all()
    )
