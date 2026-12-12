from datetime import datetime, timezone
import logging
import uuid

from fastapi import status
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import TenantScope
from app.core.config import get_settings
from app.core.exceptions import AppException
from app.models.enums import NotificationType, TicketPriority
from app.models.sla_policy import SLAPolicy
from app.models.sla_tracking import SLATracking
from app.models.ticket import Ticket
from app.models.ticket_history import TicketHistory
from app.repositories import sla_repository, ticket_repository, user_repository
from app.schemas.sla import (
    SLAPolicyCreateRequest,
    SLAPolicyUpdateRequest,
    TicketSLAStatusResponse,
)

logger = logging.getLogger(__name__)

_RELEASE_LOCK_LUA = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""


def serialize_sla_status(sla: SLATracking) -> TicketSLAStatusResponse:
    ticket = sla.ticket
    return TicketSLAStatusResponse(
        ticket_id=sla.ticket_id,
        ticket_number=ticket.ticket_number,
        company_id=ticket.company_id,
        priority=ticket.priority,
        status=ticket.status,
        policy_name=sla.policy_name,
        snapshot_first_response_minutes=sla.snapshot_first_response_minutes,
        snapshot_resolution_minutes=sla.snapshot_resolution_minutes,
        first_response_due_at=sla.first_response_due_at,
        first_responded_at=sla.first_responded_at,
        first_response_breached=sla.first_response_breached,
        resolution_due_at=sla.resolution_due_at,
        resolved_at=sla.resolved_at,
        resolution_breached=sla.resolution_breached,
        is_paused=sla.is_paused,
        paused_at=sla.paused_at,
        total_paused_seconds=sla.total_paused_seconds,
        escalated_at=sla.escalated_at,
    )


def list_policies(db: Session) -> list[SLAPolicy]:
    return sla_repository.list_sla_policies(db)


def create_policy(db: Session, payload: SLAPolicyCreateRequest) -> SLAPolicy:
    if sla_repository.get_policy_by_priority(db, payload.priority) is not None:
        raise AppException(
            code="SLA_POLICY_EXISTS",
            message=f"An SLA policy already exists for priority '{payload.priority.value}'.",
            status_code=status.HTTP_409_CONFLICT,
        )

    policy = SLAPolicy(
        priority=payload.priority,
        name=payload.name.strip(),
        first_response_minutes=payload.first_response_minutes,
        resolution_minutes=payload.resolution_minutes,
        is_active=payload.is_active,
    )
    db.add(policy)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppException(
            code="SLA_POLICY_EXISTS",
            message=f"An SLA policy already exists for priority '{payload.priority.value}'.",
            status_code=status.HTTP_409_CONFLICT,
        ) from exc
    db.refresh(policy)
    return policy


def update_policy(
    db: Session, *, priority: TicketPriority, payload: SLAPolicyUpdateRequest
) -> SLAPolicy:
    """Update SLA policy targets without altering existing ticket snapshots."""
    policy = sla_repository.get_policy_by_priority(db, priority)
    if policy is None:
        raise AppException(
            code="SLA_POLICY_NOT_FOUND",
            message=f"SLA policy for priority '{priority.value}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    fields_set = payload.model_fields_set
    new_fr = (
        payload.first_response_minutes
        if "first_response_minutes" in fields_set and payload.first_response_minutes is not None
        else policy.first_response_minutes
    )
    new_res = (
        payload.resolution_minutes
        if "resolution_minutes" in fields_set and payload.resolution_minutes is not None
        else policy.resolution_minutes
    )
    if new_res < new_fr:
        raise AppException(
            code="INVALID_SLA_TARGETS",
            message="resolution_minutes must be greater than or equal to first_response_minutes.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    if "name" in fields_set and payload.name is not None:
        policy.name = payload.name.strip()
    policy.first_response_minutes = new_fr
    policy.resolution_minutes = new_res
    if "is_active" in fields_set and payload.is_active is not None:
        policy.is_active = payload.is_active

    db.commit()
    db.refresh(policy)
    return policy


def get_ticket_sla_status(
    db: Session, *, ticket_id: uuid.UUID, tenant: TenantScope
) -> SLATracking:
    sla = sla_repository.get_ticket_sla(
        db,
        ticket_id=ticket_id,
        scoped_company_id=tenant.scoped_company_id,
    )
    if sla is None:
        raise AppException(
            code="SLA_TRACKING_NOT_FOUND",
            message="Ticket SLA status not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return sla


def list_breaches(
    db: Session,
    *,
    breach_type: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[SLATracking], int]:
    return sla_repository.list_sla_breaches(
        db, breach_type=breach_type, skip=skip, limit=limit
    )


def _record_breach_side_effects(
    db: Session,
    *,
    ticket: Ticket,
    breach_kind: str,
    now: datetime,
    team_leads: list,
    email_events: list[dict],
) -> None:
    field_name = (
        "first_response_breached"
        if breach_kind == "first_response"
        else "resolution_breached"
    )
    label = "First-response" if breach_kind == "first_response" else "Resolution"

    db.add(
        TicketHistory(
            ticket_id=ticket.id,
            actor_id=None,
            event_type="sla_breached",
            field_name=field_name,
            old_value="false",
            new_value="true",
            metadata_json={"breach_type": breach_kind, "detected_at": now.isoformat()},
        )
    )

    recipients = list(team_leads)
    if ticket.assigned_to_id is not None:
        assignee = user_repository.get_user_by_id(db, ticket.assigned_to_id)
        if assignee is not None and assignee.is_active and assignee.id not in {
            r.id for r in recipients
        }:
            recipients.append(assignee)

    for recipient in recipients:
        title = f"SLA Breach ({label}): {ticket.ticket_number}"
        message = (
            f"{label} SLA deadline breached for {ticket.priority.value.upper()} "
            f"ticket '{ticket.title}'."
        )
        ticket_repository.create_notification_idempotent(
            db,
            user_id=recipient.id,
            ticket_id=ticket.id,
            notification_type=NotificationType.SLA_BREACH,
            title=title,
            message=message,
            idempotency_key=f"sla_breach:{breach_kind}:{ticket.id}:{recipient.id}",
        )
        email_events.append(
            {
                "to_email": recipient.email,
                "subject": title,
                "body": message,
            }
        )


def run_sla_breach_sweep(
    db: Session,
    *,
    now: datetime | None = None,
    use_distributed_lock: bool = True,
    redis_url: str | None = None,
) -> dict[str, int | bool]:
    """Detect and escalate first-response & resolution SLA breaches idempotently."""
    settings = get_settings()
    check_time = now or datetime.now(timezone.utc)
    lock_key = "lock:sla_breach_sweep"
    lock_token = str(uuid.uuid4())
    redis_client: Redis | None = None
    acquired = False

    if use_distributed_lock:
        try:
            redis_client = Redis.from_url(
                redis_url or settings.REDIS_URL,
                socket_connect_timeout=2,
                socket_timeout=2,
                decode_responses=True,
            )
            acquired = bool(redis_client.set(lock_key, lock_token, nx=True, ex=55))
            if not acquired:
                return {
                    "skipped": True,
                    "first_response_breaches": 0,
                    "resolution_breaches": 0,
                }
        except RedisError as exc:
            logger.warning("Redis lock unavailable for SLA sweep: %s", exc)
            if redis_client is not None:
                redis_client.close()
                redis_client = None

    email_events: list[dict] = []
    fr_count = 0
    res_count = 0

    try:
        team_leads = ticket_repository.list_active_team_leads(db)

        fr_ids = sla_repository.find_due_first_response_tracking_ids(db, now=check_time)
        for sla_id in fr_ids:
            ticket_id = sla_repository.mark_first_response_breached_atomic(
                db, sla_tracking_id=sla_id, now=check_time
            )
            if ticket_id is None:
                continue
            ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id))
            if ticket is not None:
                _record_breach_side_effects(
                    db,
                    ticket=ticket,
                    breach_kind="first_response",
                    now=check_time,
                    team_leads=team_leads,
                    email_events=email_events,
                )
                fr_count += 1

        res_ids = sla_repository.find_due_resolution_tracking_ids(db, now=check_time)
        for sla_id in res_ids:
            ticket_id = sla_repository.mark_resolution_breached_atomic(
                db, sla_tracking_id=sla_id, now=check_time
            )
            if ticket_id is None:
                continue
            ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id))
            if ticket is not None:
                _record_breach_side_effects(
                    db,
                    ticket=ticket,
                    breach_kind="resolution",
                    now=check_time,
                    team_leads=team_leads,
                    email_events=email_events,
                )
                res_count += 1

        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        if redis_client is not None:
            if acquired:
                try:
                    redis_client.eval(_RELEASE_LOCK_LUA, 1, lock_key, lock_token)
                except RedisError:
                    pass
            redis_client.close()

    # Best-effort email alerts after DB commit (never blocks or fails sweep)
    if email_events:
        from app.services.email_service import send_email_safe

        for evt in email_events:
            send_email_safe(
                to_email=evt["to_email"],
                subject=evt["subject"],
                body=evt["body"],
            )

    return {
        "skipped": False,
        "first_response_breaches": fr_count,
        "resolution_breaches": res_count,
    }
