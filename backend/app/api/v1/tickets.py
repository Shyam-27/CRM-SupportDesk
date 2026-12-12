import uuid

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import TenantScope, get_tenant_scope, require_roles
from app.db.session import get_db
from app.models.enums import (
    TicketCategory,
    TicketPriority,
    TicketStatus,
    UserRole,
)
from app.models.user import User
from app.schemas.attachment import AttachmentResponse
from app.schemas.ticket import (
    TicketAssignRequest,
    TicketCloseRequest,
    TicketCommentCreateRequest,
    TicketCommentResponse,
    TicketCreateRequest,
    TicketDetailResponse,
    TicketHistoryResponse,
    TicketListResponse,
    TicketReopenRequest,
    TicketUpdateRequest,
)
from app.services import attachment_service, ticket_service

router = APIRouter(prefix="/tickets", tags=["Tickets"])


@router.get("", response_model=TicketListResponse)
def list_tickets(
    company_id: uuid.UUID | None = None,
    status: TicketStatus | None = None,
    priority: TicketPriority | None = None,
    category: TicketCategory | None = None,
    assigned_to_id: uuid.UUID | None = None,
    unassigned: bool | None = None,
    sla_breached: bool | None = None,
    q: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> TicketListResponse:
    """List tickets with filters and mandatory customer tenant scoping."""
    items, total = ticket_service.list_tickets(
        db,
        tenant=tenant,
        requested_company_id=company_id,
        ticket_status=status,
        priority=priority,
        category=category,
        assigned_to_id=assigned_to_id,
        unassigned=unassigned,
        sla_breached=sla_breached,
        q=q,
        skip=skip,
        limit=limit,
    )
    return TicketListResponse(
        items=[ticket_service.serialize_ticket_summary(item) for item in items],
        total=total,
    )


@router.post(
    "",
    response_model=TicketDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_ticket(
    payload: TicketCreateRequest,
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> TicketDetailResponse:
    """Create a ticket, initialize SLA tracking snapshot, and optionally auto-assign."""
    ticket = ticket_service.create_ticket(db, payload=payload, tenant=tenant)
    return ticket_service.serialize_ticket_detail(ticket, is_customer=tenant.is_customer)


@router.get("/{ticket_id}", response_model=TicketDetailResponse)
def get_ticket(
    ticket_id: uuid.UUID,
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> TicketDetailResponse:
    """Retrieve full ticket detail (internal notes stripped for customers)."""
    ticket = ticket_service.get_ticket_detail(db, ticket_id=ticket_id, tenant=tenant)
    return ticket_service.serialize_ticket_detail(ticket, is_customer=tenant.is_customer)


@router.patch("/{ticket_id}", response_model=TicketDetailResponse)
def update_ticket(
    ticket_id: uuid.UUID,
    payload: TicketUpdateRequest,
    current_user: User = Depends(
        require_roles(UserRole.AGENT, UserRole.TEAM_LEAD, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> TicketDetailResponse:
    """Update ticket fields or status with optimistic locking and state machine checks."""
    staff_scope = TenantScope(user=current_user, scoped_company_id=None)
    ticket = ticket_service.update_ticket(
        db, ticket_id=ticket_id, payload=payload, tenant=staff_scope
    )
    return ticket_service.serialize_ticket_detail(ticket, is_customer=False)


@router.post("/{ticket_id}/assign", response_model=TicketDetailResponse)
def assign_ticket(
    ticket_id: uuid.UUID,
    payload: TicketAssignRequest,
    current_user: User = Depends(
        require_roles(UserRole.AGENT, UserRole.TEAM_LEAD, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> TicketDetailResponse:
    """Assign ticket manually, via self-claim, or via race-safe round-robin."""
    ticket = ticket_service.assign_ticket(
        db, ticket_id=ticket_id, payload=payload, current_user=current_user
    )
    return ticket_service.serialize_ticket_detail(ticket, is_customer=False)


@router.post("/{ticket_id}/reopen", response_model=TicketDetailResponse)
def reopen_ticket(
    ticket_id: uuid.UUID,
    payload: TicketReopenRequest,
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> TicketDetailResponse:
    """Reopen a resolved ticket within 7 days of resolution (closed tickets rejected)."""
    ticket = ticket_service.reopen_ticket(
        db,
        ticket_id=ticket_id,
        version=payload.version,
        reason=payload.reason,
        tenant=tenant,
    )
    return ticket_service.serialize_ticket_detail(ticket, is_customer=tenant.is_customer)


@router.post("/{ticket_id}/close", response_model=TicketDetailResponse)
def close_ticket(
    ticket_id: uuid.UUID,
    payload: TicketCloseRequest,
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> TicketDetailResponse:
    """Manually close a resolved ticket (terminal state)."""
    ticket = ticket_service.close_ticket(
        db,
        ticket_id=ticket_id,
        version=payload.version,
        tenant=tenant,
    )
    return ticket_service.serialize_ticket_detail(ticket, is_customer=tenant.is_customer)


@router.get("/{ticket_id}/comments", response_model=list[TicketCommentResponse])
def list_comments(
    ticket_id: uuid.UUID,
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> list[TicketCommentResponse]:
    """List ticket comments (internal notes strictly excluded for customers)."""
    comments = ticket_service.list_comments(db, ticket_id=ticket_id, tenant=tenant)
    return [ticket_service.serialize_comment(c) for c in comments]


@router.post(
    "/{ticket_id}/comments",
    response_model=TicketCommentResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_comment(
    ticket_id: uuid.UUID,
    payload: TicketCommentCreateRequest,
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> TicketCommentResponse:
    """Add public reply or staff-only internal note (customers cannot post internal notes)."""
    comment = ticket_service.add_comment(
        db, ticket_id=ticket_id, payload=payload, tenant=tenant
    )
    return ticket_service.serialize_comment(comment)


@router.get("/{ticket_id}/history", response_model=list[TicketHistoryResponse])
def list_history(
    ticket_id: uuid.UUID,
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> list[TicketHistoryResponse]:
    """Retrieve immutable ticket audit history (internal-note events hidden from customers)."""
    history = ticket_service.list_history(db, ticket_id=ticket_id, tenant=tenant)
    return [ticket_service.serialize_history(h) for h in history]


@router.get("/{ticket_id}/attachments", response_model=list[AttachmentResponse])
def list_attachments(
    ticket_id: uuid.UUID,
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> list[AttachmentResponse]:
    """List attachment metadata for a tenant-authorized ticket."""
    items = attachment_service.list_attachments(
        db, ticket_id=ticket_id, tenant=tenant
    )
    return [AttachmentResponse.model_validate(item) for item in items]


@router.post(
    "/{ticket_id}/attachments",
    response_model=AttachmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_attachment(
    ticket_id: uuid.UUID,
    file: UploadFile = File(...),
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> AttachmentResponse:
    """Validate and store a ticket attachment securely."""
    attachment = await attachment_service.upload_attachment(
        db, ticket_id=ticket_id, upload=file, tenant=tenant
    )
    return AttachmentResponse.model_validate(attachment)


@router.get("/{ticket_id}/attachments/{attachment_id}/download")
def download_attachment(
    ticket_id: uuid.UUID,
    attachment_id: uuid.UUID,
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Authenticated attachment download with safe Content-Disposition and nosniff headers."""
    attachment, file_path = attachment_service.get_attachment_for_download(
        db,
        ticket_id=ticket_id,
        attachment_id=attachment_id,
        tenant=tenant,
    )
    safe_name = attachment_service.safe_download_filename(attachment.original_filename)
    return FileResponse(
        path=file_path,
        media_type=attachment.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
