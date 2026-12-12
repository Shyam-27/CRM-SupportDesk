import os
from pathlib import Path
import smtplib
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
from app.models import Notification, NotificationType, Ticket, User
from app.repositories import ticket_repository
from app.services.email_service import send_email_safe


def _build_admin_pg_url() -> str:
    user = os.environ.get("POSTGRES_USER", "supportdesk")
    password = os.environ.get("POSTGRES_PASSWORD", "")
    port = os.environ.get("POSTGRES_PORT", "5432")
    host = "postgres" if Path("/.dockerenv").exists() else "localhost"
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/postgres"


@pytest.fixture(scope="module", autouse=True)
def seeded_notif_test_db() -> str:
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
def db_session(seeded_notif_test_db: str):
    engine = create_engine(seeded_notif_test_db, future=True)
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


def test_notifications_scoping_read_and_mark_all_read(
    client: TestClient, db_session: Session
) -> None:
    agent1_headers = _login_headers(client, "agent1@supportdesk.local")
    agent2_headers = _login_headers(client, "agent2@supportdesk.local")
    agent1 = db_session.scalar(select(User).where(User.email == "agent1@supportdesk.local"))
    agent2 = db_session.scalar(select(User).where(User.email == "agent2@supportdesk.local"))
    t1 = db_session.scalar(select(Ticket).where(Ticket.ticket_number == "TCK-0001"))
    assert agent1 is not None and agent2 is not None and t1 is not None

    # Create two notifications for agent1 and one for agent2
    k1 = f"test:notif:{uuid.uuid4()}"
    k2 = f"test:notif:{uuid.uuid4()}"
    k3 = f"test:notif:{uuid.uuid4()}"
    ticket_repository.create_notification_idempotent(
        db_session,
        user_id=agent1.id,
        ticket_id=t1.id,
        notification_type=NotificationType.CUSTOMER_REPLY,
        title="Reply 1",
        message="First unread",
        idempotency_key=k1,
    )
    ticket_repository.create_notification_idempotent(
        db_session,
        user_id=agent1.id,
        ticket_id=t1.id,
        notification_type=NotificationType.TICKET_ASSIGNED,
        title="Assigned 2",
        message="Second unread",
        idempotency_key=k2,
    )
    ticket_repository.create_notification_idempotent(
        db_session,
        user_id=agent2.id,
        ticket_id=t1.id,
        notification_type=NotificationType.SLA_BREACH,
        title="Agent2 only",
        message="Scoped strictly to agent2",
        idempotency_key=k3,
    )
    db_session.commit()

    # Agent1 sees only own notifications
    list_a1 = client.get("/api/v1/notifications", headers=agent1_headers)
    assert list_a1.status_code == 200
    a1_body = list_a1.json()
    assert a1_body["unread_count"] >= 2
    assert all(item["user_id"] == str(agent1.id) for item in a1_body["items"])
    assert all(item["title"] != "Agent2 only" for item in a1_body["items"])

    # Agent2's notification cannot be read/marked by Agent1 -> 404
    a2_notif = db_session.scalar(
        select(Notification).where(Notification.idempotency_key == k3)
    )
    assert a2_notif is not None
    cross_read = client.patch(
        f"/api/v1/notifications/{a2_notif.id}/read", headers=agent1_headers
    )
    assert cross_read.status_code == 404

    # Agent1 marks single notification read
    n1 = db_session.scalar(select(Notification).where(Notification.idempotency_key == k1))
    assert n1 is not None
    mark_one = client.patch(
        f"/api/v1/notifications/{n1.id}/read", headers=agent1_headers
    )
    assert mark_one.status_code == 200
    assert mark_one.json()["is_read"] is True

    # Agent1 marks all read -> unread_count becomes 0
    mark_all = client.post("/api/v1/notifications/read-all", headers=agent1_headers)
    assert mark_all.status_code == 200
    assert mark_all.json()["updated_count"] >= 1

    after_all = client.get(
        "/api/v1/notifications?unread_only=true", headers=agent1_headers
    )
    assert after_all.status_code == 200
    assert after_all.json()["unread_count"] == 0
    assert after_all.json()["items"] == []


def test_idempotent_notification_creation_prevents_duplicates(
    db_session: Session,
) -> None:
    agent1 = db_session.scalar(select(User).where(User.email == "agent1@supportdesk.local"))
    t1 = db_session.scalar(select(Ticket).where(Ticket.ticket_number == "TCK-0001"))
    assert agent1 is not None and t1 is not None

    idem = f"idem-check:{uuid.uuid4()}"
    for _ in range(3):
        ticket_repository.create_notification_idempotent(
            db_session,
            user_id=agent1.id,
            ticket_id=t1.id,
            notification_type=NotificationType.SLA_BREACH,
            title="Duplicate-safe alert",
            message="Should exist once",
            idempotency_key=idem,
        )
    db_session.commit()

    rows = db_session.scalars(
        select(Notification).where(Notification.idempotency_key == idem)
    ).all()
    assert len(rows) == 1


def test_email_adapter_stub_and_smtp_failure_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()

    # 1. Disabled/stub mode when SMTP is unconfigured
    monkeypatch.setattr(settings, "EMAIL_ENABLED", False)
    stub_res = send_email_safe(
        to_email="lead@supportdesk.local",
        subject="SLA Alert",
        body="Test stub",
    )
    assert stub_res.sent is False
    assert stub_res.mode == "stub_logger"

    # 2. Configured SMTP failing does not raise or block workflow
    monkeypatch.setattr(settings, "EMAIL_ENABLED", True)
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.invalid.local")

    def _failing_smtp(*args, **kwargs):
        raise smtplib.SMTPConnectError(421, b"Service not available")

    monkeypatch.setattr(smtplib, "SMTP", _failing_smtp)
    fail_res = send_email_safe(
        to_email="lead@supportdesk.local",
        subject="SLA Alert",
        body="Should degrade gracefully",
    )
    assert fail_res.sent is False
    assert fail_res.mode == "smtp_failed_fallback"
    assert fail_res.error == "SMTPConnectError"
