"""Small serialization helpers shared by models and routes."""
from __future__ import annotations

from datetime import datetime
from typing import Any


def iso(value: datetime | None) -> str | None:
    """Serialize a datetime to an ISO-8601 string."""
    if value is None:
        return None
    return value.isoformat()


def uuid_str(value: Any) -> str | None:
    return str(value) if value is not None else None
