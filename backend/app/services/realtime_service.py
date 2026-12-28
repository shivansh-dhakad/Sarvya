"""In-process realtime event broker for authority live updates.

Events are kept in a bounded per-jurisdiction buffer so a reconnecting client can
ask for recent events with `since`. SSE connections use `subscribe()`.
The broker is process-local; notification rows in the database remain the durable
source of truth, and the frontend can poll `/events/authority/recent` as a fallback.
"""
from __future__ import annotations

import queue
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RealtimeBroker:
    def __init__(self, *, max_recent: int = 200):
        self._lock = threading.Lock()
        self._sequence = 0
        self._recent: dict[str, list[dict]] = {}
        self._subscribers: dict[str, list[queue.Queue]] = {}
        self._max_recent = max_recent

    def publish(self, jurisdiction_id, event_type: str, payload: dict) -> dict:
        key = str(jurisdiction_id or "global")
        with self._lock:
            self._sequence += 1
            event = {
                "id": f"{self._sequence}",
                "seq": self._sequence,
                "type": event_type,
                "jurisdiction_id": key,
                "created_at": _utcnow().isoformat(),
                **payload,
            }
            buffer = self._recent.setdefault(key, [])
            buffer.append(event)
            if len(buffer) > self._max_recent:
                del buffer[: len(buffer) - self._max_recent]
            subscribers = list(self._subscribers.get(key, []))
        for subscriber in subscribers:
            try:
                subscriber.put_nowait(event)
            except queue.Full:
                pass
        return event

    def recent(self, jurisdiction_id, *, since: int = 0, limit: int = 50) -> list[dict]:
        key = str(jurisdiction_id or "global")
        with self._lock:
            return [event for event in self._recent.get(key, []) if int(event["seq"]) > int(since)][-limit:]

    @contextmanager
    def subscribe(self, jurisdiction_id):
        key = str(jurisdiction_id or "global")
        channel: queue.Queue = queue.Queue(maxsize=100)
        with self._lock:
            self._subscribers.setdefault(key, []).append(channel)
        try:
            yield channel
        finally:
            with self._lock:
                subscribers = self._subscribers.get(key, [])
                if channel in subscribers:
                    subscribers.remove(channel)
                if not subscribers:
                    self._subscribers.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._sequence = 0
            self._recent.clear()
            self._subscribers.clear()


broker = RealtimeBroker()


def publish_ticket_event(jurisdiction_id, event_type: str, ticket, *, title: str, body: str | None = None, extra: dict | None = None) -> dict:
    payload = {
        "title": title,
        "body": body,
        "entity_type": "ticket",
        "entity_id": str(ticket.id) if ticket is not None else None,
        "ticket_id": str(ticket.id) if ticket is not None else None,
        "ticket_number": getattr(ticket, "ticket_number", None),
    }
    if extra:
        payload.update(extra)
    return broker.publish(jurisdiction_id, event_type, payload)
