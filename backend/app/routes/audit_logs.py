"""Audit log endpoints (administrator with `audit.read`)."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from flask import Blueprint, current_app, request

from app.extensions import db
from app.middleware.auth import authenticate
from app.middleware.rbac import require_permission
from app.models import AuditLog
from app.utils.responses import paginated_response
from app.utils.validators import coerce_uuid, parse_pagination

bp = Blueprint("audit_logs", __name__)


@bp.get("")
@authenticate
@require_permission("audit.read")
def list_audit_logs():
    page, per_page = parse_pagination(
        request.args, current_app.config["DEFAULT_PAGE_SIZE"], current_app.config["MAX_PAGE_SIZE"]
    )
    conditions = []
    action = request.args.get("action")
    if action:
        conditions.append(AuditLog.action == action)
    entity_type = request.args.get("entity_type")
    if entity_type:
        conditions.append(AuditLog.entity_type == entity_type)
    actor_id = request.args.get("actor_id")
    if actor_id:
        conditions.append(AuditLog.actor_id == coerce_uuid(actor_id, "actor_id"))

    total = db.session.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    items = db.session.scalars(
        select(AuditLog)
        .options(selectinload(AuditLog.actor))
        .where(*conditions)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).all()
    return paginated_response([item.to_dict() for item in items], page=page, per_page=per_page, total=total)
