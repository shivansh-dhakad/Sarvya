"""Pavexa backend application factory."""
from __future__ import annotations

import logging
import time
import uuid

from flask import Flask, current_app, g, request

from app.config import get_config
from app.extensions import cors, db, migrate

__version__ = "1.0.0"


def create_app(config_name: str | None = None, overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(get_config(config_name))
    if overrides:
        app.config.update(overrides)
    app.json.sort_keys = False

    if app.config.get("ENVIRONMENT") == "production":
        # Phase 2: production inference runs on Redis + RQ with the dedicated worker.
        # `auto` is useful for local development, but production must always use
        # the shared RQ queue. Normalize it here as well as in ProductionConfig
        # so deployment overrides cannot make the process exit before binding
        # Render's port.
        if str(app.config.get("QUEUE_BACKEND") or "").strip().lower() == "auto":
            app.config["QUEUE_BACKEND"] = "rq"
        if not app.config.get("REDIS_URL"):
            raise RuntimeError("REDIS_URL is required in production (inference jobs use Redis + RQ).")
        if (app.config.get("QUEUE_BACKEND") or "").lower() != "rq":
            raise RuntimeError("QUEUE_BACKEND must be 'rq' in production.")
        secret = str(app.config.get("SECRET_KEY") or "")
        if len(secret) < 32 or secret in {"dev-only-secret-change-me", "change-me-to-a-long-random-string"}:
            raise RuntimeError("SECRET_KEY must be a unique random value of at least 32 characters in production.")
        from app.middleware.rate_limit import resolve_rate_limit_backend

        if resolve_rate_limit_backend(app.config) != "redis":
            raise RuntimeError("RATE_LIMIT_BACKEND must use Redis in production so limits are shared across workers.")

    from app.utils.logging import configure_logging

    configure_logging(app)

    db.init_app(app)
    migrate.init_app(app, db, compare_type=True, render_as_batch=True)
    cors.init_app(
        app,
        resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
        allow_headers=["Content-Type", "Authorization", "Idempotency-Key", "X-Idempotency-Key", "X-Request-ID"],
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    )

    from app.services.auth_providers import create_auth_provider

    app.extensions["auth_provider"] = create_auth_provider(app)

    # Import models so SQLAlchemy metadata is complete before blueprints/CLI run.
    from app import models  # noqa: F401

    from app.routes import register_blueprints

    register_blueprints(app)

    from app.utils.errors import register_error_handlers

    register_error_handlers(app)

    from app.cli import register_cli

    register_cli(app)

    _register_request_hooks(app)
    _maybe_start_outbox_relay(app)
    return app


def _maybe_start_outbox_relay(app: Flask) -> None:
    """Start the background outbox relay in non-testing environments."""
    if not app.config.get("OUTBOX_RELAY_ENABLED") or app.config.get("TESTING"):
        return
    try:
        from app.services.inference.relay import start_outbox_relay

        start_outbox_relay(app)
    except Exception:  # noqa: BLE001 - the relay must never block app start-up
        logging.getLogger("pavexa.inference.relay").exception("Could not start the inference outbox relay")


def _register_request_hooks(app: Flask) -> None:
    request_logger = logging.getLogger("pavexa.request")

    @app.before_request
    def _start_timer():
        g.request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        g.request_start = time.perf_counter()

    @app.after_request
    def _finish(response):
        duration_ms = round((time.perf_counter() - getattr(g, "request_start", time.perf_counter())) * 1000, 2)
        request_id = getattr(g, "request_id", "")
        response.headers["X-Request-ID"] = request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(self)")
        if current_app.config.get("ENVIRONMENT") == "production":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.path.startswith("/api/"):
            request_logger.info(
                "%s %s -> %s", request.method, request.path, response.status_code,
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.path,
                    "status": response.status_code,
                    "duration_ms": duration_ms,
                },
            )
        return response
