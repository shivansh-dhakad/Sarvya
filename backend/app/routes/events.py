"""Live authority event stream (Server-Sent Events) and recent-event polling."""
from __future__ import annotations

import json
import queue
import uuid

from flask import Blueprint, Response, current_app, g, request, stream_with_context

from app.extensions import db
from app.middleware.auth import authenticate, get_bearer_token
from app.middleware.rbac import require_roles_or_permission
from app.models import User
from app.services import realtime_service
from app.utils.errors import AuthenticationError
from app.utils.responses import success_response
from app.utils.security import role_value

bp = Blueprint("events", __name__)


def _scope_key(user):
    if role_value(user.role) == "authority":
        return user.jurisdiction_id
    return request.args.get("jurisdiction_id") or user.jurisdiction_id


@bp.get("/authority/recent")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def recent_events():
    try:
        since = int(request.args.get("since") or 0)
    except ValueError:
        since = 0
    events = realtime_service.broker.recent(_scope_key(g.current_user), since=since)
    return success_response(events)


@bp.get("/authority/stream")
def authority_stream():
    """SSE stream. Accepts the access token from the Authorization header or `access_token` query."""
    token = get_bearer_token() or request.args.get("access_token")
    if not token:
        raise AuthenticationError("Authentication is required. Provide a valid Bearer token.")
    claims = current_app.extensions["auth_provider"].verify_access_token(token)
    try:
        user_id = uuid.UUID(str(claims.get("sub")))
    except (TypeError, ValueError):
        raise AuthenticationError("Invalid session token.")
    user = db.session.get(User, user_id)
    if user is None or user.is_deleted or not user.is_active:
        raise AuthenticationError("The account for this session is not active.")
    if role_value(user.role) not in ("authority", "admin"):
        raise AuthenticationError("This stream is for authority and administrator users.")
    scope = user.jurisdiction_id if role_value(user.role) == "authority" else None

    def generate():
        yield "event: ready\ndata: {}\n\n"
        with realtime_service.broker.subscribe(scope) as channel:
            while True:
                try:
                    event = channel.get(timeout=15)
                except queue.Empty:
                    yield ": keep-alive\n\n"
                    continue
                payload = json.dumps(event, default=str)
                yield f"id: {event['seq']}\nevent: {event['type']}\ndata: {payload}\n\n"

    response = Response(stream_with_context(generate()), mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Accel-Buffering"] = "no"
    return response
