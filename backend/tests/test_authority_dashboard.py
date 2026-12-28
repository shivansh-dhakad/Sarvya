"""Authority dashboard: overview, map, queue, investigation, teams and realtime events."""
from __future__ import annotations

import io
import uuid
from datetime import timedelta

from app.extensions import db
from app.models import AuditLog, DamageTicket, Notification, utcnow
from app.services import realtime_service
from tests.conftest import auth_headers

PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


def _ticket(client, headers, jurisdiction_id, **overrides):
    payload = {
        "title": "Repair pothole on Main Road",
        "description": "Authority created ticket.",
        "damage_type": "D40",
        "latitude": 12.9716,
        "longitude": 77.5946,
        **overrides,
    }
    if jurisdiction_id is not None:
        payload["jurisdiction_id"] = str(jurisdiction_id)
    response = client.post("/api/v1/tickets", headers=headers, json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


def _report(client, headers, jurisdiction_id, *, latitude=12.9716, longitude=77.5946, damage_type="D40",
            severity_claim="high", image: bool = False):
    data = {
        "description": "Deep pothole in the middle of the road.",
        "damage_type": damage_type,
        "severity_claim": severity_claim,
        "latitude": str(latitude),
        "longitude": str(longitude),
        "jurisdiction_id": str(jurisdiction_id),
    }
    if image:
        data["images"] = (io.BytesIO(PNG_BYTES), "evidence.png")
        response = client.post("/api/v1/reports", headers=headers, data=data, content_type="multipart/form-data")
    else:
        payload = {**data, "latitude": latitude, "longitude": longitude}
        response = client.post("/api/v1/reports", headers=headers, json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


def _set_old(ticket_id, days: int = 10):
    ticket = db.session.get(DamageTicket, uuid.UUID(str(ticket_id)))
    old = utcnow() - timedelta(days=days)
    ticket.created_at = old
    ticket.first_reported_at = old
    db.session.commit()


def test_authority_dashboard_role_and_jurisdiction_restrictions(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    authority_a = auth_headers(client, "authority.a@example.com")
    authority_b = auth_headers(client, "authority.b@example.com")
    ticket_a = _ticket(client, authority_a, world["jurisdiction_a"].id)
    ticket_b = _ticket(client, authority_b, world["jurisdiction_b"].id)

    # Citizens cannot use authority tools.
    for method, path in (
        ("get", "/api/v1/dashboard/authority/map"),
        ("get", "/api/v1/teams"),
        ("get", "/api/v1/events/authority/recent"),
        ("post", f"/api/v1/tickets/{ticket_a['id']}/escalate"),
        ("get", f"/api/v1/tickets/{ticket_a['id']}/investigation"),
    ):
        response = getattr(client, method)(path, headers=citizen, json={"reason": "test"})
        assert response.status_code == 403

    # Authority B cannot touch Authority A's ticket or ward.
    assert client.get(f"/api/v1/tickets/{ticket_a['id']}/investigation", headers=authority_b).status_code == 403
    assert client.post(
        f"/api/v1/tickets/{ticket_a['id']}/escalate", headers=authority_b, json={"reason": "Not allowed"}
    ).status_code == 403
    assert client.get(
        f"/api/v1/dashboard/authority/map?ward={world['jurisdiction_a'].id}", headers=authority_b
    ).status_code == 403
    assert client.post(
        "/api/v1/teams", headers=authority_b,
        json={"name": "Wrong ward team", "jurisdiction_id": str(world["jurisdiction_a"].id),
              "lead_user_id": str(world["authority_a"].id)},
    ).status_code == 403

    # Team lead must be in the same jurisdiction.
    bad_team = client.post(
        "/api/v1/teams", headers=authority_a,
        json={"name": "Cross ward team", "lead_user_id": str(world["authority_b"].id)},
    )
    assert bad_team.status_code == 422
    assert client.get(f"/api/v1/tickets/{ticket_b['id']}", headers=authority_a).status_code == 403


def test_dashboard_overview_metrics_and_charts_come_from_database(client, world):
    authority = auth_headers(client, "authority.a@example.com")
    critical = _ticket(client, authority, world["jurisdiction_a"].id, priority="critical", damage_type="D40")
    high = _ticket(client, authority, world["jurisdiction_a"].id, priority="high", damage_type="D20")
    low = _ticket(client, authority, world["jurisdiction_a"].id, priority="low", damage_type="D00")
    completed = _ticket(client, authority, world["jurisdiction_a"].id, priority="medium", damage_type="D40")
    _ticket(client, auth_headers(client, "authority.b@example.com"), world["jurisdiction_b"].id, priority="critical")
    _set_old(critical["id"], days=10)

    # Move one ticket to in progress and one to resolved.
    assert client.post(f"/api/v1/tickets/{high['id']}/status", headers=authority, json={"status": "triaged"}).status_code == 200
    assert client.post(f"/api/v1/tickets/{high['id']}/status", headers=authority, json={"status": "in_progress"}).status_code == 200
    assert client.post(f"/api/v1/tickets/{completed['id']}/status", headers=authority, json={"status": "triaged"}).status_code == 200
    assert client.post(f"/api/v1/tickets/{completed['id']}/status", headers=authority, json={"status": "in_progress"}).status_code == 200
    assert client.post(f"/api/v1/tickets/{completed['id']}/status", headers=authority, json={"status": "resolved"}).status_code == 200

    response = client.get("/api/v1/dashboard/authority", headers=authority)
    assert response.status_code == 200
    data = response.get_json()["data"]
    summary = data["summary"]
    assert summary["total_active_tickets"] == 3  # critical, high, low (completed is resolved)
    assert summary["critical_tickets"] == 1
    assert summary["high_priority_tickets"] == 1
    assert summary["pending_verification"] == 2  # critical + low are still open
    assert summary["repairs_in_progress"] == 1
    assert summary["completed_repairs"] == 1
    assert summary["overdue_tickets"] == 1
    assert summary["awaiting_assignment"] == 3

    assert data["tickets_by_damage_category"]["D40"] == 2
    assert data["tickets_by_damage_category"]["D20"] == 1
    assert data["tickets_by_priority"]["critical"] == 1
    assert len(data["repair_completion_trends"]) == 6
    assert sum(item["completed"] for item in data["repair_completion_trends"]) == 1
    assert data["resolution_duration"]["sample_size"] == 1
    assert data["resolution_duration"]["average_days"] is not None
    assert data["resolution_duration"]["by_damage_type"][0]["damage_type"] == "D40"
    assert data["ward_wise_damage"][0]["ward_id"] == str(world["jurisdiction_a"].id)
    assert data["ward_wise_damage"][0]["total"] == 4
    assert all(point["jurisdiction_id"] is None if "jurisdiction_id" in point else True for point in data["map_points"])
    assert len(data["map_points"]) == 4

    # Another jurisdiction only sees its own data.
    other = client.get("/api/v1/dashboard/authority", headers=auth_headers(client, "authority.b@example.com"))
    assert other.get_json()["data"]["summary"]["total_active_tickets"] == 1
    assert other.get_json()["data"]["summary"]["critical_tickets"] == 1


def test_priority_queue_sorting_filters_and_pagination(client, world):
    authority = auth_headers(client, "authority.a@example.com")
    low = _ticket(client, authority, world["jurisdiction_a"].id, priority="low", damage_type="D00")
    critical = _ticket(client, authority, world["jurisdiction_a"].id, priority="critical", damage_type="D40")
    high = _ticket(client, authority, world["jurisdiction_a"].id, priority="high", damage_type="D20")

    default = client.get("/api/v1/tickets", headers=authority).get_json()["data"]
    assert [item["id"] for item in default] == [critical["id"], high["id"], low["id"]]
    # New queue columns are present.
    assert default[0]["pending_duration_hours"] is not None
    assert default[0]["unique_reporter_count"] == 0
    assert default[0]["team"] is None

    by_category = client.get("/api/v1/tickets?damage_type=D20", headers=authority).get_json()["data"]
    assert [item["id"] for item in by_category] == [high["id"]]
    by_priority = client.get("/api/v1/tickets?priority=critical", headers=authority).get_json()["data"]
    assert [item["id"] for item in by_priority] == [critical["id"]]

    # Ascending priority order puts low first.
    ascending = client.get("/api/v1/tickets?sort=priority&order=asc", headers=authority).get_json()["data"]
    assert [item["id"] for item in ascending] == [low["id"], high["id"], critical["id"]]

    paged = client.get("/api/v1/tickets?per_page=2&page=2", headers=authority)
    body = paged.get_json()
    assert len(body["data"]) == 1
    assert body["meta"]["pagination"]["pages"] == 2
    assert body["meta"]["pagination"]["total"] == 3

    future = client.get("/api/v1/tickets?date_from=2099-01-01", headers=authority).get_json()["data"]
    assert future == []
    assert client.get("/api/v1/tickets?sort=nope", headers=authority).status_code == 422


def test_map_filters_layers_and_hotspot_tickets(client, world):
    authority = auth_headers(client, "authority.a@example.com")
    critical = _ticket(client, authority, world["jurisdiction_a"].id, priority="critical", damage_type="D40",
                       latitude=12.9716, longitude=77.5946)
    low = _ticket(client, authority, world["jurisdiction_a"].id, priority="low", damage_type="D00",
                  latitude=12.9800, longitude=77.6000)
    _ticket(client, auth_headers(client, "authority.b@example.com"), world["jurisdiction_b"].id, priority="critical")

    segment = client.post(
        "/api/v1/road-segments", headers=authority,
        json={
            "jurisdiction_id": str(world["jurisdiction_a"].id),
            "name": "Main Road",
            "road_code": "MAIN-1",
            "geometry": {"type": "LineString", "coordinates": [[77.59, 12.97], [77.60, 12.98]]},
        },
    )
    assert segment.status_code == 201, segment.get_json()
    hotspot = client.post(
        "/api/v1/hotspots", headers=authority,
        json={"name": "Market junction hotspot", "latitude": 12.9717, "longitude": 77.5947, "radius_m": 80,
              "status": "active"},
    )
    assert hotspot.status_code == 201, hotspot.get_json()
    hotspot_id = hotspot.get_json()["data"]["id"]

    full = client.get("/api/v1/dashboard/authority/map", headers=authority).get_json()["data"]
    assert {item["id"] for item in full["tickets"]} == {critical["id"], low["id"]}
    assert len(full["road_segments"]) == 1
    assert len(full["jurisdictions"]) == 1
    assert len(full["hotspots"]) == 1

    by_priority = client.get("/api/v1/dashboard/authority/map?priority=critical", headers=authority).get_json()["data"]
    assert [item["id"] for item in by_priority["tickets"]] == [critical["id"]]
    by_damage = client.get("/api/v1/dashboard/authority/map?damage_type=D00", headers=authority).get_json()["data"]
    assert [item["id"] for item in by_damage["tickets"]] == [low["id"]]
    by_status = client.get("/api/v1/dashboard/authority/map?status=resolved", headers=authority).get_json()["data"]
    assert by_status["tickets"] == []
    by_date = client.get("/api/v1/dashboard/authority/map?date_from=2099-01-01", headers=authority).get_json()["data"]
    assert by_date["tickets"] == []
    no_hotspot = client.get("/api/v1/dashboard/authority/map?hotspot_status=resolved", headers=authority).get_json()["data"]
    assert no_hotspot["hotspots"] == []
    active_hotspot = client.get("/api/v1/dashboard/authority/map?hotspot_status=active", headers=authority).get_json()["data"]
    assert len(active_hotspot["hotspots"]) == 1

    inside = client.get(f"/api/v1/hotspots/{hotspot_id}/tickets", headers=authority)
    assert inside.status_code == 200
    assert [item["id"] for item in inside.get_json()["data"]] == [critical["id"]]
    assert client.get(
        f"/api/v1/hotspots/{hotspot_id}/tickets", headers=auth_headers(client, "authority.b@example.com")
    ).status_code == 403


def test_teams_assignment_history_and_reassign_reason(client, world):
    authority = auth_headers(client, "authority.a@example.com")
    other_authority = auth_headers(client, "authority.b@example.com")
    ticket = _ticket(client, authority, world["jurisdiction_a"].id)

    created = client.post(
        "/api/v1/teams", headers=authority,
        json={
            "name": "North Ward Road Crew",
            "lead_user_id": str(world["authority_a"].id),
            "contact_name": "Crew Lead",
            "contact_phone": "+91 98765 43210",
            "contact_email": "crew@north.example.com",
            "specializations": ["pothole", "asphalt"],
        },
    )
    assert created.status_code == 201, created.get_json()
    team = created.get_json()["data"]
    assert team["contact_email"] == "crew@north.example.com"
    assert team["jurisdiction_id"] == str(world["jurisdiction_a"].id)

    # Other jurisdiction cannot see the team and cannot assign it.
    assert client.get("/api/v1/teams", headers=other_authority).get_json()["data"] == []
    foreign_team = client.post(
        "/api/v1/teams", headers=other_authority,
        json={"name": "South Crew", "lead_user_id": str(world["authority_b"].id)},
    )
    assert foreign_team.status_code == 201
    foreign_ticket = _ticket(client, other_authority, world["jurisdiction_b"].id)
    cross_assign = client.post(
        f"/api/v1/tickets/{foreign_ticket['id']}/assignments", headers=other_authority,
        json={"team_id": team["id"]},
    )
    assert cross_assign.status_code == 422

    assigned = client.post(
        f"/api/v1/tickets/{ticket['id']}/assignments", headers=authority,
        json={"team_id": team["id"], "expected_completion_date": "2027-01-15", "notes": "Inspect before repair."},
    )
    assert assigned.status_code == 201, assigned.get_json()
    data = assigned.get_json()["data"]
    assert data["status"] == "assigned"
    active = data["assignments"][0]
    assert active["team_id"] == team["id"]
    assert active["team"]["name"] == "North Ward Road Crew"
    assert active["team"]["contact_phone"] == "+91 98765 43210"
    assert active["expected_completion_at"].startswith("2027-01-15")
    assert active["assigned_at"] is not None

    # Reassign without a reason is rejected and leaves the assignment intact.
    no_reason = client.post(
        f"/api/v1/tickets/{ticket['id']}/assignments", headers=authority,
        json={"assignee_id": str(world["authority_a"].id)},
    )
    assert no_reason.status_code == 409

    reassigned = client.post(
        f"/api/v1/tickets/{ticket['id']}/assignments", headers=authority,
        json={"assignee_id": str(world["authority_a"].id), "reason": "Crew is on emergency leave."},
    )
    assert reassigned.status_code == 201, reassigned.get_json()
    reassigned_data = reassigned.get_json()["data"]
    assert len(reassigned_data["assignments"]) == 2
    old, new = reassigned_data["assignments"]
    assert old["status"] == "cancelled"
    assert old["reason"] == "Crew is on emergency leave."
    assert new["status"] == "assigned"
    assert reassigned_data["assignee"]["id"] == str(world["authority_a"].id)
    assert any("reassigned" in item["reason"].lower() for item in reassigned_data["status_history"])
    upper = reassigned_data["audit_history"]
    assert any(entry["action"] == "ticket.reassign" and entry["details"]["reason"] == "Crew is on emergency leave." for entry in upper)


def test_ticket_updates_escalation_notes_and_audit_history(client, world):
    authority = auth_headers(client, "authority.a@example.com")
    ticket = _ticket(client, authority, world["jurisdiction_a"].id, damage_type="D40", priority="low")

    updated = client.patch(
        f"/api/v1/tickets/{ticket['id']}", headers=authority,
        json={"damage_type": "D20", "verified_severity": "high"},
    )
    assert updated.status_code == 200, updated.get_json()
    updated_data = updated.get_json()["data"]
    assert updated_data["damage_type"] == "D20"
    assert updated_data["verified_severity"] == "high"
    assert updated_data["severity_score"] is not None

    escalated = client.post(
        f"/api/v1/tickets/{ticket['id']}/escalate", headers=authority, json={"reason": "Near school entrance"}
    )
    assert escalated.status_code == 200, escalated.get_json()
    escalated_data = escalated.get_json()["data"]
    assert escalated_data["priority"] == "critical"
    assert escalated_data["verified_severity"] == "critical"

    finding = client.post(
        f"/api/v1/tickets/{ticket['id']}/investigation/notes", headers=authority,
        json={"note_type": "finding", "body": "Crack extends under the bus stop."},
    )
    assert finding.status_code == 201, finding.get_json()
    inspection = client.post(
        f"/api/v1/tickets/{ticket['id']}/investigation/notes", headers=authority,
        json={"note_type": "inspection_request", "body": "Send a surveyor with measuring rod."},
    )
    assert inspection.status_code == 201, inspection.get_json()

    detail = client.get(f"/api/v1/tickets/{ticket['id']}", headers=authority).get_json()["data"]
    actions = [entry["action"] for entry in detail["audit_history"]]
    assert "ticket.update" in actions
    assert "ticket.escalate" in actions
    assert "ticket.investigation_note" in actions
    assert "ticket.inspection_requested" in actions
    update_audit = next(entry for entry in detail["audit_history"] if entry["action"] == "ticket.update")
    assert update_audit["details"]["changes"]["damage_type"] == {"from": "D40", "to": "D20"}
    assert len(detail["investigation_notes"]) == 2
    assert any("escalated" in (entry["reason"] or "").lower() for entry in detail["status_history"])
    assert detail["hotspots"] == []


def test_investigation_duplicate_flags_are_advisory_and_report_review_is_audited(client, world):
    authority = auth_headers(client, "authority.a@example.com")
    citizen = auth_headers(client, "citizen@example.com")
    citizen2 = auth_headers(client, "citizen2@example.com")
    # Two citizens submit the same image at the same place. They merge into one ticket.
    first = _report(client, citizen, world["jurisdiction_a"].id, image=True)
    second = _report(client, citizen2, world["jurisdiction_a"].id, image=True)
    ticket_id = first["ticket"]["id"]
    assert second["ticket"]["id"] == ticket_id

    investigation = client.get(f"/api/v1/tickets/{ticket_id}/investigation", headers=authority)
    assert investigation.status_code == 200
    data = investigation.get_json()["data"]
    assert len(data["reports"]) == 2
    assert data["duplicate_policy"].startswith("Duplicate signals are advisory only")
    assert len(data["suspect_duplicates"]) == 2
    assert all(report["duplicate_suspicion"] for report in data["reports"])
    assert all("prediction" in report for report in data["reports"])
    assert all(report["images"] and report["images"][0]["url"] for report in data["reports"])
    # High image similarity MUST NOT reject reports automatically.
    assert all(report["status"] == "linked_to_ticket" for report in data["reports"])
    db.session.expire_all()
    links = db.session.scalars(
        db.select(DamageTicket).where(DamageTicket.id == uuid.UUID(ticket_id))
    ).first().report_links
    assert len(links) == 2

    # Approval is recorded with reason and audit history.
    approved = client.post(
        f"/api/v1/tickets/{ticket_id}/reports/{first['id']}/review", headers=authority,
        json={"decision": "approve", "reason": "Photo and GPS match the ticket."},
    )
    assert approved.status_code == 200, approved.get_json()
    # Rejecting requires a reason.
    no_reason = client.post(
        f"/api/v1/tickets/{ticket_id}/reports/{second['id']}/review", headers=authority,
        json={"decision": "reject"},
    )
    assert no_reason.status_code == 422
    rejected = client.post(
        f"/api/v1/tickets/{ticket_id}/reports/{second['id']}/review", headers=authority,
        json={"decision": "reject", "reason": "Duplicate of the first report from the same spot."},
    )
    assert rejected.status_code == 200, rejected.get_json()
    rejected_data = rejected.get_json()["data"]
    assert [report["id"] for report in rejected_data["reports"]] == [first["id"]]
    assert rejected_data["ticket"]["report_count"] == 1
    assert rejected_data["ticket"]["unique_reporter_count"] == 1

    db.session.expire_all()
    actions = {row.action for row in db.session.scalars(db.select(AuditLog)).all()}
    assert "report.approved" in actions
    assert "report.rejected" in actions
    citizen_report = client.get(f"/api/v1/reports/{second['id']}", headers=citizen2).get_json()["data"]
    assert citizen_report["status"] == "rejected"


def test_realtime_events_for_escalation_reopen_overdue_and_jurisdiction_scope(client, world):
    realtime_service.broker.reset()
    authority = auth_headers(client, "authority.a@example.com")
    other_authority = auth_headers(client, "authority.b@example.com")
    ticket = _ticket(client, authority, world["jurisdiction_a"].id, priority="medium")

    escalated = client.post(
        f"/api/v1/tickets/{ticket['id']}/escalate", headers=authority, json={"reason": "Water main burst"}
    )
    assert escalated.status_code == 200
    recent = client.get("/api/v1/events/authority/recent?since=0", headers=authority).get_json()["data"]
    types = [event["type"] for event in recent]
    assert "ticket_escalated" in types
    assert any(event["ticket_id"] == ticket["id"] for event in recent)

    # Other jurisdiction does not receive the event.
    other_recent = client.get("/api/v1/events/authority/recent?since=0", headers=other_authority).get_json()["data"]
    assert other_recent == []

    # Reopening a resolved ticket emits a live event.
    assert client.post(f"/api/v1/tickets/{ticket['id']}/status", headers=authority, json={"status": "triaged"}).status_code == 200
    assert client.post(f"/api/v1/tickets/{ticket['id']}/status", headers=authority, json={"status": "in_progress"}).status_code == 200
    assert client.post(f"/api/v1/tickets/{ticket['id']}/status", headers=authority, json={"status": "resolved"}).status_code == 200
    reopened = client.post(
        f"/api/v1/tickets/{ticket['id']}/status", headers=authority,
        json={"status": "in_progress", "reason": "Citizen reported the pothole came back."},
    )
    assert reopened.status_code == 200, reopened.get_json()
    recent = client.get("/api/v1/events/authority/recent?since=0", headers=authority).get_json()["data"]
    assert "ticket_reopened" in [event["type"] for event in recent]

    # Overdue repair notification is created once per day and emits an event.
    _set_old(ticket["id"], days=10)
    first_list = client.get("/api/v1/notifications", headers=authority)
    assert first_list.status_code == 200
    recent = client.get("/api/v1/events/authority/recent?since=0", headers=authority).get_json()["data"]
    assert "overdue_repair" in [event["type"] for event in recent]
    db.session.expire_all()
    overdue_before = db.session.scalars(
        db.select(Notification).where(
            Notification.user_id == world["authority_a"].id, Notification.event_type == "overdue_repair"
        )
    ).all()
    assert len(overdue_before) == 1
    client.get("/api/v1/notifications", headers=authority)
    db.session.expire_all()
    overdue_after = db.session.scalars(
        db.select(Notification).where(
            Notification.user_id == world["authority_a"].id, Notification.event_type == "overdue_repair"
        )
    ).all()
    assert len(overdue_after) == 1

    # Recent events endpoint supports cursor paging.
    last_seq = max(event["seq"] for event in recent)
    assert client.get(f"/api/v1/events/authority/recent?since={last_seq}", headers=authority).get_json()["data"] == []
