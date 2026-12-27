"""Shared pytest fixtures.

Tests run against the in-memory SQLite database with the LOCAL auth provider.
The same models and migrations target Supabase PostgreSQL + PostGIS in production.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import Jurisdiction, User, UserProfile, UserRole
from app.services import scoring_service
from werkzeug.security import generate_password_hash

PASSWORD = "Password123"
# Fast hash for seeded test users (the default scrypt hash is slow across many fixtures).
TEST_HASH_METHOD = "pbkdf2:sha256:1000"


def _make_user(email: str, role: UserRole, full_name: str = "Test User", jurisdiction=None,
               permissions=None, is_active: bool = True, password: str = PASSWORD) -> User:
    user = User(
        email=email.lower(),
        full_name=full_name,
        role=role,
        jurisdiction_id=jurisdiction.id if jurisdiction is not None else None,
        permissions=permissions,
        is_active=is_active,
    )
    user.password_hash = generate_password_hash(password, method=TEST_HASH_METHOD)
    user.profile = UserProfile()
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture()
def app():
    application = create_app("testing")
    upload_dir = Path(application.config["UPLOAD_FOLDER"])
    with application.app_context():
        db.create_all()
        scoring_service.ensure_default_configuration()
        yield application
        db.session.remove()
        db.drop_all()
    shutil.rmtree(upload_dir, ignore_errors=True)


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def world(app):
    """Two jurisdictions and one user of each role per scope."""
    jurisdiction_a = Jurisdiction(name="North Ward", code="NORTH")
    jurisdiction_b = Jurisdiction(name="South Ward", code="SOUTH")
    db.session.add_all([jurisdiction_a, jurisdiction_b])
    db.session.commit()

    data = {
        "jurisdiction_a": jurisdiction_a,
        "jurisdiction_b": jurisdiction_b,
        "citizen": _make_user("citizen@example.com", UserRole.CITIZEN, "Citizen One"),
        "citizen2": _make_user("citizen2@example.com", UserRole.CITIZEN, "Citizen Two"),
        "authority_a": _make_user("authority.a@example.com", UserRole.AUTHORITY, "Authority North", jurisdiction_a),
        "authority_b": _make_user("authority.b@example.com", UserRole.AUTHORITY, "Authority South", jurisdiction_b),
        "authority_no_scope": _make_user("authority.none@example.com", UserRole.AUTHORITY, "Authority Unassigned"),
        "admin": _make_user("admin@example.com", UserRole.ADMIN, "Ada Admin"),
        "limited_admin": _make_user(
            "limited.admin@example.com", UserRole.ADMIN, "Limited Admin", permissions=["audit.read"]
        ),
        "inactive_citizen": _make_user(
            "inactive@example.com", UserRole.CITIZEN, "Inactive Citizen", is_active=False
        ),
    }
    return data


def login(client, email: str, password: str = PASSWORD) -> dict:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


def bearer(tokens: dict) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def auth_headers(client, email: str, password: str = PASSWORD) -> dict:
    return bearer(login(client, email, password)["tokens"])
