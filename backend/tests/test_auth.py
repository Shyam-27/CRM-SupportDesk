from datetime import timedelta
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
from app.core.security import create_access_token, hash_password, hash_token
from app.main import app
from app.models import Company, RefreshToken, User, UserRole

TRUSTED_ORIGIN = "http://localhost:5173"


def _build_admin_pg_url() -> str:
    user = os.environ.get("POSTGRES_USER", "supportdesk")
    password = os.environ.get("POSTGRES_PASSWORD", "")
    port = os.environ.get("POSTGRES_PORT", "5432")
    host = "postgres" if Path("/.dockerenv").exists() else "localhost"
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/postgres"


@pytest.fixture(scope="module", autouse=True)
def ensure_clean_migrated_test_db() -> str:
    """Ensure the isolated PostgreSQL test database exists and is migrated to head."""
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
    return test_url


@pytest.fixture()
def db_session(ensure_clean_migrated_test_db: str):
    engine = create_engine(ensure_clean_migrated_test_db, future=True)
    SessionLocalTest = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = SessionLocalTest()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture(autouse=True)
def clear_login_rate_limits() -> None:
    """Clear login rate-limit keys in Redis before each test."""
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


def _create_test_user(
    db: Session,
    *,
    role: UserRole = UserRole.AGENT,
    password: str = "StrongTestPass123!",
    is_active: bool = True,
) -> tuple[User, str]:
    company_id = None
    if role == UserRole.CUSTOMER:
        company = Company(name=f"AuthTestCo-{uuid.uuid4().hex[:8]}")
        db.add(company)
        db.flush()
        company_id = company.id

    email = f"user-{uuid.uuid4().hex[:8]}@supportdesk.local"
    user = User(
        email=email,
        full_name="Auth Test User",
        role=role,
        company_id=company_id,
        password_hash=hash_password(password),
        is_active=is_active,
        is_available=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user, password


def test_successful_login_sets_httponly_cookie_and_never_exposes_secrets(
    client: TestClient, db_session: Session
) -> None:
    user, password = _create_test_user(db_session, role=UserRole.CUSTOMER)

    resp = client.post(
        "/api/v1/auth/login",
        json={"email": user.email.upper(), "password": password},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0
    assert isinstance(body["access_token"], str)
    assert "refresh_token" not in body
    assert body["user"]["email"] == user.email
    assert body["user"]["role"] == "customer"
    assert body["user"]["company_id"] == str(user.company_id)
    assert "password_hash" not in body["user"]
    assert "password_hash" not in resp.text

    cookie_name = get_settings().REFRESH_COOKIE_NAME
    set_cookie_header = resp.headers.get("set-cookie", "")
    assert f"{cookie_name}=" in set_cookie_header
    assert "HttpOnly" in set_cookie_header
    assert "SameSite=lax" in set_cookie_header
    assert "Path=/api/v1/auth" in set_cookie_header

    raw_cookie = resp.cookies.get(cookie_name)
    assert raw_cookie is not None
    assert raw_cookie not in resp.text

    stored_token = db_session.scalar(
        select(RefreshToken).where(RefreshToken.user_id == user.id)
    )
    assert stored_token is not None
    assert stored_token.token_hash != raw_cookie
    assert stored_token.token_hash == hash_token(raw_cookie)
    assert stored_token.revoked_at is None

    # Access token grants access to /auth/me without exposing password_hash
    me_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["id"] == str(user.id)
    assert "password_hash" not in me_resp.json()


def test_login_incorrect_password_and_unknown_email_return_identical_401(
    client: TestClient, db_session: Session
) -> None:
    user, _ = _create_test_user(db_session)

    wrong_pw_resp = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": "WrongPassword999!"},
    )
    unknown_email_resp = client.post(
        "/api/v1/auth/login",
        json={
            "email": f"missing-{uuid.uuid4().hex[:8]}@supportdesk.local",
            "password": "WrongPassword999!",
        },
    )

    assert wrong_pw_resp.status_code == 401
    assert unknown_email_resp.status_code == 401
    assert wrong_pw_resp.json() == unknown_email_resp.json()
    assert wrong_pw_resp.headers.get("www-authenticate") == "Bearer"


def test_login_rejects_client_supplied_role_or_company_override(
    client: TestClient, db_session: Session
) -> None:
    user, password = _create_test_user(db_session, role=UserRole.CUSTOMER)
    resp = client.post(
        "/api/v1/auth/login",
        json={
            "email": user.email,
            "password": password,
            "role": "admin",
            "company_id": str(uuid.uuid4()),
        },
    )
    assert resp.status_code == 422


def test_expired_and_invalid_access_tokens_rejected(
    client: TestClient, db_session: Session
) -> None:
    user, password = _create_test_user(db_session)

    expired_token, _ = create_access_token(
        user_id=user.id,
        token_version=user.token_version,
        expires_delta=timedelta(seconds=-10),
    )
    expired_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert expired_resp.status_code == 401
    assert expired_resp.headers.get("www-authenticate") == "Bearer"

    invalid_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not.a.valid.jwt"},
    )
    assert invalid_resp.status_code == 401

    # Passing a refresh cookie JWT as a Bearer access token must fail
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": password},
    )
    refresh_cookie = login_resp.cookies.get(get_settings().REFRESH_COOKIE_NAME)
    wrong_type_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {refresh_cookie}"},
    )
    assert wrong_type_resp.status_code == 401


def test_refresh_token_rotation_updates_database_records(
    client: TestClient, db_session: Session
) -> None:
    user, password = _create_test_user(db_session)
    cookie_name = get_settings().REFRESH_COOKIE_NAME

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": password},
    )
    assert login_resp.status_code == 200
    first_refresh_cookie = login_resp.cookies.get(cookie_name)
    assert first_refresh_cookie is not None

    refresh_resp = client.post(
        "/api/v1/auth/refresh",
        cookies={cookie_name: first_refresh_cookie},
        headers={"Origin": TRUSTED_ORIGIN},
    )
    assert refresh_resp.status_code == 200
    refresh_body = refresh_resp.json()
    assert "access_token" in refresh_body
    assert "refresh_token" not in refresh_body
    assert "password_hash" not in refresh_body["user"]

    second_refresh_cookie = refresh_resp.cookies.get(cookie_name)
    assert second_refresh_cookie is not None
    assert second_refresh_cookie != first_refresh_cookie

    db_session.expire_all()
    records = db_session.scalars(
        select(RefreshToken)
        .where(RefreshToken.user_id == user.id)
        .order_by(RefreshToken.created_at.asc())
    ).all()
    assert len(records) == 2

    old_rec, new_rec = records[0], records[1]
    assert old_rec.token_hash == hash_token(first_refresh_cookie)
    assert old_rec.revoked_at is not None
    assert old_rec.replaced_by_jti == new_rec.jti

    assert new_rec.token_hash == hash_token(second_refresh_cookie)
    assert new_rec.revoked_at is None
    assert new_rec.replaced_by_jti is None


def test_reuse_of_revoked_refresh_token_revokes_entire_family_and_bumps_token_version(
    client: TestClient, db_session: Session
) -> None:
    user, password = _create_test_user(db_session)
    cookie_name = get_settings().REFRESH_COOKIE_NAME
    initial_tv = user.token_version

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": password},
    )
    stolen_first_cookie = login_resp.cookies.get(cookie_name)

    # Legitimate client rotates token once
    rotate_resp = client.post(
        "/api/v1/auth/refresh",
        cookies={cookie_name: stolen_first_cookie},
        headers={"Origin": TRUSTED_ORIGIN},
    )
    assert rotate_resp.status_code == 200
    latest_access_token = rotate_resp.json()["access_token"]
    latest_refresh_cookie = rotate_resp.cookies.get(cookie_name)

    # Attacker replays the already-rotated (revoked) first refresh token
    reuse_resp = client.post(
        "/api/v1/auth/refresh",
        cookies={cookie_name: stolen_first_cookie},
        headers={"Origin": TRUSTED_ORIGIN},
    )
    assert reuse_resp.status_code == 401
    assert reuse_resp.json()["error"]["code"] == "REFRESH_TOKEN_REUSED"

    db_session.expire_all()
    refreshed_user = db_session.scalar(select(User).where(User.id == user.id))
    assert refreshed_user is not None
    assert refreshed_user.token_version == initial_tv + 1

    all_tokens = db_session.scalars(
        select(RefreshToken).where(RefreshToken.user_id == user.id)
    ).all()
    assert all(tok.revoked_at is not None for tok in all_tokens)

    # Both the newer access token and newer refresh token are now invalid
    me_after_reuse = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {latest_access_token}"},
    )
    assert me_after_reuse.status_code == 401

    refresh_after_reuse = client.post(
        "/api/v1/auth/refresh",
        cookies={cookie_name: latest_refresh_cookie},
        headers={"Origin": TRUSTED_ORIGIN},
    )
    assert refresh_after_reuse.status_code == 401


def test_logout_revokes_tokens_and_invalidates_access_token_via_token_version(
    client: TestClient, db_session: Session
) -> None:
    user, password = _create_test_user(db_session)
    cookie_name = get_settings().REFRESH_COOKIE_NAME

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": password},
    )
    access_token = login_resp.json()["access_token"]
    refresh_cookie = login_resp.cookies.get(cookie_name)

    logout_resp = client.post(
        "/api/v1/auth/logout",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Origin": TRUSTED_ORIGIN,
        },
        cookies={cookie_name: refresh_cookie},
    )
    assert logout_resp.status_code == 200
    assert "Max-Age=0" in logout_resp.headers.get("set-cookie", "")

    # Existing access token must immediately fail because token_version incremented
    me_after_logout = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_after_logout.status_code == 401

    # Old refresh cookie must also fail
    refresh_after_logout = client.post(
        "/api/v1/auth/refresh",
        cookies={cookie_name: refresh_cookie},
        headers={"Origin": TRUSTED_ORIGIN},
    )
    assert refresh_after_logout.status_code == 401


def test_token_version_mismatch_invalidates_existing_access_token(
    client: TestClient, db_session: Session
) -> None:
    user, password = _create_test_user(db_session)
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": password},
    )
    access_token = login_resp.json()["access_token"]

    # Simulate administrative revocation by incrementing token_version in DB
    user.token_version += 1
    db_session.commit()

    resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert resp.status_code == 401


def test_missing_or_invalid_csrf_origin_rejected_on_refresh_and_logout(
    client: TestClient, db_session: Session
) -> None:
    user, password = _create_test_user(db_session)
    cookie_name = get_settings().REFRESH_COOKIE_NAME

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": password},
    )
    access_token = login_resp.json()["access_token"]
    refresh_cookie = login_resp.cookies.get(cookie_name)

    # Missing Origin on /refresh -> 403
    no_origin_refresh = client.post(
        "/api/v1/auth/refresh",
        cookies={cookie_name: refresh_cookie},
    )
    assert no_origin_refresh.status_code == 403

    # Untrusted Origin on /refresh -> 403
    bad_origin_refresh = client.post(
        "/api/v1/auth/refresh",
        cookies={cookie_name: refresh_cookie},
        headers={"Origin": "https://evil.example.com"},
    )
    assert bad_origin_refresh.status_code == 403

    # Missing Origin on /logout -> 403
    no_origin_logout = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {access_token}"},
        cookies={cookie_name: refresh_cookie},
    )
    assert no_origin_logout.status_code == 403

    # Untrusted Origin on /logout -> 403
    bad_origin_logout = client.post(
        "/api/v1/auth/logout",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Origin": "https://evil.example.com",
        },
        cookies={cookie_name: refresh_cookie},
    )
    assert bad_origin_logout.status_code == 403


def test_login_rate_limiting_returns_429_and_hides_account_existence(
    client: TestClient, db_session: Session
) -> None:
    user, password = _create_test_user(db_session)
    limit = get_settings().LOGIN_RATE_LIMIT_PER_MINUTE

    # Trigger limit failed attempts for existing account
    for _ in range(limit):
        r = client.post(
            "/api/v1/auth/login",
            json={"email": user.email, "password": "BadPassword123!"},
        )
        assert r.status_code == 401

    blocked_existing = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": password},
    )
    assert blocked_existing.status_code == 429
    assert int(blocked_existing.headers.get("retry-after", "0")) >= 1

    # Same behavior for unknown email (no account enumeration)
    unknown_email = f"nonexistent-{uuid.uuid4().hex[:8]}@supportdesk.local"
    for _ in range(limit):
        r = client.post(
            "/api/v1/auth/login",
            json={"email": unknown_email, "password": "BadPassword123!"},
        )
        assert r.status_code == 401

    blocked_unknown = client.post(
        "/api/v1/auth/login",
        json={"email": unknown_email, "password": "BadPassword123!"},
    )
    assert blocked_unknown.status_code == 429
    assert blocked_existing.json() == blocked_unknown.json()
