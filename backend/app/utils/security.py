"""Role and permission helpers shared by serializers, services and middleware."""
from __future__ import annotations

from typing import Iterable

ALL_ADMIN_PERMISSIONS: tuple[str, ...] = (
    "users.manage",
    "jurisdictions.manage",
    "scoring.manage",
    "audit.read",
    "tickets.manage",
    "hotspots.manage",
    "reports.read",
)

PERMISSION_DESCRIPTIONS: dict[str, str] = {
    "users.manage": "Create, update and deactivate platform users.",
    "jurisdictions.manage": "Create and edit jurisdictions and road segments.",
    "scoring.manage": "Edit scoring configurations and factors.",
    "audit.read": "Read the audit log.",
    "tickets.manage": "Create, assign and update maintenance tickets.",
    "hotspots.manage": "Create and update hotspots.",
    "reports.read": "Read and review citizen reports across all jurisdictions.",
}


def role_value(role) -> str:
    return getattr(role, "value", str(role))


def resolve_permissions(role, permissions: Iterable[str] | None) -> list[str]:
    """Effective admin permissions. Admins without an explicit list get all permissions."""
    if role_value(role) != "admin":
        return []
    if permissions is None:
        return list(ALL_ADMIN_PERMISSIONS)
    return [p for p in permissions if p in ALL_ADMIN_PERMISSIONS]


def has_permission(user, permission: str) -> bool:
    if role_value(getattr(user, "role", None)) != "admin":
        return False
    return permission in resolve_permissions(user.role, user.permissions)
