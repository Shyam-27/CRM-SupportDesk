from fastapi.testclient import TestClient

from app.api.v1 import health


def test_health_ok_when_dependencies_healthy(
    client: TestClient, monkeypatch: object
) -> None:
    monkeypatch.setattr(health, "check_database_health", lambda: True)
    monkeypatch.setattr(health, "check_redis_health", lambda: True)

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["checks"] == {"database": "ok", "redis": "ok"}


def test_health_degraded_returns_503_when_dependency_fails(
    client: TestClient, monkeypatch: object
) -> None:
    monkeypatch.setattr(health, "check_database_health", lambda: True)
    monkeypatch.setattr(health, "check_redis_health", lambda: False)

    response = client.get("/api/v1/health")

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["checks"] == {"database": "ok", "redis": "error"}
