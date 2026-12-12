import uuid

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import TenantScope
from app.core.exceptions import AppException
from app.models.company import Company
from app.repositories import company_repository
from app.schemas.company import CompanyCreateRequest, CompanyUpdateRequest


def list_companies(
    db: Session,
    *,
    is_active: bool | None = None,
    q: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[Company], int]:
    return company_repository.list_companies(
        db,
        is_active=is_active,
        q=q,
        skip=skip,
        limit=limit,
    )


def get_company(
    db: Session, *, company_id: uuid.UUID, tenant: TenantScope
) -> Company:
    company = company_repository.get_company_by_id(
        db,
        company_id,
        scoped_company_id=tenant.scoped_company_id,
    )
    if company is None:
        raise AppException(
            code="COMPANY_NOT_FOUND",
            message="Company not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return company


def create_company(db: Session, payload: CompanyCreateRequest) -> Company:
    if company_repository.get_company_by_name(db, payload.name) is not None:
        raise AppException(
            code="COMPANY_ALREADY_EXISTS",
            message="A company with this name already exists.",
            status_code=status.HTTP_409_CONFLICT,
        )

    company = Company(
        name=payload.name,
        domain=payload.domain,
        industry=payload.industry,
        plan_tier=payload.plan_tier,
        is_active=payload.is_active,
    )
    db.add(company)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppException(
            code="COMPANY_ALREADY_EXISTS",
            message="A company with this name already exists.",
            status_code=status.HTTP_409_CONFLICT,
        ) from exc
    db.refresh(company)
    return company


def update_company(
    db: Session, *, company_id: uuid.UUID, payload: CompanyUpdateRequest
) -> Company:
    company = company_repository.get_company_by_id(db, company_id)
    if company is None:
        raise AppException(
            code="COMPANY_NOT_FOUND",
            message="Company not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    fields_set = payload.model_fields_set
    if "name" in fields_set and payload.name is not None:
        existing = company_repository.get_company_by_name(db, payload.name)
        if existing is not None and existing.id != company.id:
            raise AppException(
                code="COMPANY_ALREADY_EXISTS",
                message="A company with this name already exists.",
                status_code=status.HTTP_409_CONFLICT,
            )
        company.name = payload.name
    if "domain" in fields_set:
        company.domain = payload.domain
    if "industry" in fields_set:
        company.industry = payload.industry
    if "plan_tier" in fields_set and payload.plan_tier is not None:
        company.plan_tier = payload.plan_tier
    if "is_active" in fields_set and payload.is_active is not None:
        company.is_active = payload.is_active

    db.commit()
    db.refresh(company)
    return company
