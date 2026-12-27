"""Consistent API response envelope.

Success: {"success": true, "data": ..., "meta": {...}}
Error:   {"success": false, "error": {"code": ..., "message": ..., "details": [...]}}
"""
from __future__ import annotations

from typing import Any

from flask import jsonify


def success_response(data: Any = None, *, message: str | None = None,
                     meta: dict | None = None, status: int = 200):
    body: dict[str, Any] = {"success": True, "data": data}
    if message:
        body["message"] = message
    if meta is not None:
        body["meta"] = meta
    response = jsonify(body)
    response.status_code = status
    return response


def created_response(data: Any = None, *, message: str | None = None, meta: dict | None = None):
    return success_response(data, message=message or "Resource created.", meta=meta, status=201)


def paginated_response(items: list, *, page: int, per_page: int, total: int,
                       message: str | None = None):
    pages = (total + per_page - 1) // per_page if per_page else 0
    meta = {"pagination": {"page": page, "per_page": per_page, "total": total, "pages": pages}}
    return success_response(items, message=message, meta=meta)
