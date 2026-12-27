"""Road segment endpoints for authority and administrator users."""
from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware.auth import authenticate
from app.middleware.rbac import require_roles_or_permission
from app.services import road_segment_service
from app.utils.http import json_body
from app.utils.responses import created_response, success_response

bp = Blueprint("road_segments", __name__)


@bp.get("")
@authenticate
@require_roles_or_permission("jurisdictions.manage", "authority")
def list_road_segments():
    include_inactive = request.args.get("include_inactive", "").lower() == "true"
    items = road_segment_service.list_road_segments(
        g.current_user,
        jurisdiction_id=request.args.get("jurisdiction_id") or None,
        include_inactive=include_inactive,
    )
    return success_response([segment.to_dict() for segment in items])


@bp.post("")
@authenticate
@require_roles_or_permission("jurisdictions.manage", "authority")
def create_road_segment():
    segment = road_segment_service.create_road_segment(g.current_user, json_body())
    return created_response(segment.to_dict(), message="Road segment created.")


@bp.patch("/<uuid:segment_id>")
@authenticate
@require_roles_or_permission("jurisdictions.manage", "authority")
def update_road_segment(segment_id):
    segment = road_segment_service.update_road_segment(g.current_user, segment_id, json_body())
    return success_response(segment.to_dict(), message="Road segment updated.")
