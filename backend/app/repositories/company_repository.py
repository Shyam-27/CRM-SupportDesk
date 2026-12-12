import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.company import Company


def list_companies(
    db: Session,
    *,
    is_active: bool | None = None,
    q: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[Company], int]:
    """List companies for authorized staff."""
    filters = []
    if is_active is not None:
        filters.append(Company.is_active == is_active)
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                Company.name.ilike(pattern),
                Company.domain.ilike(pattern),
                Company.industry.ilike(pattern),
            )
        )

    base_stmt = select(Company).where(*filters)
    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    items = list(
        db.scalars(
            base_stmt.order_by(Company.name.asc()).offset(skip).limit(limit)
        ).all()
    )
    return items, total


def get_company_by_id(
    db: Session,
    company_id: uuid.UUID,
    *,
    scoped_company_id: uuid.UUID | None = None,
) -> Company | None:
    """Fetch company by ID with optional customer tenant scoping."""
    stmt = select(Company).where(Company.id == company_id)
    if scoped_company_id is not None:
        stmt = stmt.where(Company.id == scoped_company_id)
    return db.scalar(stmt)


def get_company_by_name(db: Session, name: str) -> Company | None:
    return db.scalar(
        select(Company).where(func.lower(Company.name) == name.strip().lower())
    )
