"""Road segment management (scoped to the authority's jurisdiction)."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from datetime import datetime, timezone

from app.extensions import db
from app.models import DamageTicket, Jurisdiction, RoadSegment, TicketReport, TicketStatus
from app.services import audit_service, scoring_service
from app.utils.errors import AuthorizationError, ConflictError, NotFoundError, ValidationError
from app.utils.geo import geojson_to_wkt
from app.utils.security import role_value
from app.utils.validators import Validator, coerce_uuid


def _parse_datetime(raw):
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    if not isinstance(raw, str):
        raise ValidationError("Enter a valid ISO date-time.", details=[{"field": "last_inspection_at", "message": "Invalid date-time."}])
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValidationError("Enter a valid ISO date-time.", details=[{"field": "last_inspection_at", "message": "Invalid date-time."}])
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _apply_optional_inputs(segment: RoadSegment, payload: dict, validator: Validator) -> None:
    if "traffic_exposure" in payload:
        value = validator.number("traffic_exposure", min_value=0, max_value=5)
        segment.traffic_exposure = value
        if value is not None:
            from decimal import Decimal

            segment.traffic_exposure = Decimal(str(value))
    if "near_school_hospital" in payload:
        segment.near_school_hospital = validator.boolean("near_school_hospital")
    if "last_inspection_at" in payload:
        segment.last_inspection_at = _parse_datetime(payload.get("last_inspection_at"))


def _resolve_jurisdiction(actor, jurisdiction_id) -> uuid.UUID:
    role = role_value(actor.role)
    if role == "authority":
        if actor.jurisdiction_id is None:
            raise AuthorizationError("Your account is not assigned to a jurisdiction.")
        if jurisdiction_id is None:
            return actor.jurisdiction_id
        if str(actor.jurisdiction_id) != str(jurisdiction_id):
            raise AuthorizationError("You can only manage road segments in your own jurisdiction.")
        return actor.jurisdiction_id
    if jurisdiction_id is None:
        raise ValidationError(
            "jurisdiction_id is required.",
            details=[{"field": "jurisdiction_id", "message": "This field is required."}],
        )
    return uuid.UUID(str(jurisdiction_id))


def list_road_segments(actor, *, jurisdiction_id=None, include_inactive: bool = False) -> list[RoadSegment]:
    query = (
        select(RoadSegment)
        .options(selectinload(RoadSegment.jurisdiction))
        .where(RoadSegment.deleted_at.is_(None))
        .order_by(RoadSegment.name)
    )
    role = role_value(actor.role)
    if role == "authority":
        if actor.jurisdiction_id is None:
            return []
        query = query.where(RoadSegment.jurisdiction_id == actor.jurisdiction_id)
    elif jurisdiction_id:
        query = query.where(RoadSegment.jurisdiction_id == coerce_uuid(jurisdiction_id, "jurisdiction_id"))
    if not include_inactive:
        query = query.where(RoadSegment.is_active.is_(True))
    return list(db.session.scalars(query).all())


def get_segment(actor, segment_id) -> RoadSegment:
    segment = db.session.scalar(
        select(RoadSegment)
        .options(selectinload(RoadSegment.jurisdiction))
        .where(RoadSegment.id == coerce_uuid(segment_id, "segment_id"), RoadSegment.deleted_at.is_(None))
    )
    if segment is None:
        raise NotFoundError("Road segment not found.")
    if role_value(actor.role) == "authority" and segment.jurisdiction_id != actor.jurisdiction_id:
        raise AuthorizationError("This road segment belongs to another jurisdiction.")
    return segment


def _parse_geometry(value):
    if value is None:
        return None
    try:
        wkt = geojson_to_wkt(value)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise ValidationError(f"Invalid road geometry: {exc}")
    if not wkt.upper().startswith("LINESTRING"):
        raise ValidationError("Road geometry must be a GeoJSON LineString or a LINESTRING WKT string.")
    return wkt


def create_road_segment(actor, payload: dict) -> RoadSegment:
    validator = Validator(payload)
    name = validator.string("name", required=True, min_len=2, max_len=150)
    jurisdiction_id = validator.uuid("jurisdiction_id")
    road_code = validator.string("road_code", max_len=60)
    road_class = validator.string("road_class", max_len=30)
    length_m = validator.number("length_m", min_value=0, max_value=10_000_000)
    is_active = validator.boolean("is_active", default=True)
    validator.number("traffic_exposure", min_value=0, max_value=5)
    validator.boolean("near_school_hospital")
    validator.validate()

    resolved_jurisdiction = _resolve_jurisdiction(actor, jurisdiction_id)
    jurisdiction = db.session.scalar(
        select(Jurisdiction).where(Jurisdiction.id == resolved_jurisdiction, Jurisdiction.deleted_at.is_(None))
    )
    if jurisdiction is None:
        raise ValidationError("The selected jurisdiction does not exist.")

    if road_code:
        duplicate = db.session.scalar(
            select(RoadSegment).where(
                RoadSegment.jurisdiction_id == jurisdiction.id,
                func.lower(RoadSegment.road_code) == road_code.lower(),
                RoadSegment.deleted_at.is_(None),
            )
        )
        if duplicate:
            raise ConflictError("A road segment with this code already exists in this jurisdiction.")

    segment = RoadSegment(
        jurisdiction_id=jurisdiction.id,
        name=name,
        road_code=road_code,
        road_class=road_class,
        geometry=_parse_geometry(payload.get("geometry")) if payload.get("geometry") is not None else None,
        length_m=length_m,
        is_active=bool(is_active),
    )
    _apply_optional_inputs(segment, payload, validator)
    db.session.add(segment)
    db.session.flush()
    scoring_service.calculate_road_health(segment)
    audit_service.log(
        "road_segment.create", entity_type="road_segment", entity_id=str(segment.id),
        details={"name": name, "jurisdiction_id": str(jurisdiction.id)},
    )
    db.session.commit()
    return get_segment(actor, segment.id)


def update_road_segment(actor, segment_id, payload: dict) -> RoadSegment:
    segment = get_segment(actor, segment_id)
    validator = Validator(payload)
    name = validator.string("name", min_len=2, max_len=150) if "name" in payload else None
    road_code = validator.string("road_code", max_len=60) if "road_code" in payload else None
    road_class = validator.string("road_class", max_len=30) if "road_class" in payload else None
    length_m = validator.number("length_m", min_value=0, max_value=10_000_000) if "length_m" in payload else None
    is_active = validator.boolean("is_active") if "is_active" in payload else None
    if "traffic_exposure" in payload:
        validator.number("traffic_exposure", min_value=0, max_value=5)
    if "near_school_hospital" in payload:
        validator.boolean("near_school_hospital")
    validator.validate()

    if road_code is not None and road_code.lower() != (segment.road_code or "").lower():
        duplicate = db.session.scalar(
            select(RoadSegment).where(
                RoadSegment.jurisdiction_id == segment.jurisdiction_id,
                func.lower(RoadSegment.road_code) == road_code.lower(),
                RoadSegment.id != segment.id,
                RoadSegment.deleted_at.is_(None),
            )
        )
        if duplicate:
            raise ConflictError("A road segment with this code already exists in this jurisdiction.")
    if name is not None:
        segment.name = name
    if road_code is not None:
        segment.road_code = road_code
    if road_class is not None:
        segment.road_class = road_class
    if length_m is not None:
        segment.length_m = length_m
    if is_active is not None:
        segment.is_active = is_active
    if "geometry" in payload:
        segment.geometry = _parse_geometry(payload.get("geometry"))
    _apply_optional_inputs(segment, payload, validator)
    scoring_service.calculate_road_health(segment)

    audit_service.log(
        "road_segment.update", entity_type="road_segment", entity_id=str(segment.id),
        details={"changed_fields": sorted(payload.keys())},
    )
    db.session.commit()
    return get_segment(actor, segment.id)


def _ticket_evidence_summary(ticket: DamageTicket) -> list[dict]:
    from app.services import storage_service

    items = []
    for item in ticket.evidence or []:
        if item.is_deleted:
            continue
        items.append(
            {
                "id": str(item.id),
                "evidence_type": item.evidence_type.value if item.evidence_type else None,
                "verification_status": item.verification_status,
                "location_verified": bool(item.location_verified),
                "location_distance_m": item.location_distance_m,
                "gps_accuracy_m": item.gps_accuracy_m,
                "note": item.note,
                "captured_at": item.captured_at.isoformat() if item.captured_at else None,
                "created_at": item.created_at.isoformat() if item.created_at else None,
                "url": storage_service.get_image_url(item.storage_provider, item.storage_path),
            }
        )
    return items


def serialize_road_segment(segment: RoadSegment) -> dict:
    """Road segment payload plus computed road health and historical repair records."""
    data = segment.to_dict()
    data["health"] = scoring_service.calculate_road_health(segment, save=False)
    data["health_grade"] = data["health"]["health_grade"]
    repaired = db.session.scalars(
        select(DamageTicket)
        .options(
            selectinload(DamageTicket.report_links),
            selectinload(DamageTicket.evidence),
        )
        .where(
            DamageTicket.road_segment_id == segment.id,
            DamageTicket.deleted_at.is_(None),
            DamageTicket.status.in_(scoring_service.REPAIRED_TICKET_STATUSES),
        )
        .order_by(DamageTicket.resolved_at.desc())
        .limit(25)
    ).all()
    data["repair_history"] = [
        {
            "ticket_id": str(ticket.id),
            "ticket_number": ticket.ticket_number,
            "title": ticket.title,
            "damage_type": ticket.damage_type.value if ticket.damage_type else None,
            "status": ticket.status.value,
            "priority": ticket.priority.value if ticket.priority else None,
            "resolved_at": ticket.resolved_at.isoformat() if ticket.resolved_at else None,
            "approved_at": ticket.approved_at.isoformat() if ticket.approved_at else None,
            "closed_at": ticket.closed_at.isoformat() if ticket.closed_at else None,
            "repaired_at": (ticket.approved_at or ticket.resolved_at or ticket.closed_at).isoformat()
            if (ticket.approved_at or ticket.resolved_at or ticket.closed_at)
            else None,
            "reopen_count": ticket.reopen_count or 0,
            "after_evidence": _ticket_evidence_summary(ticket),
        }
        for ticket in repaired
    ]
    return data


def get_road_history(actor, segment_id) -> dict:
    """Complete road-segment history: reports, tickets, before/after images, health trends, recurring damage."""
    from sqlalchemy.orm import selectinload as _selectinload
    from app.models import Report, ReportImage, RoadHealthSnapshot, TicketStatusHistory as _History
    from app.services import storage_service

    segment = get_segment(actor, segment_id)
    base = serialize_road_segment(segment)

    tickets = db.session.scalars(
        select(DamageTicket)
        .options(
            _selectinload(DamageTicket.report_links)
            .selectinload(TicketReport.report)
            .selectinload(Report.images),
            _selectinload(DamageTicket.report_links).selectinload(TicketReport.report).selectinload(Report.reporter),
            _selectinload(DamageTicket.evidence),
            _selectinload(DamageTicket.status_history),
        )
        .where(
            DamageTicket.road_segment_id == segment.id,
            DamageTicket.deleted_at.is_(None),
        )
        .order_by(DamageTicket.created_at.desc())
    ).all()

    reports_payload: list[dict] = []
    ticket_payload: list[dict] = []
    clusters: dict[tuple[float, float], dict] = {}
    for ticket in tickets:
        before_images: list[dict] = []
        for link in ticket.report_links:
            report = link.report
            if report is None or report.deleted_at is not None:
                continue
            report_images = []
            for image in report.images:
                provider = image.redacted_storage_provider or image.storage_provider
                path = image.redacted_storage_path or image.storage_path
                item = {
                    "id": str(image.id),
                    "url": storage_service.get_image_url(provider, path),
                    "captured_at": image.captured_at.isoformat() if image.captured_at else None,
                }
                report_images.append(item)
                before_images.append(item)
            loc = report.location.to_dict() if hasattr(report.location, "to_dict") else None
            reports_payload.append(
                {
                    "id": str(report.id),
                    "reference_code": report.reference_code,
                    "ticket_id": str(ticket.id),
                    "ticket_number": ticket.ticket_number,
                    "damage_type": report.damage_type.value if report.damage_type else None,
                    "severity_claim": report.severity_claim.value if report.severity_claim else None,
                    "description": report.description,
                    "location": loc,
                    "gps_accuracy_m": report.gps_accuracy_m,
                    "submitted_at": report.submitted_at.isoformat() if report.submitted_at else None,
                    "status": report.status.value if report.status else None,
                    "reporter_name": report.reporter.full_name if report.reporter else None,
                    "images": report_images,
                }
            )
        repaired_at = ticket.approved_at or ticket.resolved_at or ticket.closed_at
        if repaired_at is None:
            for entry in sorted(ticket.status_history or [], key=lambda item: item.changed_at or utcnow()):
                if entry.to_status in scoring_service.REPAIRED_TICKET_STATUSES and entry.changed_at is not None:
                    repaired_at = entry.changed_at
        ticket_payload.append(
            {
                "id": str(ticket.id),
                "ticket_number": ticket.ticket_number,
                "title": ticket.title,
                "status": ticket.status.value,
                "priority": ticket.priority.value if ticket.priority else None,
                "damage_type": ticket.damage_type.value if ticket.damage_type else None,
                "report_count": ticket.report_count or 0,
                "reopen_count": ticket.reopen_count or 0,
                "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
                "repair_submitted_at": ticket.repair_submitted_at.isoformat() if ticket.repair_submitted_at else None,
                "approved_at": ticket.approved_at.isoformat() if ticket.approved_at else None,
                "repaired_at": repaired_at.isoformat() if repaired_at else None,
                "before_images": before_images,
                "after_images": _ticket_evidence_summary(ticket),
            }
        )
        # Recurring damage locations: cluster ticket coordinates to ~11 m.
        if hasattr(ticket.location, "lat"):
            key = (round(ticket.location.lat, 4), round(ticket.location.lng, 4))
            cluster = clusters.setdefault(
                key,
                {
                    "latitude": key[0],
                    "longitude": key[1],
                    "ticket_count": 0,
                    "report_count": 0,
                    "reopened_tickets": 0,
                    "ticket_numbers": [],
                    "damage_types": set(),
                },
            )
            cluster["ticket_count"] += 1
            cluster["report_count"] += ticket.report_count or 0
            cluster["reopened_tickets"] += 1 if (ticket.reopen_count or 0) > 0 else 0
            cluster["ticket_numbers"].append(ticket.ticket_number)
            if ticket.damage_type:
                cluster["damage_types"].add(ticket.damage_type.value)
    recurring = []
    for cluster in clusters.values():
        if cluster["ticket_count"] >= 2 or cluster["reopened_tickets"] > 0 or cluster["report_count"] >= 3:
            recurring.append(
                {
                    "latitude": cluster["latitude"],
                    "longitude": cluster["longitude"],
                    "ticket_count": cluster["ticket_count"],
                    "report_count": cluster["report_count"],
                    "reopened_tickets": cluster["reopened_tickets"],
                    "ticket_numbers": cluster["ticket_numbers"],
                    "damage_types": sorted(cluster["damage_types"]),
                }
            )
    recurring.sort(key=lambda item: (-item["reopened_tickets"], -item["ticket_count"], -item["report_count"]))

    snapshots = db.session.scalars(
        select(RoadHealthSnapshot)
        .where(RoadHealthSnapshot.road_segment_id == segment.id)
        .order_by(RoadHealthSnapshot.calculated_at.asc())
        .limit(500)
    ).all()
    health_trends = [
        {
            "condition_score": float(snapshot.condition_score) if snapshot.condition_score is not None else None,
            "health_grade": snapshot.health_grade,
            "active_ticket_count": snapshot.active_ticket_count,
            "calculated_at": snapshot.calculated_at.isoformat() if snapshot.calculated_at else None,
            "trigger": snapshot.trigger,
        }
        for snapshot in snapshots
    ]

    base.update(
        {
            "reports": reports_payload,
            "tickets": ticket_payload,
            "health_trends": health_trends,
            "recurring_damage_locations": recurring,
            "last_inspection_at": segment.last_inspection_at.isoformat() if segment.last_inspection_at else None,
        }
    )
    return base


def recalculate_health(actor, segment_id) -> RoadSegment:
    segment = get_segment(actor, segment_id)
    scoring_service.calculate_road_health(segment)
    audit_service.log(
        "road_segment.health_recalculated", entity_type="road_segment", entity_id=str(segment.id)
    )
    db.session.commit()
    return get_segment(actor, segment.id)
