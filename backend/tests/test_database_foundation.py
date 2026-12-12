from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import hash_password, verify_password
from app.db.seed import seed_database
from app.models import (
    AssignmentType,
    Company,
    Contact,
    Notification,
    NotificationType,
    SLAPolicy,
    SLATracking,
    Ticket,
    TicketAttachment,
    TicketAssignment,
    TicketCategory,
    TicketPriority,
    TicketStatus,
    User,
    UserRole,
)

EXPECTED_TABLES = {
    "companies",
    "contacts",
    "users",
    "tickets",
    "ticket_comments",
    "ticket_attachments",
    "ticket_assignments",
    "sla_policies",
    "sla_tracking",
    "ticket_history",
    "notifications",
    "ai_analyses",
    "refresh_tokens",
}


def _resolve_pg_host() -> str:
    configured_host = os.environ.get("POSTGRES_HOST", "localhost")
    if configured_host == "postgres" and not Path("/.dockerenv").exists():
        return "localhost"
    return configured_host


def _build_test_db_url(db_name: str) -> str:
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit and db_name == os.environ.get("TEST_POSTGRES_DB", "supportdesk_crm_test"):
        return explicit

    user = os.environ.get("POSTGRES_USER", "supportdesk")
    password = os.environ.get("POSTGRES_PASSWORD", "")
    port = os.environ.get("POSTGRES_PORT", "5432")
    host = _resolve_pg_host()
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{db_name}"


@pytest.fixture(scope="module")
def pg_test_url() -> str:
    """Ensure an isolated PostgreSQL test database exists and migrate it from scratch."""
    test_db_name = os.environ.get("TEST_POSTGRES_DB", "supportdesk_crm_test")
    admin_url = _build_test_db_url("postgres")
    test_url = _build_test_db_url(test_db_name)

    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": test_db_name},
            ).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{test_db_name}"'))
    except Exception as exc:
        pytest.fail(f"PostgreSQL test database setup failed: {exc}")
    finally:
        admin_engine.dispose()

    # Reset schema cleanly and run Alembic upgrade head from a blank database
    test_engine = create_engine(test_url, isolation_level="AUTOCOMMIT")
    try:
        with test_engine.connect() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    finally:
        test_engine.dispose()

    previous_db_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = test_url
    try:
        alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        command.upgrade(alembic_cfg, "head")
    finally:
        if previous_db_url is not None:
            os.environ["DATABASE_URL"] = previous_db_url

    return test_url


@pytest.fixture()
def pg_session(pg_test_url: str):
    """Provide a PostgreSQL session per test, rolled back or isolated cleanly."""
    engine = create_engine(pg_test_url, future=True)
    SessionTesting = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = SessionTesting()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_alembic_creates_all_13_tables_indexes_and_constraints(pg_test_url: str) -> None:
    engine = create_engine(pg_test_url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert EXPECTED_TABLES.issubset(tables)
        assert "alembic_version" in tables

        # Verify sequence exists
        with engine.connect() as conn:
            seq_exists = conn.execute(
                text("SELECT to_regclass('public.ticket_number_seq') IS NOT NULL")
            ).scalar()
            assert seq_exists is True

        # Verify critical indexes
        assignment_indexes = {
            idx["name"]: idx for idx in inspector.get_indexes("ticket_assignments")
        }
        assert "uq_active_ticket_assignment" in assignment_indexes
        assert assignment_indexes["uq_active_ticket_assignment"]["unique"] is True

        ticket_indexes = {idx["name"] for idx in inspector.get_indexes("tickets")}
        assert {
            "ix_tickets_company_status",
            "ix_tickets_assigned_status",
            "ix_tickets_status_priority",
            "ix_tickets_created_at",
        }.issubset(ticket_indexes)

        sla_indexes = {idx["name"] for idx in inspector.get_indexes("sla_tracking")}
        assert "ix_sla_tracking_sweep" in sla_indexes

        # Verify tenant-enforcing composite foreign keys
        ticket_fks = {fk["name"] for fk in inspector.get_foreign_keys("tickets")}
        assert "fk_tickets_company_contact" in ticket_fks

        user_fks = {fk["name"] for fk in inspector.get_foreign_keys("users")}
        assert "fk_users_company_contact" in user_fks
    finally:
        engine.dispose()


def test_user_role_and_company_constraints_enforced(pg_session: Session) -> None:
    company = Company(name=f"Constraint Co {uuid.uuid4().hex[:6]}")
    pg_session.add(company)
    pg_session.commit()

    # Customer without company_id must fail
    bad_customer = User(
        email=f"nocorp-{uuid.uuid4().hex[:6]}@example.com",
        password_hash=hash_password("ValidPass123!"),
        full_name="No Company Customer",
        role=UserRole.CUSTOMER,
        company_id=None,
    )
    pg_session.add(bad_customer)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()

    # Staff with company_id must fail
    bad_agent = User(
        email=f"corpagent-{uuid.uuid4().hex[:6]}@example.com",
        password_hash=hash_password("ValidPass123!"),
        full_name="Company Bound Agent",
        role=UserRole.AGENT,
        company_id=company.id,
    )
    pg_session.add(bad_agent)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_cross_company_ticket_contact_and_user_contact_rejected(
    pg_session: Session,
) -> None:
    company_a = Company(name=f"Tenant A {uuid.uuid4().hex[:6]}")
    company_b = Company(name=f"Tenant B {uuid.uuid4().hex[:6]}")
    pg_session.add_all([company_a, company_b])
    pg_session.flush()

    contact_b = Contact(
        company_id=company_b.id,
        full_name="Bob From B",
        email="bob@tenant-b.example.com",
    )
    user_a = User(
        email=f"alice-{uuid.uuid4().hex[:6]}@tenant-a.example.com",
        password_hash=hash_password("ValidPass123!"),
        full_name="Alice From A",
        role=UserRole.CUSTOMER,
        company_id=company_a.id,
    )
    pg_session.add_all([contact_b, user_a])
    pg_session.commit()

    # Ticket owned by Company A referencing Contact from Company B must be rejected
    cross_tenant_ticket = Ticket(
        ticket_number=f"TCK-X-{uuid.uuid4().hex[:6]}",
        company_id=company_a.id,
        contact_id=contact_b.id,
        created_by_id=user_a.id,
        title="Cross-tenant spoof",
        description="Should fail composite foreign key constraint.",
        category=TicketCategory.GENERAL,
        priority=TicketPriority.MEDIUM,
        status=TicketStatus.NEW,
    )
    pg_session.add(cross_tenant_ticket)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()

    # Customer user in Company A linking Contact from Company B must also be rejected
    cross_tenant_user = User(
        email=f"spoof-{uuid.uuid4().hex[:6]}@tenant-a.example.com",
        password_hash=hash_password("ValidPass123!"),
        full_name="Cross Contact User",
        role=UserRole.CUSTOMER,
        company_id=company_a.id,
        contact_id=contact_b.id,
    )
    pg_session.add(cross_tenant_user)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_duplicate_active_ticket_assignment_rejected_by_partial_unique_index(
    pg_session: Session,
) -> None:
    company = Company(name=f"Assign Co {uuid.uuid4().hex[:6]}")
    pg_session.add(company)
    pg_session.flush()

    contact = Contact(
        company_id=company.id,
        full_name="Contact One",
        email="contact1@assign.example.com",
    )
    customer = User(
        email=f"cust-{uuid.uuid4().hex[:6]}@assign.example.com",
        password_hash=hash_password("ValidPass123!"),
        full_name="Customer One",
        role=UserRole.CUSTOMER,
        company_id=company.id,
    )
    agent_1 = User(
        email=f"ag1-{uuid.uuid4().hex[:6]}@supportdesk.local",
        password_hash=hash_password("ValidPass123!"),
        full_name="Agent 1",
        role=UserRole.AGENT,
    )
    agent_2 = User(
        email=f"ag2-{uuid.uuid4().hex[:6]}@supportdesk.local",
        password_hash=hash_password("ValidPass123!"),
        full_name="Agent 2",
        role=UserRole.AGENT,
    )
    pg_session.add_all([contact, customer, agent_1, agent_2])
    pg_session.flush()

    ticket = Ticket(
        ticket_number=f"TCK-A-{uuid.uuid4().hex[:6]}",
        company_id=company.id,
        contact_id=contact.id,
        created_by_id=customer.id,
        assigned_to_id=agent_1.id,
        title="Assignment concurrency check",
        description="Verify only one active assignment can exist per ticket.",
    )
    pg_session.add(ticket)
    pg_session.flush()

    active_1 = TicketAssignment(
        ticket_id=ticket.id,
        agent_id=agent_1.id,
        assignment_type=AssignmentType.MANUAL,
        is_active=True,
    )
    pg_session.add(active_1)
    pg_session.commit()

    # Second concurrent active assignment must fail
    active_2 = TicketAssignment(
        ticket_id=ticket.id,
        agent_id=agent_2.id,
        assignment_type=AssignmentType.ROUND_ROBIN,
        is_active=True,
    )
    pg_session.add(active_2)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()

    # Deactivating previous assignment then adding a new active one succeeds
    active_1.is_active = False
    active_1.unassigned_at = datetime.now(timezone.utc)
    pg_session.add(
        TicketAssignment(
            ticket_id=ticket.id,
            agent_id=agent_2.id,
            assignment_type=AssignmentType.MANUAL,
            is_active=True,
        )
    )
    pg_session.commit()

    history_rows = pg_session.scalars(
        select(TicketAssignment).where(TicketAssignment.ticket_id == ticket.id)
    ).all()
    assert len(history_rows) == 2
    assert sum(1 for row in history_rows if row.is_active) == 1


def test_sla_pause_attachment_and_notification_constraints(
    pg_session: Session,
) -> None:
    company = Company(name=f"Check Co {uuid.uuid4().hex[:6]}")
    pg_session.add(company)
    pg_session.flush()

    contact = Contact(
        company_id=company.id,
        full_name="Checker",
        email="checker@example.com",
    )
    customer = User(
        email=f"chk-{uuid.uuid4().hex[:6]}@example.com",
        password_hash=hash_password("ValidPass123!"),
        full_name="Checker User",
        role=UserRole.CUSTOMER,
        company_id=company.id,
    )
    policy = SLAPolicy(
        priority=TicketPriority.HIGH,
        name="Test High SLA",
        first_response_minutes=240,
        resolution_minutes=1440,
    )
    # Reuse existing policy if already seeded in module DB
    existing_policy = pg_session.scalar(
        select(SLAPolicy).where(SLAPolicy.priority == TicketPriority.HIGH)
    )
    if existing_policy is not None:
        policy = existing_policy
    else:
        pg_session.add(policy)
        pg_session.flush()

    pg_session.add_all([contact, customer])
    pg_session.flush()

    ticket = Ticket(
        ticket_number=f"TCK-C-{uuid.uuid4().hex[:6]}",
        company_id=company.id,
        contact_id=contact.id,
        created_by_id=customer.id,
        title="Constraint checks",
        description="Verify SLA pause consistency, attachment size, and notification uniqueness.",
    )
    pg_session.add(ticket)
    pg_session.commit()

    now = datetime.now(timezone.utc)
    bad_sla = SLATracking(
        ticket_id=ticket.id,
        policy_id=policy.id,
        policy_name=policy.name,
        snapshot_first_response_minutes=240,
        snapshot_resolution_minutes=1440,
        first_response_due_at=now + timedelta(hours=4),
        resolution_due_at=now + timedelta(hours=24),
        is_paused=True,
        paused_at=None,
    )
    pg_session.add(bad_sla)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()

    bad_attachment = TicketAttachment(
        ticket_id=ticket.id,
        uploaded_by_id=customer.id,
        original_filename="empty.txt",
        stored_filename=f"{uuid.uuid4()}.txt",
        content_type="text/plain",
        file_size_bytes=0,
    )
    pg_session.add(bad_attachment)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()

    idem_key = f"notif:{uuid.uuid4()}"
    pg_session.add(
        Notification(
            user_id=customer.id,
            ticket_id=ticket.id,
            notification_type=NotificationType.NEW_TICKET,
            title="Created",
            message="Ticket created",
            idempotency_key=idem_key,
        )
    )
    pg_session.commit()

    pg_session.add(
        Notification(
            user_id=customer.id,
            ticket_id=ticket.id,
            notification_type=NotificationType.NEW_TICKET,
            title="Duplicate",
            message="Duplicate key",
            idempotency_key=idem_key,
        )
    )
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_seed_is_idempotent_and_hashes_all_demo_passwords(pg_session: Session) -> None:
    demo_pw = os.environ.get("SEED_DEMO_PASSWORD") or "TestSeedPass123!"

    first_counts = seed_database(pg_session, demo_password=demo_pw)
    second_counts = seed_database(pg_session, demo_password=demo_pw)

    assert first_counts == second_counts
    assert first_counts["sla_policies"] == 4
    assert first_counts["companies"] >= 2
    assert first_counts["contacts"] >= 3
    assert first_counts["users"] >= 7
    assert first_counts["tickets"] >= 4

    users = pg_session.scalars(select(User)).all()
    roles_present = {user.role for user in users}
    assert roles_present == {
        UserRole.CUSTOMER,
        UserRole.AGENT,
        UserRole.TEAM_LEAD,
        UserRole.ADMIN,
    }

    seeded_emails = {
        "admin@supportdesk.local",
        "lead@supportdesk.local",
        "agent1@supportdesk.local",
        "agent2@supportdesk.local",
        "agent3@supportdesk.local",
        "alice.mercer@acme.example.com",
        "priya.nair@globex.example.com",
    }
    seeded_users = [user for user in users if user.email in seeded_emails]
    assert len(seeded_users) == len(seeded_emails)

    for user in seeded_users:
        assert user.password_hash != demo_pw
        assert user.password_hash.startswith("$argon2id$")
        assert verify_password(demo_pw, user.password_hash) is True
