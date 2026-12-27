"""In-app notifications."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update

from app.extensions import db
from app.models import Notification, NotificationType
from app.utils.errors import NotFoundError
from app.utils.validators import coerce_uuid


def notify(user_id: uuid.UUID, *, title: str, body: str | None = None,
           type: NotificationType = NotificationType.SYSTEM, entity_type: str | None = None,
           entity_id: str | None = None) -> Notification:
    """Queue a notification in the current session (caller commits)."""
    notification = Notification(
        user_id=user_id,
        type=type,
        title=title[:200],
        body=body,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
    )
    db.session.add(notification)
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
