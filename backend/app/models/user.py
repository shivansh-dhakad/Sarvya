"""Users and citizen profiles."""
from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import SoftDeleteMixin, TimestampMixin, UUIDMixin
from app.models.enums import UserRole, enum_column
from app.utils.security import resolve_permissions, role_value
from app.utils.serializers import iso, uuid_str


class User(UUIDMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    """A platform account. `id` equals the Supabase Auth user id in Supabase mode."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    # Only used by the local auth provider (development / tests). NULL with Supabase Auth.
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    role: Mapped[UserRole] = mapped_column(
        enum_column(UserRole), nullable=False, default=UserRole.CITIZEN, server_default="citizen", index=True
    )
    # Authorities are scoped to one jurisdiction. NULL for citizens and global admins.
    jurisdiction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jurisdictions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # NULL means "all admin permissions". An explicit list limits an admin's permissions.
    permissions: Mapped[list | None] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=sa.true())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    profile = relationship(
        "UserProfile", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    jurisdiction = relationship("Jurisdiction", back_populates="users", foreign_keys=[jurisdiction_id])

    __table_args__ = (
        sa.Index("ix_users_role_active", "role", "is_active"),
        sa.Index("ix_users_jurisdiction_role", "jurisdiction_id", "role"),
    )

    def set_password(self, raw_password: str) -> None:
        from werkzeug.security import generate_password_hash

        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        from werkzeug.security import check_password_hash

        if not self.password_hash:
            return False
        return check_password_hash(self.password_hash, raw_password)

    @property
    def effective_permissions(self) -> list[str]:
        return resolve_permissions(self.role, self.permissions)

    def to_dict(self, *, include_profile: bool = True) -> dict:
        role = role_value(self.role)
        data = {
            "id": str(self.id),
            "email": self.email,
            "full_name": self.full_name,
            "phone": self.phone,
            "role": role,
            "jurisdiction_id": uuid_str(self.jurisdiction_id),
            "jurisdiction": self.jurisdiction.to_summary() if self.jurisdiction else None,
            "permissions": self.effective_permissions if role == "admin" else [],
            "is_active": self.is_active,
            "last_login_at": iso(self.last_login_at),
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
        }
        if include_profile:
            data["profile"] = self.profile.to_dict() if self.profile else None
        return data

    def to_summary(self) -> dict:
        return {
            "id": str(self.id),
            "full_name": self.full_name,
            "email": self.email,
            "role": role_value(self.role),
        }


class UserProfile(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "user_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    preferred_language: Mapped[str] = mapped_column(String(10), nullable=False, default="en", server_default="en")
    notification_preferences: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=sa.text("'{}'"))

    user = relationship("User", back_populates="profile")

    def to_dict(self) -> dict:
        return {
            "user_id": str(self.user_id),
            "avatar_url": self.avatar_url,
            "preferred_language": self.preferred_language,
            "notification_preferences": self.notification_preferences or {},
        }
