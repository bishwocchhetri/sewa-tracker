"""Redis-backed rate limiting with an in-process fallback for tests and dev.

Keys are fixed windows. Redis is used when ``REDIS_URL`` is configured and
reachable; otherwise a thread-safe in-memory dictionary is used. The limiter
never fails closed on a Redis outage in development; in production nginx also
applies request rate limits at the edge.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from fastapi import Request

from app.core.config import settings
from app.core.errors import AppError
from app.core.logging import client_ip_var

try:  # redis is optional at import time for test environments
    import redis as redis_lib
except Exception:  # pragma: no cover
    redis_lib = None  # type: ignore[assignment]


class RateLimiter:
    """Fixed-window rate limiter with Redis and in-memory backends."""

    def __init__(self) -> None:
        self._memory: dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()
        self._redis: Any = None
        self._redis_checked = False

    def _get_redis(self) -> Any:
        if self._redis_checked:
            return self._redis
        self._redis_checked = True
        if not settings.redis_url or redis_lib is None:
            return None
        try:
            client = redis_lib.Redis.from_url(settings.redis_url, socket_connect_timeout=0.5, socket_timeout=0.5, decode_responses=True)
            client.ping()
            self._redis = client
        except Exception:
            self._redis = None
        return self._redis

    def hit(self, key: str, limit: int, window: int) -> tuple[bool, int, int]:
        """Record a hit. Returns ``(allowed, remaining, retry_after_seconds)``."""
        if not settings.rate_limit_enabled:
            return True, limit, 0
        now = time.time()
        client = self._get_redis()
        if client is not None:
            try:
                full_key = "rl:" + key
                count = int(client.incr(full_key))
                if count == 1:
                    client.expire(full_key, window)
                ttl = max(1, int(client.ttl(full_key)))
                return count <= limit, max(0, limit - count), ttl
            except Exception:
                pass
        with self._lock:
            count, reset_at = self._memory.get(key, (0, now + window))
            if reset_at <= now:
                count, reset_at = 0, now + window
            count += 1
            self._memory[key] = (count, reset_at)
            # Opportunistic cleanup keeps the fallback bounded.
            if len(self._memory) > 5000:
                for old_key in [k for k, (_, expiry) in self._memory.items() if expiry <= now][:1000]:
                    self._memory.pop(old_key, None)
            return count <= limit, max(0, limit - count), max(1, int(reset_at - now))

    def reset(self) -> None:
        """Clear the in-memory store and forget the Redis connection."""
        with self._lock:
            self._memory.clear()
        self._redis = None
        self._redis_checked = False


limiter = RateLimiter()


def enforce_rate_limit(key: str, limit: int, window: int = 60) -> None:
    """Raise HTTP 429 when the key exceeded its limit."""
    allowed, _remaining, retry_after = limiter.hit(key, limit, window)
    if not allowed:
        raise AppError(
            429,
            "Too many requests. Please wait and try again.",
            "RATE_LIMITED",
            headers={"Retry-After": str(retry_after)},
        )


def client_key(request: Request) -> str:
    """Return a rate-limit key for the caller's IP address."""
    forwarded = request.headers.get("x-forwarded-for", "")
    ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "unknown")
    return ip or "unknown"


def rate_limit(scope: str, limit_attr: str, window: int = 60) -> Callable[..., None]:
    """Build a FastAPI dependency that limits by client IP for a scope."""

    def dependency(request: Request) -> None:
        ip = client_key(request)
        client_ip_var.set(ip)
        enforce_rate_limit(f"{scope}:{ip}", int(getattr(settings, limit_attr)), window)

    return dependency


def verify_captcha(token: str | None, remote_ip: str | None = None) -> None:
    """Optional CAPTCHA hook (disabled by default).

    When enabled, ``CAPTCHA_SECRET`` is treated as a Cloudflare Turnstile
    secret and the token is verified server-side. Without a token the request
    is rejected.
    """
    if not settings.captcha_enabled:
        return
    if not token:
        raise AppError(400, "CAPTCHA verification is required.", "CAPTCHA_REQUIRED")
    if not settings.captcha_secret:
        raise AppError(400, "CAPTCHA verification is required.", "CAPTCHA_REQUIRED")
    try:
        import httpx

        response = httpx.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data={"secret": settings.captcha_secret, "response": token, "remoteip": remote_ip or ""},
            timeout=5.0,
        )
        if not response.json().get("success"):
            raise AppError(400, "CAPTCHA verification failed.", "CAPTCHA_FAILED")
    except AppError:
        raise
    except Exception as exc:
        raise AppError(400, "CAPTCHA verification failed.", "CAPTCHA_FAILED") from exc


def dependency_noop() -> None:
    """Placeholder used when a router has no rate limit."""
    return None


# Common aliases used by routers.
login_ip_limit = rate_limit("login", "login_limit")
register_ip_limit = rate_limit("register", "register_limit", 60)
forgot_ip_limit = rate_limit("forgot", "forgot_limit", 300)
tracking_ip_limit = rate_limit("tracking", "tracking_limit")
verify_ip_limit = rate_limit("verify", "verify_limit")
upload_ip_limit = rate_limit("upload", "upload_limit")
payment_ip_limit = rate_limit("payment", "payment_limit")
