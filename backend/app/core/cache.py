"""Small Redis JSON cache with graceful fallback when Redis is unavailable."""
from __future__ import annotations

import json
import logging
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)
_client: Any = None
_checked = False


def _redis() -> Any:
    global _client, _checked
    if _checked:
        return _client
    _checked = True
    if not settings.redis_url:
        return None
    try:
        import redis

        client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=0.5, socket_timeout=0.5, decode_responses=True)
        client.ping()
        _client = client
    except Exception as exc:
        logger.warning("redis_cache_unavailable", extra={"extra_data": {"error": str(exc)}})
        _client = None
    return _client


def get_json(key: str) -> Any | None:
    """Return a cached JSON value or None."""
    client = _redis()
    if client is None:
        return None
    try:
        raw = client.get("cache:" + key)
        return json.loads(raw) if raw else None
    except Exception:
        return None


def set_json(key: str, value: Any, ttl: int = 300) -> None:
    """Cache a JSON value for ``ttl`` seconds."""
    client = _redis()
    if client is None:
        return
    try:
        client.set("cache:" + key, json.dumps(value, ensure_ascii=False, default=str), ex=ttl)
    except Exception:
        pass


def invalidate_prefix(prefix: str) -> None:
    """Delete cached keys that start with ``prefix``."""
    client = _redis()
    if client is None:
        return
    try:
        for key in client.scan_iter(match="cache:" + prefix + "*", count=200):
            client.delete(key)
    except Exception:
        pass


def reset_cache() -> None:
    """Forget the Redis client (used by tests)."""
    global _client, _checked
    _client = None
    _checked = False
