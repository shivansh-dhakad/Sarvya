"""Authentication tests: registration, login, sessions, tokens and profile."""
from __future__ import annotations

from sqlalchemy import select

from app.extensions import db
from app.models import AuditLog, User, UserRole
from tests.conftest import PASSWORD, auth_headers, bearer, login


# --------------------------------------------------------------------------- registration
def test_register_citizen_success(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "New.Citizen@Example.com",
            "password": "StrongPass1",
            "full_name": "New Citizen",
            "phone": "+91 98765 43210",
        },
    )
    assert response.status_code == 201
    body = response.get_json()
    assert body["success"] is True
    data = body["data"]
    assert data["user"]["role"] == "citizen"
    assert data["user"]["email"] == "new.citizen@example.com"
    assert data["user"]["jurisdiction_id"] is None
    assert data["tokens"]["access_token"]
    assert data["tokens"]["refresh_token"]
    # no secrets in the response
    assert "password" not in data["user"]
    assert "password_hash" not in data["user"]

    # the issued token works immediately
    me = client.get("/api/v1/auth/me", headers=bearer(data["tokens"]))
    assert me.status_code == 200
    assert me.get_json()["data"]["email"] == "new.citizen@example.com"


def test_register_duplicate_email_conflict(client, world):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "citizen@example.com", "password": "StrongPass1", "full_name": "Copy Cat"},
    )
    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "email_taken"


def test_public_registration_cannot_assign_admin_role(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "sneaky@example.com",
            "password": "StrongPass1",
            "full_name": "Sneaky User",
            "role": "admin",
        },
    )
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "privileged_role_not_allowed"
    assert db.session.scalar(select(User).where(User.email == "sneaky@example.com")) is None


def test_public_registration_cannot_assign_authority_role(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "sneaky2@example.com",
            "password": "StrongPass1",
            "full_name": "Sneaky User",
            "role": "authority",
        },
    )
    assert response.status_code == 403
    assert db.session.scalar(select(User).where(User.email == "sneaky2@example.com")) is None


def test_public_registration_cannot_set_permissions_or_jurisdiction(client, world):
    for extra in ({"permissions": ["users.manage"]}, {"jurisdiction_id": str(world["jurisdiction_a"].id)}):
        payload = {"email": "sneaky3@example.com", "password": "StrongPass1", "full_name": "Sneaky Three", **extra}
        response = client.post("/api/v1/auth/register", json=payload)
        assert response.status_code == 403
        assert response.get_json()["error"]["code"] == "privileged_role_not_allowed"


def test_register_rejects_weak_password(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "weak@example.com", "password": "short", "full_name": "Weak Password"},
    )
    assert response.status_code == 422
    error = response.get_json()["error"]
    assert error["code"] == "validation_error"
    assert any(item["field"] == "password" for item in error["details"])


def test_register_rejects_invalid_email(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "password": "StrongPass1", "full_name": "Bad Email"},
    )
    assert response.status_code == 422
    assert response.get_json()["error"]["details"][0]["field"] == "email"


def test_register_requires_json_body(client):
    response = client.post("/api/v1/auth/register", data="not json", content_type="text/plain")
    assert response.status_code == 422
    assert response.get_json()["success"] is False


# --------------------------------------------------------------------------- login
def test_login_success_returns_tokens_and_user(client, world):
    data = login(client, "citizen@example.com")
    assert data["user"]["role"] == "citizen"
    assert data["user"]["last_login_at"] is not None
    assert data["tokens"]["token_type"] == "bearer"

    audit = db.session.scalar(select(AuditLog).where(AuditLog.action == "auth.login"))
    assert audit is not None
    assert audit.entity_id == str(world["citizen"].id)


def test_login_wrong_password_returns_401(client, world):
    response = client.post("/api/v1/auth/login", json={"email": "citizen@example.com", "password": "WrongPass1"})
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "unauthenticated"
    failed = db.session.scalar(select(AuditLog).where(AuditLog.action == "auth.login_failed"))
    assert failed is not None


def test_login_unknown_email_returns_401(client, world):
    response = client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": PASSWORD})
    assert response.status_code == 401


def test_login_inactive_account_is_blocked(client, world):
    response = client.post("/api/v1/auth/login", json={"email": "inactive@example.com", "password": PASSWORD})
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "account_disabled"


# --------------------------------------------------------------------------- sessions
def test_me_requires_bearer_token(client, world):
    assert client.get("/api/v1/auth/me").status_code == 401
    bad = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert bad.status_code == 401
    unauthorised = client.get("/api/v1/auth/me", headers={"Authorization": "Basic abc"})
    assert unauthorised.status_code == 401


def test_me_returns_current_user(client, world):
    headers = auth_headers(client, "authority.a@example.com")
    response = client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 200
    data = response.get_json()["data"]
    assert data["role"] == "authority"
    assert data["jurisdiction_id"] == str(world["jurisdiction_a"].id)
    assert data["jurisdiction"]["code"] == "NORTH"


def test_refresh_issues_new_access_token(client, world):
    tokens = login(client, "citizen@example.com")["tokens"]
    response = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert response.status_code == 200
    new_tokens = response.get_json()["data"]["tokens"]
    assert new_tokens["access_token"]
    me = client.get("/api/v1/auth/me", headers=bearer(new_tokens))
    assert me.status_code == 200


def test_refresh_rejects_access_token_and_garbage(client, world):
    tokens = login(client, "citizen@example.com")["tokens"]
    as_refresh = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert as_refresh.status_code == 401
    garbage = client.post("/api/v1/auth/refresh", json={"refresh_token": "garbage"})
    assert garbage.status_code == 401
    missing = client.post("/api/v1/auth/refresh", json={})
    assert missing.status_code == 422


def test_logout(client, world):
    headers = auth_headers(client, "citizen@example.com")
    response = client.post("/api/v1/auth/logout", headers=headers)
    assert response.status_code == 200
    assert response.get_json()["data"]["logged_out"] is True
    audit = db.session.scalar(select(AuditLog).where(AuditLog.action == "auth.logout"))
    assert audit is not None


def test_deactivated_user_token_is_rejected(client, world):
    headers = auth_headers(client, "citizen@example.com")
    user = db.session.get(User, world["citizen"].id)
    user.is_active = False
    db.session.commit()
    response = client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "account_disabled"


def test_update_own_profile(client, world):
    headers = auth_headers(client, "citizen@example.com")
    response = client.patch(
        "/api/v1/auth/me", headers=headers,
        json={"full_name": "Renamed Citizen", "preferred_language": "hi"},
    )
    assert response.status_code == 200
    data = response.get_json()["data"]
    assert data["full_name"] == "Renamed Citizen"
    assert data["profile"]["preferred_language"] == "hi"


def test_register_creates_citizen_role_only(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "rolecheck@example.com", "password": "StrongPass1", "full_name": "Role Check"},
    )
    assert response.status_code == 201
    user = db.session.scalar(select(User).where(User.email == "rolecheck@example.com"))
    assert user.role == UserRole.CITIZEN
    assert user.permissions is None
    assert user.jurisdiction_id is None
