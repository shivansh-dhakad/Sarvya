"""Lightweight in-memory sliding-window rate limiter for sensitive admin endpoints."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from functools import wraps

from flask import current_app, g, request

from app.utils.errors import ApiError

_LOCK = threading.Lock()
_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


class RateLimitError(ApiError):
    status_code = 429
    code = "RATE_LIMITED"
    message = "Too many requests. Please slow down and try again shortly."


def reset_rate_limiter() -> None:
    with _LOCK:
        _BUCKETS.clear()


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
            key = f"{scope}:{identity}"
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
            return fn(*args, **kwargs)

        return wrapper

    return decorator
