"""Idempotent database seeding for SLA policies, companies, contacts, users, and sample tickets."""

from datetime import datetime, timedelta, timezone
import logging

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import (
    AssignmentType,
    Company,
    Contact,
    Notification,
    NotificationType,
    SLAPolicy,
    SLATracking,
    Ticket,
    TicketAssignment,
    TicketCategory,
    TicketComment,
    TicketHistory,
    TicketPriority,
    TicketStatus,
    User,
    UserRole,
)

logger = logging.getLogger(__name__)


SLA_POLICY_SPECS = [
    {
        "priority": TicketPriority.URGENT,
        "name": "Urgent Priority SLA",
        "first_response_minutes": 60,
        "resolution_minutes": 240,
    },
    {
        "priority": TicketPriority.HIGH,
        "name": "High Priority SLA",
        "first_response_minutes": 240,
        "resolution_minutes": 1440,
    },
    {
        "priority": TicketPriority.MEDIUM,
        "name": "Medium Priority SLA",
        "first_response_minutes": 480,
        "resolution_minutes": 2880,
    },
    {
        "priority": TicketPriority.LOW,
        "name": "Low Priority SLA",
        "first_response_minutes": 1440,
        "resolution_minutes": 4320,
    },
]


def _get_or_create_sla_policies(db: Session) -> dict[TicketPriority, SLAPolicy]:
    policies: dict[TicketPriority, SLAPolicy] = {}
    for spec in SLA_POLICY_SPECS:
        policy = db.scalar(
            select(SLAPolicy).where(SLAPolicy.priority == spec["priority"])
        )
        if policy is None:
            policy = SLAPolicy(**spec, is_active=True)
            db.add(policy)
            db.flush()
        policies[spec["priority"]] = policy
    return policies


def _get_or_create_company(
    db: Session,
    *,
    name: str,
    domain: str,
    industry: str,
    plan_tier: str,
) -> Company:
    company = db.scalar(select(Company).where(Company.name == name))
    if company is None:
        company = Company(
            name=name,
            domain=domain,
            industry=industry,
            plan_tier=plan_tier,
            is_active=True,
        )
        db.add(company)
        db.flush()
    return company


def _get_or_create_contact(
    db: Session,
    *,
    company: Company,
    full_name: str,
    email: str,
    phone: str,
    job_title: str,
) -> Contact:
    contact = db.scalar(
        select(Contact).where(
            Contact.company_id == company.id,
            Contact.email == email,
        )
    )
    if contact is None:
        contact = Contact(
            company_id=company.id,
            full_name=full_name,
            email=email,
            phone=phone,
            job_title=job_title,
            is_active=True,
        )
        db.add(contact)
        db.flush()
    return contact


def _get_or_create_user(
    db: Session,
    *,
    email: str,
    full_name: str,
    role: UserRole,
    password_hash: str,
    company_id=None,
    contact_id=None,
    is_available: bool = True,
) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(
            email=email,
            full_name=full_name,
            role=role,
            password_hash=password_hash,
            company_id=company_id,
            contact_id=contact_id,
            is_active=True,
            is_available=is_available,
        )
        db.add(user)
        db.flush()
    return user


def _seed_ticket(
    db: Session,
    *,
    ticket_number: str,
    company: Company,
    contact: Contact,
    created_by: User,
    assigned_to: User | None,
    assigned_by: User | None,
    title: str,
    description: str,
    category: TicketCategory,
    priority: TicketPriority,
    status: TicketStatus,
    policy: SLAPolicy,
    now: datetime,
    is_paused: bool = False,
    resolved_at: datetime | None = None,
    first_responded_at: datetime | None = None,
    initial_comment: tuple[User, str, bool] | None = None,
) -> Ticket:
    existing = db.scalar(select(Ticket).where(Ticket.ticket_number == ticket_number))
    if existing is not None:
        return existing

    ticket = Ticket(
        ticket_number=ticket_number,
        company_id=company.id,
        contact_id=contact.id,
        created_by_id=created_by.id,
        assigned_to_id=assigned_to.id if assigned_to else None,
        title=title,
        description=description,
        category=category,
        priority=priority,
        status=status,
        first_responded_at=first_responded_at,
        resolved_at=resolved_at,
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
        first_responded_at=first_responded_at,
        resolution_due_at=now + timedelta(minutes=policy.resolution_minutes),
        resolved_at=resolved_at,
        is_paused=is_paused,
        paused_at=now if is_paused else None,
    )
    db.add(sla)

    if assigned_to is not None:
        db.add(
            TicketAssignment(
                ticket_id=ticket.id,
                agent_id=assigned_to.id,
                assigned_by_id=assigned_by.id if assigned_by else None,
                assignment_type=AssignmentType.MANUAL,
                is_active=True,
                assigned_at=now,
            )
        )

    db.add(
        TicketHistory(
            ticket_id=ticket.id,
            actor_id=created_by.id,
            event_type="created",
            new_value=status.value,
            metadata_json={"ticket_number": ticket_number, "priority": priority.value},
        )
    )

    if initial_comment is not None:
        author, body, is_internal = initial_comment
        db.add(
            TicketComment(
                ticket_id=ticket.id,
                author_id=author.id,
                body=body,
                is_internal=is_internal,
            )
        )

    return ticket


def seed_database(db: Session, demo_password: str | None = None) -> dict[str, int]:
    """Idempotently populate SLA policies, companies, contacts, users, and sample tickets."""
    raw_password = demo_password or get_settings().SEED_DEMO_PASSWORD
    if not raw_password:
        raise RuntimeError(
            "SEED_DEMO_PASSWORD must be configured before running database seed."
        )

    hashed_pw = hash_password(raw_password)
    now = datetime.now(timezone.utc)

    policies = _get_or_create_sla_policies(db)

    acme = _get_or_create_company(
        db,
        name="Acme Corporation",
        domain="acme.example.com",
        industry="Cloud Software",
        plan_tier="enterprise",
    )
    globex = _get_or_create_company(
        db,
        name="Globex Industries",
        domain="globex.example.com",
        industry="Industrial Logistics",
        plan_tier="growth",
    )

    alice_contact = _get_or_create_contact(
        db,
        company=acme,
        full_name="Alice Mercer",
        email="alice.mercer@acme.example.com",
        phone="+1-555-0101",
        job_title="IT Operations Lead",
    )
    _get_or_create_contact(
        db,
        company=acme,
        full_name="David Chen",
        email="david.chen@acme.example.com",
        phone="+1-555-0102",
        job_title="Billing Coordinator",
    )
    priya_contact = _get_or_create_contact(
        db,
        company=globex,
        full_name="Priya Nair",
        email="priya.nair@globex.example.com",
        phone="+1-555-0201",
        job_title="Platform Manager",
    )

    # Demo accounts for all 4 roles
    admin_user = _get_or_create_user(
        db,
        email="admin@supportdesk.local",
        full_name="Morgan Vance",
        role=UserRole.ADMIN,
        password_hash=hashed_pw,
    )
    lead_user = _get_or_create_user(
        db,
        email="lead@supportdesk.local",
        full_name="Elena Rostova",
        role=UserRole.TEAM_LEAD,
        password_hash=hashed_pw,
    )
    agent1 = _get_or_create_user(
        db,
        email="agent1@supportdesk.local",
        full_name="Marcus Cole",
        role=UserRole.AGENT,
        password_hash=hashed_pw,
        is_available=True,
    )
    agent2 = _get_or_create_user(
        db,
        email="agent2@supportdesk.local",
        full_name="Sofia Alvarez",
        role=UserRole.AGENT,
        password_hash=hashed_pw,
        is_available=True,
    )
    _get_or_create_user(
        db,
        email="agent3@supportdesk.local",
        full_name="Liam O'Connor",
        role=UserRole.AGENT,
        password_hash=hashed_pw,
        is_available=False,
    )

    alice_user = _get_or_create_user(
        db,
        email="alice.mercer@acme.example.com",
        full_name="Alice Mercer",
        role=UserRole.CUSTOMER,
        password_hash=hashed_pw,
        company_id=acme.id,
        contact_id=alice_contact.id,
    )
    priya_user = _get_or_create_user(
        db,
        email="priya.nair@globex.example.com",
        full_name="Priya Nair",
        role=UserRole.CUSTOMER,
        password_hash=hashed_pw,
        company_id=globex.id,
        contact_id=priya_contact.id,
    )

    t1 = _seed_ticket(
        db,
        ticket_number="TCK-0001",
        company=acme,
        contact=alice_contact,
        created_by=alice_user,
        assigned_to=agent1,
        assigned_by=lead_user,
        title="SSO SAML callback returning 500 error in production",
        description="Users at Acme receive HTTP 500 after IdP redirect since 08:30 UTC.",
        category=TicketCategory.TECHNICAL,
        priority=TicketPriority.HIGH,
        status=TicketStatus.IN_PROGRESS,
        policy=policies[TicketPriority.HIGH],
        now=now - timedelta(hours=1),
        first_responded_at=now - timedelta(minutes=30),
        initial_comment=(
            agent1,
            "Reviewing SAML assertion logs with engineering now.",
            False,
        ),
    )

    _seed_ticket(
        db,
        ticket_number="TCK-0002",
        company=acme,
        contact=alice_contact,
        created_by=alice_user,
        assigned_to=agent2,
        assigned_by=lead_user,
        title="Invoice #4419 tax exemption certificate update",
        description="Please apply our updated annual tax exemption certificate to April billing.",
        category=TicketCategory.BILLING,
        priority=TicketPriority.MEDIUM,
        status=TicketStatus.WAITING_ON_CUSTOMER,
        policy=policies[TicketPriority.MEDIUM],
        now=now - timedelta(hours=5),
        is_paused=True,
        first_responded_at=now - timedelta(hours=3),
        initial_comment=(
            agent2,
            "Could you attach the signed 2026 PDF certificate so finance can reissue?",
            False,
        ),
    )

    _seed_ticket(
        db,
        ticket_number="TCK-0003",
        company=globex,
        contact=priya_contact,
        created_by=priya_user,
        assigned_to=None,
        assigned_by=None,
        title="Webhook deliveries failing with TLS handshake timeout",
        description="All warehouse dispatch webhooks from SupportDesk to Globex API are timing out.",
        category=TicketCategory.BUG,
        priority=TicketPriority.URGENT,
        status=TicketStatus.NEW,
        policy=policies[TicketPriority.URGENT],
        now=now - timedelta(minutes=15),
    )

    _seed_ticket(
        db,
        ticket_number="TCK-0004",
        company=globex,
        contact=priya_contact,
        created_by=priya_user,
        assigned_to=agent1,
        assigned_by=admin_user,
        title="Add CSV export column for warehouse region",
        description="Would like region code included in monthly summary CSV exports.",
        category=TicketCategory.FEATURE_REQUEST,
        priority=TicketPriority.LOW,
        status=TicketStatus.RESOLVED,
        policy=policies[TicketPriority.LOW],
        now=now - timedelta(days=2),
        first_responded_at=now - timedelta(days=2) + timedelta(hours=2),
        resolved_at=now - timedelta(days=1),
    )

    # Idempotent notification insert
    stmt = (
        pg_insert(Notification)
        .values(
            user_id=agent1.id,
            ticket_id=t1.id,
            notification_type=NotificationType.TICKET_ASSIGNED,
            title="Ticket TCK-0001 assigned",
            message="You have been assigned high-priority ticket TCK-0001.",
            is_read=False,
            idempotency_key=f"seed:ticket_assigned:{t1.ticket_number}:{agent1.email}",
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )
    db.execute(stmt)
    db.execute(
        text(
            "SELECT setval('ticket_number_seq', GREATEST("
            "COALESCE((SELECT MAX(CAST(SUBSTRING(ticket_number FROM 5) AS INTEGER)) "
            "FROM tickets WHERE ticket_number ~ '^TCK-[0-9]+$'), 0), 1))"
        )
    )
    db.commit()

    return {
        "sla_policies": db.query(SLAPolicy).count(),
        "companies": db.query(Company).count(),
        "contacts": db.query(Contact).count(),
        "users": db.query(User).count(),
        "tickets": db.query(Ticket).count(),
    }


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    with SessionLocal() as db:
        counts = seed_database(db)
        logger.info("Seed completed successfully: %s", counts)


if __name__ == "__main__":
    main()
