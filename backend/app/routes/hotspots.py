"""Hotspot endpoints for authority and administrator users."""
from __future__ import annotations

from flask import Blueprint, current_app, g, request

from app.middleware.auth import authenticate
from app.middleware.rbac import require_roles_or_permission
from app.services import hotspot_service
from app.utils.http import json_body
from app.utils.responses import created_response, paginated_response, success_response
from app.utils.validators import parse_pagination

bp = Blueprint("hotspots", __name__)


@bp.get("")
@authenticate
@require_roles_or_permission("hotspots.manage", "authority")
def list_hotspots():
    page, per_page = parse_pagination(
        request.args, current_app.config["DEFAULT_PAGE_SIZE"], current_app.config["MAX_PAGE_SIZE"]
    )
    items, total = hotspot_service.list_hotspots(
        g.current_user,
        status=request.args.get("status") or None,
        jurisdiction_id=request.args.get("jurisdiction_id") or None,
        page=page,
        per_page=per_page,
    )
    return paginated_response([item.to_dict() for item in items], page=page, per_page=per_page, total=total)


@bp.get("/<uuid:hotspot_id>")
@authenticate
@require_roles_or_permission("hotspots.manage", "authority")
def get_hotspot(hotspot_id):
    hotspot = hotspot_service.get_hotspot(g.current_user, hotspot_id)
    return success_response(hotspot.to_dict())


@bp.get("/<uuid:hotspot_id>/tickets")
@authenticate
@require_roles_or_permission("hotspots.manage", "authority")
def list_hotspot_tickets(hotspot_id):
    items = hotspot_service.list_hotspot_tickets(g.current_user, hotspot_id)
    return success_response([item.to_summary() for item in items])


@bp.post("")
@authenticate
@require_roles_or_permission("hotspots.manage", "authority")
def create_hotspot():
    hotspot = hotspot_service.create_hotspot(g.current_user, json_body())
    return created_response(hotspot.to_dict(), message="Hotspot created.")


@bp.post("/detect")
@authenticate
@require_roles_or_permission("hotspots.manage", "authority")
def detect_hotspots():
    payload = request.get_json(silent=True) or {}
    jurisdiction_id = payload.get("jurisdiction_id")
    if g.current_user.role.value == "authority":
        jurisdiction_id = g.current_user.jurisdiction_id
    result = hotspot_service.detect_hotspots(jurisdiction_id)
    return success_response(result, message="Hotspot detection completed.")
