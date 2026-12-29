"""Sliding-window API rate limiter.

Production uses Redis so limits are shared across every API worker. When Redis is not
configured (local development and tests), an in-memory fallback is used. If Redis fails
during a request, the limiter logs the error and falls back to the process-local limiter
so sensitive endpoints stay limited instead of failing open without any limit.
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import defaultdict, deque
from functools import wraps

from flask import current_app, g, request

from app.utils.errors import ApiError

logger = logging.getLogger("pavexa.rate_limit")

_LOCK = threading.Lock()
_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_REDIS_CLIENTS: dict[tuple[str, str], object] = {}

# Atomic sliding-window check: remove expired entries, reject when the limit is reached,
# otherwise add the request. Returns {1, 0} when allowed or {0, retry_after_ms} when limited.
_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  local retry = window
  if oldest[2] then
    retry = tonumber(oldest[2]) + window - now
    if retry < 0 then retry = 0 end
  end
  return {0, retry}
end
redis.call('ZADD', key, now, member)
redis.call('PEXPIRE', key, window + 1000)
return {1, 0}
"""


class RateLimitError(ApiError):
    status_code = 429
    code = "RATE_LIMITED"
    message = "Too many requests. Please slow down and try again shortly."


def resolve_rate_limit_backend(config) -> str:
    """Return 'redis' or 'memory' for the supplied Flask config."""
    requested = str(config.get("RATE_LIMIT_BACKEND") or "auto").strip().lower()
    redis_url = (config.get("RATE_LIMIT_REDIS_URL") or config.get("REDIS_URL") or "").strip()
    if requested == "auto":
        return "redis" if redis_url else "memory"
    if requested not in ("redis", "memory"):
        raise RuntimeError(
            f"Unknown RATE_LIMIT_BACKEND '{requested}'. Use auto, redis or memory."
        )
    if requested == "redis" and not redis_url:
        raise RuntimeError("RATE_LIMIT_BACKEND=redis requires RATE_LIMIT_REDIS_URL or REDIS_URL.")
    return requested


def reset_rate_limiter() -> None:
    """Clear process-local buckets and cached Redis clients (used by tests)."""
    with _LOCK:
        _BUCKETS.clear()
    for client in _REDIS_CLIENTS.values():
        try:
            client.close()
        except Exception:  # noqa: BLE001 - best effort cleanup
            pass
    _REDIS_CLIENTS.clear()


def _get_redis_client(config):
    url = (config.get("RATE_LIMIT_REDIS_URL") or config.get("REDIS_URL") or "").strip()
    if not url:
        raise RuntimeError("Redis rate limiting is selected but no Redis URL is configured.")
    cache_key = (url, str(config.get("RATE_LIMIT_KEY_PREFIX") or "pavexa:rate-limit"))
    with _LOCK:
        client = _REDIS_CLIENTS.get(cache_key)
        if client is None:
            import redis

            client = redis.from_url(
                url,
                socket_connect_timeout=5,
                socket_timeout=5,
                decode_responses=True,
            )
            _REDIS_CLIENTS[cache_key] = client
    return client


def _consume_memory(key: str, limit: int, window_seconds: int) -> None:
    now = time.monotonic()
    cutoff = now - window_seconds
    with _LOCK:
        bucket = _BUCKETS[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            raise RateLimitError(
                f"Rate limit exceeded ({limit} requests per {window_seconds}s). Please wait before retrying."
            )
        bucket.append(now)


def _consume_redis(config, key: str, limit: int, window_seconds: int) -> None:
    client = _get_redis_client(config)
    now_ms = int(time.time() * 1000)
    window_ms = int(window_seconds * 1000)
    member = f"{now_ms}-{uuid.uuid4().hex}"
    result = client.eval(_SLIDING_WINDOW_LUA, 1, key, now_ms, window_ms, limit, member)
    allowed = bool(int(result[0]))
    if not allowed:
        retry_seconds = max(1, int((int(result[1]) + 999) // 1000)) if len(result) > 1 else window_seconds
        raise RateLimitError(
            f"Rate limit exceeded ({limit} requests per {window_seconds}s). "
            f"Please wait about {retry_seconds}s before retrying."
        )


def rate_limit(scope: str, *, max_requests: int = 30, window_seconds: int = 60):
    """Apply a per-user (or per-IP) sliding-window limit to a sensitive endpoint."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if current_app.config.get("TESTING") and not current_app.config.get("ENABLE_RATE_LIMIT_IN_TESTS"):
                return fn(*args, **kwargs)
            configured = current_app.config.get("ADMIN_RATE_LIMIT_PER_MINUTE")
            limit = int(configured) if configured else max_requests
            user_id = getattr(getattr(g, "current_user", None), "id", None)
            identity = str(user_id) if user_id else (request.remote_addr or "anonymous")
            prefix = str(current_app.config.get("RATE_LIMIT_KEY_PREFIX") or "pavexa:rate-limit")
            key = f"{prefix}:{scope}:{identity}"

            if resolve_rate_limit_backend(current_app.config) == "redis":
                try:
                    _consume_redis(current_app.config, key, limit, window_seconds)
                except RateLimitError:
                    raise
                except Exception:  # noqa: BLE001 - keep limits active if Redis is unavailable
                    logger.warning(
                        "Redis rate limiter unavailable; using in-memory fallback",
                        exc_info=True,
                    )
                else:
                    # Call the view only after the limiter succeeds; never re-run it on error.
                    return fn(*args, **kwargs)
            _consume_memory(key, limit, window_seconds)
            return fn(*args, **kwargs)

        return wrapper

    return decorator
