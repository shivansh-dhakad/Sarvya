"""Repair team endpoints for authority and administrator users."""
from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware.auth import authenticate
from app.middleware.rbac import require_roles_or_permission
from app.services import team_service
from app.utils.http import json_body
from app.utils.responses import created_response, success_response

bp = Blueprint("teams", __name__)


@bp.get("")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def list_teams():
    items = team_service.list_teams(
        g.current_user,
        jurisdiction_id=request.args.get("jurisdiction_id") or None,
        include_inactive=request.args.get("include_inactive", "").lower() == "true",
    )
    return success_response([team.to_dict() for team in items])


@bp.post("")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def create_team():
    team = team_service.create_team(g.current_user, json_body())
    return created_response(team.to_dict(), message="Repair team created.")


@bp.get("/<uuid:team_id>")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def get_team(team_id):
    return success_response(team_service.get_team(g.current_user, team_id).to_dict())


@bp.patch("/<uuid:team_id>")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def update_team(team_id):
    team = team_service.update_team(g.current_user, team_id, json_body())
    return success_response(team.to_dict(), message="Repair team updated.")
