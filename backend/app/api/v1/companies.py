import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import TenantScope, get_tenant_scope, require_roles
from app.db.session import get_db
from app.models.enums import UserRole
from app.schemas.company import (
    CompanyCreateRequest,
    CompanyListResponse,
    CompanyResponse,
    CompanyUpdateRequest,
)
from app.services import company_service

router = APIRouter(prefix="/companies", tags=["Companies"])


@router.get(
    "",
    response_model=CompanyListResponse,
    dependencies=[Depends(require_roles(UserRole.AGENT, UserRole.TEAM_LEAD, UserRole.ADMIN))],
)
def list_companies(
    is_active: bool | None = None,
    q: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> CompanyListResponse:
    """Search and paginate companies for internal support staff."""
    items, total = company_service.list_companies(
        db, is_active=is_active, q=q, skip=skip, limit=limit
    )
    return CompanyListResponse(
        items=[CompanyResponse.model_validate(item) for item in items],
        total=total,
    )


@router.get("/{company_id}", response_model=CompanyResponse)
def get_company(
    company_id: uuid.UUID,
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> CompanyResponse:
    """View company details (customers may only view their own company)."""
    company = company_service.get_company(db, company_id=company_id, tenant=tenant)
    return CompanyResponse.model_validate(company)


@router.post(
    "",
    response_model=CompanyResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.ADMIN))],
)
def create_company(
    payload: CompanyCreateRequest,
    db: Session = Depends(get_db),
) -> CompanyResponse:
    """Admin-only company creation."""
    company = company_service.create_company(db, payload)
    return CompanyResponse.model_validate(company)


@router.patch(
    "/{company_id}",
    response_model=CompanyResponse,
    dependencies=[Depends(require_roles(UserRole.ADMIN))],
)
def update_company(
    company_id: uuid.UUID,
    payload: CompanyUpdateRequest,
    db: Session = Depends(get_db),
) -> CompanyResponse:
    """Admin-only company modification."""
    company = company_service.update_company(db, company_id=company_id, payload=payload)
    return CompanyResponse.model_validate(company)
