import hashlib
import logging

from fastapi import status
from redis import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.exceptions import AppException

logger = logging.getLogger(__name__)


class LoginRateLimiter:
    """Redis-backed sliding/fixed-window rate limiter for failed login attempts."""

    def __init__(self, redis_url: str | None = None) -> None:
        settings = get_settings()
        self.redis_url = redis_url or settings.REDIS_URL
        self.max_attempts = settings.LOGIN_RATE_LIMIT_PER_MINUTE
        self.window_seconds = settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS

    def _client(self) -> Redis:
        return Redis.from_url(
            self.redis_url,
            socket_connect_timeout=2,
            socket_timeout=2,
            decode_responses=True,
        )

    @staticmethod
    def _build_key(client_ip: str, normalized_email: str) -> str:
        """Hash email so raw PII is never stored in Redis keys."""
        email_digest = hashlib.sha256(normalized_email.encode("utf-8")).hexdigest()[:24]
        safe_ip = client_ip.strip() or "unknown"
        return f"rate_limit:login:ip_email:{safe_ip}:{email_digest}"

    def check_limit(self, *, client_ip: str, normalized_email: str) -> None:
        """Raise 429 Too Many Requests if failed login threshold is already reached."""
        key = self._build_key(client_ip, normalized_email)
        client: Redis | None = None
        try:
            client = self._client()
            raw_count = client.get(key)
            if raw_count is not None and int(raw_count) >= self.max_attempts:
                ttl = client.ttl(key)
                retry_after = ttl if isinstance(ttl, int) and ttl > 0 else self.window_seconds
                raise AppException(
                    code="RATE_LIMIT_EXCEEDED",
                    message="Too many failed login attempts. Please try again later.",
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    headers={"Retry-After": str(retry_after)},
                )
        except AppException:
            raise
        except RedisError as exc:
            logger.warning("Redis unavailable during login rate-limit check: %s", exc)
        finally:
            if client is not None:
                client.close()

    def record_failure(self, *, client_ip: str, normalized_email: str) -> None:
        """Increment failed login counter and enforce expiry window."""
        key = self._build_key(client_ip, normalized_email)
        client: Redis | None = None
        try:
            client = self._client()
            count = client.incr(key)
            if count == 1:
                client.expire(key, self.window_seconds)
        except RedisError as exc:
            logger.warning("Redis unavailable during login failure tracking: %s", exc)
        finally:
            if client is not None:
                client.close()

    def reset(self, *, client_ip: str, normalized_email: str) -> None:
        """Clear failed-attempt counter after a successful authentication."""
        key = self._build_key(client_ip, normalized_email)
        client: Redis | None = None
        try:
            client = self._client()
            client.delete(key)
        except RedisError as exc:
            logger.warning("Redis unavailable during login counter reset: %s", exc)
        finally:
            if client is not None:
                client.close()
