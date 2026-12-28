"""Scoring configuration endpoints (administrator only)."""
from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware.auth import authenticate
from app.middleware.rate_limit import rate_limit
from app.middleware.rbac import require_permission, require_roles
from app.services import scoring_service, ticket_service
from app.utils.http import json_body
from app.utils.responses import created_response, success_response
from app.utils.security import ALL_ADMIN_PERMISSIONS, PERMISSION_DESCRIPTIONS

bp = Blueprint("scoring", __name__)


@bp.get("/meta")
@authenticate
@require_roles("admin")
def scoring_meta():
    return success_response(
        {
            "factor_keys": list(scoring_service.KNOWN_FACTOR_KEYS),
            "weighted_factor_keys": list(scoring_service.WEIGHTED_FACTOR_KEYS),
            "default_factors": scoring_service.DEFAULT_SCORING_FACTORS,
            "default_settings": scoring_service.DEFAULT_SETTINGS,
            "setting_limits": {k: {"min": v[0], "max": v[1]} for k, v in scoring_service.SETTING_LIMITS.items()},
            "sample_tickets": scoring_service.DEFAULT_SAMPLE_TICKETS,
            "priority_thresholds": scoring_service.DEFAULT_PRIORITY_THRESHOLDS,
            "permissions": [
                {"key": key, "description": PERMISSION_DESCRIPTIONS.get(key, "")} for key in ALL_ADMIN_PERMISSIONS
            ],
        }
    )


@bp.get("/configurations")
@authenticate
@require_permission("scoring.manage")
def list_configurations():
    items = scoring_service.list_configurations()
    return success_response([item.to_dict() for item in items])


@bp.get("/configurations/active")
@authenticate
@require_permission("scoring.manage")
def active_configuration():
    config = scoring_service.ensure_default_configuration(created_by=g.current_user.id)
    return success_response(config.to_dict())


@bp.post("/configurations")
@authenticate
@require_permission("scoring.manage")
@rate_limit("scoring_write", max_requests=20)
def create_configuration():
    config = scoring_service.create_configuration(json_body(), created_by=g.current_user.id)
    return created_response(config.to_dict(), message="Scoring configuration created.")


@bp.post("/preview")
@authenticate
@require_permission("scoring.manage")
def preview_scoring():
    payload = request.get_json(silent=True) or {}
    return success_response(scoring_service.preview_scores(payload))


@bp.post("/configurations/<uuid:config_id>/activate")
@authenticate
@require_permission("scoring.manage")
@rate_limit("scoring_write", max_requests=20)
def activate_configuration(config_id):
    config = scoring_service.activate_configuration(str(config_id), actor_id=g.current_user.id)
    return success_response(config.to_dict(), message="Scoring configuration activated.")


@bp.get("/configurations/<uuid:config_id>")
@authenticate
@require_permission("scoring.manage")
def get_configuration(config_id):
    config = scoring_service.get_configuration(str(config_id))
    return success_response(config.to_dict())


@bp.patch("/factors/<uuid:factor_id>")
@authenticate
@require_permission("scoring.manage")
@rate_limit("scoring_write", max_requests=30)
def update_factor(factor_id):
    factor = scoring_service.update_factor(str(factor_id), json_body(), created_by=g.current_user.id)
    return success_response(
        factor.to_dict(), message="Scoring factor updated as a new configuration version."
    )


@bp.post("/configurations/<uuid:config_id>/recalculate/preview")
@authenticate
@require_permission("scoring.manage")
def preview_recalculate_with_configuration(config_id):
    """Preview affected open tickets before executing a recalculation."""
    config = scoring_service.get_configuration(str(config_id))
    payload = request.get_json(silent=True) or {}
    result = scoring_service.preview_recalculation(
        config=config, jurisdiction_id=payload.get("jurisdiction_id")
    )
    return success_response(result)


@bp.post("/configurations/<uuid:config_id>/recalculate")
@authenticate
@require_permission("scoring.manage")
@rate_limit("scoring_recalculate", max_requests=10)
def recalculate_with_configuration(config_id):
    """Controlled recalculation of open tickets (does not change saved history)."""
    config = scoring_service.get_configuration(str(config_id))
    payload = request.get_json(silent=True) or {}
    result = scoring_service.recalculate_open_tickets(
        trigger=f"configuration_v{config.version}_recalculation",
        config=config,
        jurisdiction_id=payload.get("jurisdiction_id"),
        actor_id=g.current_user.id,
    )
    return success_response(result, message="Open tickets recalculated.")


@bp.post("/recalculate")
@authenticate
@require_permission("scoring.manage")
@rate_limit("scoring_recalculate", max_requests=10)
def recalculate_active():
    payload = request.get_json(silent=True) or {}
    result = scoring_service.recalculate_open_tickets(
        trigger="manual_recalculation",
        jurisdiction_id=payload.get("jurisdiction_id"),
        actor_id=g.current_user.id,
    )
    return success_response(result, message="Open tickets recalculated.")


@bp.get("/tickets/<uuid:ticket_id>/explanation")
@authenticate
@require_permission("scoring.manage")
def ticket_explanation(ticket_id):
    ticket = ticket_service.get_ticket(g.current_user, ticket_id)
    return success_response(scoring_service.ticket_explanation(ticket))
