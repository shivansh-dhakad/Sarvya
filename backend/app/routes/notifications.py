"""Notification endpoints for the signed-in user."""
from __future__ import annotations

from flask import Blueprint, current_app, g, request

from app.middleware.auth import authenticate
from app.services import notification_service
from app.utils.security import role_value
from app.utils.responses import paginated_response, success_response
from app.utils.validators import parse_pagination

bp = Blueprint("notifications", __name__)


@bp.get("")
@authenticate
def list_notifications():
    page, per_page = parse_pagination(
        request.args, current_app.config["DEFAULT_PAGE_SIZE"], current_app.config["MAX_PAGE_SIZE"]
    )
    unread_only = request.args.get("unread_only", "").lower() == "true"
    if role_value(g.current_user.role) == "authority":
        notification_service.notify_overdue_tickets(g.current_user.jurisdiction_id)
    items, total = notification_service.list_for_user(
        g.current_user.id, page=page, per_page=per_page, unread_only=unread_only
    )
    return paginated_response(
        [item.to_dict() for item in items], page=page, per_page=per_page, total=total
    )


@bp.get("/unread-count")
@authenticate
def unread_count():
    return success_response({"unread_count": notification_service.unread_count(g.current_user.id)})


@bp.patch("/<uuid:notification_id>/read")
@authenticate
def mark_read(notification_id):
    notification = notification_service.mark_read(g.current_user.id, notification_id)
    return success_response(notification.to_dict(), message="Notification marked as read.")


@bp.post("/read-all")
@authenticate
def mark_all_read():
    updated = notification_service.mark_all_read(g.current_user.id)
    return success_response({"updated": updated}, message="All notifications marked as read.")
