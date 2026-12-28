"""Repair team records scoped by jurisdiction."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import Jurisdiction, RepairTeam, User, UserRole
from app.services import audit_service
from app.utils.errors import AuthorizationError, NotFoundError, ValidationError
from app.utils.security import role_value
from app.utils.validators import Validator, coerce_uuid


def _base_query():
    return select(RepairTeam).options(
        selectinload(RepairTeam.jurisdiction), selectinload(RepairTeam.lead_user)
    )


def _assert_team_access(actor, team: RepairTeam) -> None:
    role = role_value(actor.role)
    if role == "admin":
        return
    if role == "authority":
        if actor.jurisdiction_id is None or team.jurisdiction_id != actor.jurisdiction_id:
            raise AuthorizationError("This repair team belongs to another jurisdiction.")
        return
    raise AuthorizationError("This action is not allowed for your role.")


def get_team(actor, team_id) -> RepairTeam:
    team = db.session.scalar(
        _base_query().where(RepairTeam.id == coerce_uuid(team_id, "team_id"), RepairTeam.deleted_at.is_(None))
    )
    if team is None:
        raise NotFoundError("Repair team not found.")
    _assert_team_access(actor, team)
    return team


def list_teams(actor, *, jurisdiction_id: str | None = None, include_inactive: bool = False) -> list[RepairTeam]:
    conditions = [RepairTeam.deleted_at.is_(None)]
    role = role_value(actor.role)
    if role == "authority":
        if actor.jurisdiction_id is None:
            return []
        conditions.append(RepairTeam.jurisdiction_id == actor.jurisdiction_id)
    elif role == "admin":
        if jurisdiction_id:
            conditions.append(RepairTeam.jurisdiction_id == coerce_uuid(jurisdiction_id, "jurisdiction_id"))
    else:
        raise AuthorizationError("This action is not allowed for your role.")
    if not include_inactive:
        conditions.append(RepairTeam.is_active.is_(True))
    return list(db.session.scalars(_base_query().where(*conditions).order_by(RepairTeam.name.asc())).all())


def _resolve_jurisdiction(actor, jurisdiction_id) -> Jurisdiction:
    role = role_value(actor.role)
    if role == "authority":
        if actor.jurisdiction_id is None:
            raise AuthorizationError("Your account is not assigned to a jurisdiction.")
        if jurisdiction_id is None:
            jurisdiction_id = actor.jurisdiction_id
        elif jurisdiction_id != actor.jurisdiction_id:
            raise AuthorizationError("You can only manage teams in your own jurisdiction.")
    elif role == "admin":
        if jurisdiction_id is None:
            raise ValidationError(
                "jurisdiction_id is required.",
                details=[{"field": "jurisdiction_id", "message": "This field is required."}],
            )
    else:
        raise AuthorizationError("This action is not allowed for your role.")
    jurisdiction = db.session.scalar(
        select(Jurisdiction).where(Jurisdiction.id == jurisdiction_id, Jurisdiction.deleted_at.is_(None))
    )
    if jurisdiction is None:
        raise ValidationError("The selected jurisdiction does not exist.")
    return jurisdiction


def _resolve_lead(lead_user_id, jurisdiction_id) -> User:
    lead = db.session.get(User, lead_user_id)
    if lead is None or lead.deleted_at is not None or not lead.is_active or lead.role != UserRole.AUTHORITY:
        raise ValidationError("The team lead must be an active authority user.")
    if lead.jurisdiction_id != jurisdiction_id:
        raise ValidationError("The team lead must belong to the team's jurisdiction.")
    return lead


def create_team(actor, payload: dict) -> RepairTeam:
    validator = Validator(payload)
    name = validator.string("name", required=True, min_len=2, max_len=150)
    jurisdiction_id = validator.uuid("jurisdiction_id")
    lead_user_id = validator.uuid("lead_user_id", required=True)
    contact_name = validator.string("contact_name", max_len=120)
    contact_phone = validator.string("contact_phone", max_len=30)
    contact_email = validator.email("contact_email", required=False)
    specializations = validator.list_of("specializations", item_type=str, default=[], max_items=20)
    validator.validate()

    jurisdiction = _resolve_jurisdiction(actor, jurisdiction_id)
    lead = _resolve_lead(lead_user_id, jurisdiction.id)
    duplicate = db.session.scalar(
        select(RepairTeam.id).where(
            RepairTeam.jurisdiction_id == jurisdiction.id,
            RepairTeam.name == name,
            RepairTeam.deleted_at.is_(None),
        )
    )
    if duplicate is not None:
        raise ValidationError("A repair team with this name already exists in the jurisdiction.")

    team = RepairTeam(
        jurisdiction_id=jurisdiction.id,
        name=name,
        lead_user_id=lead.id,
        contact_name=contact_name,
        contact_phone=contact_phone,
        contact_email=contact_email,
        specializations=specializations or [],
        created_by=actor.id,
    )
    db.session.add(team)
    db.session.flush()
    audit_service.log(
        "team.create", entity_type="team", entity_id=str(team.id), details={"name": name, "jurisdiction_id": str(jurisdiction.id)}
    )
    db.session.commit()
    return get_team(actor, team.id)


def update_team(actor, team_id, payload: dict) -> RepairTeam:
    team = get_team(actor, team_id)
    validator = Validator(payload)
    name = validator.string("name", min_len=2, max_len=150) if "name" in payload else None
    lead_user_id = validator.uuid("lead_user_id") if "lead_user_id" in payload else None
    contact_name = validator.string("contact_name", max_len=120) if "contact_name" in payload else None
    contact_phone = validator.string("contact_phone", max_len=30) if "contact_phone" in payload else None
    contact_email = validator.email("contact_email", required=False) if "contact_email" in payload else None
    is_active = validator.boolean("is_active") if "is_active" in payload else None
    specializations = validator.list_of("specializations", item_type=str, max_items=20) if "specializations" in payload else None
    validator.validate()

    if name and name != team.name:
        duplicate = db.session.scalar(
            select(RepairTeam.id).where(
                RepairTeam.jurisdiction_id == team.jurisdiction_id,
                RepairTeam.name == name,
                RepairTeam.id != team.id,
                RepairTeam.deleted_at.is_(None),
            )
        )
        if duplicate is not None:
            raise ValidationError("A repair team with this name already exists in the jurisdiction.")
        team.name = name
    if lead_user_id is not None:
        team.lead_user_id = _resolve_lead(lead_user_id, team.jurisdiction_id).id
    if "contact_name" in payload:
        team.contact_name = contact_name
    if "contact_phone" in payload:
        team.contact_phone = contact_phone
    if "contact_email" in payload:
        team.contact_email = contact_email
    if "specializations" in payload:
        team.specializations = specializations or []
    if is_active is not None:
        team.is_active = bool(is_active)
    audit_service.log(
        "team.update", entity_type="team", entity_id=str(team.id), details={"changed_fields": sorted(payload.keys())}
    )
    db.session.commit()
    return get_team(actor, team.id)
