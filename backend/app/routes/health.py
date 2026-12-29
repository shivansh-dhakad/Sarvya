from __future__ import annotations

import hmac
from datetime import datetime, timezone

import sqlalchemy as sa
from flask import Blueprint, current_app, jsonify, request

from app.extensions import db
from app.middleware.rate_limit import rate_limit
from app.utils.errors import AuthenticationError
from app.utils.responses import success_response

bp = Blueprint("health", __name__)


@bp.get("/health")
def health():
    db_ok = True
    try:
        db.session.execute(sa.text("SELECT 1"))
    except Exception:
        db_ok = False
    payload = {
        "success": True,
        "data": {
            "status": "ok" if db_ok else "degraded",
            "database": "ok" if db_ok else "unavailable",
            "service": "pavexa-api",
            "auth_provider": current_app.extensions["auth_provider"].name,
        },
    }
    if db_ok:
        try:
            from app.services.inference.health import inference_health_summary

            payload["data"]["inference"] = inference_health_summary()
        except Exception:  # noqa: BLE001 - health must stay available even if a query fails
            db.session.rollback()
            payload["data"]["inference"] = {"status": "unknown"}
    return jsonify(payload), 200 if db_ok else 503


@bp.route("/wakeup", methods=["GET", "HEAD"])
@rate_limit("wakeup", max_requests=30, window_seconds=60)
def wakeup():
    """Lightweight keep-alive endpoint for an external scheduled job.

    It deliberately does not touch the database or inference stack, so a simple
    request is enough to wake a sleeping Render web service. Set WAKEUP_TOKEN
    in the deployment environment to require the X-Wakeup-Token header.
    """
    expected = str(current_app.config.get("WAKEUP_TOKEN") or "")
    supplied = request.headers.get("X-Wakeup-Token", "")
    if expected and not hmac.compare_digest(supplied, expected):
        raise AuthenticationError("A valid X-Wakeup-Token header is required.", code="invalid_wakeup_token")

    return success_response(
        {
            "status": "awake",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        message="Wake-up request acknowledged.",
    )


@bp.get("/health/inference")
def inference_health():
    """Queue, worker heartbeat and job counts for monitoring (read-only, no secrets)."""
    from app.services.inference.health import inference_health_detail

    detail = inference_health_detail()
    return success_response(detail)
