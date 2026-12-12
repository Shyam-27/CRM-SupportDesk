from datetime import datetime, timedelta, timezone
import uuid

from fastapi import status
from sqlalchemy.orm import Session

from app.api.deps import TenantScope
from app.core.exceptions import AppException
from app.models.contact import Contact
from app.models.enums import (
    AssignmentType,
    NotificationType,
    TicketCategory,
    TicketPriority,
    TicketStatus,
    UserRole,
)
from app.models.sla_tracking import SLATracking
from app.models.ticket import Ticket
from app.models.ticket_assignment import TicketAssignment
from app.models.ticket_comment import TicketComment
from app.models.ticket_history import TicketHistory
from app.models.user import User
from app.repositories import (
    company_repository,
    contact_repository,
    ticket_repository,
    user_repository,
)
from app.schemas.ticket import (
    SLATrackingSummaryResponse,
    TicketAssignRequest,
    TicketAttachmentSummaryResponse,
    TicketCommentCreateRequest,
    TicketCommentResponse,
    TicketCreateRequest,
    TicketDetailResponse,
    TicketHistoryResponse,
    TicketSummaryResponse,
    TicketUpdateRequest,
)

REOPEN_WINDOW = timedelta(days=7)

ALLOWED_TRANSITIONS: dict[TicketStatus, frozenset[TicketStatus]] = {
    TicketStatus.NEW: frozenset({TicketStatus.OPEN, TicketStatus.IN_PROGRESS}),
    TicketStatus.OPEN: frozenset(
        {
            TicketStatus.IN_PROGRESS,
            TicketStatus.WAITING_ON_CUSTOMER,
            TicketStatus.RESOLVED,
        }
    ),
    TicketStatus.IN_PROGRESS: frozenset(
        {
            TicketStatus.OPEN,
            TicketStatus.WAITING_ON_CUSTOMER,
            TicketStatus.RESOLVED,
        }
    ),
    TicketStatus.WAITING_ON_CUSTOMER: frozenset(
        {TicketStatus.OPEN, TicketStatus.IN_PROGRESS, TicketStatus.RESOLVED}
    ),
    TicketStatus.RESOLVED: frozenset({TicketStatus.CLOSED, TicketStatus.OPEN}),
    TicketStatus.CLOSED: frozenset(),
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _assert_version_matches(ticket: Ticket, expected_version: int) -> None:
    if ticket.version != expected_version:
        raise AppException(
            code="CONFLICT_OPTIMISTIC_LOCK",
            message="Ticket was modified by another user. Refresh and retry.",
            status_code=status.HTTP_409_CONFLICT,
            details={"current_version": ticket.version},
        )


def _assert_reopen_window(ticket: Ticket, now: datetime) -> None:
    if ticket.status == TicketStatus.CLOSED:
        raise AppException(
            code="TICKET_CLOSED",
            message="Closed tickets cannot be reopened.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    if ticket.status != TicketStatus.RESOLVED:
        raise AppException(
            code="INVALID_STATUS_TRANSITION",
            message="Only resolved tickets can be reopened.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    if ticket.resolved_at is None or (now - ticket.resolved_at) > REOPEN_WINDOW:
        raise AppException(
            code="REOPEN_WINDOW_EXPIRED",
            message="Tickets can only be reopened within 7 days of resolution.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )


def _pause_sla(sla: SLATracking | None, now: datetime) -> None:
    if sla is not None and not sla.is_paused:
        sla.is_paused = True
        sla.paused_at = now


def _resume_sla(sla: SLATracking | None, now: datetime) -> None:
    if sla is not None and sla.is_paused and sla.paused_at is not None:
        delta = max(timedelta(0), now - sla.paused_at)
        sla.total_paused_seconds += int(delta.total_seconds())
        sla.resolution_due_at = sla.resolution_due_at + delta
        if sla.first_responded_at is None:
            sla.first_response_due_at = sla.first_response_due_at + delta
        sla.is_paused = False
        sla.paused_at = None


def _record_history(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    event_type: str,
    field_name: str | None = None,
    old_value: str | None = None,
    new_value: str | None = None,
    metadata_json: dict | None = None,
) -> None:
    db.add(
        TicketHistory(
            ticket_id=ticket_id,
            actor_id=actor_id,
            event_type=event_type,
            field_name=field_name,
            old_value=old_value,
            new_value=new_value,
            metadata_json=metadata_json,
        )
    )


def _apply_status_transition(
    db: Session,
    *,
    ticket: Ticket,
    target_status: TicketStatus,
    actor_id: uuid.UUID | None,
    now: datetime,
    reason: str | None = None,
) -> bool:
    """Validate and apply status transition with SLA pause/resume and audit logging."""
    current = ticket.status
    if target_status == current:
        return False

    if current == TicketStatus.CLOSED:
        raise AppException(
            code="TICKET_CLOSED",
            message="Closed tickets are terminal and cannot be reopened or transitioned.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    if target_status == TicketStatus.OPEN and current == TicketStatus.RESOLVED:
        _assert_reopen_window(ticket, now)
    elif target_status not in ALLOWED_TRANSITIONS[current]:
        raise AppException(
            code="INVALID_STATUS_TRANSITION",
            message=f"Transition from '{current.value}' to '{target_status.value}' is not allowed.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    sla = ticket.sla_tracking

    if current == TicketStatus.WAITING_ON_CUSTOMER:
        _resume_sla(sla, now)

    if current == TicketStatus.RESOLVED and target_status == TicketStatus.OPEN:
        if ticket.resolved_at is not None and sla is not None:
            resolved_span = max(timedelta(0), now - ticket.resolved_at)
            sla.total_paused_seconds += int(resolved_span.total_seconds())
            sla.resolution_due_at = sla.resolution_due_at + resolved_span
            sla.resolved_at = None
        ticket.resolved_at = None
        ticket.reopened_count += 1
        event_type = "reopened"
    elif target_status == TicketStatus.WAITING_ON_CUSTOMER:
        _pause_sla(sla, now)
        event_type = "status_changed"
    elif target_status == TicketStatus.RESOLVED:
        ticket.resolved_at = now
        if sla is not None:
            sla.resolved_at = now
            if now > sla.resolution_due_at:
                sla.resolution_breached = True
        event_type = "status_changed"
    elif target_status == TicketStatus.CLOSED:
        ticket.closed_at = now
        event_type = "closed"
    else:
        event_type = "status_changed"

    ticket.status = target_status
    _record_history(
        db,
        ticket_id=ticket.id,
        actor_id=actor_id,
        event_type=event_type,
        field_name="status",
        old_value=current.value,
        new_value=target_status.value,
        metadata_json={"reason": reason} if reason else None,
    )
    return True


def _assign_to_agent(
    db: Session,
    *,
    ticket: Ticket,
    agent: User,
    assigned_by_id: uuid.UUID | None,
    assignment_type: AssignmentType,
    now: datetime,
) -> TicketAssignment:
    previous_agent_id = str(ticket.assigned_to_id) if ticket.assigned_to_id else None
    ticket_repository.deactivate_active_assignments(
        db, ticket_id=ticket.id, unassigned_at=now
    )
    assignment = TicketAssignment(
        ticket_id=ticket.id,
        agent_id=agent.id,
        assigned_by_id=assigned_by_id,
        assignment_type=assignment_type,
        is_active=True,
        assigned_at=now,
    )
    db.add(assignment)
    db.flush()

    ticket.assigned_to_id = agent.id
    agent.last_assigned_at = now

    if ticket.status == TicketStatus.NEW:
        _apply_status_transition(
            db,
            ticket=ticket,
            target_status=TicketStatus.OPEN,
            actor_id=assigned_by_id,
            now=now,
        )

    _record_history(
        db,
        ticket_id=ticket.id,
        actor_id=assigned_by_id,
        event_type="assigned",
        field_name="assigned_to_id",
        old_value=previous_agent_id,
        new_value=str(agent.id),
        metadata_json={
            "agent_name": agent.full_name,
            "assignment_type": assignment_type.value,
        },
    )
    ticket_repository.create_notification_idempotent(
        db,
        user_id=agent.id,
        ticket_id=ticket.id,
        notification_type=NotificationType.TICKET_ASSIGNED,
        title=f"Ticket {ticket.ticket_number} assigned",
        message=f"Ticket '{ticket.title}' has been assigned to you ({assignment_type.value}).",
        idempotency_key=f"ticket_assigned:{ticket.id}:{assignment.id}",
    )
    return assignment


def _resolve_company_and_contact_for_creation(
    db: Session,
    *,
    tenant: TenantScope,
    payload: TicketCreateRequest,
) -> tuple[uuid.UUID, uuid.UUID]:
    if tenant.is_customer:
        assert tenant.scoped_company_id is not None
        if (
            payload.company_id is not None
            and payload.company_id != tenant.scoped_company_id
        ):
            raise AppException(
                code="FORBIDDEN",
                message="Customers cannot create tickets for another company.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        company_id = tenant.scoped_company_id

        if payload.contact_id is not None:
            contact = contact_repository.get_contact_by_id(
                db, payload.contact_id, scoped_company_id=company_id
            )
            if contact is None:
                raise AppException(
                    code="CONTACT_NOT_FOUND",
                    message="Contact not found for your company.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            return company_id, contact.id

        if tenant.user.contact_id is not None:
            return company_id, tenant.user.contact_id

        existing = contact_repository.get_contact_by_company_and_email(
            db, company_id=company_id, email=tenant.user.email
        )
        if existing is None:
            existing = Contact(
                company_id=company_id,
                full_name=tenant.user.full_name,
                email=tenant.user.email,
                is_active=True,
            )
            db.add(existing)
            db.flush()
        tenant.user.contact_id = existing.id
        return company_id, existing.id

    # Staff creation path
    if payload.contact_id is None:
        raise AppException(
            code="CONTACT_REQUIRED",
            message="Staff ticket creation requires a valid contact_id.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    contact = contact_repository.get_contact_by_id(db, payload.contact_id)
    if contact is None:
        raise AppException(
            code="CONTACT_NOT_FOUND",
            message="Referenced contact was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if payload.company_id is not None and payload.company_id != contact.company_id:
        raise AppException(
            code="INVALID_CONTACT_COMPANY",
            message="Provided company_id does not match the contact's company.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    company = company_repository.get_company_by_id(db, contact.company_id)
    if company is None or not company.is_active:
        raise AppException(
            code="COMPANY_INACTIVE",
            message="Target company is inactive or unavailable.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    return contact.company_id, contact.id


def serialize_ticket_summary(ticket: Ticket) -> TicketSummaryResponse:
    sla = (
        SLATrackingSummaryResponse.model_validate(ticket.sla_tracking)
        if ticket.sla_tracking is not None
        else None
    )
    return TicketSummaryResponse(
        id=ticket.id,
        ticket_number=ticket.ticket_number,
        company_id=ticket.company_id,
        company_name=ticket.company.name,
        contact_id=ticket.contact_id,
        contact_name=ticket.contact.full_name,
        created_by_id=ticket.created_by_id,
        assigned_to_id=ticket.assigned_to_id,
        assigned_to_name=ticket.assigned_to.full_name if ticket.assigned_to else None,
        title=ticket.title,
        category=ticket.category,
        priority=ticket.priority,
        status=ticket.status,
        version=ticket.version,
        first_responded_at=ticket.first_responded_at,
        resolved_at=ticket.resolved_at,
        closed_at=ticket.closed_at,
        reopened_count=ticket.reopened_count,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
        sla_tracking=sla,
    )


def serialize_comment(comment: TicketComment) -> TicketCommentResponse:
    return TicketCommentResponse(
        id=comment.id,
        ticket_id=comment.ticket_id,
        author_id=comment.author_id,
        author_name=comment.author.full_name,
        author_role=comment.author.role,
        body=comment.body,
        is_internal=comment.is_internal,
        created_at=comment.created_at,
    )


def serialize_history(entry: TicketHistory) -> TicketHistoryResponse:
    return TicketHistoryResponse(
        id=entry.id,
        ticket_id=entry.ticket_id,
        actor_id=entry.actor_id,
        actor_name=entry.actor.full_name if entry.actor else None,
        event_type=entry.event_type,
        field_name=entry.field_name,
        old_value=entry.old_value,
        new_value=entry.new_value,
        metadata_json=entry.metadata_json,
        created_at=entry.created_at,
    )


def serialize_ticket_detail(
    ticket: Ticket, *, is_customer: bool
) -> TicketDetailResponse:
    summary = serialize_ticket_summary(ticket)
    visible_comments = [
        serialize_comment(c)
        for c in sorted(ticket.comments, key=lambda item: item.created_at)
        if not (is_customer and c.is_internal)
    ]
    visible_history = [
        serialize_history(h)
        for h in sorted(ticket.history, key=lambda item: item.created_at)
        if not (is_customer and h.event_type == "internal_note_added")
    ]
    attachments = [
        TicketAttachmentSummaryResponse.model_validate(a)
        for a in sorted(ticket.attachments, key=lambda item: item.created_at)
    ]
    return TicketDetailResponse(
        **summary.model_dump(),
        description=ticket.description,
        comments=visible_comments,
        history=visible_history,
        attachments=attachments,
    )


def list_tickets(
    db: Session,
    *,
    tenant: TenantScope,
    requested_company_id: uuid.UUID | None = None,
    ticket_status: TicketStatus | None = None,
    priority: TicketPriority | None = None,
    category: TicketCategory | None = None,
    assigned_to_id: uuid.UUID | None = None,
    unassigned: bool | None = None,
    sla_breached: bool | None = None,
    q: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[Ticket], int]:
    effective_company_id = tenant.resolve_company_filter(requested_company_id)
    return ticket_repository.list_tickets(
        db,
        company_id=effective_company_id,
        status=ticket_status,
        priority=priority,
        category=category,
        assigned_to_id=assigned_to_id,
        unassigned=unassigned,
        sla_breached=sla_breached,
        q=q,
        skip=skip,
        limit=limit,
    )


def get_ticket_detail(
    db: Session, *, ticket_id: uuid.UUID, tenant: TenantScope
) -> Ticket:
    ticket = ticket_repository.get_ticket_by_id(
        db,
        ticket_id,
        scoped_company_id=tenant.scoped_company_id,
        with_details=True,
    )
    if ticket is None:
        raise AppException(
            code="TICKET_NOT_FOUND",
            message="Ticket not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return ticket


def create_ticket(
    db: Session, *, payload: TicketCreateRequest, tenant: TenantScope
) -> Ticket:
    now = _utc_now()
    company_id, contact_id = _resolve_company_and_contact_for_creation(
        db, tenant=tenant, payload=payload
    )

    policy = ticket_repository.get_active_sla_policy(db, payload.priority)
    if policy is None:
        raise AppException(
            code="SLA_POLICY_NOT_FOUND",
            message=f"No active SLA policy configured for priority '{payload.priority.value}'.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    ticket_number = ticket_repository.next_ticket_number(db)
    ticket = Ticket(
        ticket_number=ticket_number,
        company_id=company_id,
        contact_id=contact_id,
        created_by_id=tenant.user.id,
        title=payload.title,
        description=payload.description,
        category=payload.category,
        priority=payload.priority,
        status=TicketStatus.NEW,
        version=1,
    )
    db.add(ticket)
    db.flush()

    sla = SLATracking(
        ticket_id=ticket.id,
        policy_id=policy.id,
        policy_name=policy.name,
        snapshot_first_response_minutes=policy.first_response_minutes,
        snapshot_resolution_minutes=policy.resolution_minutes,
        first_response_due_at=now + timedelta(minutes=policy.first_response_minutes),
        resolution_due_at=now + timedelta(minutes=policy.resolution_minutes),
        is_paused=False,
    )
    db.add(sla)
    ticket.sla_tracking = sla

    _record_history(
        db,
        ticket_id=ticket.id,
        actor_id=tenant.user.id,
        event_type="created",
        new_value=TicketStatus.NEW.value,
        metadata_json={
            "ticket_number": ticket_number,
            "priority": payload.priority.value,
            "category": payload.category.value,
        },
    )

    if payload.auto_assign:
        agent = ticket_repository.get_next_round_robin_agent_for_update(db)
        if agent is not None:
            _assign_to_agent(
                db,
                ticket=ticket,
                agent=agent,
                assigned_by_id=None,
                assignment_type=AssignmentType.ROUND_ROBIN,
                now=now,
            )
        else:
            _record_history(
                db,
                ticket_id=ticket.id,
                actor_id=None,
                event_type="auto_assign_skipped",
                metadata_json={"reason": "No active and available agents."},
            )

    for lead in ticket_repository.list_active_team_leads(db):
        ticket_repository.create_notification_idempotent(
            db,
            user_id=lead.id,
            ticket_id=ticket.id,
            notification_type=NotificationType.NEW_TICKET,
            title=f"New ticket {ticket_number}",
            message=f"{payload.priority.value.upper()} ticket created: {payload.title}",
            idempotency_key=f"new_ticket:{ticket.id}:{lead.id}",
        )

    db.commit()
    return get_ticket_detail(db, ticket_id=ticket.id, tenant=tenant)


def update_ticket(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    payload: TicketUpdateRequest,
    tenant: TenantScope,
) -> Ticket:
    now = _utc_now()
    ticket = ticket_repository.get_ticket_by_id_for_update(
        db, ticket_id, scoped_company_id=tenant.scoped_company_id
    )
    if ticket is None:
        raise AppException(
            code="TICKET_NOT_FOUND",
            message="Ticket not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    _assert_version_matches(ticket, payload.version)

    if ticket.status == TicketStatus.CLOSED and payload.status != TicketStatus.CLOSED:
        raise AppException(
            code="TICKET_CLOSED",
            message="Closed tickets cannot be modified.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    fields_set = payload.model_fields_set
    changed = False

    if "title" in fields_set and payload.title is not None and payload.title != ticket.title:
        _record_history(
            db,
            ticket_id=ticket.id,
            actor_id=tenant.user.id,
            event_type="title_changed",
            field_name="title",
            old_value=ticket.title,
            new_value=payload.title,
        )
        ticket.title = payload.title
        changed = True

    if (
        "description" in fields_set
        and payload.description is not None
        and payload.description != ticket.description
    ):
        _record_history(
            db,
            ticket_id=ticket.id,
            actor_id=tenant.user.id,
            event_type="description_changed",
            field_name="description",
        )
        ticket.description = payload.description
        changed = True

    if (
        "category" in fields_set
        and payload.category is not None
        and payload.category != ticket.category
    ):
        _record_history(
            db,
            ticket_id=ticket.id,
            actor_id=tenant.user.id,
            event_type="category_changed",
            field_name="category",
            old_value=ticket.category.value,
            new_value=payload.category.value,
        )
        ticket.category = payload.category
        changed = True

    if (
        "priority" in fields_set
        and payload.priority is not None
        and payload.priority != ticket.priority
    ):
        _record_history(
            db,
            ticket_id=ticket.id,
            actor_id=tenant.user.id,
            event_type="priority_changed",
            field_name="priority",
            old_value=ticket.priority.value,
            new_value=payload.priority.value,
        )
        ticket.priority = payload.priority
        changed = True

    if "status" in fields_set and payload.status is not None:
        if _apply_status_transition(
            db,
            ticket=ticket,
            target_status=payload.status,
            actor_id=tenant.user.id,
            now=now,
        ):
            changed = True

    if changed:
        ticket.version += 1

    db.commit()
    return get_ticket_detail(db, ticket_id=ticket.id, tenant=tenant)


def assign_ticket(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    payload: TicketAssignRequest,
    current_user: User,
) -> Ticket:
    now = _utc_now()

    if current_user.role == UserRole.AGENT:
        if payload.mode == "round_robin":
            raise AppException(
                code="FORBIDDEN",
                message="Only Team Leads and Admins can trigger round-robin assignment.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        if payload.mode == "manual" and payload.agent_id != current_user.id:
            raise AppException(
                code="FORBIDDEN",
                message="Agents can only self-claim tickets.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    ticket = ticket_repository.get_ticket_by_id_for_update(db, ticket_id)
    if ticket is None:
        raise AppException(
            code="TICKET_NOT_FOUND",
            message="Ticket not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    _assert_version_matches(ticket, payload.version)

    if ticket.status == TicketStatus.CLOSED:
        raise AppException(
            code="TICKET_CLOSED",
            message="Closed tickets cannot be assigned.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    if current_user.role == UserRole.AGENT and ticket.assigned_to_id not in (
        None,
        current_user.id,
    ):
        raise AppException(
            code="FORBIDDEN",
            message="Agents cannot reassign tickets already owned by another agent.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    if payload.mode == "round_robin":
        target_agent = ticket_repository.get_next_round_robin_agent_for_update(db)
        if target_agent is None:
            raise AppException(
                code="NO_AVAILABLE_AGENTS",
                message="No active and available agents found for round-robin assignment.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        assignment_type = AssignmentType.ROUND_ROBIN
        assigned_by_id = current_user.id
    elif payload.mode == "claim":
        target_agent = user_repository.get_user_by_id(db, current_user.id)
        if target_agent is None or not target_agent.is_active:
            raise AppException(
                code="AGENT_UNAVAILABLE",
                message="Your account is not eligible to claim this ticket.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        assignment_type = AssignmentType.CLAIM
        assigned_by_id = current_user.id
    else:
        assert payload.agent_id is not None
        target_agent = user_repository.get_user_by_id(db, payload.agent_id)
        if (
            target_agent is None
            or not target_agent.is_active
            or target_agent.role not in (UserRole.AGENT, UserRole.TEAM_LEAD)
        ):
            raise AppException(
                code="INVALID_ASSIGNEE",
                message="Target assignee must be an active support agent or team lead.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        assignment_type = (
            AssignmentType.CLAIM
            if target_agent.id == current_user.id and current_user.role == UserRole.AGENT
            else AssignmentType.MANUAL
        )
        assigned_by_id = current_user.id

    _assign_to_agent(
        db,
        ticket=ticket,
        agent=target_agent,
        assigned_by_id=assigned_by_id,
        assignment_type=assignment_type,
        now=now,
    )
    ticket.version += 1
    db.commit()

    staff_scope = TenantScope(user=current_user, scoped_company_id=None)
    return get_ticket_detail(db, ticket_id=ticket.id, tenant=staff_scope)


def reopen_ticket(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    version: int,
    reason: str | None,
    tenant: TenantScope,
) -> Ticket:
    now = _utc_now()
    ticket = ticket_repository.get_ticket_by_id_for_update(
        db, ticket_id, scoped_company_id=tenant.scoped_company_id
    )
    if ticket is None:
        raise AppException(
            code="TICKET_NOT_FOUND",
            message="Ticket not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    _assert_version_matches(ticket, version)
    _apply_status_transition(
        db,
        ticket=ticket,
        target_status=TicketStatus.OPEN,
        actor_id=tenant.user.id,
        now=now,
        reason=reason,
    )
    ticket.version += 1
    db.commit()
    return get_ticket_detail(db, ticket_id=ticket.id, tenant=tenant)


def close_ticket(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    version: int,
    tenant: TenantScope,
) -> Ticket:
    now = _utc_now()
    ticket = ticket_repository.get_ticket_by_id_for_update(
        db, ticket_id, scoped_company_id=tenant.scoped_company_id
    )
    if ticket is None:
        raise AppException(
            code="TICKET_NOT_FOUND",
            message="Ticket not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    _assert_version_matches(ticket, version)
    _apply_status_transition(
        db,
        ticket=ticket,
        target_status=TicketStatus.CLOSED,
        actor_id=tenant.user.id,
        now=now,
    )
    ticket.version += 1
    db.commit()
    return get_ticket_detail(db, ticket_id=ticket.id, tenant=tenant)


def list_comments(
    db: Session, *, ticket_id: uuid.UUID, tenant: TenantScope
) -> list[TicketComment]:
    ticket = ticket_repository.get_ticket_by_id(
        db, ticket_id, scoped_company_id=tenant.scoped_company_id
    )
    if ticket is None:
        raise AppException(
            code="TICKET_NOT_FOUND",
            message="Ticket not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return ticket_repository.list_ticket_comments(
        db,
        ticket_id=ticket.id,
        include_internal=not tenant.is_customer,
    )


def add_comment(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    payload: TicketCommentCreateRequest,
    tenant: TenantScope,
) -> TicketComment:
    if tenant.is_customer and payload.is_internal:
        raise AppException(
            code="FORBIDDEN",
            message="Customers are not permitted to create internal notes.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    now = _utc_now()
    ticket = ticket_repository.get_ticket_by_id_for_update(
        db, ticket_id, scoped_company_id=tenant.scoped_company_id
    )
    if ticket is None:
        raise AppException(
            code="TICKET_NOT_FOUND",
            message="Ticket not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    if ticket.status == TicketStatus.CLOSED:
        raise AppException(
            code="TICKET_CLOSED",
            message="Cannot post comments to a closed ticket.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    comment = TicketComment(
        ticket_id=ticket.id,
        author_id=tenant.user.id,
        body=payload.body,
        is_internal=payload.is_internal,
    )
    db.add(comment)
    db.flush()

    event_type = "internal_note_added" if payload.is_internal else "comment_added"
    _record_history(
        db,
        ticket_id=ticket.id,
        actor_id=tenant.user.id,
        event_type=event_type,
        metadata_json={"comment_id": str(comment.id), "is_internal": payload.is_internal},
    )

    sla = ticket.sla_tracking
    if not payload.is_internal:
        if tenant.is_customer:
            if ticket.status == TicketStatus.WAITING_ON_CUSTOMER:
                _apply_status_transition(
                    db,
                    ticket=ticket,
                    target_status=TicketStatus.OPEN,
                    actor_id=tenant.user.id,
                    now=now,
                    reason="Customer replied",
                )
                ticket.version += 1

            recipients = (
                [ticket.assigned_to]
                if ticket.assigned_to is not None and ticket.assigned_to.is_active
                else ticket_repository.list_active_team_leads(db)
            )
            for recipient in recipients:
                ticket_repository.create_notification_idempotent(
                    db,
                    user_id=recipient.id,
                    ticket_id=ticket.id,
                    notification_type=NotificationType.CUSTOMER_REPLY,
                    title=f"Customer replied on {ticket.ticket_number}",
                    message=f"{tenant.user.full_name} replied on '{ticket.title}'.",
                    idempotency_key=f"customer_reply:{comment.id}:{recipient.id}",
                )
        else:
            if ticket.first_responded_at is None:
                ticket.first_responded_at = now
                if sla is not None:
                    sla.first_responded_at = now
                    if now > sla.first_response_due_at and not sla.is_paused:
                        sla.first_response_breached = True

            if ticket.created_by_id != tenant.user.id:
                ticket_repository.create_notification_idempotent(
                    db,
                    user_id=ticket.created_by_id,
                    ticket_id=ticket.id,
                    notification_type=NotificationType.AGENT_REPLY,
                    title=f"Support reply on {ticket.ticket_number}",
                    message=f"{tenant.user.full_name} replied on '{ticket.title}'.",
                    idempotency_key=f"agent_reply:{comment.id}:{ticket.created_by_id}",
                )

    db.commit()
    db.refresh(comment)
    # Ensure author relationship is loaded for response serialization
    _ = comment.author
    return comment


def list_history(
    db: Session, *, ticket_id: uuid.UUID, tenant: TenantScope
) -> list[TicketHistory]:
    ticket = ticket_repository.get_ticket_by_id(
        db, ticket_id, scoped_company_id=tenant.scoped_company_id
    )
    if ticket is None:
        raise AppException(
            code="TICKET_NOT_FOUND",
            message="Ticket not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return ticket_repository.list_ticket_history(
        db,
        ticket_id=ticket.id,
        include_internal_events=not tenant.is_customer,
    )
