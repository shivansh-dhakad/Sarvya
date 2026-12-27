"""Authorization tests: role gates, admin permissions and jurisdiction scoping."""
from __future__ import annotations

import io
import uuid

from sqlalchemy import select

from app.extensions import db
from app.models import User
from tests.conftest import auth_headers

REPORT_PAYLOAD_A = {
    "description": "Large pothole near the school gate on the main road.",
    "damage_type": "D40",
    "severity_claim": "high",
    "latitude": 12.9716,
    "longitude": 77.5946,
}


def _create_report(client, headers, **overrides):
    payload = {**REPORT_PAYLOAD_A, **overrides}
    response = client.post("/api/v1/reports", headers=headers, json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


def _create_ticket(client, headers, jurisdiction_id, **overrides):
    payload = {
        "jurisdiction_id": str(jurisdiction_id),
        "title": "Repair pothole on Main Road",
        "description": "Citizens reported a deep pothole.",
        "damage_type": "D40",
        "latitude": 12.9716,
        "longitude": 77.5946,
        **overrides,
    }
    response = client.post("/api/v1/tickets", headers=headers, json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


# --------------------------------------------------------------------------- unauthenticated
def test_protected_endpoints_require_authentication(client, world):
    endpoints = [
        ("get", "/api/v1/reports"),
        ("get", "/api/v1/tickets"),
        ("get", "/api/v1/users"),
        ("get", "/api/v1/jurisdictions"),
        ("get", "/api/v1/road-segments"),
        ("get", "/api/v1/hotspots"),
        ("get", "/api/v1/scoring/configurations"),
        ("get", "/api/v1/audit-logs"),
        ("get", "/api/v1/notifications"),
        ("get", "/api/v1/dashboard/citizen"),
        ("get", "/api/v1/dashboard/authority"),
        ("get", "/api/v1/dashboard/admin"),
        ("post", "/api/v1/tickets"),
        ("post", "/api/v1/reports"),
    ]
    for method, url in endpoints:
        response = getattr(client, method)(url)
        assert response.status_code == 401, f"{method.upper()} {url} returned {response.status_code}"
        assert response.get_json()["error"]["code"] == "unauthenticated"


# --------------------------------------------------------------------------- role gates
def test_citizen_cannot_use_authority_or_admin_endpoints(client, world):
    headers = auth_headers(client, "citizen@example.com")
    checks = [
        ("get", "/api/v1/tickets"),
        ("post", "/api/v1/tickets"),
        ("get", "/api/v1/road-segments"),
        ("get", "/api/v1/hotspots"),
        ("get", "/api/v1/users"),
        ("get", "/api/v1/audit-logs"),
        ("get", "/api/v1/scoring/configurations"),
        ("get", "/api/v1/dashboard/authority"),
        ("get", "/api/v1/dashboard/admin"),
        ("post", "/api/v1/jurisdictions"),
    ]
    for method, url in checks:
        response = getattr(client, method)(url, headers=headers, json={})
        assert response.status_code == 403, f"{method.upper()} {url} returned {response.status_code}"
        assert response.get_json()["error"]["code"] == "forbidden"


def test_authority_cannot_use_admin_endpoints(client, world):
    headers = auth_headers(client, "authority.a@example.com")
    checks = [
        ("get", "/api/v1/users"),
        ("post", "/api/v1/users"),
        ("get", "/api/v1/audit-logs"),
        ("get", "/api/v1/scoring/configurations"),
        ("post", "/api/v1/jurisdictions"),
        ("get", "/api/v1/dashboard/admin"),
        ("get", "/api/v1/dashboard/citizen"),
    ]
    for method, url in checks:
        response = getattr(client, method)(url, headers=headers, json={})
        assert response.status_code == 403, f"{method.upper()} {url} returned {response.status_code}"


def test_authority_cannot_create_reports(client, world):
    headers = auth_headers(client, "authority.a@example.com")
    payload = {**REPORT_PAYLOAD_A, "jurisdiction_id": str(world["jurisdiction_a"].id)}
    response = client.post("/api/v1/reports", headers=headers, json=payload)
    assert response.status_code == 403


def test_admin_can_access_admin_endpoints(client, world):
    headers = auth_headers(client, "admin@example.com")
    for url in ("/api/v1/users", "/api/v1/audit-logs", "/api/v1/dashboard/admin"):
        assert client.get(url, headers=headers).status_code == 200, url


# --------------------------------------------------------------------------- citizen isolation
def test_citizen_only_sees_own_reports(client, world):
    citizen_headers = auth_headers(client, "citizen@example.com")
    other_headers = auth_headers(client, "citizen2@example.com")
    report = _create_report(client, citizen_headers, jurisdiction_id=str(world["jurisdiction_a"].id))

    listing_other = client.get("/api/v1/reports", headers=other_headers)
    assert listing_other.status_code == 200
    assert listing_other.get_json()["data"] == []

    direct = client.get(f"/api/v1/reports/{report['id']}", headers=other_headers)
    assert direct.status_code == 403

    listing_own = client.get("/api/v1/reports", headers=citizen_headers)
    assert [item["id"] for item in listing_own.get_json()["data"]] == [report["id"]]


def test_citizen_cannot_add_image_to_foreign_report(client, world):
    owner_headers = auth_headers(client, "citizen@example.com")
    other_headers = auth_headers(client, "citizen2@example.com")
    report = _create_report(client, owner_headers, jurisdiction_id=str(world["jurisdiction_a"].id))
    response = client.post(
        f"/api/v1/reports/{report['id']}/images",
        headers=other_headers,
        data={"file": (io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"0" * 32), "proof.png")},
    )
    assert response.status_code == 403


# --------------------------------------------------------------------------- jurisdiction scoping
def test_authority_lists_only_own_jurisdiction_tickets(client, world):
    authority_a = auth_headers(client, "authority.a@example.com")
    authority_b = auth_headers(client, "authority.b@example.com")
    ticket_a = _create_ticket(client, authority_a, world["jurisdiction_a"].id)
    ticket_b = _create_ticket(client, authority_b, world["jurisdiction_b"].id)

    list_a = client.get("/api/v1/tickets", headers=authority_a)
    assert list_a.status_code == 200
    ids_a = [item["id"] for item in list_a.get_json()["data"]]
    assert ticket_a["id"] in ids_a
    assert ticket_b["id"] not in ids_a

    list_b = client.get("/api/v1/tickets", headers=authority_b)
    ids_b = [item["id"] for item in list_b.get_json()["data"]]
    assert ticket_b["id"] in ids_b
    assert ticket_a["id"] not in ids_b

    # admin sees every jurisdiction
    admin = auth_headers(client, "admin@example.com")
    all_ids = {item["id"] for item in client.get("/api/v1/tickets", headers=admin).get_json()["data"]}
    assert {ticket_a["id"], ticket_b["id"]}.issubset(all_ids)


def test_authority_cannot_read_or_modify_foreign_ticket(client, world):
    authority_a = auth_headers(client, "authority.a@example.com")
    authority_b = auth_headers(client, "authority.b@example.com")
    ticket_b = _create_ticket(client, authority_b, world["jurisdiction_b"].id)

    assert client.get(f"/api/v1/tickets/{ticket_b['id']}", headers=authority_a).status_code == 403
    patch = client.patch(f"/api/v1/tickets/{ticket_b['id']}", headers=authority_a, json={"title": "Hijacked"})
    assert patch.status_code == 403
    status = client.post(
        f"/api/v1/tickets/{ticket_b['id']}/status", headers=authority_a, json={"status": "triaged"}
    )
    assert status.status_code == 403
    assign = client.post(
        f"/api/v1/tickets/{ticket_b['id']}/assignments",
        headers=authority_a,
        json={"assignee_id": str(world["authority_a"].id)},
    )
    assert assign.status_code == 403

    # admin may read and modify it
    admin = auth_headers(client, "admin@example.com")
    assert client.get(f"/api/v1/tickets/{ticket_b['id']}", headers=admin).status_code == 200


def test_authority_cannot_create_ticket_in_foreign_jurisdiction(client, world):
    authority_a = auth_headers(client, "authority.a@example.com")
    response = client.post(
        "/api/v1/tickets",
        headers=authority_a,
        json={
            "jurisdiction_id": str(world["jurisdiction_b"].id),
            "title": "Cross jurisdiction ticket",
            "latitude": 12.9,
            "longitude": 77.5,
        },
    )
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "forbidden"


def test_authority_without_jurisdiction_sees_no_tickets_and_cannot_create(client, world):
    headers = auth_headers(client, "authority.none@example.com")
    listing = client.get("/api/v1/tickets", headers=headers)
    assert listing.status_code == 200
    assert listing.get_json()["data"] == []

    create = client.post(
        "/api/v1/tickets",
        headers=headers,
        json={"title": "No scope ticket", "latitude": 12.9, "longitude": 77.5},
    )
    assert create.status_code == 403

    reports = client.get("/api/v1/reports", headers=headers)
    assert reports.status_code == 200
    assert reports.get_json()["data"] == []


def test_authority_report_visibility_is_scoped(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    report_a = _create_report(client, citizen, jurisdiction_id=str(world["jurisdiction_a"].id))
    report_b = _create_report(client, citizen, jurisdiction_id=str(world["jurisdiction_b"].id))

    authority_a = auth_headers(client, "authority.a@example.com")
    listing = client.get("/api/v1/reports", headers=authority_a)
    assert [item["id"] for item in listing.get_json()["data"]] == [report_a["id"]]
    assert client.get(f"/api/v1/reports/{report_a['id']}", headers=authority_a).status_code == 200
    assert client.get(f"/api/v1/reports/{report_b['id']}", headers=authority_a).status_code == 403

    review = client.patch(
        f"/api/v1/reports/{report_b['id']}/status", headers=authority_a, json={"status": "under_review"}
    )
    assert review.status_code == 403


def test_authority_cannot_manage_foreign_road_segments(client, world):
    authority_a = auth_headers(client, "authority.a@example.com")
    response = client.post(
        "/api/v1/road-segments",
        headers=authority_a,
        json={"jurisdiction_id": str(world["jurisdiction_b"].id), "name": "Foreign Road"},
    )
    assert response.status_code == 403


# --------------------------------------------------------------------------- admin permissions
def test_limited_admin_permissions_are_enforced(client, world):
    headers = auth_headers(client, "limited.admin@example.com")

    assert client.get("/api/v1/audit-logs", headers=headers).status_code == 200
    assert client.get("/api/v1/dashboard/admin", headers=headers).status_code == 200
    denied = client.get("/api/v1/users", headers=headers)
    assert denied.status_code == 403
    assert "required_permission" in denied.get_json()["error"]["details"]
    assert client.post("/api/v1/jurisdictions", headers=headers, json={"name": "X", "code": "X1"}).status_code == 403

    # shared authority/admin endpoints also require the matching admin permission
    for path, permission in (
        ("/api/v1/tickets", "tickets.manage"),
        ("/api/v1/hotspots", "hotspots.manage"),
        ("/api/v1/reports", "reports.read"),
        ("/api/v1/road-segments", "jurisdictions.manage"),
    ):
        denied = client.get(path, headers=headers)
        assert denied.status_code == 403, path
        assert denied.get_json()["error"]["details"]["required_permission"] == permission

    full_admin = auth_headers(client, "admin@example.com")
    assert client.get("/api/v1/tickets", headers=full_admin).status_code == 200
    assert client.get("/api/v1/reports", headers=full_admin).status_code == 200
    assert client.get("/api/v1/hotspots", headers=full_admin).status_code == 200
    assert client.get("/api/v1/road-segments", headers=full_admin).status_code == 200


def test_admin_permissions_are_configurable(client, world):
    admin = auth_headers(client, "admin@example.com")
    limited_id = str(world["limited_admin"].id)
    assert client.get("/api/v1/users", headers=auth_headers(client, "limited.admin@example.com")).status_code == 403

    update = client.patch(
        f"/api/v1/users/{limited_id}", headers=admin,
        json={"permissions": ["audit.read", "users.manage"]},
    )
    assert update.status_code == 200
    assert set(update.get_json()["data"]["permissions"]) == {"audit.read", "users.manage"}

    allowed = client.get("/api/v1/users", headers=auth_headers(client, "limited.admin@example.com"))
    assert allowed.status_code == 200

    # resetting permissions to null restores full administrator access
    reset = client.patch(f"/api/v1/users/{limited_id}", headers=admin, json={"permissions": None})
    assert reset.status_code == 200
    assert "scoring.manage" in reset.get_json()["data"]["permissions"]


def test_admin_cannot_change_own_role_or_deactivate_self(client, world):
    admin = auth_headers(client, "admin@example.com")
    admin_id = str(world["admin"].id)
    demote = client.patch(f"/api/v1/users/{admin_id}", headers=admin, json={"role": "citizen"})
    assert demote.status_code == 422
    deactivate = client.patch(f"/api/v1/users/{admin_id}", headers=admin, json={"is_active": False})
    assert deactivate.status_code == 422
    delete = client.delete(f"/api/v1/users/{admin_id}", headers=admin)
    assert delete.status_code == 422


def test_admin_user_management_rules(client, world):
    admin = auth_headers(client, "admin@example.com")

    # authority requires a jurisdiction
    missing_scope = client.post(
        "/api/v1/users", headers=admin,
        json={"email": "new.authority@example.com", "password": "StrongPass1", "full_name": "New Authority",
              "role": "authority"},
    )
    assert missing_scope.status_code == 422

    # citizen accounts cannot be minted here
    citizen_attempt = client.post(
        "/api/v1/users", headers=admin,
        json={"email": "new.citizen@example.com", "password": "StrongPass1", "full_name": "New Citizen",
              "role": "citizen"},
    )
    assert citizen_attempt.status_code == 422

    created = client.post(
        "/api/v1/users", headers=admin,
        json={"email": "new.authority@example.com", "password": "StrongPass1", "full_name": "New Authority",
              "role": "authority", "jurisdiction_id": str(world["jurisdiction_a"].id)},
    )
    assert created.status_code == 201, created.get_json()
    new_user = created.get_json()["data"]
    assert new_user["role"] == "authority"
    assert new_user["jurisdiction_id"] == str(world["jurisdiction_a"].id)

    # the new authority can log in and is scoped to jurisdiction A
    new_headers = auth_headers(client, "new.authority@example.com", "StrongPass1")
    assert client.get("/api/v1/tickets", headers=new_headers).status_code == 200

    # deactivation blocks access
    deleted = client.delete(f"/api/v1/users/{new_user['id']}", headers=admin)
    assert deleted.status_code == 200
    assert client.get("/api/v1/tickets", headers=new_headers).status_code == 401
    row = db.session.get(User, uuid.UUID(new_user["id"]))
    assert row.is_deleted and not row.is_active

    # soft-deleted users are hidden from the list
    listing = client.get("/api/v1/users", headers=admin)
    assert new_user["id"] not in [item["id"] for item in listing.get_json()["data"]]


def test_admin_role_change_clears_jurisdiction_for_non_authority(client, world):
    admin = auth_headers(client, "admin@example.com")
    authority_id = str(world["authority_a"].id)
    changed = client.patch(
        f"/api/v1/users/{authority_id}", headers=admin,
        json={"role": "admin", "permissions": ["audit.read"]},
    )
    assert changed.status_code == 200
    data = changed.get_json()["data"]
    assert data["role"] == "admin"
    assert data["jurisdiction_id"] is None
    assert data["permissions"] == ["audit.read"]

    # changing back to authority requires a jurisdiction
    invalid = client.patch(f"/api/v1/users/{authority_id}", headers=admin, json={"role": "authority"})
    assert invalid.status_code == 422


def test_audit_logs_are_written_for_admin_actions(client, world):
    admin = auth_headers(client, "admin@example.com")
    client.post(
        "/api/v1/jurisdictions", headers=admin, json={"name": "East Ward", "code": "EAST"}
    )
    logs = client.get("/api/v1/audit-logs?action=jurisdiction.create", headers=admin)
    assert logs.status_code == 200
    data = logs.get_json()["data"]
    assert len(data) == 1
    assert data[0]["entity_type"] == "jurisdiction"
    assert data[0]["actor"]["email"] == "admin@example.com"


def test_assignable_users_are_scoped_to_jurisdiction(client, world):
    authority_a = auth_headers(client, "authority.a@example.com")
    emails_a = {item["email"] for item in client.get("/api/v1/users/assignable", headers=authority_a).get_json()["data"]}
    assert emails_a == {"authority.a@example.com"}

    admin = auth_headers(client, "admin@example.com")
    all_emails = {item["email"] for item in client.get("/api/v1/users/assignable", headers=admin).get_json()["data"]}
    assert {"authority.a@example.com", "authority.b@example.com"}.issubset(all_emails)
    scoped_b = {
        item["email"]
        for item in client.get(
            f"/api/v1/users/assignable?jurisdiction_id={world['jurisdiction_b'].id}", headers=admin
        ).get_json()["data"]
    }
    assert scoped_b == {"authority.b@example.com"}

    citizen = auth_headers(client, "citizen@example.com")
    assert client.get("/api/v1/users/assignable", headers=citizen).status_code == 403
