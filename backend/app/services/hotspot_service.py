"""Hotspot management. Hotspot detection (clustering) runs in Phase 2; this service stores and lists them."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import Hotspot, HotspotStatus, Jurisdiction, RoadSegment
from app.services import audit_service
from app.utils.errors import AuthorizationError, ValidationError
from app.utils.geo import make_point
from app.utils.security import role_value
from app.utils.validators import Validator, coerce_uuid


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
        .order_by(Hotspot.risk_score.desc().nullslast(), Hotspot.created_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).all()
    return list(items), total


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
