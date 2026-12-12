import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import TenantScope, get_current_user, get_tenant_scope, require_roles
from app.db.session import get_db
from app.models.enums import TicketPriority, UserRole
from app.schemas.sla import (
    SLABreachListResponse,
    SLAPolicyCreateRequest,
    SLAPolicyResponse,
    SLAPolicyUpdateRequest,
    TicketSLAStatusResponse,
)
from app.services import sla_service

router = APIRouter(prefix="/sla", tags=["SLA"])


@router.get(
    "/policies",
    response_model=list[SLAPolicyResponse],
    dependencies=[Depends(get_current_user)],
)
def list_sla_policies(db: Session = Depends(get_db)) -> list[SLAPolicyResponse]:
    """List configured SLA rules per priority."""
    policies = sla_service.list_policies(db)
    return [SLAPolicyResponse.model_validate(p) for p in policies]


@router.post(
    "/policies",
    response_model=SLAPolicyResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.ADMIN))],
)
def create_sla_policy(
    payload: SLAPolicyCreateRequest,
    db: Session = Depends(get_db),
) -> SLAPolicyResponse:
    """Admin-only creation of an SLA policy."""
    policy = sla_service.create_policy(db, payload)
    return SLAPolicyResponse.model_validate(policy)


@router.put(
    "/policies/{priority}",
    response_model=SLAPolicyResponse,
    dependencies=[Depends(require_roles(UserRole.ADMIN))],
)
def update_sla_policy(
    priority: TicketPriority,
    payload: SLAPolicyUpdateRequest,
    db: Session = Depends(get_db),
) -> SLAPolicyResponse:
    """Admin-only SLA policy update (preserves existing ticket snapshots)."""
    policy = sla_service.update_policy(db, priority=priority, payload=payload)
    return SLAPolicyResponse.model_validate(policy)


@router.get("/tickets/{ticket_id}", response_model=TicketSLAStatusResponse)
def get_ticket_sla_status(
    ticket_id: uuid.UUID,
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> TicketSLAStatusResponse:
    """Retrieve SLA tracking status for a tenant-authorized ticket."""
    sla = sla_service.get_ticket_sla_status(db, ticket_id=ticket_id, tenant=tenant)
    return sla_service.serialize_sla_status(sla)


@router.get(
    "/breaches",
    response_model=SLABreachListResponse,
    dependencies=[Depends(require_roles(UserRole.TEAM_LEAD, UserRole.ADMIN))],
)
def list_sla_breaches(
    breach_type: str | None = Query(default=None, pattern="^(first_response|resolution)$"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> SLABreachListResponse:
    """List tickets with breached first-response or resolution SLAs (Team Lead & Admin)."""
    items, total = sla_service.list_breaches(
        db, breach_type=breach_type, skip=skip, limit=limit
    )
    return SLABreachListResponse(
        items=[sla_service.serialize_sla_status(item) for item in items],
        total=total,
    )
