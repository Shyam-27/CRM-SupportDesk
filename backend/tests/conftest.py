from pathlib import Path
import os

from dotenv import load_dotenv
import pytest
from fastapi.testclient import TestClient

# Load root .env if present (safe no-op if already injected by container/CI)
ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"
if ROOT_ENV.exists():
    load_dotenv(ROOT_ENV, override=False)

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-key-at-least-32-chars")
os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://supportdesk:test@localhost:5432/supportdesk_test"
)
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("CELERY_BROKER_URL", "redis://localhost:6379/1")
os.environ.setdefault("CELERY_RESULT_BACKEND", "redis://localhost:6379/2")

from app.main import app  # noqa: E402


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
