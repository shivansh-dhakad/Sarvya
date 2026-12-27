"""Role-based access control middleware.

Every protected endpoint uses `@authenticate` and then one of:

* `@require_roles("admin", ...)` - role gate
* `@require_permission("users.manage")` - admin permission gate (configurable per admin)

Jurisdiction scoping for authority users is enforced in the services, using
`can_access_jurisdiction` / `authority_jurisdiction_filter`.
"""
from __future__ import annotations

import uuid
from functools import wraps

from flask import g

from app.utils.errors import AuthenticationError, AuthorizationError
from app.utils.security import has_permission, role_value


def current_user():
    user = getattr(g, "current_user", None)
    if user is None:
        raise AuthenticationError("Authentication is required. Provide a valid Bearer token.")
    return user


def require_roles(*allowed_roles):
    allowed = {role_value(role) for role in allowed_roles}

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if role_value(user.role) not in allowed:
                raise AuthorizationError(
                    "This action is not allowed for your role.",
                    details={"required_roles": sorted(allowed), "your_role": role_value(user.role)},
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def require_roles_or_permission(permission: str, *allowed_roles):
    """Allow the listed roles, and administrators only when they hold `permission`.

    Used for endpoints shared by authority users and administrators: an authority
    user passes by role (and is then limited by jurisdiction in the service), while
    an administrator needs the matching configurable permission.
    """
    allowed = {role_value(role) for role in allowed_roles}

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            role = role_value(user.role)
            if role in allowed:
                return fn(*args, **kwargs)
            if role == "admin":
                if has_permission(user, permission):
                    return fn(*args, **kwargs)
                raise AuthorizationError(
                    "Your administrator account does not include the permission required for this action.",
                    details={"required_permission": permission},
                )
            raise AuthorizationError(
                "This action is not allowed for your role.",
                details={"required_roles": sorted(allowed), "your_role": role},
            )

        return wrapper

    return decorator


def require_permission(permission: str):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if role_value(user.role) != "admin":
                raise AuthorizationError("Administrator access is required for this action.")
            if not has_permission(user, permission):
                raise AuthorizationError(
                    "Your administrator account does not include the permission required for this action.",
                    details={"required_permission": permission},
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def can_access_jurisdiction(user, jurisdiction_id) -> bool:
    """Admins see every jurisdiction. Authorities see only their assigned jurisdiction."""
    role = role_value(user.role)
    if role == "admin":
        return True
    if role == "authority":
        if user.jurisdiction_id is None or jurisdiction_id is None:
            return False
        return user.jurisdiction_id == jurisdiction_id
    return False


def as_uuid(value) -> uuid.UUID | None:
    if value is None or isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        return None
