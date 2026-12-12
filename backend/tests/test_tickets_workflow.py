from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from redis import Redis
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.seed import seed_database
from app.models import Company, Contact, Ticket, TicketAssignment, TicketStatus, User, UserRole


def _build_admin_pg_url() -> str:
    user = os.environ.get("POSTGRES_USER", "supportdesk")
    password = os.environ.get("POSTGRES_PASSWORD", "")
    port = os.environ.get("POSTGRES_PORT", "5432")
    host = "postgres" if Path("/.dockerenv").exists() else "localhost"
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/postgres"


@pytest.fixture(scope="module", autouse=True)
def seeded_ticket_test_db() -> str:
    """Reset test database to head and run idempotent seed."""
    test_db_name = os.environ.get("TEST_POSTGRES_DB", "supportdesk_crm_test")
    admin_url = _build_admin_pg_url()
    test_url = get_settings().DATABASE_URL

    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": test_db_name},
            ).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{test_db_name}"'))
    finally:
        admin_engine.dispose()

    test_engine = create_engine(test_url, isolation_level="AUTOCOMMIT")
    try:
        with test_engine.connect() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    finally:
        test_engine.dispose()

    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(alembic_cfg, "head")

    demo_pw = os.environ.get("SEED_DEMO_PASSWORD") or "DemoPass123!"
    session_factory = sessionmaker(bind=create_engine(test_url, future=True))
    with session_factory() as session:
        seed_database(session, demo_password=demo_pw)

    return test_url


@pytest.fixture()
def db_session(seeded_ticket_test_db: str):
    engine = create_engine(seeded_ticket_test_db, future=True)
    SessionTesting = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = SessionTesting()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture(autouse=True)
def clear_rate_limits() -> None:
    redis_client = Redis.from_url(get_settings().REDIS_URL, decode_responses=True)
    try:
        keys = redis_client.keys("rate_limit:login:*")
        if keys:
            redis_client.delete(*keys)
        yield
    finally:
        keys = redis_client.keys("rate_limit:login:*")
        if keys:
            redis_client.delete(*keys)
        redis_client.close()


def _demo_password() -> str:
    return os.environ.get("SEED_DEMO_PASSWORD") or "DemoPass123!"


def _login_headers(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": _demo_password()},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_customer_ticket_creation_snapshots_sla_and_blocks_company_override(
    client: TestClient, db_session: Session
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    globex = db_session.scalar(select(Company).where(Company.name == "Globex Industries"))
    priya_contact = db_session.scalar(
        select(Contact).where(Contact.email == "priya.nair@globex.example.com")
    )
    assert globex is not None and priya_contact is not None

    # Customer cannot spoof another company_id in payload -> 403
    bad_company_resp = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "Cross company attempt",
            "description": "Trying to log ticket against Globex.",
            "company_id": str(globex.id),
        },
    )
    assert bad_company_resp.status_code == 403

    # Customer cannot attach another company's contact_id -> 404
    bad_contact_resp = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "Cross contact attempt",
            "description": "Trying to link Priya contact.",
            "contact_id": str(priya_contact.id),
        },
    )
    assert bad_contact_resp.status_code == 404

    # Valid ticket creation
    create_resp = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "API gateway returning 502 intermittently",
            "description": "Acme EU region sees 502 responses on /v2/orders.",
            "category": "technical",
            "priority": "high",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    ticket = create_resp.json()
    assert ticket["ticket_number"].startswith("TCK-")
    assert ticket["status"] == "new"
    assert ticket["version"] == 1
    assert ticket["company_name"] == "Acme Corporation"
    assert ticket["sla_tracking"]["snapshot_first_response_minutes"] == 240
    assert ticket["sla_tracking"]["snapshot_resolution_minutes"] == 1440
    assert ticket["sla_tracking"]["is_paused"] is False
    assert [h["event_type"] for h in ticket["history"]] == ["created"]


def test_ticket_state_machine_and_closed_terminal_enforcement(
    client: TestClient,
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    agent_headers = _login_headers(client, "agent1@supportdesk.local")

    created = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "State machine workflow check",
            "description": "Verify allowed and invalid status transitions.",
            "category": "bug",
            "priority": "medium",
        },
    ).json()
    tid = created["id"]
    ver = created["version"]

    # Customer cannot directly PATCH ticket -> 403
    assert (
        client.patch(
            f"/api/v1/tickets/{tid}",
            headers=alice_headers,
            json={"version": ver, "status": "in_progress"},
        ).status_code
        == 403
    )

    # Invalid transition: new -> resolved -> 422
    invalid_jump = client.patch(
        f"/api/v1/tickets/{tid}",
        headers=agent_headers,
        json={"version": ver, "status": "resolved"},
    )
    assert invalid_jump.status_code == 422

    # Valid chain: new -> open -> in_progress -> resolved -> closed
    for next_status in ("open", "in_progress", "resolved"):
        step = client.patch(
            f"/api/v1/tickets/{tid}",
            headers=agent_headers,
            json={"version": ver, "status": next_status},
        )
        assert step.status_code == 200, step.text
        ver = step.json()["version"]
        assert step.json()["status"] == next_status

    close_resp = client.post(
        f"/api/v1/tickets/{tid}/close",
        headers=alice_headers,
        json={"version": ver},
    )
    assert close_resp.status_code == 200
    assert close_resp.json()["status"] == "closed"
    assert close_resp.json()["closed_at"] is not None
    ver = close_resp.json()["version"]

    # Closed ticket cannot transition or be reopened
    reopen_closed = client.post(
        f"/api/v1/tickets/{tid}/reopen",
        headers=alice_headers,
        json={"version": ver, "reason": "Try reopening closed"},
    )
    assert reopen_closed.status_code == 422
    assert reopen_closed.json()["error"]["code"] == "TICKET_CLOSED"

    patch_closed = client.patch(
        f"/api/v1/tickets/{tid}",
        headers=agent_headers,
        json={"version": ver, "status": "open"},
    )
    assert patch_closed.status_code == 422


def test_optimistic_locking_rejects_stale_and_concurrent_updates_with_409(
    client: TestClient,
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    agent_headers = _login_headers(client, "agent1@supportdesk.local")
    lead_headers = _login_headers(client, "lead@supportdesk.local")

    ticket = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "Concurrency optimistic lock test",
            "description": "Two concurrent writers must not overwrite silently.",
            "priority": "medium",
        },
    ).json()
    tid = ticket["id"]

    # Launch two concurrent PATCH requests with the same version=1
    def _update(headers: dict[str, str], title: str) -> int:
        with TestClient(client.app) as local_client:
            resp = local_client.patch(
                f"/api/v1/tickets/{tid}",
                headers=headers,
                json={"version": 1, "title": title},
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_update, agent_headers, "Updated by Agent")
        f2 = pool.submit(_update, lead_headers, "Updated by Lead")
        statuses = sorted([f1.result(), f2.result()])

    assert statuses == [200, 409]


def test_round_robin_skips_unavailable_and_inactive_agents_and_prevents_concurrent_double_assign(
    client: TestClient, db_session: Session
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    lead_headers = _login_headers(client, "lead@supportdesk.local")
    agent1_headers = _login_headers(client, "agent1@supportdesk.local")

    agent3 = db_session.scalar(select(User).where(User.email == "agent3@supportdesk.local"))
    assert agent3 is not None and agent3.is_available is False

    # Create two tickets with auto_assign=True: should alternate between agent1 and agent2, never agent3
    assigned_ids = []
    for idx in range(3):
        resp = client.post(
            "/api/v1/tickets",
            headers=alice_headers,
            json={
                "title": f"Round robin routing test {idx}",
                "description": "Verify unavailable agent3 is never selected.",
                "priority": "medium",
                "auto_assign": True,
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["assigned_to_id"] is not None
        assert data["assigned_to_id"] != str(agent3.id)
        assert data["status"] == "open"
        assigned_ids.append(data["assigned_to_id"])

    # Both available agents (agent1 & agent2) were rotated fairly
    assert len(set(assigned_ids)) == 2

    # Agent cannot trigger round-robin -> 403
    unassigned = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "Concurrent assign check",
            "description": "Verify concurrent assignments cannot overlap.",
            "priority": "high",
        },
    ).json()
    tid = unassigned["id"]

    assert (
        client.post(
            f"/api/v1/tickets/{tid}/assign",
            headers=agent1_headers,
            json={"version": 1, "mode": "round_robin"},
        ).status_code
        == 403
    )

    # Concurrent assignment requests with version=1 -> one 200, one 409
    def _assign_rr() -> int:
        with TestClient(client.app) as local_client:
            r = local_client.post(
                f"/api/v1/tickets/{tid}/assign",
                headers=lead_headers,
                json={"version": 1, "mode": "round_robin"},
            )
            return r.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted([pool.submit(_assign_rr).result(), pool.submit(_assign_rr).result()])
    assert results == [200, 409]

    active_rows = db_session.scalars(
        select(TicketAssignment).where(
            TicketAssignment.ticket_id == uuid.UUID(tid),
            TicketAssignment.is_active.is_(True),
        )
    ).all()
    assert len(active_rows) == 1

    # When no active+available agents exist, auto_assign leaves unassigned cleanly
    agents = db_session.scalars(select(User).where(User.role == UserRole.AGENT)).all()
    prev_avail = {a.id: a.is_available for a in agents}
    try:
        for a in agents:
            a.is_available = False
        db_session.commit()

        fallback_ticket = client.post(
            "/api/v1/tickets",
            headers=alice_headers,
            json={
                "title": "No agents available test",
                "description": "Should stay unassigned when no agents are available.",
                "priority": "medium",
                "auto_assign": True,
            },
        )
        assert fallback_ticket.status_code == 201
        assert fallback_ticket.json()["assigned_to_id"] is None
        assert fallback_ticket.json()["status"] == "new"
    finally:
        for a in agents:
            a.is_available = prev_avail[a.id]
        db_session.commit()


def test_internal_notes_hidden_from_customers_and_customer_reply_resumes_sla(
    client: TestClient,
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    agent_headers = _login_headers(client, "agent1@supportdesk.local")

    ticket = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "Internal note & SLA pause test",
            "description": "Customer cannot see internal notes; reply resumes SLA.",
            "priority": "high",
        },
    ).json()
    tid = ticket["id"]
    ver = ticket["version"]

    # Customer cannot post internal note -> 403
    cust_internal = client.post(
        f"/api/v1/tickets/{tid}/comments",
        headers=alice_headers,
        json={"body": "Attempt internal note", "is_internal": True},
    )
    assert cust_internal.status_code == 403

    # Staff posts internal note -> allowed, hidden from customer
    staff_internal = client.post(
        f"/api/v1/tickets/{tid}/comments",
        headers=agent_headers,
        json={"body": "SECRET INTERNAL DEBUG NOTE", "is_internal": True},
    )
    assert staff_internal.status_code == 201

    # Staff posts public reply and moves ticket to waiting_on_customer
    staff_public = client.post(
        f"/api/v1/tickets/{tid}/comments",
        headers=agent_headers,
        json={"body": "Please send your request ID.", "is_internal": False},
    )
    assert staff_public.status_code == 201

    open_resp = client.patch(
        f"/api/v1/tickets/{tid}",
        headers=agent_headers,
        json={"version": ver, "status": "open"},
    )
    ver = open_resp.json()["version"]
    wait_resp = client.patch(
        f"/api/v1/tickets/{tid}",
        headers=agent_headers,
        json={"version": ver, "status": "waiting_on_customer"},
    )
    assert wait_resp.status_code == 200
    assert wait_resp.json()["sla_tracking"]["is_paused"] is True
    paused_due_before = wait_resp.json()["sla_tracking"]["resolution_due_at"]

    # Customer inspects ticket detail, comments, and history -> NO internal note visible
    cust_detail = client.get(f"/api/v1/tickets/{tid}", headers=alice_headers)
    assert cust_detail.status_code == 200
    assert "SECRET INTERNAL DEBUG NOTE" not in cust_detail.text
    assert len(cust_detail.json()["comments"]) == 1
    assert all(
        h["event_type"] != "internal_note_added"
        for h in cust_detail.json()["history"]
    )

    cust_comments = client.get(f"/api/v1/tickets/{tid}/comments", headers=alice_headers)
    assert "SECRET INTERNAL DEBUG NOTE" not in cust_comments.text

    # Staff CAN see internal note
    staff_comments = client.get(f"/api/v1/tickets/{tid}/comments", headers=agent_headers)
    assert "SECRET INTERNAL DEBUG NOTE" in staff_comments.text

    # Customer posts reply -> ticket transitions waiting_on_customer -> open and SLA resumes
    cust_reply = client.post(
        f"/api/v1/tickets/{tid}/comments",
        headers=alice_headers,
        json={"body": "Here is request ID req-9981.", "is_internal": False},
    )
    assert cust_reply.status_code == 201

    after_reply = client.get(f"/api/v1/tickets/{tid}", headers=alice_headers).json()
    assert after_reply["status"] == "open"
    assert after_reply["sla_tracking"]["is_paused"] is False
    assert after_reply["sla_tracking"]["paused_at"] is None
    assert after_reply["sla_tracking"]["resolution_due_at"] >= paused_due_before


def test_seven_day_reopen_boundary_enforced(
    client: TestClient, db_session: Session
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    agent_headers = _login_headers(client, "agent1@supportdesk.local")

    # Case 1: Resolved 6 days 23 hours ago -> reopen succeeds
    t_recent = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "Reopen within 7 days",
            "description": "Should allow reopen at 6d 23h.",
            "priority": "medium",
        },
    ).json()
    tid_recent = t_recent["id"]
    ver_r = client.patch(
        f"/api/v1/tickets/{tid_recent}",
        headers=agent_headers,
        json={"version": 1, "status": "open"},
    ).json()["version"]
    ver_r = client.patch(
        f"/api/v1/tickets/{tid_recent}",
        headers=agent_headers,
        json={"version": ver_r, "status": "resolved"},
    ).json()["version"]

    db_ticket_recent = db_session.scalar(
        select(Ticket).where(Ticket.id == uuid.UUID(tid_recent))
    )
    assert db_ticket_recent is not None
    db_ticket_recent.resolved_at = datetime.now(timezone.utc) - timedelta(days=6, hours=23)
    db_session.commit()

    reopen_ok = client.post(
        f"/api/v1/tickets/{tid_recent}/reopen",
        headers=alice_headers,
        json={"version": ver_r, "reason": "Issue recurred"},
    )
    assert reopen_ok.status_code == 200
    assert reopen_ok.json()["status"] == "open"
    assert reopen_ok.json()["reopened_count"] == 1
    assert reopen_ok.json()["resolved_at"] is None

    # Case 2: Resolved 7 days 1 minute ago -> reopen fails with 422
    t_expired = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "Reopen past 7 days",
            "description": "Should fail reopen at 7d 1m.",
            "priority": "medium",
        },
    ).json()
    tid_exp = t_expired["id"]
    ver_e = client.patch(
        f"/api/v1/tickets/{tid_exp}",
        headers=agent_headers,
        json={"version": 1, "status": "open"},
    ).json()["version"]
    ver_e = client.patch(
        f"/api/v1/tickets/{tid_exp}",
        headers=agent_headers,
        json={"version": ver_e, "status": "resolved"},
    ).json()["version"]

    db_ticket_exp = db_session.scalar(
        select(Ticket).where(Ticket.id == uuid.UUID(tid_exp))
    )
    assert db_ticket_exp is not None
    db_ticket_exp.resolved_at = datetime.now(timezone.utc) - timedelta(days=7, minutes=1)
    db_session.commit()

    reopen_expired = client.post(
        f"/api/v1/tickets/{tid_exp}/reopen",
        headers=alice_headers,
        json={"version": ver_e, "reason": "Too late"},
    )
    assert reopen_expired.status_code == 422
    assert reopen_expired.json()["error"]["code"] == "REOPEN_WINDOW_EXPIRED"


def test_cross_company_ticket_isolation_across_all_ticket_endpoints(
    client: TestClient, db_session: Session
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    globex = db_session.scalar(select(Company).where(Company.name == "Globex Industries"))
    globex_ticket = db_session.scalar(
        select(Ticket).where(Ticket.ticket_number == "TCK-0003")
    )
    assert globex is not None and globex_ticket is not None

    # List filtered by other company_id -> 403
    assert (
        client.get(
            f"/api/v1/tickets?company_id={globex.id}", headers=alice_headers
        ).status_code
        == 403
    )

    # Default list returns only Acme tickets
    list_resp = client.get("/api/v1/tickets", headers=alice_headers)
    assert list_resp.status_code == 200
    assert all(item["company_id"] != str(globex.id) for item in list_resp.json()["items"])

    # Direct lookups on Globex ticket return 404 (matching missing UUID)
    missing_id = uuid.uuid4()
    for method, suffix, body in [
        ("GET", "", None),
        ("GET", "/comments", None),
        ("POST", "/comments", {"body": "Cross tenant reply", "is_internal": False}),
        ("GET", "/history", None),
        ("POST", "/reopen", {"version": 1}),
        ("POST", "/close", {"version": 1}),
    ]:
        cross = client.request(
            method,
            f"/api/v1/tickets/{globex_ticket.id}{suffix}",
            headers=alice_headers,
            json=body,
        )
        missing = client.request(
            method,
            f"/api/v1/tickets/{missing_id}{suffix}",
            headers=alice_headers,
            json=body,
        )
        assert cross.status_code == 404
        assert missing.status_code == 404
        assert cross.json() == missing.json()
