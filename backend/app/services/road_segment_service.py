"""Road segment management (scoped to the authority's jurisdiction)."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import Jurisdiction, RoadSegment
from app.services import audit_service
from app.utils.errors import AuthorizationError, ConflictError, NotFoundError, ValidationError
from app.utils.geo import geojson_to_wkt
from app.utils.security import role_value
from app.utils.validators import Validator, coerce_uuid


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
    db.session.add(segment)
    db.session.flush()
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

    audit_service.log(
        "road_segment.update", entity_type="road_segment", entity_id=str(segment.id),
        details={"changed_fields": sorted(payload.keys())},
    )
    db.session.commit()
    return get_segment(actor, segment.id)
