"""Administrator user management. Requires the `users.manage` permission."""
from __future__ import annotations

from flask import Blueprint, current_app, g, request

from app.middleware.auth import authenticate
from app.middleware.rate_limit import rate_limit
from app.middleware.rbac import require_permission, require_roles
from app.services import user_service
from app.utils.http import json_body
from app.utils.responses import created_response, paginated_response, success_response
from app.utils.validators import parse_pagination

bp = Blueprint("users", __name__)


@bp.get("/assignable")
@authenticate
@require_roles("authority", "admin")
def list_assignable_users():
    """Active authority users in the caller's jurisdiction (for ticket assignment)."""
    users = user_service.list_assignable_users(
        g.current_user, jurisdiction_id=request.args.get("jurisdiction_id") or None
    )
    return success_response([user.to_summary() for user in users])


@bp.get("")
@authenticate
@require_permission("users.manage")
def list_users():
    page, per_page = parse_pagination(
        request.args, current_app.config["DEFAULT_PAGE_SIZE"], current_app.config["MAX_PAGE_SIZE"]
    )
    is_active_raw = request.args.get("is_active")
    is_active = None
    if is_active_raw is not None and is_active_raw.lower() in {"true", "false"}:
        is_active = is_active_raw.lower() == "true"
    items, total = user_service.list_users(
        role=request.args.get("role") or None,
        jurisdiction_id=request.args.get("jurisdiction_id") or None,
        search=request.args.get("search") or None,
        is_active=is_active,
        page=page,
        per_page=per_page,
    )
    return paginated_response([user.to_dict() for user in items], page=page, per_page=per_page, total=total)


@bp.post("")
@authenticate
@require_permission("users.manage")
@rate_limit("users_write", max_requests=20)
def create_user():
    user = user_service.create_staff(json_body())
    return created_response(user.to_dict(), message="Staff account created.")


@bp.get("/<uuid:user_id>")
@authenticate
@require_permission("users.manage")
def get_user(user_id):
    return success_response(user_service.get_user(user_id).to_dict())


@bp.patch("/<uuid:user_id>")
@authenticate
@require_permission("users.manage")
@rate_limit("users_write", max_requests=30)
def update_user(user_id):
    user = user_service.update_user(g.current_user, user_id, json_body())
    return success_response(user.to_dict(), message="User updated.")


@bp.delete("/<uuid:user_id>")
@authenticate
@require_permission("users.manage")
@rate_limit("users_write", max_requests=20)
def deactivate_user(user_id):
    user = user_service.deactivate_user(g.current_user, user_id)
    return success_response({"id": str(user.id), "deactivated": True}, message="User deactivated.")
