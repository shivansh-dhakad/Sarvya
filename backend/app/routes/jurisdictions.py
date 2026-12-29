"""Jurisdiction endpoints. Reads are available to signed-in users; writes need `jurisdictions.manage`."""
from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware.auth import authenticate
from app.middleware.rbac import require_permission
from app.services import jurisdiction_service
from app.utils.http import json_body
from app.utils.responses import created_response, success_response
from app.utils.security import role_value

bp = Blueprint("jurisdictions", __name__)


@bp.get("/public")
def public_jurisdictions():
    """Active jurisdictions for signup/report forms (no sensitive data)."""
    items = jurisdiction_service.list_jurisdictions(include_inactive=False)
    return success_response([item.to_summary() for item in items])


@bp.get("")
@authenticate
def list_jurisdictions():
    role = role_value(g.current_user.role)
    include_inactive = request.args.get("include_inactive", "").lower() == "true" and role == "admin"
    items = jurisdiction_service.list_jurisdictions(include_inactive=include_inactive)
    if role == "authority":
        items = [item for item in items if item.id == g.current_user.jurisdiction_id]
    return success_response([item.to_dict() for item in items])


@bp.post("")
@authenticate
@require_permission("jurisdictions.manage")
def create_jurisdiction():
    jurisdiction = jurisdiction_service.create_jurisdiction(json_body(), actor_id=g.current_user.id)
    return created_response(jurisdiction.to_dict(), message="Jurisdiction created.")


@bp.patch("/<uuid:jurisdiction_id>")
@authenticate
@require_permission("jurisdictions.manage")
def update_jurisdiction(jurisdiction_id):
    jurisdiction = jurisdiction_service.update_jurisdiction(jurisdiction_id, json_body())
    return success_response(jurisdiction.to_dict(), message="Jurisdiction updated.")


@bp.delete("/<uuid:jurisdiction_id>")
@authenticate
@require_permission("jurisdictions.manage")
def delete_jurisdiction(jurisdiction_id):
    jurisdiction_service.delete_jurisdiction(jurisdiction_id)
    return success_response({"id": str(jurisdiction_id), "deleted": True}, message="Jurisdiction removed.")
