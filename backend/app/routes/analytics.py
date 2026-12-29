"""Repair verification and road health analytics endpoints."""
from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware.auth import authenticate
from app.middleware.rbac import require_roles_or_permission
from app.services import analytics_service
from app.utils.responses import success_response

bp = Blueprint("analytics", __name__)


@bp.get("/authority")
@bp.get("/repair")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def authority_analytics():
    data = analytics_service.repair_analytics(
        g.current_user,
        jurisdiction_id=request.args.get("jurisdiction_id") or request.args.get("ward") or None,
    )
    return success_response(data)
