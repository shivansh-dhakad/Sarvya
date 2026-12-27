"""Audit logging service. Rows are added to the current session; the caller commits."""
from __future__ import annotations

import logging
import uuid

from flask import g, has_request_context, request

from app.extensions import db
from app.models import AuditLog

logger = logging.getLogger("pavexa.audit")


def log(action: str, *, entity_type: str | None = None, entity_id=None, details: dict | None = None,
        actor_id: uuid.UUID | None = None) -> AuditLog:
    if actor_id is None:
        current = getattr(g, "current_user", None) if _has_app_context() else None
        actor_id = getattr(current, "id", None)

    ip_address = None
    user_agent = None
    if has_request_context():
        forwarded = request.headers.get("X-Forwarded-For")
        ip_address = forwarded.split(",")[0].strip() if forwarded else request.remote_addr
        user_agent = request.user_agent.string[:255] if request.user_agent else None

    entry = AuditLog(
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        ip_address=ip_address,
        user_agent=user_agent,
        details=details,
    )
    db.session.add(entry)
    logger.info("audit action=%s entity=%s/%s", action, entity_type, entity_id, extra={
        "actor_id": str(actor_id) if actor_id else None, "entity_type": entity_type,
        "entity_id": str(entity_id) if entity_id is not None else None,
    })
    return entry


def _has_app_context() -> bool:
    from flask import has_app_context

    return has_app_context()
