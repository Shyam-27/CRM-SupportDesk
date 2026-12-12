import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from redis import Redis
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.seed import seed_database
from app.main import app
from app.models import Company, Ticket, TicketStatus, User


def _build_admin_pg_url() -> str:
    user = os.environ.get("POSTGRES_USER", "supportdesk")
    password = os.environ.get("POSTGRES_PASSWORD", "")
    port = os.environ.get("POSTGRES_PORT", "5432")
    host = "postgres" if Path("/.dockerenv").exists() else "localhost"
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/postgres"


@pytest.fixture(scope="module", autouse=True)
def seeded_analytics_test_db() -> str:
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


@pytest.fixture(autouse=True)
def clear_rate_limits():
    redis_client = Redis.from_url(get_settings().REDIS_URL, decode_responses=True)
    try:
        for key in redis_client.scan_iter("auth:login_rl:*"):
            redis_client.delete(key)
    finally:
        redis_client.close()


def _db_session() -> Session:
    engine = create_engine(get_settings().DATABASE_URL, future=True)
    return sessionmaker(bind=engine, future=True)()


def _login_headers(client: TestClient, email: str) -> dict[str, str]:
    demo_pw = os.environ.get("SEED_DEMO_PASSWORD") or "DemoPass123!"
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": demo_pw},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_analytics_tenant_isolation_and_role_permissions(client: TestClient) -> None:
    db = _db_session()
    try:
        acme = db.scalar(select(Company).where(Company.domain == "acme.example.com"))
        globex = db.scalar(select(Company).where(Company.domain == "globex.example.com"))
        agent1 = db.scalar(select(User).where(User.email == "agent1@supportdesk.local"))
        assert acme is not None and globex is not None and agent1 is not None

        acme_tickets = list(db.scalars(select(Ticket).where(Ticket.company_id == acme.id)).all())
        globex_tickets = list(db.scalars(select(Ticket).where(Ticket.company_id == globex.id)).all())
        all_tickets = list(db.scalars(select(Ticket)).all())
    finally:
        db.close()

    # Acme customer sees only Acme metrics and NO agent workload
    acme_headers = _login_headers(client, "alice.mercer@acme.example.com")
    acme_resp = client.get("/api/v1/analytics/dashboard", headers=acme_headers)
    assert acme_resp.status_code == 200, acme_resp.text
    acme_data = acme_resp.json()
    assert acme_data["scope_company_id"] == str(acme.id)
    assert acme_data["total_tickets"] == len(acme_tickets)
    assert acme_data["agent_workload"] == []
    assert all(item["company_id"] == str(acme.id) for item in acme_data["recent_activity"])

    # Acme customer attempting to query Globex analytics is blocked with 403
    forbidden_resp = client.get(
        f"/api/v1/analytics/dashboard?company_id={globex.id}",
        headers=acme_headers,
    )
    assert forbidden_resp.status_code == 403

    # Globex customer sees only Globex metrics
    globex_headers = _login_headers(client, "priya.nair@globex.example.com")
    globex_resp = client.get("/api/v1/analytics/dashboard", headers=globex_headers)
    assert globex_resp.status_code == 200
    assert globex_resp.json()["total_tickets"] == len(globex_tickets)
    assert globex_resp.json()["agent_workload"] == []

    # Support Agent sees global ticket metrics + strictly their own workload row
    agent_headers = _login_headers(client, "agent1@supportdesk.local")
    agent_resp = client.get("/api/v1/analytics/dashboard", headers=agent_headers)
    assert agent_resp.status_code == 200
    agent_data = agent_resp.json()
    assert agent_data["total_tickets"] == len(all_tickets)
    assert len(agent_data["agent_workload"]) == 1
    assert agent_data["agent_workload"][0]["user_id"] == str(agent1.id)

    # Team Lead sees full team workload & can filter by company_id
    lead_headers = _login_headers(client, "lead@supportdesk.local")
    lead_resp = client.get("/api/v1/analytics/dashboard", headers=lead_headers)
    assert lead_resp.status_code == 200
    lead_data = lead_resp.json()
    assert len(lead_data["agent_workload"]) >= 2

    lead_filtered = client.get(
        f"/api/v1/analytics/dashboard?company_id={acme.id}",
        headers=lead_headers,
    )
    assert lead_filtered.status_code == 200
    assert lead_filtered.json()["total_tickets"] == len(acme_tickets)


def test_analytics_aggregation_accuracy(client: TestClient) -> None:
    admin_headers = _login_headers(client, "admin@supportdesk.local")

    db = _db_session()
    try:
        all_tickets = list(db.scalars(select(Ticket)).all())
        open_statuses = {
            TicketStatus.NEW,
            TicketStatus.OPEN,
            TicketStatus.IN_PROGRESS,
            TicketStatus.WAITING_ON_CUSTOMER,
        }
        expected_total = len(all_tickets)
        expected_open = sum(1 for t in all_tickets if t.status in open_statuses)
        expected_resolved = sum(1 for t in all_tickets if t.status == TicketStatus.RESOLVED)
        expected_closed = sum(1 for t in all_tickets if t.status == TicketStatus.CLOSED)
    finally:
        db.close()

    resp = client.get("/api/v1/analytics/dashboard?trend_days=14", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert data["total_tickets"] == expected_total
    assert data["open_tickets"] == expected_open
    assert data["resolved_tickets"] == expected_resolved
    assert data["closed_tickets"] == expected_closed
    assert sum(item["count"] for item in data["tickets_by_status"]) == expected_total
    assert sum(item["count"] for item in data["tickets_by_priority"]) == expected_total
    assert sum(item["count"] for item in data["tickets_by_category"]) == expected_total
    assert 0.0 <= data["sla_compliance_percentage"] <= 100.0
    assert len(data["ticket_trends"]) == 14
    assert sum(pt["created_count"] for pt in data["ticket_trends"]) == expected_total
