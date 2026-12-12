import gzip
import io
import os
from pathlib import Path
import tarfile
import uuid
import zipfile

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from redis import Redis
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.seed import seed_database
from app.models import Ticket


def _build_admin_pg_url() -> str:
    user = os.environ.get("POSTGRES_USER", "supportdesk")
    password = os.environ.get("POSTGRES_PASSWORD", "")
    port = os.environ.get("POSTGRES_PORT", "5432")
    host = "postgres" if Path("/.dockerenv").exists() else "localhost"
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/postgres"


@pytest.fixture(scope="module", autouse=True)
def seeded_attach_test_db() -> str:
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
def db_session(seeded_attach_test_db: str):
    engine = create_engine(seeded_attach_test_db, future=True)
    SessionTesting = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = SessionTesting()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture(autouse=True)
def isolated_upload_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    settings = get_settings()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    redis_client = Redis.from_url(settings.REDIS_URL, decode_responses=True)
    try:
        keys = redis_client.keys("rate_limit:login:*")
        if keys:
            redis_client.delete(*keys)
        yield tmp_path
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


def _make_valid_zip_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("diagnostic.log", "2026-12-12T10:00:00Z INFO ok\n")
    return buf.getvalue()


def _make_valid_tar_bytes() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        data = b"sample tar payload\n"
        info = tarfile.TarInfo(name="trace.txt")
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _make_valid_gz_bytes() -> bytes:
    return gzip.compress(b"compressed diagnostics\n")


def test_valid_attachment_uploads_and_safe_downloads(
    client: TestClient, db_session: Session, isolated_upload_dir: Path
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    acme_ticket = db_session.scalar(
        select(Ticket).where(Ticket.ticket_number == "TCK-0001")
    )
    assert acme_ticket is not None

    samples = [
        ("app.log", b"2026-12-12 ERROR connection timeout\n", "text/plain"),
        ("notes.txt", b"Plain troubleshooting note", "text/plain"),
        ("payload.json", b'{"status": "error", "code": 502}', "application/json"),
        ("metrics.csv", b"ts,latency_ms\n1700000000,42\n", "text/csv"),
        ("capture.pcap", b"\xd4\xc3\xb2\xa1\x02\x00\x04\x00", "application/vnd.tcpdump.pcap"),
        ("capture.pcapng", b"\x0a\x0d\x0d\x0a\x1c\x00\x00\x00", "application/x-pcapng"),
        ("bundle.zip", _make_valid_zip_bytes(), "application/zip"),
        ("archive.tar", _make_valid_tar_bytes(), "application/x-tar"),
        ("diag.gz", _make_valid_gz_bytes(), "application/gzip"),
        ("bundle.tgz", _make_valid_gz_bytes(), "application/gzip"),
    ]

    for filename, content, mime in samples:
        up = client.post(
            f"/api/v1/tickets/{acme_ticket.id}/attachments",
            headers=alice_headers,
            files={"file": (filename, io.BytesIO(content), mime)},
        )
        assert up.status_code == 201, f"{filename} failed: {up.text}"
        meta = up.json()
        assert meta["original_filename"] == filename
        assert meta["file_size_bytes"] == len(content)
        # Never expose stored_filename or disk path
        assert "stored_filename" not in meta
        assert str(isolated_upload_dir) not in up.text

        dl = client.get(
            f"/api/v1/tickets/{acme_ticket.id}/attachments/{meta['id']}/download",
            headers=alice_headers,
        )
        assert dl.status_code == 200
        assert dl.content == content
        assert dl.headers.get("x-content-type-options") == "nosniff"
        assert f'attachment; filename="{filename}"' in dl.headers.get(
            "content-disposition", ""
        )


def test_attachment_size_limit_and_invalid_extensions_rejected(
    client: TestClient, db_session: Session
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    acme_ticket = db_session.scalar(
        select(Ticket).where(Ticket.ticket_number == "TCK-0001")
    )
    assert acme_ticket is not None

    # > 5 MB rejected
    oversized = b"A" * (5 * 1024 * 1024 + 1)
    big_resp = client.post(
        f"/api/v1/tickets/{acme_ticket.id}/attachments",
        headers=alice_headers,
        files={"file": ("huge.log", io.BytesIO(oversized), "text/plain")},
    )
    assert big_resp.status_code == 422
    assert big_resp.json()["error"]["code"] == "ATTACHMENT_TOO_LARGE"

    # Disallowed extensions rejected
    for bad_name, mime in [
        ("malware.exe", "application/octet-stream"),
        ("script.sh", "text/plain"),
        ("xss.html", "text/html"),
        ("vector.svg", "image/svg+xml"),
        ("photo.png", "image/png"),
    ]:
        resp = client.post(
            f"/api/v1/tickets/{acme_ticket.id}/attachments",
            headers=alice_headers,
            files={"file": (bad_name, io.BytesIO(b"hello"), mime)},
        )
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "UNSUPPORTED_ATTACHMENT_TYPE"


def test_mime_spoofing_executable_signatures_and_path_traversal_rejected(
    client: TestClient, db_session: Session
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    acme_ticket = db_session.scalar(
        select(Ticket).where(Ticket.ticket_number == "TCK-0001")
    )
    assert acme_ticket is not None

    # 1. MIME spoofing: .txt with application/x-msdownload or .zip with invalid magic bytes
    spoofed_mime = client.post(
        f"/api/v1/tickets/{acme_ticket.id}/attachments",
        headers=alice_headers,
        files={"file": ("notes.txt", io.BytesIO(b"hello"), "application/x-msdownload")},
    )
    assert spoofed_mime.status_code == 422
    assert spoofed_mime.json()["error"]["code"] == "INVALID_ATTACHMENT_MIME"

    spoofed_zip = client.post(
        f"/api/v1/tickets/{acme_ticket.id}/attachments",
        headers=alice_headers,
        files={"file": ("fake.zip", io.BytesIO(b"not really a zip"), "application/zip")},
    )
    assert spoofed_zip.status_code == 422
    assert spoofed_zip.json()["error"]["code"] == "INVALID_ATTACHMENT_SIGNATURE"

    # 2. Executable signatures disguised as allowed extensions (PE, ELF, Mach-O)
    for sig_name, payload in [
        ("pe_disguised.txt", b"MZ\x90\x00\x03\x00\x00\x00"),
        ("elf_disguised.log", b"\x7fELF\x02\x01\x01\x00"),
        ("macho_disguised.txt", b"\xcf\xfa\xed\xfe\x07\x00\x00\x01"),
        ("pe_as_zip.zip", b"MZ\x90\x00fakezip"),
    ]:
        mime = "application/zip" if sig_name.endswith(".zip") else "text/plain"
        resp = client.post(
            f"/api/v1/tickets/{acme_ticket.id}/attachments",
            headers=alice_headers,
            files={"file": (sig_name, io.BytesIO(payload), mime)},
        )
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "EXECUTABLE_ATTACHMENT_REJECTED"

    # 3. Path traversal filenames rejected
    for evil_name in ("../../etc/passwd.txt", "..\\secret.log", "dir/sub.txt"):
        resp = client.post(
            f"/api/v1/tickets/{acme_ticket.id}/attachments",
            headers=alice_headers,
            files={"file": (evil_name, io.BytesIO(b"traversal"), "text/plain")},
        )
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "INVALID_FILENAME"


def test_cross_company_and_unauthenticated_attachment_access_rejected(
    client: TestClient, db_session: Session
) -> None:
    alice_headers = _login_headers(client, "alice.mercer@acme.example.com")
    priya_headers = _login_headers(client, "priya.nair@globex.example.com")

    acme_ticket = db_session.scalar(
        select(Ticket).where(Ticket.ticket_number == "TCK-0001")
    )
    globex_ticket = db_session.scalar(
        select(Ticket).where(Ticket.ticket_number == "TCK-0003")
    )
    assert acme_ticket is not None and globex_ticket is not None

    # Alice uploads to Acme's ticket
    up = client.post(
        f"/api/v1/tickets/{acme_ticket.id}/attachments",
        headers=alice_headers,
        files={"file": ("acme.log", io.BytesIO(b"acme log data"), "text/plain")},
    )
    assert up.status_code == 201
    att_id = up.json()["id"]

    # Unauthenticated download -> 401
    unauth = client.get(
        f"/api/v1/tickets/{acme_ticket.id}/attachments/{att_id}/download"
    )
    assert unauth.status_code == 401

    # Priya (Globex) cannot list, upload to, or download Acme's attachment -> 404
    assert (
        client.get(
            f"/api/v1/tickets/{acme_ticket.id}/attachments", headers=priya_headers
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/tickets/{acme_ticket.id}/attachments",
            headers=priya_headers,
            files={"file": ("evil.txt", io.BytesIO(b"hi"), "text/plain")},
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/tickets/{acme_ticket.id}/attachments/{att_id}/download",
            headers=priya_headers,
        ).status_code
        == 404
    )
    # Also mismatched (globex_ticket.id, acme_attachment.id) fails -> 404
    assert (
        client.get(
            f"/api/v1/tickets/{globex_ticket.id}/attachments/{att_id}/download",
            headers=priya_headers,
        ).status_code
        == 404
    )
