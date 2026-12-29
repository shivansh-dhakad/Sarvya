"""Shared ticket rules (active statuses, overdue definition)."""
from __future__ import annotations

from datetime import datetime, timezone

from app.models.enums import TicketStatus

ACTIVE_TICKET_STATUSES = (
    TicketStatus.OPEN,
    TicketStatus.TRIAGED,
    TicketStatus.ASSIGNED,
    TicketStatus.IN_PROGRESS,
    TicketStatus.REPAIR_SUBMITTED,
    TicketStatus.UNDER_VERIFICATION,
    TicketStatus.REOPENED,
)
OVERDUE_AFTER_DAYS = 7


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def is_overdue_ticket(ticket, *, now: datetime | None = None) -> bool:
    """Overdue = active ticket past its SLA due time, or open longer than the overdue window."""
    if ticket.status not in ACTIVE_TICKET_STATUSES:
        return False
    reference = as_utc(now) or datetime.now(timezone.utc)
    if ticket.sla_due_at is not None:
        return as_utc(ticket.sla_due_at) < reference
    start = as_utc(ticket.first_reported_at or ticket.created_at)
    if start is None:
        return False
    return (reference - start).total_seconds() > OVERDUE_AFTER_DAYS * 86400
