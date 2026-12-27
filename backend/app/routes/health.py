from __future__ import annotations

import sqlalchemy as sa
from flask import Blueprint, current_app, jsonify

from app.extensions import db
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


@bp.get("/health/inference")
def inference_health():
    """Queue, worker heartbeat and job counts for monitoring (read-only, no secrets)."""
    from app.services.inference.health import inference_health_detail

    detail = inference_health_detail()
    return success_response(detail)
