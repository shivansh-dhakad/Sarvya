"""Role-specific dashboard aggregates."""
from __future__ import annotations

from flask import Blueprint, g

from app.middleware.auth import authenticate
from app.middleware.rbac import require_roles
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


@bp.get("/admin")
@authenticate
@require_roles("admin")
def admin_dashboard():
    return success_response(dashboard_service.admin_dashboard())
