import logging

from fastapi import APIRouter, Response, status
from redis import Redis

from app.core.config import get_settings
from app.db.session import check_database_health
from app.schemas.health import DependencyChecks, HealthResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Health"])


def check_redis_health() -> bool:
    """Verify Redis connectivity with PING."""
    settings = get_settings()
    client: Redis | None = None
    try:
        client = Redis.from_url(
            settings.REDIS_URL,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        return bool(client.ping())
    except Exception as exc:
        logger.warning("Redis health check failed: %s", exc)
        return False
    finally:
        if client is not None:
            client.close()


@router.get("/health", response_model=HealthResponse)
def health_check(response: Response) -> HealthResponse:
    """Liveness and dependency readiness endpoint for API, PostgreSQL, and Redis."""
    settings = get_settings()
    db_ok = check_database_health()
    redis_ok = check_redis_health()
    all_ok = db_ok and redis_ok

    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthResponse(
        status="ok" if all_ok else "degraded",
        service=settings.APP_NAME,
        environment=settings.APP_ENV,
        checks=DependencyChecks(
            database="ok" if db_ok else "error",
            redis="ok" if redis_ok else "error",
        ),
    )
