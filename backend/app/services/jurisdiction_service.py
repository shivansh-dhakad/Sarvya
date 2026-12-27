"""Jurisdiction management."""
from __future__ import annotations

import re
import uuid

from sqlalchemy import func, select

from app.extensions import db
from app.models import DamageTicket, Jurisdiction, User
from app.services import audit_service
from app.utils.errors import ConflictError, NotFoundError, ValidationError
from app.utils.geo import geojson_to_wkt, make_point
from app.utils.validators import Validator, coerce_uuid

_CODE_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


def list_jurisdictions(*, include_inactive: bool = False) -> list[Jurisdiction]:
    query = select(Jurisdiction).where(Jurisdiction.deleted_at.is_(None)).order_by(Jurisdiction.name)
    if not include_inactive:
        query = query.where(Jurisdiction.is_active.is_(True))
    return list(db.session.scalars(query).all())


def get_jurisdiction(jurisdiction_id) -> Jurisdiction:
    jurisdiction = db.session.scalar(
        select(Jurisdiction).where(
            Jurisdiction.id == coerce_uuid(jurisdiction_id, "jurisdiction_id"), Jurisdiction.deleted_at.is_(None)
        )
    )
    if jurisdiction is None:
        raise NotFoundError("Jurisdiction not found.")
    return jurisdiction


def _parse_boundary(value):
    if value is None:
        return None
    try:
        wkt = geojson_to_wkt(value)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise ValidationError(f"Invalid boundary geometry: {exc}")
    if not wkt.upper().startswith("POLYGON"):
        raise ValidationError("The boundary must be a GeoJSON Polygon or a POLYGON WKT string.")
    return wkt


def create_jurisdiction(payload: dict, *, actor_id=None) -> Jurisdiction:
    validator = Validator(payload)
    name = validator.string("name", required=True, min_len=2, max_len=150)
    code = validator.string("code", required=True, min_len=2, max_len=30, pattern=_CODE_PATTERN)
    description = validator.string("description", max_len=1000)
    center_lat = validator.latitude("center_latitude", required=False)
    center_lng = validator.longitude("center_longitude", required=False)
    is_active = validator.boolean("is_active", default=True)
    validator.validate()

    if (center_lat is None) != (center_lng is None):
        raise ValidationError("center_latitude and center_longitude must be provided together.")
    boundary = _parse_boundary(payload.get("boundary")) if payload.get("boundary") is not None else None
    code = code.upper()

    if db.session.scalar(select(Jurisdiction).where(func.lower(Jurisdiction.code) == code.lower())):
        raise ConflictError("A jurisdiction with this code already exists.")
    if db.session.scalar(select(Jurisdiction).where(func.lower(Jurisdiction.name) == name.lower())):
        raise ConflictError("A jurisdiction with this name already exists.")

    jurisdiction = Jurisdiction(
        name=name,
        code=code,
        description=description,
        center=make_point(center_lat, center_lng) if center_lat is not None else None,
        boundary=boundary,
        is_active=bool(is_active),
    )
    db.session.add(jurisdiction)
    db.session.flush()
    audit_service.log(
        "jurisdiction.create", entity_type="jurisdiction", entity_id=str(jurisdiction.id),
        details={"name": name, "code": code}, actor_id=actor_id,
    )
    db.session.commit()
    return jurisdiction


def update_jurisdiction(jurisdiction_id, payload: dict) -> Jurisdiction:
    jurisdiction = get_jurisdiction(jurisdiction_id)
    validator = Validator(payload)
    name = validator.string("name", min_len=2, max_len=150) if "name" in payload else None
    code = validator.string("code", min_len=2, max_len=30, pattern=_CODE_PATTERN) if "code" in payload else None
    description = validator.string("description", max_len=1000) if "description" in payload else None
    is_active = validator.boolean("is_active") if "is_active" in payload else None
    center_lat = validator.latitude("center_latitude", required=False) if "center_latitude" in payload else None
    center_lng = validator.longitude("center_longitude", required=False) if "center_longitude" in payload else None
    validator.validate()

    if name is not None:
        duplicate = db.session.scalar(
            select(Jurisdiction).where(
                func.lower(Jurisdiction.name) == name.lower(), Jurisdiction.id != jurisdiction.id
            )
        )
        if duplicate:
            raise ConflictError("A jurisdiction with this name already exists.")
        jurisdiction.name = name
    if code is not None:
        code = code.upper()
        duplicate = db.session.scalar(
            select(Jurisdiction).where(
                func.lower(Jurisdiction.code) == code.lower(), Jurisdiction.id != jurisdiction.id
            )
        )
        if duplicate:
            raise ConflictError("A jurisdiction with this code already exists.")
        jurisdiction.code = code
    if description is not None:
        jurisdiction.description = description
    if is_active is not None:
        jurisdiction.is_active = is_active
    if "boundary" in payload:
        jurisdiction.boundary = _parse_boundary(payload.get("boundary"))
    if "center_latitude" in payload or "center_longitude" in payload:
        if (center_lat is None) != (center_lng is None):
            raise ValidationError("center_latitude and center_longitude must be provided together.")
        jurisdiction.center = make_point(center_lat, center_lng) if center_lat is not None else None

    audit_service.log(
        "jurisdiction.update", entity_type="jurisdiction", entity_id=str(jurisdiction.id),
        details={"changed_fields": sorted(payload.keys())},
    )
    db.session.commit()
    return jurisdiction


def delete_jurisdiction(jurisdiction_id) -> Jurisdiction:
    jurisdiction = get_jurisdiction(jurisdiction_id)
    active_tickets = db.session.scalar(
        select(func.count()).select_from(DamageTicket).where(
            DamageTicket.jurisdiction_id == jurisdiction.id, DamageTicket.deleted_at.is_(None)
        )
    ) or 0
    if active_tickets:
        raise ConflictError("This jurisdiction has maintenance tickets and cannot be removed.")
    assigned_users = db.session.scalar(
        select(func.count()).select_from(User).where(
            User.jurisdiction_id == jurisdiction.id, User.deleted_at.is_(None)
        )
    ) or 0
    if assigned_users:
        raise ConflictError("Reassign the authority users of this jurisdiction before removing it.")
    jurisdiction.soft_delete()
    jurisdiction.is_active = False
    audit_service.log("jurisdiction.delete", entity_type="jurisdiction", entity_id=str(jurisdiction.id))
    db.session.commit()
    return jurisdiction


def find_jurisdiction_by_id(jurisdiction_id) -> Jurisdiction | None:
    try:
        parsed = uuid.UUID(str(jurisdiction_id))
    except (ValueError, TypeError):
        return None
    return db.session.get(Jurisdiction, parsed)
