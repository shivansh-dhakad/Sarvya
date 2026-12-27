"""Notification service with pluggable delivery channels.

In-app notifications are persisted directly to the `notifications` table. Additional
channels (`email`, `push`) can be registered via `register_channel_handler(...)`
without modifying domain services.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy import func, select, update

from app.extensions import db
from app.models import Notification, NotificationType
from app.utils.errors import NotFoundError
from app.utils.validators import coerce_uuid

logger = logging.getLogger("pavexa.notifications")

# Supported event types emitted across the citizen reporting lifecycle.
NOTIFICATION_EVENTS = (
    "report_received",
    "ai_processing_completed",
    "ticket_created",
    "report_merged",
    "repair_assigned",
    "repair_started",
    "repair_completed",
    "ticket_closed",
    "ticket_reopened",
    "manual_review_requested",
    "citizen_feedback",
)

ChannelHandler = Callable[[Notification], None]
_CHANNEL_HANDLERS: dict[str, ChannelHandler] = {}


def register_channel_handler(channel: str, handler: ChannelHandler) -> None:
    """Register an external delivery channel handler (e.g. 'email', 'push')."""
    _CHANNEL_HANDLERS[channel.strip().lower()] = handler


def get_registered_channels() -> list[str]:
    return ["in_app", *sorted(_CHANNEL_HANDLERS.keys())]


def _dispatch_external_channels(notification: Notification) -> None:
    for channel in notification.channels or []:
        key = str(channel).lower()
        if key == "in_app":
            continue
        handler = _CHANNEL_HANDLERS.get(key)
        if handler is None:
            continue
        try:
            handler(notification)
        except Exception:  # noqa: BLE001 - external channel errors must not fail DB writes
            logger.exception("Notification delivery failed for channel=%s event=%s", key, notification.event_type)


def notify(
    user_id: uuid.UUID,
    *,
    title: str,
    body: str | None = None,
    type: NotificationType = NotificationType.SYSTEM,
    event_type: str | None = None,
    channels: list[str] | None = None,
    metadata: dict | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> Notification:
    """Queue a notification in the current session (caller commits)."""
    resolved_channels = list(channels) if channels else ["in_app"]
    if "in_app" not in resolved_channels:
        resolved_channels.insert(0, "in_app")
    notification = Notification(
        user_id=user_id,
        type=type,
        event_type=event_type,
        channels=resolved_channels,
        metadata_json=metadata,
        title=title[:200],
        body=body,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
    )
    db.session.add(notification)
    _dispatch_external_channels(notification)
    return notification


def list_for_user(user_id: uuid.UUID, *, page: int, per_page: int, unread_only: bool = False) -> tuple[list, int]:
    conditions = [Notification.user_id == user_id]
    if unread_only:
        conditions.append(Notification.is_read.is_(False))
    total = db.session.scalar(select(func.count()).select_from(Notification).where(*conditions)) or 0
    items = db.session.scalars(
        select(Notification)
        .where(*conditions)
        .order_by(Notification.created_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).all()
    return items, total


def unread_count(user_id: uuid.UUID) -> int:
    return db.session.scalar(
        select(func.count()).select_from(Notification).where(
            Notification.user_id == user_id, Notification.is_read.is_(False)
        )
    ) or 0


def mark_read(user_id: uuid.UUID, notification_id: str) -> Notification:
    notification = db.session.scalar(
        select(Notification).where(
            Notification.id == coerce_uuid(notification_id, "notification_id"),
            Notification.user_id == user_id,
        )
    )
    if notification is None:
        raise NotFoundError("Notification not found.")
    if not notification.is_read:
        notification.is_read = True
        notification.read_at = datetime.now(timezone.utc)
        db.session.commit()
    return notification


def mark_all_read(user_id: uuid.UUID) -> int:
    result = db.session.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
        .values(is_read=True, read_at=datetime.now(timezone.utc))
    )
    db.session.commit()
    return result.rowcount or 0
