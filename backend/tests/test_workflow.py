"""Core workflow tests: reports, evidence, ticket creation, scoring, assignment, status and dashboards."""
from __future__ import annotations

import io

from tests.conftest import auth_headers

PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


def _report(client, headers, jurisdiction_id, **overrides):
    payload = {
        "description": "Deep pothole in the middle of the road near the market.",
        "damage_type": "D40",
        "severity_claim": "high",
        "latitude": 12.9716,
        "longitude": 77.5946,
        "jurisdiction_id": str(jurisdiction_id),
        "address_text": "Main Road, near market",
        **overrides,
    }
    response = client.post("/api/v1/reports", headers=headers, json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


def _ticket(client, headers, jurisdiction_id, report_ids=None, **overrides):
    payload = {
        "title": "Repair pothole on Main Road",
        "description": "Repair requested after multiple citizen reports.",
        "damage_type": "D40",
        "latitude": 12.9716,
        "longitude": 77.5946,
        "report_ids": report_ids or [],
        **overrides,
    }
    if jurisdiction_id is not None:
        payload["jurisdiction_id"] = str(jurisdiction_id)
    response = client.post("/api/v1/tickets", headers=headers, json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


def test_health_endpoint(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.get_json()
    assert body["success"] is True
    assert body["data"]["database"] == "ok"
    assert body["data"]["auth_provider"] == "local"
    assert response.headers.get("X-Request-ID")


def test_wakeup_endpoint_is_lightweight_and_supports_shared_token(client, app):
    response = client.get("/api/v1/wakeup")
    assert response.status_code == 200
    assert response.get_json()["data"]["status"] == "awake"

    app.config["WAKEUP_TOKEN"] = "cron-secret"
    assert client.get("/api/v1/wakeup").status_code == 401
    assert client.get("/api/v1/wakeup", headers={"X-Wakeup-Token": "wrong"}).status_code == 401
    authorized = client.get("/api/v1/wakeup", headers={"X-Wakeup-Token": "cron-secret"})
    assert authorized.status_code == 200
    assert authorized.get_json()["success"] is True


def test_unknown_route_returns_json_envelope(client):
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    body = response.get_json()
    assert body["success"] is False
    assert body["error"]["code"] == "not_found"


def test_report_lifecycle_and_validation(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    report = _report(client, citizen, world["jurisdiction_a"].id)
    assert report["reference_code"].startswith("RPT-")
    # Phase 4: the first valid report creates and links a ticket immediately.
    assert report["status"] == "linked_to_ticket"
    assert report["location"] == {"latitude": 12.9716, "longitude": 77.5946}
    assert report["reporter"]["email"] == "citizen@example.com"
    assert report["images"] == []
    assert report["ticket"] is not None
    assert report["ticket"]["report_count"] == 1

    # missing location is rejected
    bad = client.post(
        "/api/v1/reports", headers=citizen,
        json={"description": "No coordinates", "jurisdiction_id": str(world["jurisdiction_a"].id)},
    )
    assert bad.status_code == 422
    assert any(item["field"] == "latitude" for item in bad.get_json()["error"]["details"])

    # jurisdiction in another active list works, non-existent fails
    bad_j = client.post(
        "/api/v1/reports", headers=citizen,
        json={"description": "Bad jurisdiction", "latitude": 10.0, "longitude": 76.0,
              "jurisdiction_id": "00000000-0000-0000-0000-000000000000"},
    )
    assert bad_j.status_code == 422

    # a report linked to a ticket cannot be withdrawn by the citizen
    withdrawn = client.post(f"/api/v1/reports/{report['id']}/withdraw", headers=citizen)
    assert withdrawn.status_code == 409

    # linked reports cannot be linked to a second ticket
    authority = auth_headers(client, "authority.a@example.com")
    link = client.post(
        "/api/v1/tickets", headers=authority,
        json={"title": "Link linked report", "report_ids": [report["id"]]},
    )
    assert link.status_code == 409


def test_client_uuid_makes_report_creation_idempotent(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    payload = {
        "description": "Idempotent submission test near the bus stop.",
        "latitude": 12.9716,
        "longitude": 77.5946,
        "jurisdiction_id": str(world["jurisdiction_a"].id),
        "client_uuid": "offline-submission-0001",
    }
    first = client.post("/api/v1/reports", headers=citizen, json=payload)
    second = client.post("/api/v1/reports", headers=citizen, json=payload)
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.get_json()["data"]["id"] == second.get_json()["data"]["id"]


def test_report_image_upload_and_validation(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    report = _report(client, citizen, world["jurisdiction_a"].id)

    uploaded = client.post(
        f"/api/v1/reports/{report['id']}/images", headers=citizen,
        data={"file": (io.BytesIO(PNG_BYTES), "evidence.png")},
    )
    assert uploaded.status_code == 201, uploaded.get_json()
    images = uploaded.get_json()["data"]["images"]
    assert len(images) == 1
    assert images[0]["is_primary"] is True
    assert images[0]["mime_type"] == "image/png"
    assert images[0]["storage_provider"] == "local"
    assert images[0]["url"].startswith("/api/v1/files/reports/")
    assert len(images[0]["checksum_sha256"]) == 64

    # the stored file is served by the dev file endpoint
    served = client.get(images[0]["url"])
    assert served.status_code == 200
    assert served.data == PNG_BYTES

    # a text file disguised as an image is rejected
    rejected = client.post(
        f"/api/v1/reports/{report['id']}/images", headers=citizen,
        data={"file": (io.BytesIO(b"definitely not an image"), "hack.png")},
    )
    assert rejected.status_code == 422


def test_ticket_aggregates_multiple_reports_and_keeps_report_identity(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    citizen2 = auth_headers(client, "citizen2@example.com")
    authority = auth_headers(client, "authority.a@example.com")

    report1 = _report(client, citizen, world["jurisdiction_a"].id, severity_claim="high")
    # Same damage category, a few metres away: this report merges into the first ticket.
    report2 = _report(
        client, citizen2, world["jurisdiction_a"].id, severity_claim="critical", damage_type="D40",
        latitude=12.97165, longitude=77.59465,
    )

    assert report1["ticket"] is not None
    assert report2["ticket"] is not None
    assert report2["ticket"]["id"] == report1["ticket"]["id"]
    ticket_id = report1["ticket"]["id"]
    ticket = client.get(f"/api/v1/tickets/{ticket_id}", headers=authority).get_json()["data"]
    assert ticket["ticket_number"].startswith("TKT-")
    assert ticket["status"] == "open"
    assert ticket["report_count"] == 2
    assert ticket["jurisdiction_id"] == str(world["jurisdiction_a"].id)
    assert ticket["priority_score"] is not None
    assert ticket["priority"] in {"low", "medium", "high", "critical"}
    assert ticket["damage_type"] == "D40"
    assert len(ticket["reports"]) == 2
    assert ticket["reports"][0]["is_primary"] is True
    assert {r["reporter"]["email"] for r in ticket["reports"]} == {"citizen@example.com", "citizen2@example.com"}
    assert len(ticket["status_history"]) == 2
    assert ticket["status_history"][0]["to_status"] == "open"
    assert any(entry["details"].get("priority_score") == ticket["priority_score"] for entry in ticket["status_history"])

    # every report still exists on its own, now linked to the ticket
    for report, headers in ((report1, citizen), (report2, citizen2)):
        fetched = client.get(f"/api/v1/reports/{report['id']}", headers=headers).get_json()["data"]
        assert fetched["status"] == "linked_to_ticket"
        assert fetched["ticket"]["id"] == ticket["id"]
        assert fetched["reporter"]["email"] == report["reporter"]["email"]

    # both citizens received a notification
    for headers in (citizen, citizen2):
        notes = client.get("/api/v1/notifications", headers=headers).get_json()["data"]
        assert any(note["entity_id"] == ticket["id"] for note in notes)

    # a report can only be linked once
    again = client.post(
        "/api/v1/tickets", headers=authority,
        json={"title": "Duplicate link", "report_ids": [report1["id"]]},
    )
    assert again.status_code == 409

    # linked reports cannot be withdrawn or rejected individually
    withdraw = client.post(f"/api/v1/reports/{report1['id']}/withdraw", headers=citizen)
    assert withdraw.status_code == 409
    review = client.patch(
        f"/api/v1/reports/{report1['id']}/status", headers=authority, json={"status": "rejected"}
    )
    assert review.status_code == 409


def test_ticket_creation_validations(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    authority_a = auth_headers(client, "authority.a@example.com")
    authority_b = auth_headers(client, "authority.b@example.com")

    report_a = _report(client, citizen, world["jurisdiction_a"].id)
    report_b = _report(client, citizen, world["jurisdiction_b"].id)

    # reports from another jurisdiction are rejected
    cross = client.post(
        "/api/v1/tickets", headers=authority_a,
        json={"title": "Cross report ticket", "report_ids": [report_b["id"]]},
    )
    assert cross.status_code == 422

    # missing location and reports is rejected
    no_location = client.post("/api/v1/tickets", headers=authority_a, json={"title": "No location"})
    assert no_location.status_code == 422

    # admin must pass a jurisdiction
    admin = auth_headers(client, "admin@example.com")
    admin_missing = client.post("/api/v1/tickets", headers=admin, json={"title": "Admin ticket without jurisdiction"})
    assert admin_missing.status_code == 422

    # authority can create a manual ticket with coordinates (no linked reports)
    ok = _ticket(client, authority_a, None, latitude=12.9716, longitude=77.5946)
    assert ok["report_count"] == 0


def test_scoring_prefers_damage_and_severity(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    authority = auth_headers(client, "authority.a@example.com")

    low_report = _report(
        client, citizen, world["jurisdiction_a"].id, damage_type="D00", severity_claim="low"
    )
    high_report = _report(
        client, citizen, world["jurisdiction_a"].id, damage_type="D40", severity_claim="critical",
        latitude=12.9800, longitude=77.6000,
    )
    low_ticket = client.get(f"/api/v1/tickets/{low_report['ticket']['id']}", headers=authority).get_json()["data"]
    high_ticket = client.get(f"/api/v1/tickets/{high_report['ticket']['id']}", headers=authority).get_json()["data"]

    assert high_ticket["priority_score"] > low_ticket["priority_score"]
    assert high_ticket["damage_type"] == "D40"
    assert low_ticket["damage_type"] == "D00"


def test_ticket_status_workflow_and_assignment(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    authority = auth_headers(client, "authority.a@example.com")
    report = _report(client, citizen, world["jurisdiction_a"].id)
    ticket = client.get(f"/api/v1/tickets/{report['ticket']['id']}", headers=authority).get_json()["data"]
    assert ticket["priority"] in {"low", "medium", "high", "critical"}

    # assigning to a citizen is rejected
    bad_assignee = client.post(
        f"/api/v1/tickets/{ticket['id']}/assignments", headers=authority,
        json={"assignee_id": str(world["citizen"].id)},
    )
    assert bad_assignee.status_code == 422

    # assigning to an authority from another jurisdiction is rejected
    cross_assignee = client.post(
        f"/api/v1/tickets/{ticket['id']}/assignments", headers=authority,
        json={"assignee_id": str(world["authority_b"].id)},
    )
    assert cross_assignee.status_code == 422

    # open -> resolved is not an allowed transition
    invalid = client.post(f"/api/v1/tickets/{ticket['id']}/status", headers=authority, json={"status": "resolved"})
    assert invalid.status_code == 422

    assigned = client.post(
        f"/api/v1/tickets/{ticket['id']}/assignments", headers=authority,
        json={"assignee_id": str(world["authority_a"].id), "notes": "Please inspect today."},
    )
    assert assigned.status_code == 201, assigned.get_json()
    assigned_data = assigned.get_json()["data"]
    assert assigned_data["status"] == "assigned"
    assert assigned_data["assignee"]["email"] == "authority.a@example.com"

    # a second active assignment is rejected
    duplicate = client.post(
        f"/api/v1/tickets/{ticket['id']}/assignments", headers=authority,
        json={"assignee_id": str(world["authority_a"].id)},
    )
    assert duplicate.status_code == 409

    # the assignee accepts: ticket moves to in_progress
    assignment_id = assigned_data["assignments"][0]["id"]
    accepted = client.patch(
        f"/api/v1/tickets/{ticket['id']}/assignments/{assignment_id}", headers=authority,
        json={"status": "accepted"},
    )
    assert accepted.status_code == 200
    accepted_data = accepted.get_json()["data"]
    assert accepted_data["status"] == "in_progress"
    assert accepted_data["assignments"][0]["status"] == "accepted"

    # a citizen cannot accept an assignment
    citizen_attempt = client.patch(
        f"/api/v1/tickets/{ticket['id']}/assignments/{assignment_id}", headers=citizen,
        json={"status": "completed"},
    )
    assert citizen_attempt.status_code == 403

    # evidence upload
    evidence = client.post(
        f"/api/v1/tickets/{ticket['id']}/evidence", headers=authority,
        data={"file": (io.BytesIO(PNG_BYTES), "after.png"), "evidence_type": "completion", "note": "Pothole filled."},
    )
    assert evidence.status_code == 201, evidence.get_json()
    assert evidence.get_json()["data"]["url"].startswith("/api/v1/files/tickets/")

    # resolve: report and assignment follow
    resolved = client.post(
        f"/api/v1/tickets/{ticket['id']}/status", headers=authority,
        json={"status": "resolved", "reason": "Repair completed and verified."},
    )
    assert resolved.status_code == 200, resolved.get_json()
    resolved_data = resolved.get_json()["data"]
    assert resolved_data["status"] == "resolved"
    assert resolved_data["resolved_at"] is not None
    assert resolved_data["assignments"][0]["status"] == "completed"
    assert resolved_data["reports"][0]["status"] == "resolved"
    assert len(resolved_data["status_history"]) >= 4

    report_after = client.get(f"/api/v1/reports/{report['id']}", headers=citizen).get_json()["data"]
    assert report_after["status"] == "resolved"
    assert report_after["ticket"]["status"] == "resolved"

    # closed tickets cannot be assigned
    closed = client.post(f"/api/v1/tickets/{ticket['id']}/status", headers=authority, json={"status": "closed"})
    assert closed.status_code == 200
    terminal = client.post(
        f"/api/v1/tickets/{ticket['id']}/assignments", headers=authority,
        json={"assignee_id": str(world["authority_a"].id)},
    )
    assert terminal.status_code == 422


def test_ticket_update_recalculates_priority(client, world):
    authority = auth_headers(client, "authority.a@example.com")
    ticket = _ticket(client, authority, world["jurisdiction_a"].id, damage_type="D00", verified_severity="low")
    original_score = ticket["priority_score"]

    updated = client.patch(
        f"/api/v1/tickets/{ticket['id']}", headers=authority,
        json={"damage_type": "D40", "verified_severity": "critical"},
    )
    assert updated.status_code == 200
    data = updated.get_json()["data"]
    assert data["damage_type"] == "D40"
    assert data["verified_severity"] == "critical"
    assert data["priority_score"] > original_score


def test_dashboards_return_role_data(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    authority = auth_headers(client, "authority.a@example.com")
    admin = auth_headers(client, "admin@example.com")

    report = _report(client, citizen, world["jurisdiction_a"].id)
    ticket = client.get(f"/api/v1/tickets/{report['ticket']['id']}", headers=authority).get_json()["data"]

    citizen_dash = client.get("/api/v1/dashboard/citizen", headers=citizen)
    assert citizen_dash.status_code == 200
    cd = citizen_dash.get_json()["data"]
    assert cd["summary"]["total_reports"] == 1
    assert cd["summary"]["linked_tickets"] == 1
    assert cd["recent_reports"][0]["id"] == report["id"]

    authority_dash = client.get("/api/v1/dashboard/authority", headers=authority)
    assert authority_dash.status_code == 200
    ad = authority_dash.get_json()["data"]
    assert ad["summary"]["total_tickets"] == 1
    assert ad["summary"]["open_tickets"] == 1
    assert ad["tickets_by_status"]["open"] == 1
    assert ad["recent_tickets"][0]["id"] == ticket["id"]
    assert len(ad["map_points"]) == 1
    assert ad["map_points"][0]["location"]["latitude"] == 12.9716

    admin_dash = client.get("/api/v1/dashboard/admin", headers=admin)
    assert admin_dash.status_code == 200
    summary = admin_dash.get_json()["data"]["summary"]
    assert summary["total_users"] >= 8
    assert summary["total_tickets"] == 1
    assert summary["total_reports"] == 1
    assert summary["total_jurisdictions"] == 2


def test_scoring_configuration_admin_endpoints(client, world):
    admin = auth_headers(client, "admin@example.com")
    meta = client.get("/api/v1/scoring/meta", headers=admin)
    assert meta.status_code == 200
    assert "damage_severity" in meta.get_json()["data"]["factor_keys"]

    active = client.get("/api/v1/scoring/configurations/active", headers=admin)
    assert active.status_code == 200
    config = active.get_json()["data"]
    assert config["is_active"] is True
    assert len(config["factors"]) == 6
    assert config["settings"]["spatial_matching_radius_m"] == 25

    # Weight changes that break the 100% total are rejected.
    damage_factor = next(f for f in config["factors"] if f["factor_key"] == "damage_severity")
    invalid = client.patch(
        f"/api/v1/scoring/factors/{damage_factor['id']}", headers=admin, json={"weight": 0.5}
    )
    assert invalid.status_code == 422

    # Updating a factor creates a NEW version; the old version is kept unchanged.
    threshold_factor = next(f for f in config["factors"] if f["factor_key"] == "priority_thresholds")
    updated = client.patch(
        f"/api/v1/scoring/factors/{threshold_factor['id']}", headers=admin,
        json={"parameters": {"critical": 80, "high": 55, "medium": 35}},
    )
    assert updated.status_code == 200
    assert updated.get_json()["data"]["parameters"]["critical"] == 80
    old_version = client.get(f"/api/v1/scoring/configurations/{config['id']}", headers=admin).get_json()["data"]
    assert old_version["version"] == 1
    old_threshold = next(f for f in old_version["factors"] if f["factor_key"] == "priority_thresholds")
    assert old_threshold["parameters"]["critical"] == 75

    new_config = client.post(
        "/api/v1/scoring/configurations", headers=admin,
        json={"name": "Default severity model", "description": "Tuned weights", "activate": True},
    )
    assert new_config.status_code == 201, new_config.get_json()
    created = new_config.get_json()["data"]
    assert created["version"] == 3
    assert created["is_active"] is True

    configurations = client.get("/api/v1/scoring/configurations", headers=admin).get_json()["data"]
    active_ones = [item for item in configurations if item["is_active"]]
    assert len(active_ones) == 1
    assert active_ones[0]["id"] == created["id"]

    reactivate = client.post(f"/api/v1/scoring/configurations/{config['id']}/activate", headers=admin)
    assert reactivate.status_code == 200
    assert reactivate.get_json()["data"]["is_active"] is True


def test_jurisdiction_and_road_segment_management(client, world):
    admin = auth_headers(client, "admin@example.com")
    authority = auth_headers(client, "authority.a@example.com")

    created = client.post(
        "/api/v1/jurisdictions", headers=admin,
        json={"name": "East Ward", "code": "east", "center_latitude": 12.98, "center_longitude": 77.60},
    )
    assert created.status_code == 201, created.get_json()
    jurisdiction = created.get_json()["data"]
    assert jurisdiction["code"] == "EAST"
    assert jurisdiction["center"] == {"latitude": 12.98, "longitude": 77.6}

    duplicate = client.post("/api/v1/jurisdictions", headers=admin, json={"name": "Other", "code": "EAST"})
    assert duplicate.status_code == 409

    segment = client.post(
        "/api/v1/road-segments", headers=authority,
        json={"name": "Main Road", "road_code": "MR-1", "road_class": "arterial", "length_m": 1200},
    )
    assert segment.status_code == 201, segment.get_json()
    segment_data = segment.get_json()["data"]
    assert segment_data["jurisdiction_id"] == str(world["jurisdiction_a"].id)

    listing = client.get("/api/v1/road-segments", headers=authority)
    assert listing.status_code == 200
    assert [item["id"] for item in listing.get_json()["data"]] == [segment_data["id"]]

    # a segment in use by tickets blocks jurisdiction deletion
    client.patch(
        f"/api/v1/tickets/{_ticket(client, authority, None, road_segment_id=segment_data['id'])['id']}",
        headers=admin, json={"title": "Ticket with segment"},
    )
    cannot_delete = client.delete(f"/api/v1/jurisdictions/{world['jurisdiction_a'].id}", headers=admin)
    assert cannot_delete.status_code == 409

    public = client.get("/api/v1/jurisdictions/public")
    assert public.status_code == 200
    assert all("name" in item for item in public.get_json()["data"])
