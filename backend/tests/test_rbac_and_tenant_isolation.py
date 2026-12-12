import os
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import jwt
import pytest
from redis import Redis
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.seed import seed_database
from app.models import Company, Contact, User, UserRole


def _build_admin_pg_url() -> str:
    user = os.environ.get("POSTGRES_USER", "supportdesk")
    password = os.environ.get("POSTGRES_PASSWORD", "")
    port = os.environ.get("POSTGRES_PORT", "5432")
    host = "postgres" if Path("/.dockerenv").exists() else "localhost"
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/postgres"


@pytest.fixture(scope="module", autouse=True)
def seeded_test_db() -> str:
    """Reset test database to head and run idempotent seed with realistic demo accounts."""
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
def db_session(seeded_test_db: str):
    engine = create_engine(seeded_test_db, future=True)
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


def _login_headers(client: TestClient, email: str, password: str | None = None) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password or _demo_password()},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_unauthenticated_access_to_protected_endpoints_returns_401(
    client: TestClient, db_session: Session
) -> None:
    acme = db_session.scalar(select(Company).where(Company.name == "Acme Corporation"))
    alice_contact = db_session.scalar(
        select(Contact).where(Contact.email == "alice.mercer@acme.example.com")
    )
    assert acme is not None and alice_contact is not None

    endpoints = [
        ("GET", "/api/v1/users"),
        ("POST", "/api/v1/users"),
        ("PATCH", "/api/v1/users/me/availability"),
        ("GET", "/api/v1/companies"),
        ("GET", f"/api/v1/companies/{acme.id}"),
        ("POST", "/api/v1/companies"),
        ("PATCH", f"/api/v1/companies/{acme.id}"),
        ("GET", "/api/v1/contacts"),
        ("GET", f"/api/v1/contacts/{alice_contact.id}"),
        ("GET", f"/api/v1/contacts/{alice_contact.id}/tickets"),
        ("POST", "/api/v1/contacts"),
        ("PATCH", f"/api/v1/contacts/{alice_contact.id}"),
    ]

    for method, url in endpoints:
        resp = client.request(method, url)
        assert resp.status_code == 401, f"{method} {url} returned {resp.status_code}"


def test_customer_attempting_staff_only_operations_returns_403(
    client: TestClient, db_session: Session
) -> None:
    headers = _login_headers(client, "alice.mercer@acme.example.com")
    acme = db_session.scalar(select(Company).where(Company.name == "Acme Corporation"))
    alice_contact = db_session.scalar(
        select(Contact).where(Contact.email == "alice.mercer@acme.example.com")
    )
    agent1 = db_session.scalar(select(User).where(User.email == "agent1@supportdesk.local"))
    assert acme is not None and alice_contact is not None and agent1 is not None

    forbidden_requests = [
        ("GET", "/api/v1/users", None),
        (
            "POST",
            "/api/v1/users",
            {
                "email": "evil-staff@supportdesk.local",
                "full_name": "Evil Staff",
                "password": "ValidPassword123!",
                "role": "admin",
            },
        ),
        ("PATCH", f"/api/v1/users/{agent1.id}", {"role": "admin"}),
        ("PATCH", "/api/v1/users/me/availability", {"is_available": False}),
        ("GET", "/api/v1/companies", None),
        ("POST", "/api/v1/companies", {"name": "Unauthorized Co"}),
        ("PATCH", f"/api/v1/companies/{acme.id}", {"name": "Hijacked Acme"}),
        (
            "POST",
            "/api/v1/contacts",
            {
                "company_id": str(acme.id),
                "full_name": "Unauthorized Contact",
                "email": "unauth@acme.example.com",
            },
        ),
        (
            "PATCH",
            f"/api/v1/contacts/{alice_contact.id}",
            {"job_title": "CEO"},
        ),
    ]

    for method, url, payload in forbidden_requests:
        resp = client.request(method, url, headers=headers, json=payload)
        assert resp.status_code == 403, f"{method} {url} -> {resp.status_code}: {resp.text}"


def test_agent_attempting_admin_only_operations_returns_403(
    client: TestClient, db_session: Session
) -> None:
    headers = _login_headers(client, "agent1@supportdesk.local")
    acme = db_session.scalar(select(Company).where(Company.name == "Acme Corporation"))
    agent2 = db_session.scalar(select(User).where(User.email == "agent2@supportdesk.local"))
    assert acme is not None and agent2 is not None

    for method, url, payload in [
        (
            "POST",
            "/api/v1/users",
            {
                "email": "new-agent@supportdesk.local",
                "full_name": "New Agent",
                "password": "ValidPassword123!",
                "role": "agent",
            },
        ),
        ("PATCH", f"/api/v1/users/{agent2.id}", {"role": "admin"}),
        ("POST", "/api/v1/companies", {"name": "Agent Created Co"}),
        ("PATCH", f"/api/v1/companies/{acme.id}", {"plan_tier": "standard"}),
    ]:
        resp = client.request(method, url, headers=headers, json=payload)
        assert resp.status_code == 403


def test_team_lead_attempting_admin_only_operations_returns_403(
    client: TestClient, db_session: Session
) -> None:
    headers = _login_headers(client, "lead@supportdesk.local")
    acme = db_session.scalar(select(Company).where(Company.name == "Acme Corporation"))
    agent1 = db_session.scalar(select(User).where(User.email == "agent1@supportdesk.local"))
    assert acme is not None and agent1 is not None

    for method, url, payload in [
        (
            "POST",
            "/api/v1/users",
            {
                "email": "lead-created@supportdesk.local",
                "full_name": "Lead Created",
                "password": "ValidPassword123!",
                "role": "agent",
            },
        ),
        ("PATCH", f"/api/v1/users/{agent1.id}", {"is_active": False}),
        ("POST", "/api/v1/companies", {"name": "Lead Created Co"}),
        ("PATCH", f"/api/v1/companies/{acme.id}", {"is_active": False}),
    ]:
        resp = client.request(method, url, headers=headers, json=payload)
        assert resp.status_code == 403


def test_customer_cannot_access_other_company_or_detect_existence(
    client: TestClient, db_session: Session
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    acme = db_session.scalar(select(Company).where(Company.name == "Acme Corporation"))
    globex = db_session.scalar(select(Company).where(Company.name == "Globex Industries"))
    assert acme is not None and globex is not None

    own_resp = client.get(f"/api/v1/companies/{acme.id}", headers=alice_headers)
    assert own_resp.status_code == 200
    assert own_resp.json()["name"] == "Acme Corporation"

    other_resp = client.get(f"/api/v1/companies/{globex.id}", headers=alice_headers)
    missing_resp = client.get(f"/api/v1/companies/{uuid.uuid4()}", headers=alice_headers)

    assert other_resp.status_code == 404
    assert missing_resp.status_code == 404
    assert other_resp.json() == missing_resp.json()


def test_cross_company_contact_and_ticket_history_access_blocked_without_enumeration(
    client: TestClient, db_session: Session
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    priya_contact = db_session.scalar(
        select(Contact).where(Contact.email == "priya.nair@globex.example.com")
    )
    alice_contact = db_session.scalar(
        select(Contact).where(Contact.email == "alice.mercer@acme.example.com")
    )
    assert priya_contact is not None and alice_contact is not None

    # Listing contacts returns only Acme contacts
    list_resp = client.get("/api/v1/contacts", headers=alice_headers)
    assert list_resp.status_code == 200
    returned_emails = {c["email"] for c in list_resp.json()["items"]}
    assert "alice.mercer@acme.example.com" in returned_emails
    assert "priya.nair@globex.example.com" not in returned_emails

    # Direct lookup of Globex contact matches non-existent UUID response (404)
    cross_contact = client.get(
        f"/api/v1/contacts/{priya_contact.id}", headers=alice_headers
    )
    missing_contact = client.get(
        f"/api/v1/contacts/{uuid.uuid4()}", headers=alice_headers
    )
    assert cross_contact.status_code == 404
    assert missing_contact.status_code == 404
    assert cross_contact.json() == missing_contact.json()

    # Direct lookup of Globex contact ticket history also returns 404
    cross_tickets = client.get(
        f"/api/v1/contacts/{priya_contact.id}/tickets", headers=alice_headers
    )
    assert cross_tickets.status_code == 404

    # Own contact ticket history succeeds and contains only Acme tickets
    own_tickets = client.get(
        f"/api/v1/contacts/{alice_contact.id}/tickets", headers=alice_headers
    )
    assert own_tickets.status_code == 200
    ticket_numbers = {t["ticket_number"] for t in own_tickets.json()["tickets"]}
    assert {"TCK-0001", "TCK-0002"}.issubset(ticket_numbers)
    assert "TCK-0003" not in ticket_numbers
    assert "TCK-0004" not in ticket_numbers


def test_attempts_to_manipulate_company_id_are_rejected(
    client: TestClient, db_session: Session
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    admin_headers = _login_headers(client, "admin@supportdesk.local")
    acme = db_session.scalar(select(Company).where(Company.name == "Acme Corporation"))
    globex = db_session.scalar(select(Company).where(Company.name == "Globex Industries"))
    alice_contact = db_session.scalar(
        select(Contact).where(Contact.email == "alice.mercer@acme.example.com")
    )
    priya_contact = db_session.scalar(
        select(Contact).where(Contact.email == "priya.nair@globex.example.com")
    )
    assert (
        acme is not None
        and globex is not None
        and alice_contact is not None
        and priya_contact is not None
    )

    # Customer passing another company_id in query string -> 403
    spoof_query = client.get(
        f"/api/v1/contacts?company_id={globex.id}", headers=alice_headers
    )
    assert spoof_query.status_code == 403

    # Staff attempting to reassign a contact's company_id -> 422
    reassign_resp = client.patch(
        f"/api/v1/contacts/{alice_contact.id}",
        headers=admin_headers,
        json={"company_id": str(globex.id)},
    )
    assert reassign_resp.status_code == 422

    # Admin creating customer with mismatched company_id and contact_id -> 422
    mismatch_user = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": f"mismatch-{uuid.uuid4().hex[:6]}@acme.example.com",
            "full_name": "Mismatch User",
            "password": "ValidPassword123!",
            "role": "customer",
            "company_id": str(acme.id),
            "contact_id": str(priya_contact.id),
        },
    )
    assert mismatch_user.status_code == 422


def test_role_elevation_via_payload_or_forged_jwt_role_claim_fails(
    client: TestClient, db_session: Session
) -> None:
    alice = db_session.scalar(
        select(User).where(User.email == "alice.mercer@acme.example.com")
    )
    agent1 = db_session.scalar(select(User).where(User.email == "agent1@supportdesk.local"))
    assert alice is not None and agent1 is not None

    # Agent trying to inject role="admin" on self-availability endpoint -> 422
    agent_headers = _login_headers(client, "agent1@supportdesk.local")
    resp = client.patch(
        "/api/v1/users/me/availability",
        headers=agent_headers,
        json={"is_available": True, "role": "admin"},
    )
    assert resp.status_code == 422

    # Even if a JWT includes a forged role="admin" claim, backend ignores JWT role and loads DB role
    settings = get_settings()
    forged_claim_token = jwt.encode(
        {
            "sub": str(alice.id),
            "type": "access",
            "tv": alice.token_version,
            "role": "admin",
            "jti": str(uuid.uuid4()),
            "iat": 1700000000,
            "exp": 2999999999,
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    forged_resp = client.post(
        "/api/v1/companies",
        headers={"Authorization": f"Bearer {forged_claim_token}"},
        json={"name": "Forged JWT Co"},
    )
    assert forged_resp.status_code == 403


def test_inactive_user_cannot_access_protected_resources(
    client: TestClient, db_session: Session
) -> None:
    admin_headers = _login_headers(client, "admin@supportdesk.local")

    temp_password = "TempUserPass123!"
    temp_email = f"deactivated-{uuid.uuid4().hex[:6]}@supportdesk.local"
    create_resp = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": temp_email,
            "full_name": "Temporary Agent",
            "password": temp_password,
            "role": "agent",
        },
    )
    assert create_resp.status_code == 201
    temp_user_id = create_resp.json()["id"]

    user_headers = _login_headers(client, temp_email, temp_password)
    assert client.get("/api/v1/auth/me", headers=user_headers).status_code == 200

    # Admin deactivates user -> token_version bumps and refresh tokens are revoked
    deactivate_resp = client.patch(
        f"/api/v1/users/{temp_user_id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert deactivate_resp.status_code == 200
    assert deactivate_resp.json()["is_active"] is False

    assert client.get("/api/v1/auth/me", headers=user_headers).status_code == 401
    assert client.get("/api/v1/companies", headers=user_headers).status_code == 401

    login_after = client.post(
        "/api/v1/auth/login",
        json={"email": temp_email, "password": temp_password},
    )
    assert login_after.status_code == 401


def test_password_hash_never_exposed_in_any_api_response(
    client: TestClient, db_session: Session
) -> None:
    admin_headers = _login_headers(client, "admin@supportdesk.local")

    users_resp = client.get("/api/v1/users", headers=admin_headers)
    assert users_resp.status_code == 200
    assert "password_hash" not in users_resp.text
    assert "token_version" not in users_resp.text

    new_email = f"safe-user-{uuid.uuid4().hex[:6]}@supportdesk.local"
    create_resp = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": new_email,
            "full_name": "Safe Output User",
            "password": "SafePassword123!",
            "role": "agent",
        },
    )
    assert create_resp.status_code == 201
    assert "password_hash" not in create_resp.text
    assert "SafePassword123!" not in create_resp.text

    patch_resp = client.patch(
        f"/api/v1/users/{create_resp.json()['id']}",
        headers=admin_headers,
        json={"full_name": "Updated Safe User"},
    )
    assert patch_resp.status_code == 200
    assert "password_hash" not in patch_resp.text


def test_correct_permissions_across_all_four_roles(
    client: TestClient, db_session: Session
) -> None:
    admin_headers = _login_headers(client, "admin@supportdesk.local")
    lead_headers = _login_headers(client, "lead@supportdesk.local")
    agent_headers = _login_headers(client, "agent1@supportdesk.local")
    customer_headers = _login_headers(client, "priya.nair@globex.example.com")

    # Admin creates & updates a company
    co_name = f"Wayne Enterprises {uuid.uuid4().hex[:6]}"
    create_co = client.post(
        "/api/v1/companies",
        headers=admin_headers,
        json={"name": co_name, "domain": "wayne.example.com", "plan_tier": "enterprise"},
    )
    assert create_co.status_code == 201
    company_id = create_co.json()["id"]

    # Duplicate company name returns 409
    dup_co = client.post(
        "/api/v1/companies",
        headers=admin_headers,
        json={"name": co_name},
    )
    assert dup_co.status_code == 409

    update_co = client.patch(
        f"/api/v1/companies/{company_id}",
        headers=admin_headers,
        json={"industry": "Aerospace"},
    )
    assert update_co.status_code == 200
    assert update_co.json()["industry"] == "Aerospace"

    # Team Lead lists companies, toggles availability, creates contact
    assert client.get("/api/v1/companies", headers=lead_headers).status_code == 200
    lead_avail = client.patch(
        "/api/v1/users/me/availability",
        headers=lead_headers,
        json={"is_available": False},
    )
    assert lead_avail.status_code == 200
    assert lead_avail.json()["is_available"] is False

    create_contact = client.post(
        "/api/v1/contacts",
        headers=lead_headers,
        json={
            "company_id": company_id,
            "full_name": "Lucius Fox",
            "email": "lucius@wayne.example.com",
            "job_title": "CTO",
        },
    )
    assert create_contact.status_code == 201
    contact_id = create_contact.json()["id"]

    # Agent updates contact and views its ticket history
    update_contact = client.patch(
        f"/api/v1/contacts/{contact_id}",
        headers=agent_headers,
        json={"phone": "+1-555-0999"},
    )
    assert update_contact.status_code == 200
    assert update_contact.json()["phone"] == "+1-555-0999"

    history_resp = client.get(
        f"/api/v1/contacts/{contact_id}/tickets", headers=agent_headers
    )
    assert history_resp.status_code == 200
    assert history_resp.json()["tickets"] == []

    # Customer (Globex) views own company and own contacts
    globex = db_session.scalar(select(Company).where(Company.name == "Globex Industries"))
    assert globex is not None
    assert (
        client.get(f"/api/v1/companies/{globex.id}", headers=customer_headers).status_code
        == 200
    )
    globex_contacts = client.get("/api/v1/contacts", headers=customer_headers)
    assert globex_contacts.status_code == 200
    assert {c["email"] for c in globex_contacts.json()["items"]} == {
        "priya.nair@globex.example.com"
    }

    # Customer (Globex) cannot view newly created Wayne Enterprises or Lucius Fox
    assert (
        client.get(f"/api/v1/companies/{company_id}", headers=customer_headers).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/contacts/{contact_id}", headers=customer_headers).status_code
        == 404
    )
