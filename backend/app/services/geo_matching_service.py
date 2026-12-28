"""Geospatial intelligence: road-segment association and duplicate-report matching.

Core rules
----------
* The first valid report for a distinct damage issue creates a ticket.
* Later reports matching the same physical damage merge into that ticket.
* Spatial distance is a CANDIDATE FILTER, never the only merge condition:
  damage category, time window, road segment and (when available) an exact
  image checksum also take part in the decision.
* Different nearby potholes stay separate tickets because the matching
  radius, damage category and road segment checks keep them apart.
* Concurrency: matching runs in one transaction under a PostGIS advisory
  lock keyed by a small geographic cell (plus neighbour cells). Unrelated
  areas lock different cells. On SQLite (tests/dev) a per-cell in-process
  lock gives the same behavior. `ticket_reports.report_id` is unique, so a
  retried or racing insertion can never link a report twice.
"""
from __future__ import annotations

import hashlib
import math
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models.enums import DAMAGE_TYPE_LABELS
from app.models import (
    DamageTicket,
    DamageType,
    NotificationType,
    Report,
    ReportStatus,
    RoadSegment,
    TicketPriority,
    TicketReport,
    TicketStatus,
    utcnow,
)
from app.services import audit_service, notification_service, scoring_service
from app.utils.geo import GeoPoint, distance_to_geometry_m, haversine_m, make_point

MAX_MATCH_ATTEMPTS = 6
_LOCK_REGISTRY_GUARD = threading.Lock()
_CELL_LOCKS: dict[str, threading.RLock] = {}


# --------------------------------------------------------------------------- locking


def _cell_lock(key: str) -> threading.RLock:
    with _LOCK_REGISTRY_GUARD:
        lock = _CELL_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _CELL_LOCKS[key] = lock
        return lock


def _cell_index(lat: float, lng: float, radius_m: float) -> tuple[int, int]:
    radius = max(float(radius_m), 1.0)
    lat_step = radius / 111_320.0
    lat0 = lat / lat_step
    lng_step = radius / max(111_320.0 * math.cos(math.radians(lat)), 1.0)
    lng0 = lng / max(lng_step, 1e-9)
    return int(math.floor(lat0)), int(math.floor(lng0))


def _lock_keys(jurisdiction_id, lat: float, lng: float, radius_m: float) -> list[str]:
    row, col = _cell_index(lat, lng, radius_m)
    keys = [
        f"geo-match:{jurisdiction_id}:{row + dr}:{col + dc}"
        for dr in (-1, 0, 1)
        for dc in (-1, 0, 1)
    ]
    return sorted(keys)


@contextmanager
def geo_advisory_locks(keys: list[str]):
    """Transaction-scoped PostgreSQL advisory locks, or process locks on SQLite."""
    dialect = db.session.get_bind().dialect.name
    if dialect == "postgresql":
        for key in keys:
            db.session.execute(select(func.pg_advisory_xact_lock(func.hashtext(key))))
    else:
        for key in keys:
            _cell_lock(key).acquire()
    try:
        yield
    finally:
        if dialect != "postgresql":
            for key in reversed(keys):
                _cell_lock(key).release()


# --------------------------------------------------------------------------- road segments


def _segment_geometry(segment: RoadSegment):
    return segment.geometry


def associate_road_segment(report: Report, *, commit: bool = False) -> RoadSegment | None:
    """Assign the nearest active road segment within the configured distance.

    If no segment is close enough, the report is marked `unassigned` for review.
    """
    if report.road_segment_id is not None:
        report.road_assignment_status = "assigned"
        if commit:
            db.session.commit()
        return db.session.get(RoadSegment, report.road_segment_id)
    if report.location is None or not hasattr(report.location, "lat"):
        report.road_assignment_status = "unassigned"
        if commit:
            db.session.commit()
        return None
    settings = scoring_service.get_active_settings()
    max_distance = float(settings["road_segment_max_distance_m"])
    segments = db.session.scalars(
        select(RoadSegment).where(
            RoadSegment.jurisdiction_id == report.jurisdiction_id,
            RoadSegment.deleted_at.is_(None),
            RoadSegment.is_active.is_(True),
        )
    ).all()
    best: RoadSegment | None = None
    best_distance = float("inf")
    for segment in segments:
        distance = distance_to_geometry_m(report.location, _segment_geometry(segment))
        if distance is not None and distance <= max_distance and distance < best_distance:
            best, best_distance = segment, distance
    if best is not None:
        report.road_segment_id = best.id
        report.road_assignment_status = "assigned"
        report.match_metadata = {
            **(report.match_metadata or {}),
            "road_segment_distance_m": round(best_distance, 2),
        }
    else:
        report.road_assignment_status = "unassigned"
    if commit:
        db.session.commit()
    return best


# --------------------------------------------------------------------------- matching rules


def _report_image_signatures(report: Report) -> set[str]:
    return {image.checksum_sha256 for image in report.images if image.checksum_sha256}


def _ticket_image_signatures(ticket: DamageTicket) -> set[str]:
    signatures: set[str] = set()
    for link in ticket.report_links:
        if link.report is not None:
            signatures.update(_report_image_signatures(link.report))
    return signatures


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _match_candidate_tickets(report: Report, settings: dict, *, now: datetime | None = None) -> list[dict]:
    """Return matching candidate tickets ordered by confidence (best first)."""
    base_radius = float(settings["spatial_matching_radius_m"])
    window_days = float(settings["matching_time_window_days"])
    checks_at = now or utcnow()
    report_point: GeoPoint | None = report.location if hasattr(report.location, "lat") else None
    if report_point is None:
        return []

    conditions = [
        DamageTicket.deleted_at.is_(None),
        DamageTicket.jurisdiction_id == report.jurisdiction_id,
        DamageTicket.status.in_(scoring_service.ACTIVE_TICKET_STATUSES),
        DamageTicket.location.is_not(None),
    ]
    if report.damage_type and report.damage_type != DamageType.UNKNOWN:
        # Candidate filter: same damage category (or a ticket whose category is unknown).
        conditions.append(DamageTicket.damage_type.in_([report.damage_type, DamageType.UNKNOWN]))
    if window_days > 0 and report.submitted_at is not None:
        earliest = _as_utc(report.submitted_at) - timedelta(days=window_days)
        conditions.append(
            (DamageTicket.last_reported_at.is_(None)) | (DamageTicket.last_reported_at >= earliest)
        )

    query = (
        select(DamageTicket)
        .options(selectinload(DamageTicket.report_links).selectinload(TicketReport.report).selectinload(Report.images))
        .where(*conditions)
    )
    # PostGIS pre-filter on PostgreSQL (spatial index on damage_tickets.location).
    if db.session.get_bind().dialect.name == "postgresql":
        query = query.where(func.ST_DWithin(DamageTicket.location, report_point, base_radius * 2))

    candidates: list[dict] = []
    report_signatures = _report_image_signatures(report)
    for ticket in db.session.scalars(query).all():
        if not hasattr(ticket.location, "lat"):
            continue
        distance = haversine_m(report_point, ticket.location)
        # GPS accuracy widens the effective radius (never narrows it below base radius).
        accuracy_allowance = min(float(report.gps_accuracy_m or 0.0), base_radius)
        effective_radius = base_radius + accuracy_allowance
        if distance > effective_radius:
            continue

        # Road segment: if both sides are known and differ, do not merge.
        if report.road_segment_id and ticket.road_segment_id and report.road_segment_id != ticket.road_segment_id:
            continue

        # Damage category must agree unless one side is unknown.
        if (
            report.damage_type
            and report.damage_type != DamageType.UNKNOWN
            and ticket.damage_type
            and ticket.damage_type != DamageType.UNKNOWN
            and report.damage_type != ticket.damage_type
        ):
            continue

        # Time window check per candidate.
        last = _as_utc(ticket.last_reported_at or ticket.created_at)
        if last is not None and window_days > 0 and report.submitted_at is not None:
            if abs((_as_utc(report.submitted_at) - last).total_seconds()) > window_days * 86400:
                continue

        image_match = bool(report_signatures & _ticket_image_signatures(ticket))
        distance_score = max(0.0, 1.0 - (distance / max(effective_radius, 1.0)))
        confidence = min(1.0, distance_score + (0.25 if image_match else 0.0))
        reasons = [
            f"distance {distance:.2f} m within {effective_radius:.2f} m",
            f"damage category {report.damage_type.value if report.damage_type else 'unknown'}",
        ]
        if report.road_segment_id and ticket.road_segment_id:
            reasons.append("same road segment")
        if image_match:
            reasons.append("identical image checksum")
        candidates.append(
            {
                "ticket": ticket,
                "distance_m": round(distance, 2),
                "confidence": round(confidence, 4),
                "image_match": image_match,
                "reasons": reasons,
            }
        )
    candidates.sort(key=lambda item: (-item["image_match"], -item["confidence"], item["distance_m"]))
    return candidates


def _damage_label(damage_type: DamageType | None) -> str:
    if damage_type is None:
        return "Road damage"
    return DAMAGE_TYPE_LABELS.get(damage_type.value, damage_type.value)


# --------------------------------------------------------------------------- process report


def process_report(report_id, *, actor_id: uuid.UUID | None = None, trigger: str = "auto_matching") -> dict:
    """Create or merge the ticket for a citizen report. Idempotent and concurrency-safe."""
    parsed_id = uuid.UUID(str(report_id)) if not isinstance(report_id, uuid.UUID) else report_id
    last_error: Exception | None = None
    for attempt in range(MAX_MATCH_ATTEMPTS):
        try:
            result = _process_report_once(parsed_id, actor_id=actor_id, trigger=trigger)
            return result
        except (IntegrityError, OperationalError) as exc:
            db.session.rollback()
            last_error = exc
            if attempt < MAX_MATCH_ATTEMPTS - 1:
                import time

                time.sleep(0.05 * (attempt + 1))
            # A racing worker committed first: re-check for the existing link on retry.
            existing = _existing_link_result(parsed_id)
            if existing is not None:
                return existing
            if attempt == MAX_MATCH_ATTEMPTS - 1:
                raise
    raise last_error or RuntimeError("Report matching failed.")


def _existing_link_result(report_id: uuid.UUID) -> dict | None:
    link = db.session.scalar(
        select(TicketReport)
        .options(selectinload(TicketReport.ticket))
        .where(TicketReport.report_id == report_id)
    )
    if link is None or link.ticket is None:
        return None
    return {"action": "already_linked", "ticket_id": str(link.ticket_id), "ticket_number": link.ticket.ticket_number}


def _process_report_once(report_id: uuid.UUID, *, actor_id=None, trigger: str = "auto_matching") -> dict:
    report = db.session.scalar(
        select(Report)
        .options(selectinload(Report.images), selectinload(Report.ticket_link), selectinload(Report.reporter))
        .where(Report.id == report_id)
    )
    if report is None:
        return {"action": "skipped", "reason": "report_not_found"}
    if report.ticket_link is not None:
        link = report.ticket_link
        return {
            "action": "already_linked",
            "ticket_id": str(link.ticket_id),
            "ticket_number": link.ticket.ticket_number if link.ticket else None,
        }
    if report.status in (ReportStatus.WITHDRAWN, ReportStatus.REJECTED) or report.deleted_at is not None:
        return {"action": "skipped", "reason": "report_not_matchable"}

    config = scoring_service.ensure_default_configuration()
    settings = scoring_service.configuration_settings(config)

    point: GeoPoint | None = report.location if hasattr(report.location, "lat") else None
    if point is None:
        return {"action": "skipped", "reason": "missing_location"}

    keys = _lock_keys(report.jurisdiction_id, point.lat, point.lng, float(settings["spatial_matching_radius_m"]))
    with geo_advisory_locks(keys):
        # Fresh read after acquiring the lock: another worker may have committed a ticket.
        db.session.expire_all()
        report = db.session.scalar(
            select(Report)
            .options(selectinload(Report.images), selectinload(Report.ticket_link), selectinload(Report.reporter))
            .where(Report.id == report_id)
        )
        if report is None:
            return {"action": "skipped", "reason": "report_not_found"}
        if report.ticket_link is not None:
            link = report.ticket_link
            return {
                "action": "already_linked",
                "ticket_id": str(link.ticket_id),
                "ticket_number": link.ticket.ticket_number if link.ticket else None,
            }
        if report.status in (ReportStatus.WITHDRAWN, ReportStatus.REJECTED) or report.deleted_at is not None:
            return {"action": "skipped", "reason": "report_not_matchable"}

        # Road segment association happens before matching so it can be part of the decision.
        associate_road_segment(report)

        candidates = _match_candidate_tickets(report, settings)
        if candidates:
            best = candidates[0]
            return _merge_report_into_ticket(report, best, trigger=trigger)
        return _create_ticket_for_report(report, config=config, trigger=trigger)


def _merge_report_into_ticket(report: Report, match: dict, *, trigger: str) -> dict:
    ticket: DamageTicket = match["ticket"]
    already_from_reporter = any(
        link.report is not None and link.report.reporter_id == report.reporter_id
        for link in ticket.report_links
    )
    db.session.add(
        TicketReport(
            ticket_id=ticket.id,
            report_id=report.id,
            linked_by=None,
            is_primary=False,
            note=f"Auto-matched: {'; '.join(match['reasons'])}",
        )
    )
    report.status = ReportStatus.LINKED_TO_TICKET
    report.match_metadata = {
        "decision": "merged_into_existing_ticket",
        "ticket_id": str(ticket.id),
        "ticket_number": ticket.ticket_number,
        "distance_m": match["distance_m"],
        "confidence": match["confidence"],
        "reasons": match["reasons"],
        "matched_at": scoring_service.iso(utcnow()),
        "trigger": trigger,
    }
    # Count unique valid submissions only: a second report from the same reporter
    # is linked for evidence but does not inflate the ticket report count.
    if not already_from_reporter:
        ticket.report_count = (ticket.report_count or 0) + 1
    ticket.unique_reporter_count = (ticket.unique_reporter_count or 0) + (0 if already_from_reporter else 1)
    submitted = _as_utc(report.submitted_at)
    if submitted is not None:
        first = _as_utc(ticket.first_reported_at)
        last = _as_utc(ticket.last_reported_at)
        if first is None or submitted < first:
            ticket.first_reported_at = report.submitted_at
        if last is None or submitted > last:
            ticket.last_reported_at = report.submitted_at
    if ticket.road_segment_id is None and report.road_segment_id is not None:
        ticket.road_segment_id = report.road_segment_id
    if ticket.damage_type == DamageType.UNKNOWN and report.damage_type != DamageType.UNKNOWN:
        ticket.damage_type = report.damage_type

    merge_score = scoring_service.apply_score_to_ticket(ticket, trigger="duplicate_report_merged")
    scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)

    from app.models import TicketStatusHistory

    db.session.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            from_status=ticket.status,
            to_status=ticket.status,
            changed_by=report.reporter_id,
            reason=f"Report {report.reference_code} merged by geospatial matching",
            details={
                "priority_score": merge_score["score"],
                "priority": ticket.priority.value if ticket.priority else None,
                "scoring_configuration_version": merge_score["configuration_version"],
                "merged_report_code": report.reference_code,
                "distance_m": match["distance_m"],
            },
        )
    )

    notification_service.notify(
        report.reporter_id,
        title=f"Report {report.reference_code} merged into ticket {ticket.ticket_number}",
        body=f"Your report was merged with an existing ticket ({ticket.ticket_number}) tracking the same damage.",
        type=NotificationType.REPORT_UPDATE,
        event_type="report_merged",
        metadata={"ticket_number": ticket.ticket_number, "reference_code": report.reference_code, "merged": True},
        entity_type="ticket",
        entity_id=str(ticket.id),
    )
    audit_service.log(
        "report.auto_merged",
        entity_type="report",
        entity_id=str(report.id),
        actor_id=report.reporter_id,
        details={
            "ticket_id": str(ticket.id),
            "ticket_number": ticket.ticket_number,
            "distance_m": match["distance_m"],
            "confidence": match["confidence"],
            "reasons": match["reasons"],
        },
    )
    db.session.commit()
    _run_hotspot_detection(report.jurisdiction_id)
    return {
        "action": "merged",
        "ticket_id": str(ticket.id),
        "ticket_number": ticket.ticket_number,
        "distance_m": match["distance_m"],
        "confidence": match["confidence"],
    }


def _create_ticket_for_report(report: Report, *, config, trigger: str) -> dict:
    from app.services.ticket_service import _generate_ticket_number

    label = _damage_label(report.damage_type)
    place = report.address_text or f"{report.location.lat:.5f}, {report.location.lng:.5f}" if hasattr(report.location, "lat") else "reported location"
    title = f"{label} near {place}"[:200]
    ticket = DamageTicket(
        ticket_number=_generate_ticket_number(),
        jurisdiction_id=report.jurisdiction_id,
        road_segment_id=report.road_segment_id,
        title=title,
        description=report.description,
        location=report.location,
        damage_type=report.damage_type if report.damage_type else DamageType.UNKNOWN,
        status=TicketStatus.OPEN,
        report_count=1,
        unique_reporter_count=1,
        first_reported_at=report.submitted_at,
        last_reported_at=report.submitted_at,
        created_by=report.reporter_id,
    )
    db.session.add(ticket)
    db.session.flush()
    db.session.add(
        TicketReport(
            ticket_id=ticket.id,
            report_id=report.id,
            linked_by=None,
            is_primary=True,
            note=f"Created from first valid report ({trigger})",
        )
    )
    report.status = ReportStatus.LINKED_TO_TICKET
    report.match_metadata = {
        "decision": "created_new_ticket",
        "ticket_id": str(ticket.id),
        "ticket_number": ticket.ticket_number,
        "reasons": ["first valid report for a distinct damage issue"],
        "matched_at": scoring_service.iso(utcnow()),
        "trigger": trigger,
    }
    score = scoring_service.apply_score_to_ticket(ticket, trigger="ticket_created", config=config)
    scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)

    from app.models import TicketStatusHistory

    db.session.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            from_status=None,
            to_status=TicketStatus.OPEN,
            changed_by=report.reporter_id,
            reason="Ticket created from citizen report",
            details={
                "priority_score": score["score"],
                "priority": score["priority"].value,
                "escalated": score["escalated"],
                "scoring_configuration_version": score["configuration_version"],
                "factor_scores": {entry["factor_key"]: entry["normalized"] for entry in score["factors"]},
            },
        )
    )
    notification_service.notify(
        report.reporter_id,
        title="Your report was linked to a maintenance ticket",
        body=f"Report {report.reference_code} is now tracked under ticket {ticket.ticket_number}.",
        type=NotificationType.REPORT_UPDATE,
        event_type="ticket_created",
        metadata={"ticket_number": ticket.ticket_number, "reference_code": report.reference_code, "merged": False},
        entity_type="ticket",
        entity_id=str(ticket.id),
    )
    audit_service.log(
        "ticket.auto_created",
        entity_type="ticket",
        entity_id=str(ticket.id),
        actor_id=report.reporter_id,
        details={
            "ticket_number": ticket.ticket_number,
            "report_id": str(report.id),
            "priority": score["priority"].value,
            "priority_score": score["score"],
            "escalated": score["escalated"],
        },
    )
    if score["priority"] == TicketPriority.CRITICAL:
        notification_service.notify_authorities(
            report.jurisdiction_id,
            title=f"New critical ticket {ticket.ticket_number}",
            body=f"{ticket.title} ({score['score']}/100)",
            event_type="critical_ticket",
            entity_type="ticket",
            entity_id=str(ticket.id),
            metadata={"ticket_number": ticket.ticket_number, "ticket_id": str(ticket.id), "priority_score": score["score"]},
        )
    db.session.commit()
    _run_hotspot_detection(report.jurisdiction_id)
    return {
        "action": "created",
        "ticket_id": str(ticket.id),
        "ticket_number": ticket.ticket_number,
        "priority": ticket.priority.value if ticket.priority else None,
        "priority_score": float(ticket.priority_score) if ticket.priority_score is not None else None,
        "escalated": bool(score["escalated"]),
    }


def _run_hotspot_detection(jurisdiction_id) -> None:
    try:
        from app.services import hotspot_service

        hotspot_service.detect_hotspots(jurisdiction_id=jurisdiction_id)
    except Exception:  # noqa: BLE001 - hotspot detection must not fail report submission
        db.session.rollback()
