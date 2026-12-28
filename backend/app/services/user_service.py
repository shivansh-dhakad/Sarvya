"""User administration service (admin-only operations)."""
from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import Jurisdiction, User, UserProfile, UserRole
from app.services import audit_service
from app.services.auth_service import AuthService
from app.utils.errors import AuthorizationError, NotFoundError, ValidationError
from app.utils.security import ALL_ADMIN_PERMISSIONS, role_value
from app.utils.validators import Validator, coerce_uuid


def _user_query():
    return select(User).options(selectinload(User.profile), selectinload(User.jurisdiction))


def _active_jurisdiction(jurisdiction_id) -> Jurisdiction:
    try:
        parsed = uuid.UUID(str(jurisdiction_id))
    except (ValueError, TypeError):
        raise ValidationError("jurisdiction_id must be a valid UUID.")
    jurisdiction = db.session.scalar(
        select(Jurisdiction).where(
            Jurisdiction.id == parsed, Jurisdiction.deleted_at.is_(None), Jurisdiction.is_active.is_(True)
        )
    )
    if jurisdiction is None:
        raise ValidationError("The selected jurisdiction does not exist or is inactive.")
    return jurisdiction


def list_users(*, role: str | None = None, jurisdiction_id: str | None = None, search: str | None = None,
               is_active: bool | None = None, page: int = 1, per_page: int = 20) -> tuple[list[User], int]:
    conditions = [User.deleted_at.is_(None)]
    if role:
        try:
            conditions.append(User.role == UserRole(role))
        except ValueError:
            raise ValidationError("Invalid role filter.", details=[{"field": "role", "message": "Use citizen, authority or admin."}])
    if jurisdiction_id:
        conditions.append(User.jurisdiction_id == coerce_uuid(jurisdiction_id, "jurisdiction_id"))
    if is_active is not None:
        conditions.append(User.is_active.is_(is_active))
    if search:
        pattern = f"%{search.strip()}%"
        conditions.append(or_(User.full_name.ilike(pattern), User.email.ilike(pattern)))

    total = db.session.scalar(select(func.count()).select_from(User).where(*conditions)) or 0
    items = db.session.scalars(
        _user_query().where(*conditions).order_by(User.created_at.desc()).offset((page - 1) * per_page).limit(per_page)
    ).all()
    return list(items), total


def get_user(user_id) -> User:
    user = db.session.scalar(
        _user_query().where(User.id == coerce_uuid(user_id, "user_id"), User.deleted_at.is_(None))
    )
    if user is None:
        raise NotFoundError("User not found.")
    return user


def list_assignable_users(actor: User, *, jurisdiction_id: str | None = None) -> list[User]:
    """Active authority users that `actor` is allowed to assign tickets to."""
    conditions = [
        User.deleted_at.is_(None),
        User.is_active.is_(True),
        User.role == UserRole.AUTHORITY,
    ]
    role = role_value(actor.role)
    if role == "authority":
        if actor.jurisdiction_id is None:
            return []
        conditions.append(User.jurisdiction_id == actor.jurisdiction_id)
    elif role == "admin":
        if jurisdiction_id:
            conditions.append(User.jurisdiction_id == coerce_uuid(jurisdiction_id, "jurisdiction_id"))
    else:
        raise AuthorizationError("This action is not allowed for your role.")
    return list(db.session.scalars(_user_query().where(*conditions).order_by(User.full_name)).all())


def create_staff(payload: dict) -> User:
    """Admin creates an authority or administrator account. Public registration only creates citizens."""
    validator = Validator(payload)
    email = validator.email()
    password = validator.password()
    full_name = validator.string("full_name", required=True, min_len=2, max_len=120)
    phone = validator.phone()
    role_raw = validator.enum("role", UserRole, required=True)
    jurisdiction_id = validator.uuid("jurisdiction_id")
    permissions = payload.get("permissions")
    if permissions is not None:
        if not isinstance(permissions, list) or any(p not in ALL_ADMIN_PERMISSIONS for p in permissions):
            validator._error("permissions", f"Each permission must be one of: {', '.join(ALL_ADMIN_PERMISSIONS)}.")
        elif role_raw != UserRole.ADMIN.value:
            validator._error("permissions", "Permissions can only be set for administrator accounts.")
    validator.validate()

    role = UserRole(role_raw)
    if role == UserRole.CITIZEN:
        raise ValidationError(
            "Only authority and administrator accounts can be created here.",
            details=[{"field": "role", "message": "Use authority or admin."}],
        )

    jurisdiction = None
    if role == UserRole.AUTHORITY:
        if not jurisdiction_id:
            raise ValidationError(
                "An authority account must be assigned to a jurisdiction.",
                details=[{"field": "jurisdiction_id", "message": "This field is required."}],
            )
        jurisdiction = _active_jurisdiction(jurisdiction_id)
    elif jurisdiction_id:
        raise ValidationError("Only authority accounts belong to a jurisdiction.")

    user = AuthService().create_staff_user(
        email=email,
        password=password,
        full_name=full_name,
        role=role,
        jurisdiction_id=jurisdiction.id if jurisdiction else None,
        permissions=permissions if role == UserRole.ADMIN else None,
        phone=phone,
    )
    return get_user(user.id)


def update_user(actor: User, user_id, payload: dict) -> User:
    target = get_user(user_id)
    validator = Validator(payload)
    full_name = validator.string("full_name", min_len=2, max_len=120) if "full_name" in payload else None
    phone = validator.phone() if "phone" in payload else None
    role_raw = validator.enum("role", UserRole) if "role" in payload else None
    is_active = validator.boolean("is_active") if "is_active" in payload else None
    jurisdiction_id = validator.uuid("jurisdiction_id") if "jurisdiction_id" in payload else None
    permissions_present = "permissions" in payload
    permissions = payload.get("permissions")
    if permissions_present and permissions is not None:
        if not isinstance(permissions, list) or any(p not in ALL_ADMIN_PERMISSIONS for p in permissions):
            validator._error("permissions", f"Each permission must be one of: {', '.join(ALL_ADMIN_PERMISSIONS)}.")
    validator.validate()

    new_role = UserRole(role_raw) if role_raw else target.role
    if target.id == actor.id:
        if new_role != target.role:
            raise ValidationError("You cannot change your own role.")
        if is_active is False:
            raise ValidationError("You cannot deactivate your own account.")

    # Prevent privilege escalation by restricted administrators.
    if actor.permissions is not None:
        actor_perms = set(actor.permissions)
        if new_role == UserRole.ADMIN and target.role != UserRole.ADMIN:
            raise AuthorizationError("Only full administrators can promote accounts to administrator.")
        if permissions_present:
            if permissions is None:
                raise AuthorizationError("Only full administrators can grant unrestricted admin permissions.")
            disallowed = set(permissions) - actor_perms
            if disallowed:
                raise AuthorizationError(
                    f"You cannot grant permissions you do not hold: {', '.join(sorted(disallowed))}."
                )

    effective_jurisdiction = target.jurisdiction_id
    if "jurisdiction_id" in payload:
        effective_jurisdiction = jurisdiction_id

    if new_role == UserRole.AUTHORITY:
        if effective_jurisdiction is None:
            raise ValidationError(
                "An authority account must be assigned to a jurisdiction.",
                details=[{"field": "jurisdiction_id", "message": "This field is required."}],
            )
        target.jurisdiction_id = _active_jurisdiction(effective_jurisdiction).id
    else:
        target.jurisdiction_id = None

    if full_name is not None:
        target.full_name = full_name
    if phone is not None:
        target.phone = phone
    target.role = new_role

    if new_role == UserRole.ADMIN:
        if permissions_present:
            # None resets to "all permissions"; an explicit list limits the admin.
            target.permissions = list(permissions) if permissions is not None else None
    else:
        target.permissions = None

    if is_active is not None and target.id != actor.id:
        target.is_active = is_active

    changed = sorted(key for key in payload.keys())
    audit_service.log(
        "user.update", entity_type="user", entity_id=str(target.id),
        details={"changed_fields": changed, "role": role_value(target.role), "is_active": target.is_active},
    )
    db.session.commit()
    return get_user(user_id)


def deactivate_user(actor: User, user_id) -> User:
    target = get_user(user_id)
    if target.id == actor.id:
        raise ValidationError("You cannot deactivate your own account.")
    target.soft_delete()
    target.is_active = False
    audit_service.log("user.deactivate", entity_type="user", entity_id=str(target.id), details={"email": target.email})
    db.session.commit()
    return target


def update_self(user: User, payload: dict) -> User:
    validator = Validator(payload)
    full_name = validator.string("full_name", min_len=2, max_len=120) if "full_name" in payload else None
    phone = validator.phone() if "phone" in payload else None
    language = validator.string("preferred_language", max_len=10, choices=["en", "hi"]) if "preferred_language" in payload else None
    notification_preferences = (
        validator.dict_field("notification_preferences") if "notification_preferences" in payload else None
    )
    validator.validate()

    if full_name is not None:
        user.full_name = full_name
    if phone is not None:
        user.phone = phone
    if user.profile is None:
        user.profile = UserProfile(user_id=user.id)
    if language is not None:
        user.profile.preferred_language = language
    if notification_preferences is not None:
        user.profile.notification_preferences = notification_preferences

    audit_service.log("user.update_self", entity_type="user", entity_id=str(user.id), actor_id=user.id)
    db.session.commit()
    return get_user(user.id)
