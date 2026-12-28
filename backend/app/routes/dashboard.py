"""Role-specific dashboard aggregates."""
from __future__ import annotations

from flask import Blueprint, g

from app.middleware.auth import authenticate
from app.middleware.rbac import require_roles, require_roles_or_permission
from flask import request

from app.services import dashboard_service
from app.utils.responses import success_response

bp = Blueprint("dashboard", __name__)


@bp.get("/citizen")
@authenticate
@require_roles("citizen")
def citizen_dashboard():
    return success_response(dashboard_service.citizen_dashboard(g.current_user))


@bp.get("/authority")
@authenticate
@require_roles("authority")
def authority_dashboard():
    return success_response(dashboard_service.authority_dashboard(g.current_user))


@bp.get("/authority/map")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def authority_map():
    filters = {
        "priority": request.args.get("priority") or None,
        "damage_type": request.args.get("damage_type") or None,
        "status": request.args.get("status") or None,
        "date_from": request.args.get("date_from") or None,
        "date_to": request.args.get("date_to") or None,
        "ward": request.args.get("ward") or request.args.get("jurisdiction_id") or None,
        "hotspot_status": request.args.get("hotspot_status") or None,
    }
    return success_response(dashboard_service.authority_map(g.current_user, filters))


@bp.get("/admin")
@authenticate
@require_roles("admin")
def admin_dashboard():
    return success_response(dashboard_service.admin_dashboard())


@bp.get("/admin/monitoring")
@authenticate
@require_roles("admin")
def admin_monitoring():
    return success_response(dashboard_service.admin_monitoring())
