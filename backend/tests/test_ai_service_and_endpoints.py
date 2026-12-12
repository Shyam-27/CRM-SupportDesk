from datetime import datetime, timezone
import json
import os
from pathlib import Path
from types import SimpleNamespace
import uuid

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from redis import Redis
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.ai import get_ai_service
from app.core.config import get_settings
from app.db.seed import seed_database
from app.main import app
from app.models import AIAnalysis, Company, Contact, Ticket, TicketComment, TicketStatus, User
from app.services.ai import AIService, GeminiProvider


def _build_admin_pg_url() -> str:
    user = os.environ.get("POSTGRES_USER", "supportdesk")
    password = os.environ.get("POSTGRES_PASSWORD", "")
    port = os.environ.get("POSTGRES_PORT", "5432")
    host = "postgres" if Path("/.dockerenv").exists() else "localhost"
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/postgres"


@pytest.fixture(scope="module", autouse=True)
def seeded_ai_test_db() -> str:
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
def clear_rate_limits_and_overrides():
    app.dependency_overrides.clear()
    redis_client = Redis.from_url(get_settings().REDIS_URL, decode_responses=True)
    try:
        for key in redis_client.scan_iter("auth:login_rl:*"):
            redis_client.delete(key)
    finally:
        redis_client.close()
    yield
    app.dependency_overrides.clear()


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


def _sample_ticket_id(db: Session, company_domain: str = "acme.example.com") -> uuid.UUID:
    company = db.scalar(select(Company).where(Company.domain == company_domain))
    assert company is not None
    ticket = db.scalar(select(Ticket).where(Ticket.company_id == company.id))
    assert ticket is not None
    return ticket.id


class _FakeInteractions:
    def __init__(self, handler):
        self._handler = handler
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self._handler(**kwargs)


class _FakeGenAIClient:
    def __init__(self, handler):
        self.interactions = _FakeInteractions(handler)


def test_missing_api_key_runs_deterministic_fallback_and_persists(client: TestClient) -> None:
    db = _db_session()
    try:
        ticket_id = _sample_ticket_id(db)
    finally:
        db.close()

    no_key_settings = get_settings().model_copy(update={"AI_API_KEY": ""})
    app.dependency_overrides[get_ai_service] = lambda: AIService(settings=no_key_settings)

    agent_headers = _login_headers(client, "agent1@supportdesk.local")

    # Deterministic fallback preview on unsaved draft
    preview = client.post(
        "/api/v1/ai/predict",
        headers=agent_headers,
        json={
            "title": "Critical production outage - system down",
            "description": "Unacceptable! Our entire team is blocked and invoice export throws error 500!!!",
        },
    )
    assert preview.status_code == 200, preview.text
    preview_data = preview.json()
    assert preview_data["is_fallback"] is True
    assert preview_data["provider_used"] == "fallback_rules"
    assert preview_data["model_name"] == "deterministic-v1"
    assert preview_data["suggested_priority"] == "urgent"
    assert preview_data["sentiment"] == "angry"
    assert preview_data["is_urgent_flagged"] is True

    # Repeat deterministic call produces identical classification
    preview_2 = client.post(
        "/api/v1/ai/predict",
        headers=agent_headers,
        json={
            "title": "Critical production outage - system down",
            "description": "Unacceptable! Our entire team is blocked and invoice export throws error 500!!!",
        },
    )
    assert preview_2.json()["suggested_category"] == preview_data["suggested_category"]
    assert preview_2.json()["suggested_priority"] == preview_data["suggested_priority"]

    # Ticket analysis + persistence check
    analyze_resp = client.post(
        f"/api/v1/ai/tickets/{ticket_id}/analyze",
        headers=agent_headers,
    )
    assert analyze_resp.status_code == 200, analyze_resp.text
    analysis = analyze_resp.json()
    assert analysis["is_fallback"] is True
    assert analysis["provider_used"] == "fallback_rules"
    assert analysis["suggested_reply"]

    history_resp = client.get(
        f"/api/v1/ai/tickets/{ticket_id}/analyses",
        headers=agent_headers,
    )
    assert history_resp.status_code == 200
    assert history_resp.json()["total"] >= 1
    assert history_resp.json()["items"][0]["id"] == analysis["id"]


def test_gemini_success_excludes_internal_notes_and_foreign_tenants(client: TestClient) -> None:
    db = _db_session()
    try:
        acme = db.scalar(select(Company).where(Company.domain == "acme.example.com"))
        globex = db.scalar(select(Company).where(Company.domain == "globex.example.com"))
        agent = db.scalar(select(User).where(User.email == "agent1@supportdesk.local"))
        assert acme is not None and globex is not None and agent is not None

        acme_ticket = db.scalar(
            select(Ticket).where(
                Ticket.company_id == acme.id,
                Ticket.status != TicketStatus.CLOSED,
            )
        )
        assert acme_ticket is not None

        # Inject a confidential internal note on Acme ticket
        internal_note = TicketComment(
            ticket_id=acme_ticket.id,
            author_id=agent.id,
            body="INTERNAL_SECRET_DIAGNOSTIC_DO_NOT_LEAK_42",
            is_internal=True,
        )
        db.add(internal_note)

        # Create a resolved ticket for Acme (allowed same-company context) and one for Globex (FORBIDDEN)
        acme_contact = db.scalar(select(Contact).where(Contact.company_id == acme.id))
        globex_contact = db.scalar(select(Contact).where(Contact.company_id == globex.id))
        assert acme_contact is not None and globex_contact is not None

        same_co_resolved = Ticket(
            ticket_number="TCK-9901",
            company_id=acme.id,
            contact_id=acme_contact.id,
            created_by_id=agent.id,
            title="SAME_COMPANY_RESOLVED_ACME_FIX",
            description="Cleared webhook queue cache.",
            status=TicketStatus.RESOLVED,
            resolved_at=datetime.now(timezone.utc),
        )
        foreign_resolved = Ticket(
            ticket_number="TCK-9902",
            company_id=globex.id,
            contact_id=globex_contact.id,
            created_by_id=agent.id,
            title="FOREIGN_COMPANY_GLOBEX_SECRET_FIX",
            description="Globex private resolution steps.",
            status=TicketStatus.RESOLVED,
            resolved_at=datetime.now(timezone.utc),
        )
        db.add_all([same_co_resolved, foreign_resolved])
        db.commit()
        ticket_id = acme_ticket.id
    finally:
        db.close()

    fake_client = _FakeGenAIClient(
        lambda **kwargs: SimpleNamespace(
            output_text=json.dumps(
                {
                    "suggested_category": "technical",
                    "suggested_priority": "high",
                    "sentiment": "frustrated",
                    "is_urgent_flagged": False,
                    "confidence": 0.91,
                    "reasoning": "Customer reports timeout while exporting data.",
                    "suggested_reply": "Hi Alice, we are reviewing the export timeout and will update you shortly.",
                }
            )
        )
    )
    provider = GeminiProvider(
        api_key="fake-test-key-never-real",
        model_name="gemini-4-hydrogen",
        client=fake_client,
    )
    app.dependency_overrides[get_ai_service] = lambda: AIService(primary_provider=provider)

    agent_headers = _login_headers(client, "agent1@supportdesk.local")
    resp = client.post(
        f"/api/v1/ai/tickets/{ticket_id}/suggest-reply",
        headers=agent_headers,
        json={"tone": "empathetic", "instructions": "Include ETA check"},
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["provider_used"] == "gemini"
    assert payload["model_name"] == "gemini-4-hydrogen"
    assert payload["is_fallback"] is False
    assert payload["suggested_category"] == "technical"
    assert payload["suggested_priority"] == "high"
    assert payload["sentiment"] == "frustrated"

    assert len(fake_client.interactions.calls) == 1
    sent_call = fake_client.interactions.calls[0]
    assert sent_call["store"] is False
    sent_prompt = sent_call["input"]
    assert "INTERNAL_SECRET_DIAGNOSTIC_DO_NOT_LEAK_42" not in sent_prompt
    assert "FOREIGN_COMPANY_GLOBEX_SECRET_FIX" not in sent_prompt
    assert "SAME_COMPANY_RESOLVED_ACME_FIX" in sent_prompt

    # Verify DB persistence row
    db_verify = _db_session()
    try:
        saved = db_verify.get(AIAnalysis, uuid.UUID(payload["id"]))
        assert saved is not None
        assert saved.provider_used == "gemini"
        assert saved.is_fallback is False
    finally:
        db_verify.close()


def test_gemini_timeout_and_invalid_json_trigger_safe_fallback(client: TestClient) -> None:
    db = _db_session()
    try:
        ticket_id = _sample_ticket_id(db)
    finally:
        db.close()

    agent_headers = _login_headers(client, "agent1@supportdesk.local")

    # Case 1: TimeoutError from Gemini Interactions API
    timeout_client = _FakeGenAIClient(lambda **kwargs: (_ for _ in ()).throw(TimeoutError("timed out")))
    timeout_provider = GeminiProvider(
        api_key="fake-test-key-never-real",
        model_name="gemini-4-hydrogen",
        timeout_seconds=1.0,
        client=timeout_client,
    )
    app.dependency_overrides[get_ai_service] = lambda: AIService(primary_provider=timeout_provider)

    resp_timeout = client.post(
        f"/api/v1/ai/tickets/{ticket_id}/analyze",
        headers=agent_headers,
    )
    assert resp_timeout.status_code == 200, resp_timeout.text
    data_timeout = resp_timeout.json()
    assert data_timeout["is_fallback"] is True
    assert data_timeout["provider_used"] == "fallback_rules"
    assert "Fallback reason" in data_timeout["reasoning"]

    # Case 2: Invalid non-JSON response from Gemini
    bad_json_client = _FakeGenAIClient(
        lambda **kwargs: SimpleNamespace(output_text="not valid json {{{")
    )
    bad_json_provider = GeminiProvider(
        api_key="fake-test-key-never-real",
        model_name="gemini-4-hydrogen",
        client=bad_json_client,
    )
    app.dependency_overrides[get_ai_service] = lambda: AIService(primary_provider=bad_json_provider)

    resp_invalid = client.post(
        f"/api/v1/ai/tickets/{ticket_id}/analyze",
        headers=agent_headers,
    )
    assert resp_invalid.status_code == 200, resp_invalid.text
    data_invalid = resp_invalid.json()
    assert data_invalid["is_fallback"] is True
    assert data_invalid["provider_used"] == "fallback_rules"

    # Case 3: Schema-invalid enum returned by Gemini
    bad_schema_client = _FakeGenAIClient(
        lambda **kwargs: SimpleNamespace(
            output_text=json.dumps(
                {
                    "suggested_category": "nonexistent_category",
                    "suggested_priority": "high",
                    "sentiment": "neutral",
                    "is_urgent_flagged": False,
                    "confidence": 0.5,
                    "reasoning": "Invalid category.",
                    "suggested_reply": "Hello team, checking this now.",
                }
            )
        )
    )
    bad_schema_provider = GeminiProvider(
        api_key="fake-test-key-never-real",
        model_name="gemini-4-hydrogen",
        client=bad_schema_client,
    )
    app.dependency_overrides[get_ai_service] = lambda: AIService(primary_provider=bad_schema_provider)

    resp_schema = client.post(
        f"/api/v1/ai/tickets/{ticket_id}/suggest-reply",
        headers=agent_headers,
    )
    assert resp_schema.status_code == 200
    assert resp_schema.json()["is_fallback"] is True
    assert resp_schema.json()["provider_used"] == "fallback_rules"


def test_customer_rbac_blocks_staff_ai_ticket_endpoints_but_allows_draft_predict(
    client: TestClient,
) -> None:
    db = _db_session()
    try:
        acme_ticket_id = _sample_ticket_id(db, "acme.example.com")
        globex_ticket_id = _sample_ticket_id(db, "globex.example.com")
    finally:
        db.close()

    customer_headers = _login_headers(client, "alice.mercer@acme.example.com")

    # Customers MAY preview triage for their own unsaved ticket draft
    predict_resp = client.post(
        "/api/v1/ai/predict",
        headers=customer_headers,
        json={
            "title": "Cannot reset MFA password",
            "description": "Account locked out when trying SSO login.",
        },
    )
    assert predict_resp.status_code == 200
    assert predict_resp.json()["suggested_category"] == "account"

    # Customers MUST be blocked from staff-only ticket AI endpoints on BOTH own and other company tickets
    for tid in (acme_ticket_id, globex_ticket_id):
        assert (
            client.post(f"/api/v1/ai/tickets/{tid}/analyze", headers=customer_headers).status_code
            == 403
        )
        assert (
            client.get(f"/api/v1/ai/tickets/{tid}/analyses", headers=customer_headers).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/ai/tickets/{tid}/suggest-reply", headers=customer_headers
            ).status_code
            == 403
        )
