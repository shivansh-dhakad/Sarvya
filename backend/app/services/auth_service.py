"""Authentication flows: registration, login, refresh, logout and identity provisioning."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from flask import current_app, g
from sqlalchemy import func, select

from app.extensions import db
from app.models import User, UserProfile, UserRole
from app.services import audit_service
from app.utils.errors import AuthenticationError, AuthorizationError, ConflictError
from app.utils.security import role_value

logger = logging.getLogger("pavexa.auth")


def get_provider():
    return current_app.extensions["auth_provider"]


def _normalise_email(email: str) -> str:
    return (email or "").strip().lower()


def find_user_by_email(email: str) -> User | None:
    return db.session.scalar(select(User).where(func.lower(User.email) == _normalise_email(email)))


def ensure_account_active(user: User) -> None:
    if user.is_deleted or not user.is_active:
        raise AuthorizationError(
            "Your account has been deactivated. Contact an administrator.",
            code="account_disabled", status_code=403,
        )


class AuthService:
    # -- registration -------------------------------------------------------
    def register_citizen(self, *, email: str, password: str, full_name: str, phone: str | None = None):
        """Public self-registration. Always creates a CITIZEN account."""
        user, tokens = self._provision_user(
            email=email, password=password, full_name=full_name, phone=phone,
            role=UserRole.CITIZEN, jurisdiction_id=None, permissions=None,
            issue_tokens=True, audit_action="auth.register",
        )
        return user, tokens

    def create_staff_user(self, *, email: str, password: str, full_name: str, role: UserRole,
                          jurisdiction_id: uuid.UUID | None = None, permissions: list[str] | None = None,
                          phone: str | None = None) -> User:
        """Create an authority or administrator account. Only callable by an authorized admin or CLI."""
        if role not in (UserRole.AUTHORITY, UserRole.ADMIN):
            raise ValueError("create_staff_user only accepts the authority and admin roles")
        user, _ = self._provision_user(
            email=email, password=password, full_name=full_name, phone=phone, role=role,
            jurisdiction_id=jurisdiction_id, permissions=permissions,
            issue_tokens=False, audit_action="user.create",
        )
        return user

    def _provision_user(self, *, email, password, full_name, phone, role, jurisdiction_id, permissions,
                        issue_tokens: bool, audit_action: str):
        provider = get_provider()
        email = _normalise_email(email)
        if find_user_by_email(email) is not None:
            raise ConflictError("An account with this email already exists.", code="email_taken")

        password_hash = None
        if provider.is_external:
            identity = provider.create_identity(email, password, {"full_name": full_name, "role": role_value(role)})
            user_id = uuid.UUID(str(identity["id"]))
        else:
            user_id = uuid.uuid4()
            from werkzeug.security import generate_password_hash

            password_hash = generate_password_hash(password)

        user = User(
            id=user_id,
            email=email,
            password_hash=password_hash,
            full_name=full_name,
            phone=phone,
            role=role,
            jurisdiction_id=jurisdiction_id,
            permissions=permissions,
            is_active=True,
        )
        user.profile = UserProfile()
        db.session.add(user)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            # The local auth identity is the DB row itself; for Supabase the auth user
            # remains and an admin can retry or the person can sign in later.
            raise

        tokens = None
        if issue_tokens:
            if provider.is_external:
                tokens = provider.sign_in(email, password)
            else:
                tokens = provider.issue_tokens(user)

        audit_service.log(
            audit_action, entity_type="user", entity_id=str(user.id),
            actor_id=user.id if audit_action == "auth.register" else None,
            details={"email": email, "role": role_value(role)},
        )
        db.session.commit()
        if tokens is not None:
            user.last_login_at = datetime.now(timezone.utc)
            db.session.commit()
        return user, tokens

    # -- login / session ----------------------------------------------------
    def login(self, *, email: str, password: str):
        provider = get_provider()
        email = _normalise_email(email)

        if provider.is_external:
            tokens = provider.sign_in(email, password)
            claims = provider.verify_access_token(tokens["access_token"])
            try:
                user_id = uuid.UUID(str(claims["sub"]))
            except (ValueError, KeyError, TypeError):
                raise AuthenticationError("Invalid session token.")
            user = db.session.get(User, user_id)
            if user is None or user.is_deleted:
                raise AuthorizationError(
                    "This account is not provisioned on the platform. Contact an administrator.",
                    code="account_not_provisioned", status_code=403,
                )
        else:
            user = find_user_by_email(email)
            if user is None or not user.check_password(password):
                audit_service.log("auth.login_failed", entity_type="user", details={"email": email})
                db.session.commit()
                raise AuthenticationError("Invalid email or password.")
            if user.is_deleted or not user.is_active:
                audit_service.log("auth.login_blocked", entity_type="user", entity_id=str(user.id),
                                  actor_id=user.id, details={"reason": "account_disabled"})
                db.session.commit()
                ensure_account_active(user)
            tokens = provider.issue_tokens(user)

        user.last_login_at = datetime.now(timezone.utc)
        audit_service.log("auth.login", entity_type="user", entity_id=str(user.id), actor_id=user.id)
        db.session.commit()
        return user, tokens

    def refresh(self, refresh_token: str) -> dict:
        provider = get_provider()
        if not refresh_token:
            raise AuthenticationError("A refresh token is required.", code="refresh_token_required")
        if provider.is_external:
            return provider.refresh(refresh_token)

        claims = provider.decode_refresh_token(refresh_token)
        try:
            user_id = uuid.UUID(str(claims["sub"]))
        except (ValueError, KeyError, TypeError):
            raise AuthenticationError("Invalid refresh token.")
        user = db.session.get(User, user_id)
        if user is None or user.is_deleted:
            raise AuthenticationError("Your session is no longer valid. Please sign in again.")
        ensure_account_active(user)
        return provider.issue_tokens(user)

    def logout(self, access_token: str | None = None) -> None:
        provider = get_provider()
        if provider.is_external and access_token:
            provider.sign_out(access_token)
        user = getattr(g, "current_user", None)
        if user is not None:
            audit_service.log("auth.logout", entity_type="user", entity_id=str(user.id), actor_id=user.id)
            db.session.commit()
