import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import TenantScope, get_tenant_scope, require_roles
from app.db.session import get_db
from app.models.enums import UserRole
from app.schemas.contact import (
    ContactCreateRequest,
    ContactListResponse,
    ContactResponse,
    ContactTicketHistoryResponse,
    ContactTicketSummaryResponse,
    ContactUpdateRequest,
)
from app.services import contact_service

router = APIRouter(prefix="/contacts", tags=["Contacts"])


@router.get("", response_model=ContactListResponse)
def list_contacts(
    company_id: uuid.UUID | None = None,
    is_active: bool | None = None,
    q: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> ContactListResponse:
    """List contacts strictly scoped to the caller's company for customers."""
    items, total = contact_service.list_contacts(
        db,
        tenant=tenant,
        requested_company_id=company_id,
        is_active=is_active,
        q=q,
        skip=skip,
        limit=limit,
    )
    return ContactListResponse(
        items=[ContactResponse.model_validate(item) for item in items],
        total=total,
    )


@router.get("/{contact_id}", response_model=ContactResponse)
def get_contact(
    contact_id: uuid.UUID,
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> ContactResponse:
    """View contact details (customers cannot access contacts of other companies)."""
    contact = contact_service.get_contact(db, contact_id=contact_id, tenant=tenant)
    return ContactResponse.model_validate(contact)


@router.get("/{contact_id}/tickets", response_model=ContactTicketHistoryResponse)
def get_contact_tickets(
    contact_id: uuid.UUID,
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> ContactTicketHistoryResponse:
    """Display read-only ticket history for a tenant-authorized contact."""
    contact, tickets = contact_service.get_contact_ticket_history(
        db, contact_id=contact_id, tenant=tenant
    )
    return ContactTicketHistoryResponse(
        contact=ContactResponse.model_validate(contact),
        tickets=[ContactTicketSummaryResponse.model_validate(t) for t in tickets],
    )


@router.post(
    "",
    response_model=ContactResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.AGENT, UserRole.TEAM_LEAD, UserRole.ADMIN))],
)
def create_contact(
    payload: ContactCreateRequest,
    db: Session = Depends(get_db),
) -> ContactResponse:
    """Staff creation of a contact under a valid company."""
    contact = contact_service.create_contact(db, payload)
    return ContactResponse.model_validate(contact)


@router.patch(
    "/{contact_id}",
    response_model=ContactResponse,
    dependencies=[Depends(require_roles(UserRole.AGENT, UserRole.TEAM_LEAD, UserRole.ADMIN))],
)
def update_contact(
    contact_id: uuid.UUID,
    payload: ContactUpdateRequest,
    db: Session = Depends(get_db),
) -> ContactResponse:
    """Staff update of contact fields (company reassignment prohibited)."""
    contact = contact_service.update_contact(db, contact_id=contact_id, payload=payload)
    return ContactResponse.model_validate(contact)
