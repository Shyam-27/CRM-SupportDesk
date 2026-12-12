from pathlib import Path
import os

from dotenv import load_dotenv
import pytest
from fastapi.testclient import TestClient

# Load root .env if present (safe no-op if already injected by container/CI)
ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"
if ROOT_ENV.exists():
    load_dotenv(ROOT_ENV, override=False)

_running_in_docker = Path("/.dockerenv").exists()
_pg_user = os.environ.get("POSTGRES_USER", "supportdesk")
_pg_password = os.environ.get("POSTGRES_PASSWORD", "test")
_pg_port = os.environ.get("POSTGRES_PORT", "5432")
_pg_host = os.environ.get("POSTGRES_HOST", "localhost")
if _pg_host == "postgres" and not _running_in_docker:
    _pg_host = "localhost"

_test_db = os.environ.get("TEST_POSTGRES_DB", "supportdesk_crm_test")
_redis_host = os.environ.get("REDIS_HOST", "localhost")
if _redis_host == "redis" and not _running_in_docker:
    _redis_host = "localhost"
_redis_port = os.environ.get("REDIS_PORT", "6379")

os.environ["APP_ENV"] = "test"
os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-key-at-least-32-chars")
os.environ["DATABASE_URL"] = (
    os.environ.get("TEST_DATABASE_URL")
    or f"postgresql+psycopg://{_pg_user}:{_pg_password}@{_pg_host}:{_pg_port}/{_test_db}"
)
os.environ["REDIS_URL"] = f"redis://{_redis_host}:{_redis_port}/0"
os.environ["CELERY_BROKER_URL"] = f"redis://{_redis_host}:{_redis_port}/1"
os.environ["CELERY_RESULT_BACKEND"] = f"redis://{_redis_host}:{_redis_port}/2"

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.main import app  # noqa: E402


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
