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
from app.models import Notification, NotificationType, TicketStatus, User, UserRole, utcnow
from app.services import realtime_service
from app.services.ticket_rules import ACTIVE_TICKET_STATUSES, as_utc, is_overdue_ticket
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
    "critical_ticket",
    "hotspot_escalation",
    "overdue_repair",
    "ticket_reopened",
    "repair_verification_failed",
    "ticket_escalated",
    "inspection_requested",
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


def notify_authorities(
    jurisdiction_id,
    *,
    title: str,
    body: str | None = None,
    event_type: str,
    entity_type: str | None = "ticket",
    entity_id: str | None = None,
    metadata: dict | None = None,
    exclude_user_id=None,
) -> list[Notification]:
    """Persist in-app notifications for active authorities and publish a live event."""
    if jurisdiction_id is None:
        return []
    officers = db.session.scalars(
        select(User).where(
            User.jurisdiction_id == jurisdiction_id,
            User.role == UserRole.AUTHORITY,
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
    ).all()
    created: list[Notification] = []
    for officer in officers:
        if exclude_user_id is not None and officer.id == exclude_user_id:
            continue
        created.append(
            notify(
                officer.id,
                title=title,
                body=body,
                type=NotificationType.TICKET_UPDATE,
                event_type=event_type,
                metadata=metadata,
                entity_type=entity_type,
                entity_id=entity_id,
            )
        )
    metadata = metadata or {}
    realtime_service.broker.publish(
        jurisdiction_id,
        event_type,
        {
            "title": title,
            "body": body,
            "entity_type": entity_type,
            "entity_id": str(entity_id) if entity_id is not None else None,
            "ticket_id": metadata.get("ticket_id") or (str(entity_id) if entity_type == "ticket" and entity_id else None),
            "ticket_number": metadata.get("ticket_number"),
            "metadata": metadata,
        },
    )
    return created


def notify_overdue_tickets(jurisdiction_id) -> int:
    """Create overdue notifications (one per ticket per day) and publish live events."""
    if jurisdiction_id is None:
        return 0
    from app.models import DamageTicket

    now = utcnow()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tickets = db.session.scalars(
        select(DamageTicket).where(
            DamageTicket.jurisdiction_id == jurisdiction_id,
            DamageTicket.deleted_at.is_(None),
            DamageTicket.status.in_(ACTIVE_TICKET_STATUSES),
        )
    ).all()
    created = 0
    for ticket in tickets:
        if not is_overdue_ticket(ticket, now=now):
            continue
        already = db.session.scalar(
            select(Notification.id).where(
                Notification.event_type == "overdue_repair",
                Notification.entity_id == str(ticket.id),
                Notification.created_at >= day_start,
            ).limit(1)
        )
        if already is not None:
            continue
        title = f"Repair overdue for ticket {ticket.ticket_number}"
        body = f"{ticket.title} has been pending beyond the repair target."
        notify_authorities(
            jurisdiction_id,
            title=title,
            body=body,
            event_type="overdue_repair",
            entity_type="ticket",
            entity_id=str(ticket.id),
            metadata={"ticket_number": ticket.ticket_number, "ticket_id": str(ticket.id)},
        )
        created += 1
    if created:
        db.session.commit()
    return created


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
