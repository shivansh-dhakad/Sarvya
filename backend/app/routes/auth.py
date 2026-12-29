"""Authentication endpoints: register (citizens only), login, refresh, logout, current user."""
from __future__ import annotations

from flask import Blueprint, g

from app.middleware.auth import authenticate
from app.middleware.rate_limit import rate_limit
from app.models import UserRole
from app.services import user_service
from app.services.auth_service import AuthService
from app.utils.errors import AuthorizationError
from app.utils.http import json_body
from app.utils.responses import created_response, success_response
from app.utils.validators import Validator

bp = Blueprint("auth", __name__)


@bp.post("/register")
@rate_limit("auth_register", max_requests=10)
def register():
    data = json_body()
    # Privileged roles and scopes must never be self-assigned through public registration.
    if any(key in data for key in ("role", "permissions", "jurisdiction_id", "is_active")):
        role = data.get("role")
        if role in (None, "", UserRole.CITIZEN.value) and "permissions" not in data \
                and "jurisdiction_id" not in data and "is_active" not in data:
            pass  # explicit citizen signup is fine
        else:
            raise AuthorizationError(
                "Public registration only creates citizen accounts. Authority and administrator "
                "accounts are created by an administrator.",
                code="privileged_role_not_allowed",
            )
    validator = Validator(data)
    email = validator.email()
    password = validator.password()
    full_name = validator.string("full_name", required=True, min_len=2, max_len=120)
    phone = validator.phone()
    validator.validate()

    user, tokens = AuthService().register_citizen(email=email, password=password, full_name=full_name, phone=phone)
    return created_response({"user": user.to_dict(), "tokens": tokens}, message="Account created.")


@bp.post("/login")
@rate_limit("auth_login", max_requests=20)
def login():
    data = json_body()
    validator = Validator(data)
    email = validator.email()
    password = validator.string("password", required=True, max_len=128)
    validator.validate()

    user, tokens = AuthService().login(email=email, password=password)
    return success_response({"user": user.to_dict(), "tokens": tokens}, message="Signed in.")


@bp.post("/refresh")
@rate_limit("auth_refresh", max_requests=30)
def refresh():
    data = json_body()
    validator = Validator(data)
    refresh_token = validator.string("refresh_token", required=True, max_len=4096)
    validator.validate()
    tokens = AuthService().refresh(refresh_token)
    return success_response({"tokens": tokens}, message="Session refreshed.")


@bp.post("/logout")
@authenticate
def logout():
    AuthService().logout(g.get("access_token"))
    return success_response({"logged_out": True}, message="Signed out.")


@bp.get("/me")
@authenticate
def me():
    return success_response(g.current_user.to_dict())


@bp.patch("/me")
@authenticate
def update_me():
    user = user_service.update_self(g.current_user, json_body())
    return success_response(user.to_dict(), message="Profile updated.")
