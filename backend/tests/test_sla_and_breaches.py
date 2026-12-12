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
from app.models import (
    Notification,
    NotificationType,
    SLATracking,
    Ticket,
    TicketHistory,
    User,
    UserRole,
)
from app.services.sla_service import run_sla_breach_sweep


def _build_admin_pg_url() -> str:
    user = os.environ.get("POSTGRES_USER", "supportdesk")
    password = os.environ.get("POSTGRES_PASSWORD", "")
    port = os.environ.get("POSTGRES_PORT", "5432")
    host = "postgres" if Path("/.dockerenv").exists() else "localhost"
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/postgres"


@pytest.fixture(scope="module", autouse=True)
def seeded_sla_test_db() -> str:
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
def db_session(seeded_sla_test_db: str):
    engine = create_engine(seeded_sla_test_db, future=True)
    SessionTesting = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = SessionTesting()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture(autouse=True)
def clear_redis_test_keys() -> None:
    redis_client = Redis.from_url(get_settings().REDIS_URL, decode_responses=True)
    try:
        for pattern in ("rate_limit:login:*", "lock:sla_breach_sweep"):
            keys = redis_client.keys(pattern)
            if keys:
                redis_client.delete(*keys)
        yield
    finally:
        for pattern in ("rate_limit:login:*", "lock:sla_breach_sweep"):
            keys = redis_client.keys(pattern)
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


def test_independent_first_response_and_resolution_breaches_and_no_duplicates(
    client: TestClient, db_session: Session
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    agent_headers = _login_headers(client, "agent1@supportdesk.local")
    lead_headers = _login_headers(client, "lead@supportdesk.local")

    # Ticket A: misses first-response deadline, resolution deadline still in future
    t_fr = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "First response breach test",
            "description": "Verify first_response_breached flips independently.",
            "priority": "urgent",
            "auto_assign": True,
        },
    ).json()
    tid_fr = uuid.UUID(t_fr["id"])

    # Ticket B: receives first response on time, then misses resolution deadline
    t_res = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "Resolution breach test",
            "description": "Verify resolution_breached flips independently.",
            "priority": "high",
        },
    ).json()
    tid_res = uuid.UUID(t_res["id"])
    assert (
        client.post(
            f"/api/v1/tickets/{tid_res}/comments",
            headers=agent_headers,
            json={"body": "Initial response sent on time.", "is_internal": False},
        ).status_code
        == 201
    )

    # Backdate deadlines cleanly in DB to simulate exact breach windows
    now = datetime.now(timezone.utc)
    sla_fr = db_session.scalar(select(SLATracking).where(SLATracking.ticket_id == tid_fr))
    sla_res = db_session.scalar(select(SLATracking).where(SLATracking.ticket_id == tid_res))
    assert sla_fr is not None and sla_res is not None

    sla_fr.first_response_due_at = now - timedelta(minutes=15)
    sla_fr.resolution_due_at = now + timedelta(hours=3)
    sla_res.resolution_due_at = now - timedelta(minutes=10)
    db_session.commit()

    # Run concurrent sweeps — Redis lock + atomic SQL prevent duplicate notifications
    def _sweep() -> dict:
        engine = create_engine(get_settings().DATABASE_URL, future=True)
        LocalSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        try:
            with LocalSession() as s:
                return run_sla_breach_sweep(s, now=now, use_distributed_lock=True)
        finally:
            engine.dispose()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(_sweep).result(), pool.submit(_sweep).result()]

    # Run a third sequential sweep without lock contention — still 0 new breaches
    third = run_sla_breach_sweep(db_session, now=now, use_distributed_lock=True)
    assert third["first_response_breaches"] == 0
    assert third["resolution_breaches"] == 0
    assert sum(int(r["first_response_breaches"]) for r in results) >= 1
    assert sum(int(r["resolution_breaches"]) for r in results) >= 1

    # Verify independent flags
    fr_status = client.get(f"/api/v1/sla/tickets/{tid_fr}", headers=lead_headers).json()
    assert fr_status["first_response_breached"] is True
    assert fr_status["resolution_breached"] is False
    assert fr_status["escalated_at"] is not None

    res_status = client.get(f"/api/v1/sla/tickets/{tid_res}", headers=lead_headers).json()
    assert res_status["first_response_breached"] is False
    assert res_status["resolution_breached"] is True

    # Verify Team Lead received exactly 1 notification per ticket breach (no duplicates)
    lead_user = db_session.scalar(select(User).where(User.email == "lead@supportdesk.local"))
    assert lead_user is not None
    fr_notifs = db_session.scalars(
        select(Notification).where(
            Notification.user_id == lead_user.id,
            Notification.ticket_id == tid_fr,
            Notification.notification_type == NotificationType.SLA_BREACH,
        )
    ).all()
    res_notifs = db_session.scalars(
        select(Notification).where(
            Notification.user_id == lead_user.id,
            Notification.ticket_id == tid_res,
            Notification.notification_type == NotificationType.SLA_BREACH,
        )
    ).all()
    assert len(fr_notifs) == 1
    assert len(res_notifs) == 1

    # Verify SLA breach history recorded
    fr_history = db_session.scalars(
        select(TicketHistory).where(
            TicketHistory.ticket_id == tid_fr,
            TicketHistory.event_type == "sla_breached",
        )
    ).all()
    assert len(fr_history) == 1

    # Verify /sla/breaches endpoint RBAC (Lead/Admin allowed, Customer forbidden)
    assert (
        client.get("/api/v1/sla/breaches", headers=lead_headers).status_code == 200
    )
    assert (
        client.get("/api/v1/sla/breaches", headers=alice_headers).status_code == 403
    )


def test_multiple_pause_resume_cycles_accumulate_and_skip_breach_while_paused(
    client: TestClient, db_session: Session
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    agent_headers = _login_headers(client, "agent1@supportdesk.local")

    ticket = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "Cumulative pause/resume cycles",
            "description": "Test two pause/resume cycles on waiting_on_customer.",
            "priority": "high",
        },
    ).json()
    tid = uuid.UUID(ticket["id"])
    ver = ticket["version"]
    initial_res_due = datetime.fromisoformat(
        ticket["sla_tracking"]["resolution_due_at"].replace("Z", "+00:00")
    )

    # First public response so only resolution timer matters
    assert (
        client.post(
            f"/api/v1/tickets/{tid}/comments",
            headers=agent_headers,
            json={"body": "Need logs from your server.", "is_internal": False},
        ).status_code
        == 201
    )

    # Cycle 1: open -> waiting_on_customer (simulate 60 min paused)
    ver = client.patch(
        f"/api/v1/tickets/{tid}",
        headers=agent_headers,
        json={"version": ver, "status": "open"},
    ).json()["version"]
    ver = client.patch(
        f"/api/v1/tickets/{tid}",
        headers=agent_headers,
        json={"version": ver, "status": "waiting_on_customer"},
    ).json()["version"]

    sla = db_session.scalar(select(SLATracking).where(SLATracking.ticket_id == tid))
    assert sla is not None
    sla.paused_at = datetime.now(timezone.utc) - timedelta(minutes=60)
    db_session.commit()

    # Sweep with future timestamp while paused must NOT mark this paused ticket breached
    run_sla_breach_sweep(
        db_session,
        now=initial_res_due + timedelta(hours=5),
        use_distributed_lock=False,
    )
    db_session.expire_all()
    sla = db_session.scalar(select(SLATracking).where(SLATracking.ticket_id == tid))
    assert sla is not None and sla.resolution_breached is False
    assert sla.escalated_at is None

    # Customer replies -> Cycle 1 resumes
    assert (
        client.post(
            f"/api/v1/tickets/{tid}/comments",
            headers=alice_headers,
            json={"body": "Attached first log batch.", "is_internal": False},
        ).status_code
        == 201
    )
    after_c1 = client.get(f"/api/v1/sla/tickets/{tid}", headers=alice_headers).json()
    assert after_c1["is_paused"] is False
    assert after_c1["total_paused_seconds"] >= 3590
    ver = client.get(f"/api/v1/tickets/{tid}", headers=alice_headers).json()["version"]

    # Cycle 2: open -> waiting_on_customer (simulate another 90 min paused)
    ver = client.patch(
        f"/api/v1/tickets/{tid}",
        headers=agent_headers,
        json={"version": ver, "status": "waiting_on_customer"},
    ).json()["version"]

    db_session.expire_all()
    sla = db_session.scalar(select(SLATracking).where(SLATracking.ticket_id == tid))
    assert sla is not None
    sla.paused_at = datetime.now(timezone.utc) - timedelta(minutes=90)
    db_session.commit()

    assert (
        client.post(
            f"/api/v1/tickets/{tid}/comments",
            headers=alice_headers,
            json={"body": "Attached second log batch.", "is_internal": False},
        ).status_code
        == 201
    )

    after_c2 = client.get(f"/api/v1/sla/tickets/{tid}", headers=alice_headers).json()
    assert after_c2["is_paused"] is False
    # Total paused >= 150 minutes (9000s)
    assert after_c2["total_paused_seconds"] >= 8980
    shifted_res_due = datetime.fromisoformat(
        after_c2["resolution_due_at"].replace("Z", "+00:00")
    )
    assert shifted_res_due >= initial_res_due + timedelta(minutes=149)


def test_sla_policy_snapshot_preserved_when_admin_updates_policy(
    client: TestClient,
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    admin_headers = _login_headers(client, "admin@supportdesk.local")

    # Create ticket under original HIGH policy (240m / 1440m)
    existing_ticket = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "Existing ticket before SLA edit",
            "description": "Must retain 240/1440 snapshot.",
            "priority": "high",
        },
    ).json()
    existing_id = existing_ticket["id"]
    assert (
        existing_ticket["sla_tracking"]["snapshot_first_response_minutes"] == 240
    )
    assert existing_ticket["sla_tracking"]["snapshot_resolution_minutes"] == 1440

    # Non-admin cannot update SLA policies
    assert (
        client.put(
            "/api/v1/sla/policies/high",
            headers=alice_headers,
            json={"first_response_minutes": 30, "resolution_minutes": 120},
        ).status_code
        == 403
    )

    try:
        # Admin updates HIGH policy to 30 / 120
        update_resp = client.put(
            "/api/v1/sla/policies/high",
            headers=admin_headers,
            json={"first_response_minutes": 30, "resolution_minutes": 120},
        )
        assert update_resp.status_code == 200

        # Existing ticket snapshot remains unchanged!
        rechecked = client.get(
            f"/api/v1/sla/tickets/{existing_id}", headers=alice_headers
        ).json()
        assert rechecked["snapshot_first_response_minutes"] == 240
        assert rechecked["snapshot_resolution_minutes"] == 1440

        # Newly created HIGH ticket captures new 30 / 120 snapshot
        new_ticket = client.post(
            "/api/v1/tickets",
            headers=alice_headers,
            json={
                "title": "New ticket after SLA edit",
                "description": "Should snapshot new 30/120 targets.",
                "priority": "high",
            },
        ).json()
        assert new_ticket["sla_tracking"]["snapshot_first_response_minutes"] == 30
        assert new_ticket["sla_tracking"]["snapshot_resolution_minutes"] == 120
    finally:
        # Restore HIGH policy
        client.put(
            "/api/v1/sla/policies/high",
            headers=admin_headers,
            json={"first_response_minutes": 240, "resolution_minutes": 1440},
        )


def test_reopened_ticket_adjusts_resolution_deadline_and_preserves_first_response_history(
    client: TestClient, db_session: Session
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    agent_headers = _login_headers(client, "agent1@supportdesk.local")

    ticket = client.post(
        "/api/v1/tickets",
        headers=alice_headers,
        json={
            "title": "Reopen SLA deadline adjustment",
            "description": "Verify reopen shifts resolution deadline and preserves first response.",
            "priority": "medium",
        },
    ).json()
    tid = uuid.UUID(ticket["id"])
    ver = ticket["version"]
    original_res_due = datetime.fromisoformat(
        ticket["sla_tracking"]["resolution_due_at"].replace("Z", "+00:00")
    )

    # First response sent
    assert (
        client.post(
            f"/api/v1/tickets/{tid}/comments",
            headers=agent_headers,
            json={"body": "Investigating.", "is_internal": False},
        ).status_code
        == 201
    )
    ver = client.patch(
        f"/api/v1/tickets/{tid}",
        headers=agent_headers,
        json={"version": ver, "status": "open"},
    ).json()["version"]
    resolved_resp = client.patch(
        f"/api/v1/tickets/{tid}",
        headers=agent_headers,
        json={"version": ver, "status": "resolved"},
    ).json()
    ver = resolved_resp["version"]
    recorded_first_responded_at = resolved_resp["sla_tracking"]["first_responded_at"]
    assert recorded_first_responded_at is not None

    # Simulate ticket being resolved 3 hours ago, with prior first_response_breached=True preserved
    db_ticket = db_session.scalar(select(Ticket).where(Ticket.id == tid))
    db_sla = db_session.scalar(select(SLATracking).where(SLATracking.ticket_id == tid))
    assert db_ticket is not None and db_sla is not None
    three_hours_ago = datetime.now(timezone.utc) - timedelta(hours=3)
    db_ticket.resolved_at = three_hours_ago
    db_sla.resolved_at = three_hours_ago
    db_sla.first_response_breached = True
    db_session.commit()

    reopened = client.post(
        f"/api/v1/tickets/{tid}/reopen",
        headers=alice_headers,
        json={"version": ver, "reason": "Same error appeared again"},
    )
    assert reopened.status_code == 200
    data = reopened.json()
    sla_after = data["sla_tracking"]

    assert sla_after["resolved_at"] is None
    assert sla_after["total_paused_seconds"] >= 10700  # ~3 hours
    new_res_due = datetime.fromisoformat(
        sla_after["resolution_due_at"].replace("Z", "+00:00")
    )
    assert new_res_due >= original_res_due + timedelta(hours=2, minutes=59)
    # Historical first-response timestamp and breach flag are preserved
    assert sla_after["first_responded_at"] == recorded_first_responded_at
    assert sla_after["first_response_breached"] is True
