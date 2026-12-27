"""Demo accounts for local demos and evaluation.

Run `flask --app app seed-demo` to create them. The command is idempotent: existing
accounts are kept. These accounts are for development and demos only; change the
password or remove them before a real deployment.
"""
from __future__ import annotations

from sqlalchemy import select

from app.extensions import db
from app.models import Jurisdiction, UserRole
from app.services.auth_service import AuthService, find_user_by_email

DEMO_PASSWORD = "Demo@1234"

DEMO_JURISDICTION = {
    "name": "Central Ward",
    "code": "CENTRAL",
    "description": "Demo jurisdiction for local evaluation.",
}

DEMO_ACCOUNTS: list[dict] = [
    {
        "role": UserRole.CITIZEN.value,
        "label": "Citizen",
        "email": "citizen@pavexa.demo",
        "full_name": "Demo Citizen",
    },
    {
        "role": UserRole.AUTHORITY.value,
        "label": "Authority",
        "email": "authority@pavexa.demo",
        "full_name": "Demo Authority",
    },
    {
        "role": UserRole.ADMIN.value,
        "label": "Administrator",
        "email": "admin@pavexa.demo",
        "full_name": "Demo Admin",
    },
]


def seed_demo_accounts() -> dict:
    """Create the demo jurisdiction and the 3 demo accounts if they do not exist yet."""
    jurisdiction = db.session.scalar(
        select(Jurisdiction).where(Jurisdiction.code == DEMO_JURISDICTION["code"])
    )
    if jurisdiction is None:
        jurisdiction = Jurisdiction(**DEMO_JURISDICTION)
        db.session.add(jurisdiction)
        db.session.commit()

    auth = AuthService()
    created: list[str] = []
    existing: list[str] = []
    for account in DEMO_ACCOUNTS:
        if find_user_by_email(account["email"]) is not None:
            existing.append(account["email"])
            continue
        role = UserRole(account["role"])
        if role == UserRole.CITIZEN:
            auth.register_citizen(
                email=account["email"], password=DEMO_PASSWORD, full_name=account["full_name"]
            )
        else:
            auth.create_staff_user(
                email=account["email"],
                password=DEMO_PASSWORD,
                full_name=account["full_name"],
                role=role,
                jurisdiction_id=jurisdiction.id if role == UserRole.AUTHORITY else None,
            )
        created.append(account["email"])

    return {
        "jurisdiction": jurisdiction.name,
        "jurisdiction_code": jurisdiction.code,
        "password": DEMO_PASSWORD,
        "accounts": DEMO_ACCOUNTS,
        "created": created,
        "existing": existing,
    }
