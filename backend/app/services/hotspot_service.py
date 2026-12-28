"""Hotspot management and DBSCAN-based geographic hotspot detection (Phase 4).

A hotspot represents an AREA with multiple reports/tickets. It never changes the
physical severity of one pothole: a critical ticket stays critical outside a hotspot.

Detection
---------
* Candidate reports are filtered by jurisdiction, active status and the configured
  time window (PostGIS geography columns on PostgreSQL, WKT on SQLite).
* Clusters are found with DBSCAN over haversine distance (eps = hotspot radius,
  min_samples = minimum reports to form a cluster).
* Each hotspot stores zone id, boundary polygon, unique reporters, distinct tickets,
  critical tickets, active reports, average/maximum ticket priority, dates, status.
* When distinct reporters reach the configured threshold (default 10) inside the
  radius and window, the zone is escalated to HIGH SEVERITY. The threshold is
  administrator-configurable through the scoring configuration settings.
"""
from __future__ import annotations

import math
import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    DamageTicket,
    Hotspot,
    HotspotStatus,
    Jurisdiction,
    Report,
    ReportStatus,
    RoadSegment,
    TicketAssignment,
    TicketPriority,
    TicketReport,
    utcnow,
)
from app.services import audit_service, notification_service, scoring_service
from app.utils.errors import AuthorizationError, NotFoundError, ValidationError
from app.utils.geo import GeoPoint, convex_hull_wkt, haversine_m, make_point
from app.utils.security import role_value
from app.utils.validators import Validator, coerce_uuid

ACTIVE_REPORT_STATUSES = (
    ReportStatus.SUBMITTED,
    ReportStatus.UNDER_REVIEW,
    ReportStatus.LINKED_TO_TICKET,
)


def list_hotspots(actor, *, status: str | None = None, jurisdiction_id: str | None = None,
                  page: int = 1, per_page: int = 20) -> tuple[list[Hotspot], int]:
    conditions = [Hotspot.deleted_at.is_(None)]
    role = role_value(actor.role)
    if role == "authority":
        if actor.jurisdiction_id is None:
            return [], 0
        conditions.append(Hotspot.jurisdiction_id == actor.jurisdiction_id)
    elif role == "admin":
        if jurisdiction_id:
            conditions.append(Hotspot.jurisdiction_id == coerce_uuid(jurisdiction_id, "jurisdiction_id"))
    else:
        raise AuthorizationError("This action is not allowed for your role.")
    if status:
        try:
            conditions.append(Hotspot.status == HotspotStatus(status))
        except ValueError:
            raise ValidationError("Invalid status filter.")

    total = db.session.scalar(select(func.count()).select_from(Hotspot).where(*conditions)) or 0
    items = db.session.scalars(
        select(Hotspot)
        .options(selectinload(Hotspot.jurisdiction), selectinload(Hotspot.road_segment))
        .where(*conditions)
        .order_by(
            Hotspot.risk_score.desc().nullslast(),
            Hotspot.unique_reporter_count.desc(),
            Hotspot.critical_ticket_count.desc(),
            Hotspot.created_at.desc(),
            Hotspot.id.asc(),
        )
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).all()
    return list(items), total


def get_hotspot(actor, hotspot_id) -> Hotspot:
    hotspot = db.session.scalar(
        select(Hotspot)
        .options(selectinload(Hotspot.jurisdiction), selectinload(Hotspot.road_segment))
        .where(Hotspot.id == coerce_uuid(hotspot_id, "hotspot_id"), Hotspot.deleted_at.is_(None))
    )
    if hotspot is None:
        raise NotFoundError("Hotspot not found.")
    role = role_value(actor.role)
    if role == "authority" and hotspot.jurisdiction_id != actor.jurisdiction_id:
        raise AuthorizationError("This hotspot belongs to another jurisdiction.")
    if role not in ("authority", "admin"):
        raise AuthorizationError("This action is not allowed for your role.")
    return hotspot


def create_hotspot(actor, payload: dict) -> Hotspot:
    validator = Validator(payload)
    name = validator.string("name", required=True, min_len=3, max_len=150)
    jurisdiction_id = validator.uuid("jurisdiction_id")
    road_segment_id = validator.uuid("road_segment_id")
    latitude = validator.latitude(required=False)
    longitude = validator.longitude(required=False)
    radius_m = validator.integer("radius_m", min_value=10, max_value=50000)
    risk_score = validator.number("risk_score", min_value=0, max_value=100)
    status = validator.enum("status", HotspotStatus, default=HotspotStatus.ACTIVE.value)
    validator.validate()

    if (latitude is None) != (longitude is None):
        raise ValidationError("latitude and longitude must be provided together.")

    role = role_value(actor.role)
    if role == "authority":
        if actor.jurisdiction_id is None:
            raise AuthorizationError("Your account is not assigned to a jurisdiction.")
        if jurisdiction_id is None:
            jurisdiction_id = actor.jurisdiction_id
        elif jurisdiction_id != actor.jurisdiction_id:
            raise AuthorizationError("You can only create hotspots in your own jurisdiction.")
    elif role == "admin":
        if jurisdiction_id is None:
            raise ValidationError("jurisdiction_id is required.")
    else:
        raise AuthorizationError("This action is not allowed for your role.")

    jurisdiction = db.session.scalar(
        select(Jurisdiction).where(Jurisdiction.id == jurisdiction_id, Jurisdiction.deleted_at.is_(None))
    )
    if jurisdiction is None:
        raise ValidationError("The selected jurisdiction does not exist.")

    if road_segment_id:
        segment = db.session.scalar(
            select(RoadSegment).where(RoadSegment.id == road_segment_id, RoadSegment.deleted_at.is_(None))
        )
        if segment is None:
            raise ValidationError("The selected road segment does not exist.")
        if segment.jurisdiction_id != jurisdiction.id:
            raise ValidationError("The road segment does not belong to the selected jurisdiction.")

    hotspot = Hotspot(
        name=name,
        jurisdiction_id=jurisdiction.id,
        road_segment_id=road_segment_id,
        center=make_point(latitude, longitude) if latitude is not None else None,
        radius_m=radius_m,
        risk_score=risk_score,
        status=HotspotStatus(status),
    )
    db.session.add(hotspot)
    db.session.flush()
    audit_service.log("hotspot.create", entity_type="hotspot", entity_id=str(hotspot.id), details={"name": name})
    db.session.commit()
    return hotspot


# --------------------------------------------------------------------------- clustering


def _dbscan(points: list[GeoPoint], eps_m: float, min_samples: int) -> list[list[int]]:
    """Small DBSCAN over haversine distance. Returns clusters as lists of point indexes."""
    n = len(points)
    if n == 0:
        return []
    neighbours: list[list[int]] = [[] for _ in range(n)]
    for i in range(n):
        for j in range(i, n):
            if haversine_m(points[i], points[j]) <= eps_m:
                neighbours[i].append(j)
                if j != i:
                    neighbours[j].append(i)
    labels = [None] * n  # None = unvisited, -1 = noise, >=0 cluster id
    cluster_id = 0
    for i in range(n):
        if labels[i] is not None:
            continue
        if len(neighbours[i]) < min_samples:
            labels[i] = -1
            continue
        labels[i] = cluster_id
        queue = list(neighbours[i])
        while queue:
            j = queue.pop()
            if labels[j] == -1:
                labels[j] = cluster_id
            if labels[j] is not None:
                continue
            labels[j] = cluster_id
            if len(neighbours[j]) >= min_samples:
                for k in neighbours[j]:
                    if labels[k] is None:
                        queue.append(k)
        cluster_id += 1
    clusters: dict[int, list[int]] = {}
    for index, label in enumerate(labels):
        if label is not None and label >= 0:
            clusters.setdefault(label, []).append(index)
    return list(clusters.values())


def _square_polygon_wkt(center: GeoPoint, radius_m: float) -> str:
    lat_delta = radius_m / 111_320.0
    lng_delta = radius_m / max(111_320.0 * math.cos(math.radians(center.lat)), 1.0)
    ring = [
        (center.lng - lng_delta, center.lat - lat_delta),
        (center.lng + lng_delta, center.lat - lat_delta),
        (center.lng + lng_delta, center.lat + lat_delta),
        (center.lng - lng_delta, center.lat + lat_delta),
        (center.lng - lng_delta, center.lat - lat_delta),
    ]
    return "POLYGON((" + ", ".join(f"{x} {y}" for x, y in ring) + "))"


def _zone_boundary(points: list[GeoPoint], center: GeoPoint, radius_m: float) -> str:
    hull = convex_hull_wkt(points)
    return hull or _square_polygon_wkt(center, max(radius_m, 10.0))


def _hotspot_stats(reports: list[Report]) -> dict:
    reporters = set()
    tickets: dict = {}
    active_reports = 0
    for report in reports:
        if report.status in ACTIVE_REPORT_STATUSES:
            active_reports += 1
            reporters.add(report.reporter_id)
        if report.ticket_link is not None and report.ticket_link.ticket is not None:
            ticket = report.ticket_link.ticket
            tickets[ticket.id] = ticket
    reporters_all = {report.reporter_id for report in reports}
    ticket_list = list(tickets.values())
    priorities = [
        float(ticket.priority_score) for ticket in ticket_list if ticket.priority_score is not None
    ]
    critical = sum(1 for ticket in ticket_list if ticket.priority == TicketPriority.CRITICAL)
    avg_priority = round(sum(priorities) / len(priorities), 2) if priorities else None
    max_priority = round(max(priorities), 2) if priorities else None
    return {
        "unique_reporters": len(reporters_all),
        "active_reporters": len(reporters),
        "distinct_tickets": len(ticket_list),
        "critical_tickets": critical,
        "active_reports": active_reports,
        "total_reports": len(reports),
        "avg_priority": avg_priority,
        "max_priority": max_priority,
    }


def _detect_for_jurisdiction(jurisdiction: Jurisdiction, config, *, now=None) -> list[Hotspot]:
    settings = scoring_service.configuration_settings(config)
    eps = float(settings["hotspot_radius_m"])
    window_days = int(settings["hotspot_time_window_days"])
    escalate_at = int(settings["hotspot_min_reporters"])
    min_cluster = int(settings["hotspot_min_cluster_reporters"])
    checks_at = now or utcnow()
    since = checks_at - timedelta(days=window_days)

    reports = list(
        db.session.scalars(
            select(Report)
            .options(
                selectinload(Report.ticket_link).selectinload(TicketReport.ticket),
                selectinload(Report.images),
            )
            .where(
                Report.jurisdiction_id == jurisdiction.id,
                Report.deleted_at.is_(None),
                Report.status.in_(ACTIVE_REPORT_STATUSES),
                Report.location.is_not(None),
                Report.submitted_at >= since,
            )
            # Deterministic input order keeps DBSCAN clusters and risk ordering stable.
            .order_by(Report.submitted_at.asc(), Report.id.asc())
        ).all()
    )
    reports = [report for report in reports if hasattr(report.location, "lat")]
    points = [report.location for report in reports]
    clusters = _dbscan(points, eps, max(min_cluster, 1)) if reports else []

    seen_ids: set[uuid.UUID] = set()
    results: list[Hotspot] = []
    # Sort clusters by their first report so creation and risk ties are stable.
    clusters = sorted(clusters, key=lambda indexes: min(indexes) if indexes else 0)
    for indexes in clusters:
        cluster_reports = [reports[index] for index in indexes]
        cluster_points = [points[index] for index in indexes]
        stats = _hotspot_stats(cluster_reports)
        if stats["total_reports"] == 0:
            continue
        if stats["unique_reporters"] < max(min_cluster, 1):
            continue

        center = GeoPoint(
            lat=sum(point.lat for point in cluster_points) / len(cluster_points),
            lng=sum(point.lng for point in cluster_points) / len(cluster_points),
        )
        spread = max(haversine_m(center, point) for point in cluster_points)
        radius_m = int(round(max(eps, spread)))
        boundary = _zone_boundary(cluster_points, center, radius_m)
        high = stats["unique_reporters"] >= escalate_at
        severity = "high" if high else "normal"

        avg_priority = stats["avg_priority"] or 0.0
        risk_score = min(
            100.0,
            round(15.0 + stats["unique_reporters"] * 4.0 + avg_priority * 0.35 + stats["critical_tickets"] * 5.0, 2),
        )

        # Upsert an existing active hotspot close to this cluster centre (stable order).
        existing = None
        for hotspot in db.session.scalars(
            select(Hotspot)
            .where(
                Hotspot.jurisdiction_id == jurisdiction.id,
                Hotspot.deleted_at.is_(None),
                Hotspot.status != HotspotStatus.RESOLVED,
                Hotspot.center.is_not(None),
            )
            .order_by(Hotspot.created_at.asc(), Hotspot.id.asc())
        ).all():
            if hasattr(hotspot.center, "lat") and haversine_m(center, hotspot.center) <= max(eps, radius_m):
                existing = hotspot
                break

        address = next((report.address_text for report in cluster_reports if report.address_text), None)
        was_high = bool(existing is not None and existing.severity == "high")
        if existing is None:
            name = f"Hotspot near {address}" if address else f"Hotspot near {center.lat:.4f}, {center.lng:.4f}"
            hotspot = Hotspot(
                name=name[:150],
                jurisdiction_id=jurisdiction.id,
                road_segment_id=next(
                    (report.road_segment_id for report in cluster_reports if report.road_segment_id), None
                ),
                center=center,
                boundary=boundary,
                radius_m=radius_m,
                status=HotspotStatus.ACTIVE,
            )
            db.session.add(hotspot)
        else:
            hotspot = existing
            hotspot.center = center
            hotspot.boundary = boundary
            hotspot.radius_m = radius_m

        hotspot.risk_score = Decimal(str(risk_score))
        hotspot.report_count = stats["total_reports"]
        hotspot.ticket_count = stats["distinct_tickets"]
        hotspot.unique_reporter_count = stats["unique_reporters"]
        hotspot.distinct_ticket_count = stats["distinct_tickets"]
        hotspot.critical_ticket_count = stats["critical_tickets"]
        hotspot.active_report_count = stats["active_reports"]
        hotspot.avg_priority_score = (
            Decimal(str(stats["avg_priority"])) if stats["avg_priority"] is not None else None
        )
        hotspot.max_priority_score = (
            Decimal(str(stats["max_priority"])) if stats["max_priority"] is not None else None
        )
        hotspot.severity = severity
        hotspot._escalated_now = bool(severity == "high" and not was_high)
        hotspot.window_days = window_days
        hotspot.config_version = config.version
        hotspot.status = HotspotStatus.ACTIVE
        hotspot.first_detected_at = hotspot.first_detected_at or checks_at
        hotspot.last_detected_at = checks_at
        db.session.flush()
        seen_ids.add(hotspot.id)
        results.append(hotspot)

    # Previously active zones that no longer meet the cluster minimum move to monitoring.
    for hotspot in db.session.scalars(
        select(Hotspot).where(
            Hotspot.jurisdiction_id == jurisdiction.id,
            Hotspot.deleted_at.is_(None),
            Hotspot.status == HotspotStatus.ACTIVE,
        )
    ).all():
        if hotspot.id not in seen_ids:
            hotspot.status = HotspotStatus.MONITORING

    return results


def detect_hotspots(jurisdiction_id=None, *, commit: bool = True, now=None) -> dict:
    """Re-run hotspot clustering for one jurisdiction or all active jurisdictions."""
    config = scoring_service.ensure_default_configuration()
    settings = scoring_service.configuration_settings(config)
    if jurisdiction_id is not None:
        jurisdictions = [
            jurisdiction
            for jurisdiction in [
                db.session.scalar(
                    select(Jurisdiction).where(
                        Jurisdiction.id == coerce_uuid(jurisdiction_id, "jurisdiction_id"),
                        Jurisdiction.deleted_at.is_(None),
                    )
                )
            ]
            if jurisdiction is not None
        ]
    else:
        jurisdictions = list(
            db.session.scalars(
                select(Jurisdiction).where(
                    Jurisdiction.deleted_at.is_(None), Jurisdiction.is_active.is_(True)
                )
            ).all()
        )
    hotspots: list[Hotspot] = []
    for jurisdiction in jurisdictions:
        hotspots.extend(_detect_for_jurisdiction(jurisdiction, config, now=now))
    if commit:
        db.session.commit()
        for hotspot in hotspots:
            if getattr(hotspot, "_escalated_now", False):
                notification_service.notify_authorities(
                    hotspot.jurisdiction_id,
                    title=f"Hotspot escalated: {hotspot.name}",
                    body=(
                        f"{hotspot.unique_reporter_count} unique reporters within {hotspot.radius_m} m "
                        f"in the last {hotspot.window_days} days."
                    ),
                    event_type="hotspot_escalation",
                    entity_type="hotspot",
                    entity_id=str(hotspot.id),
                    metadata={
                        "hotspot_id": str(hotspot.id),
                        "unique_reporter_count": hotspot.unique_reporter_count,
                        "severity": hotspot.severity,
                    },
                )
            audit_service.log(
                "hotspot.detected",
                entity_type="hotspot",
                entity_id=str(hotspot.id),
                details={
                    "severity": hotspot.severity,
                    "unique_reporters": hotspot.unique_reporter_count,
                    "distinct_tickets": hotspot.distinct_ticket_count,
                    "config_version": hotspot.config_version,
                },
            )
        db.session.commit()
    return {
        "detected": len(hotspots),
        "high_severity": sum(1 for hotspot in hotspots if hotspot.severity == "high"),
        "escalation_threshold_reporters": int(settings["hotspot_min_reporters"]),
        "hotspot_radius_m": float(settings["hotspot_radius_m"]),
        "window_days": int(settings["hotspot_time_window_days"]),
        "configuration_version": config.version,
        "hotspots": [hotspot.to_dict() for hotspot in hotspots],
    }


def list_hotspot_tickets(actor, hotspot_id):
    """Tickets located inside a hotspot zone."""
    hotspot = get_hotspot(actor, hotspot_id)
    if not hasattr(hotspot.center, "lat"):
        return []
    conditions = [
        DamageTicket.jurisdiction_id == hotspot.jurisdiction_id,
        DamageTicket.deleted_at.is_(None),
        DamageTicket.location.is_not(None),
    ]
    radius = float(hotspot.radius_m or 0) or 100.0
    tickets = db.session.scalars(
        select(DamageTicket)
        .options(
            selectinload(DamageTicket.jurisdiction),
            selectinload(DamageTicket.road_segment),
            selectinload(DamageTicket.assignments).selectinload(TicketAssignment.assignee),
        )
        .where(*conditions)
        .order_by(DamageTicket.priority_score.desc().nullslast(), DamageTicket.created_at.desc(), DamageTicket.id.asc())
    ).all()
    result = []
    for ticket in tickets:
        if hasattr(ticket.location, "lat") and haversine_m(hotspot.center, ticket.location) <= radius:
            result.append(ticket)
    return result
