"""Repair verification workflow tests: GPS, duplicates, approval, disputes, timeouts, reopen, road health, analytics."""
from __future__ import annotations

import io
import uuid
from datetime import timedelta

import numpy as np
from PIL import Image
import pytest
from sqlalchemy import select

from app.extensions import db
from app.models import (
    AuditLog,
    DamageTicket,
    Notification,
    RoadHealthSnapshot,
    RoadSegment,
    TicketStatus,
    utcnow,
)
from app.services.inference import engine as engine_module
from app.services import scoring_service
from tests.conftest import auth_headers

LAT = 12.9716
LNG = 77.5946


def _image_bytes(seed: int = 1, size=(420, 340)) -> bytes:
    """Deterministic, textured, good-quality PNG with an independent perceptual hash per seed."""
    rng = np.random.default_rng(seed)
    width, height = size
    arr = rng.integers(30, 225, size=(height, width, 3), dtype=np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(arr).save(buffer, format="PNG")
    return buffer.getvalue()


class StubEngine:
    loaded = True
    model_versions = {"main": "stub-main@1088+tta", "secondary": "stub-secondary@640"}
    ensemble_metadata = {"preset": "final", "strategy": "stub ensemble"}

    def __init__(self, detections=None):
        self.detections = list(detections or [])

    def predict(self, rgb):
        height, width = rgb.shape[:2]
        rows = [
            (cls_id, score, min(x1, width - 1.0), min(y1, height - 1.0), min(x2, float(width)), min(y2, float(height)))
            for cls_id, score, x1, y1, x2, y2 in self.detections
        ]
        return {"detections": rows, "model_versions": self.model_versions, "ensemble_metadata": self.ensemble_metadata}


@pytest.fixture()
def stub_engine():
    stub = StubEngine([])
    engine_module.set_engine(stub)
    yield stub
    engine_module.reset_engine()


def _report(client, headers, jurisdiction_id, *, image_bytes=None, **overrides):
    payload = {
        "description": "Deep pothole in the middle of the road.",
        "damage_type": "D40",
        "severity_claim": "high",
        "latitude": LAT,
        "longitude": LNG,
        "jurisdiction_id": str(jurisdiction_id),
        "address_text": "Main Road",
        **overrides,
    }
    if image_bytes is not None:
        files = [(io.BytesIO(image_bytes), "before.png")]
        data = {key: str(value) for key, value in payload.items()}
        data["images"] = files
        response = client.post("/api/v1/reports", headers=headers, data=data, content_type="multipart/form-data")
    else:
        response = client.post("/api/v1/reports", headers=headers, json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


def _segment(client, headers, **overrides):
    payload = {
        "name": "Verification Road",
        "road_code": f"VR-{uuid.uuid4().hex[:6]}",
        "road_class": "collector",
        "geometry": {"type": "LineString", "coordinates": [[77.5940, 12.9716], [77.5952, 12.9716]]},
        **overrides,
    }
    response = client.post("/api/v1/road-segments", headers=headers, json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


def _to_in_progress(client, authority, ticket_id):
    triage = client.post(f"/api/v1/tickets/{ticket_id}/status", headers=authority, json={"status": "triaged", "reason": "Triage"})
    assert triage.status_code == 200, triage.get_json()
    response = client.post(f"/api/v1/tickets/{ticket_id}/status", headers=authority, json={"status": "in_progress", "reason": "Crew started"})
    assert response.status_code == 200, response.get_json()


def _upload_after(client, headers, ticket_id, *, image_bytes=None, lat=LAT, lng=LNG, accuracy=8.0, **extra):
    data = {
        "file": (io.BytesIO(image_bytes if image_bytes is not None else _image_bytes(99)), "after.png"),
        "latitude": str(lat),
        "longitude": str(lng),
        "gps_accuracy_m": str(accuracy),
        "note": "Pothole filled and compacted.",
        **{key: str(value) for key, value in extra.items()},
    }
    return client.post(f"/api/v1/tickets/{ticket_id}/repair-evidence", headers=headers, data=data, content_type="multipart/form-data")


def _closed_ticket_setup(client, world, stub_engine, *, seed=2):
    authority = auth_headers(client, "authority.a@example.com")
    citizen = auth_headers(client, "citizen@example.com")
    report = _report(client, citizen, world["jurisdiction_a"].id, image_bytes=_image_bytes(seed))
    ticket_id = report["ticket"]["id"]
    _to_in_progress(client, authority, ticket_id)
    uploaded = _upload_after(client, authority, ticket_id, image_bytes=_image_bytes(seed + 100))
    assert uploaded.status_code == 201, uploaded.get_json()
    started = client.post(f"/api/v1/tickets/{ticket_id}/verification/start", headers=authority, json={"reason": "Start review"})
    assert started.status_code == 200, started.get_json()
    approved = client.post(
        f"/api/v1/tickets/{ticket_id}/verification/decision", headers=authority,
        json={"decision": "approve", "reason": "Repair evidence verified"},
    )
    assert approved.status_code == 200, approved.get_json()
    closed = client.post(f"/api/v1/tickets/{ticket_id}/close", headers=authority, json={"reason": "Final closure"})
    assert closed.status_code == 200, closed.get_json()
    return report, ticket_id, authority, citizen


# --------------------------------------------------------------------------- GPS


def test_after_photo_gps_validation_and_accuracy_tolerance(client, world, stub_engine):
    authority = auth_headers(client, "authority.a@example.com")
    citizen = auth_headers(client, "citizen@example.com")
    report = _report(client, citizen, world["jurisdiction_a"].id)
    ticket_id = report["ticket"]["id"]
    _to_in_progress(client, authority, ticket_id)

    # ~111 m away with only 8 m accuracy: far outside the tolerance -> rejected.
    far = _upload_after(client, authority, ticket_id, lat=LAT + 0.001, lng=LNG, accuracy=8.0)
    assert far.status_code == 422
    assert far.get_json()["error"]["code"] == "validation_error"

    # Missing GPS accuracy is rejected.
    missing = client.post(
        f"/api/v1/tickets/{ticket_id}/repair-evidence", headers=authority,
        data={"file": (io.BytesIO(_image_bytes(5)), "after.png"), "latitude": str(LAT), "longitude": str(LNG)},
        content_type="multipart/form-data",
    )
    assert missing.status_code == 422

    # Configured distance tolerance is respected: with a 1 m base radius, ~22 m is too far
    # even after adding 10 m GPS accuracy.
    admin = auth_headers(client, "admin@example.com")
    tight = client.post(
        "/api/v1/scoring/configurations", headers=admin,
        json={"name": "Tight evidence radius", "activate": True, "settings": {"evidence_max_distance_m": 1}},
    )
    assert tight.status_code == 201, tight.get_json()
    too_far = _upload_after(client, authority, ticket_id, lat=LAT + 0.0002, lng=LNG, accuracy=10.0)
    assert too_far.status_code == 422

    # Restore a 30 m base radius: ~22 m is now allowed because base + GPS accuracy covers it.
    restored = client.post(
        "/api/v1/scoring/configurations", headers=admin,
        json={"name": "Default evidence radius", "activate": True, "settings": {"evidence_max_distance_m": 30}},
    )
    assert restored.status_code == 201, restored.get_json()
    within = _upload_after(client, authority, ticket_id, lat=LAT + 0.0002, lng=LNG, accuracy=10.0)
    assert within.status_code == 201, within.get_json()
    data = within.get_json()["data"]
    assert data["location_verified"] is True
    assert data["location_distance_m"] is not None and 15 <= data["location_distance_m"] <= 30
    assert data["gps_accuracy_m"] == 10.0
    assert data["evidence_type"] == "completion"


# --------------------------------------------------------------------------- duplicates and YOLO


def test_duplicate_after_evidence_is_flagged_and_cannot_be_approved(client, world, stub_engine):
    authority = auth_headers(client, "authority.a@example.com")
    citizen = auth_headers(client, "citizen@example.com")
    original = _image_bytes(7)
    report = _report(client, citizen, world["jurisdiction_a"].id, image_bytes=original)
    ticket_id = report["ticket"]["id"]
    _to_in_progress(client, authority, ticket_id)

    # Same exact bytes as the original damage photo -> exact duplicate.
    uploaded = _upload_after(client, authority, ticket_id, image_bytes=original)
    assert uploaded.status_code == 201, uploaded.get_json()
    data = uploaded.get_json()["data"]
    assert data["duplicate_detected"] is True
    assert data["verification_status"] == "failed"
    checks = {item["code"]: item for item in data["verification_checks"]["checks"]}
    assert checks["duplicate_image"]["passed"] is False
    assert checks["duplicate_image"]["exact_match"] is True

    # Approval is refused and the ticket returns to in_progress.
    client.post(f"/api/v1/tickets/{ticket_id}/verification/start", headers=authority, json={"reason": "Start"})
    decision = client.post(
        f"/api/v1/tickets/{ticket_id}/verification/decision", headers=authority,
        json={"decision": "approve", "reason": "Trying duplicate"},
    )
    assert decision.status_code == 409
    ticket = client.get(f"/api/v1/tickets/{ticket_id}", headers=authority).get_json()["data"]
    assert ticket["status"] == "in_progress"


def test_remaining_damage_from_yolo_requires_review_and_missing_prediction_is_not_proof(client, world, stub_engine):
    authority = auth_headers(client, "authority.a@example.com")
    citizen = auth_headers(client, "citizen@example.com")
    report = _report(client, citizen, world["jurisdiction_a"].id, image_bytes=_image_bytes(11))
    ticket_id = report["ticket"]["id"]
    _to_in_progress(client, authority, ticket_id)

    # Model still detects damage in the after photo -> flagged for further review.
    stub_engine.detections = [(3, 0.91, 100.0, 120.0, 300.0, 260.0)]
    uploaded = _upload_after(client, authority, ticket_id, image_bytes=_image_bytes(12))
    assert uploaded.status_code == 201, uploaded.get_json()
    data = uploaded.get_json()["data"]
    assert data["verification_status"] == "failed"
    assert data["yolo_result"]["detected_damage"] is True
    assert data["yolo_result"]["decision"] == "damage_detected"

    # Model unavailable must require manual inspection, never assume success.
    stub_engine.detections = []
    engine_module.reset_engine()
    # Force the engine fetch to fail by pointing weights at a missing file.
    from app.services.inference import engine as engine_mod
    engine_mod._engine = None
    import app.services.inference.engine as eng
    original_get_engine = eng.get_engine
    eng.get_engine = lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("model offline"))
    try:
        second = _upload_after(client, authority, ticket_id, image_bytes=_image_bytes(13))
    finally:
        eng.get_engine = original_get_engine
    assert second.status_code == 201, second.get_json()
    second_data = second.get_json()["data"]
    assert second_data["verification_status"] == "needs_review"
    assert second_data["yolo_result"]["status"] == "unavailable"
    assert second_data["yolo_result"]["requires_manual_review"] is True


# --------------------------------------------------------------------------- reporter feedback and timeout


def test_reporter_feedback_does_not_close_and_missing_response_allows_documented_decision(client, world, stub_engine):
    authority = auth_headers(client, "authority.a@example.com")
    citizen = auth_headers(client, "citizen@example.com")
    report = _report(client, citizen, world["jurisdiction_a"].id, image_bytes=_image_bytes(21))
    ticket_id = report["ticket"]["id"]
    _to_in_progress(client, authority, ticket_id)
    uploaded = _upload_after(client, authority, ticket_id, image_bytes=_image_bytes(22))
    assert uploaded.status_code == 201, uploaded.get_json()
    assert uploaded.get_json()["data"]["verification_status"] == "passed"

    # Reporter was notified when repair evidence was submitted.
    notes = db.session.scalars(
        select(Notification).where(
            Notification.user_id == world["citizen"].id,
            Notification.event_type == "repair_evidence_submitted",
        )
    ).all()
    assert len(notes) >= 1

    # Confirmation and comment are recorded but never close the ticket.
    confirm = client.post(
        f"/api/v1/tickets/{ticket_id}/feedback", headers=citizen,
        json={"feedback_type": "confirm_repair", "comment": "Looks fixed."},
    )
    assert confirm.status_code == 201, confirm.get_json()
    assert confirm.get_json()["data"]["closed"] is False
    comment = client.post(
        f"/api/v1/tickets/{ticket_id}/feedback", headers=citizen,
        json={"feedback_type": "comment", "comment": "Please check the edge."},
    )
    assert comment.status_code == 201, comment.get_json()
    ticket = client.get(f"/api/v1/tickets/{ticket_id}", headers=authority).get_json()["data"]
    assert ticket["status"] == "repair_submitted"

    # Before the feedback window ends, a timeout decision is rejected.
    early = client.post(
        f"/api/v1/tickets/{ticket_id}/verification/timeout-decision", headers=authority,
        json={"decision": "close", "reason": "No answer yet"},
    )
    assert early.status_code == 409

    # After the configurable window, an authorized reviewer can make a documented decision.
    row = db.session.get(DamageTicket, uuid.UUID(ticket_id))
    row.reporter_notified_at = utcnow() - timedelta(hours=100)
    db.session.commit()
    decided = client.post(
        f"/api/v1/tickets/{ticket_id}/verification/timeout-decision", headers=authority,
        json={"decision": "close", "reason": "No reporter response after the feedback window; evidence verified."},
    )
    assert decided.status_code == 200, decided.get_json()
    assert decided.get_json()["data"]["status"] == "closed"
    audit_actions = {entry.action for entry in db.session.scalars(select(AuditLog)).all()}
    assert "ticket.reporter_response_timeout_decision" in audit_actions


def test_reporter_dispute_and_reopen_flow(client, world, stub_engine):
    report, ticket_id, authority, citizen = _closed_ticket_setup(client, world, stub_engine, seed=31)
    assert client.get(f"/api/v1/tickets/{ticket_id}", headers=authority).get_json()["data"]["status"] == "closed"

    # Reopen a closed ticket after subsequent evidence of unresolved damage.
    reopened = client.post(
        f"/api/v1/tickets/{ticket_id}/reopen", headers=authority,
        json={"reason": "Pothole reappeared after rain"},
    )
    assert reopened.status_code == 200, reopened.get_json()
    data = reopened.get_json()["data"]
    assert data["status"] == "reopened"
    assert data["reopen_count"] == 1
    assert data["reopened_at"] is not None

    # New after evidence from reopened state, then reporter disputes it.
    second = _upload_after(client, authority, ticket_id, image_bytes=_image_bytes(32))
    assert second.status_code == 201, second.get_json()
    dispute = client.post(
        f"/api/v1/tickets/{ticket_id}/feedback", headers=citizen,
        json={"feedback_type": "dispute_repair", "comment": "Still uneven near the corner."},
    )
    assert dispute.status_code == 201, dispute.get_json()
    assert dispute.get_json()["data"]["closed"] is False
    assert dispute.get_json()["data"]["ticket_status"] == "repair_submitted"

    # Authority rejects the repair evidence with a reason -> returns to in_progress.
    rejected = client.post(
        f"/api/v1/tickets/{ticket_id}/verification/decision", headers=authority,
        json={"decision": "reject", "reason": "Dispute confirmed; area still damaged."},
    )
    assert rejected.status_code == 200, rejected.get_json()
    assert rejected.get_json()["data"]["status"] == "in_progress"


# --------------------------------------------------------------------------- audit history


def test_every_transition_records_user_time_reason(client, world, stub_engine):
    report, ticket_id, authority, citizen = _closed_ticket_setup(client, world, stub_engine, seed=41)
    detail = client.get(f"/api/v1/tickets/{ticket_id}", headers=authority).get_json()["data"]
    statuses = [entry["to_status"] for entry in detail["status_history"]]
    assert "repair_submitted" in statuses
    assert "under_verification" in statuses
    assert "approved" in statuses
    assert "closed" in statuses
    for entry in detail["status_history"]:
        if entry["from_status"] is None:
            continue
        assert entry["reason"], entry
        assert entry["changed_at"], entry
        # Automatic citizen-created open entries use reporter; all authority transitions must have a user.
        if entry["to_status"] in ("triaged", "in_progress", "repair_submitted", "under_verification", "approved", "closed"):
            assert entry["changed_by"] is not None, entry
    actions = {entry["action"] for entry in detail["audit_history"]}
    assert {"ticket.repair_evidence_submitted", "ticket.verification_started", "ticket.approved", "ticket.closed"} <= actions


# --------------------------------------------------------------------------- road health / history / analytics


def test_road_health_formula_grades_reopen_and_configurable_boundaries(client, world, stub_engine):
    authority = auth_headers(client, "authority.a@example.com")
    citizen = auth_headers(client, "citizen@example.com")
    admin = auth_headers(client, "admin@example.com")

    segment = _segment(client, authority)
    segment_id = segment["id"]
    # No tickets, no inspection -> not assessed, no perfect score.
    assert segment["condition_score"] is None
    assert segment["health"]["health_grade"] == "not_assessed"

    # An uninspected road with a verified repair is capped below a perfect score.
    report = _report(client, citizen, world["jurisdiction_a"].id, image_bytes=_image_bytes(51))
    ticket_id = report["ticket"]["id"]
    _to_in_progress(client, authority, ticket_id)
    upload = _upload_after(client, authority, ticket_id, image_bytes=_image_bytes(52))
    assert upload.status_code == 201
    client.post(f"/api/v1/tickets/{ticket_id}/verification/start", headers=authority, json={"reason": "Start"})
    client.post(
        f"/api/v1/tickets/{ticket_id}/verification/decision", headers=authority,
        json={"decision": "approve", "reason": "Verified"},
    )
    client.post(f"/api/v1/tickets/{ticket_id}/close", headers=authority, json={"reason": "Closed"})
    uninspected = client.get(f"/api/v1/road-segments/{segment_id}", headers=authority).get_json()["data"]
    assert uninspected["condition_score"] is not None
    assert uninspected["condition_score"] <= 84
    assert uninspected["health"]["factors"]["uninspected_cap_applied"] is True
    assert uninspected["health"]["health_grade"] != "healthy"
    assert uninspected["health"]["factors"]["evidence_coverage"] == 1.0
    assert uninspected["health"]["recent_verified_repairs"] == 1

    # Fresh inspection + verified history -> healthy.
    inspected = client.patch(
        f"/api/v1/road-segments/{segment_id}", headers=authority,
        json={"last_inspection_at": utcnow().isoformat()},
    ).get_json()["data"]
    assert inspected["health"]["health_grade"] == "healthy"

    # Active damage lowers health.
    report2 = _report(client, citizen, world["jurisdiction_a"].id, lat=LAT, lng=LNG, image_bytes=_image_bytes(53))
    ticket2 = report2["ticket"]["id"]
    damaged = client.get(f"/api/v1/road-segments/{segment_id}", headers=authority).get_json()["data"]
    assert damaged["health"]["factors"]["active_damage_penalty"] > 0
    assert damaged["health"]["factors"]["evidence_coverage"] < 1.0
    assert damaged["condition_score"] < inspected["condition_score"]

    # Reopening adds a penalty.
    before_reopen = damaged["condition_score"]
    client.post(
        f"/api/v1/tickets/{ticket_id}/reopen", headers=authority,
        json={"reason": "Damage is visible again"},
    )
    reopened = client.get(f"/api/v1/road-segments/{segment_id}", headers=authority).get_json()["data"]
    assert reopened["health"]["factors"]["reopened_penalty"] > 0
    assert reopened["condition_score"] < before_reopen

    # Grade boundaries are configurable.
    client.post(
        "/api/v1/scoring/configurations", headers=admin,
        json={
            "name": "Strict road health grades",
            "activate": True,
            "settings": {
                "health_healthy_min": 99,
                "health_good_min": 98,
                "health_needs_attention_min": 97,
                "health_poor_min": 96,
            },
        },
    )
    strict = client.get(f"/api/v1/road-segments/{segment_id}", headers=authority).get_json()["data"]
    assert strict["health"]["grade_boundaries"]["healthy"] == 99
    assert strict["health"]["health_grade"] in ("needs_attention", "poor", "critical")

    # History endpoint: reports, tickets, before/after images, health trend, recurring damage, last inspection.
    history = client.get(f"/api/v1/road-segments/{segment_id}/history", headers=authority)
    assert history.status_code == 200, history.get_json()
    hdata = history.get_json()["data"]
    assert len(hdata["reports"]) >= 2
    assert len(hdata["tickets"]) >= 2
    assert hdata["last_inspection_at"] is not None
    assert len(hdata["health_trends"]) >= 1
    assert any(snapshot["health_grade"] for snapshot in hdata["health_trends"])
    closed_history = next(item for item in hdata["tickets"] if item["id"] == ticket_id)
    assert closed_history["before_images"]
    assert closed_history["after_images"]
    assert closed_history["repaired_at"] is not None
    assert len(hdata["recurring_damage_locations"]) >= 1
    assert db.session.scalars(select(RoadHealthSnapshot).where(RoadHealthSnapshot.road_segment_id == uuid.UUID(segment_id))).first() is not None

    # Health boundaries must stay ordered.
    bad = client.post(
        "/api/v1/scoring/configurations", headers=admin,
        json={
            "name": "Broken grades",
            "activate": False,
            "settings": {"health_healthy_min": 40, "health_good_min": 60},
        },
    )
    assert bad.status_code == 422


def test_analytics_use_real_recorded_data_and_scope(client, world, stub_engine):
    authority = auth_headers(client, "authority.a@example.com")
    other = auth_headers(client, "authority.b@example.com")
    citizen = auth_headers(client, "citizen@example.com")

    _segment(client, authority)
    _segment(client, authority)
    report, ticket_id, _, _ = _closed_ticket_setup(client, world, stub_engine, seed=61)
    # Reopen it once so reopen rate is real.
    client.post(f"/api/v1/tickets/{ticket_id}/reopen", headers=authority, json={"reason": "Damage returned"})
    # Another open ticket on the same location for a recurring area.
    _report(client, citizen, world["jurisdiction_a"].id, image_bytes=_image_bytes(62))

    response = client.get("/api/v1/analytics/authority", headers=authority)
    assert response.status_code == 200, response.get_json()
    data = response.get_json()["data"]
    assert data["average_repair_duration"]["sample_size"] >= 1
    assert data["average_repair_duration"]["average_days"] is not None
    assert data["repair_completion_rate"]["completed_tickets"] >= 1
    assert data["repair_completion_rate"]["rate_percent"] is not None
    assert data["reopened_ticket_rate"]["reopened_tickets"] >= 1
    assert data["reopened_ticket_rate"]["rate_percent"] >= 50.0
    assert len(data["recurring_damage_areas"]) >= 1
    ward = next(item for item in data["ward_wise_road_health"] if item["ward_id"] == str(world["jurisdiction_a"].id))
    assert ward["total_segments"] >= 1
    assert ward["grade_counts"]["not_assessed"] >= 1
    assert len(data["critical_ticket_resolution_trends"]) == 6
    assert all("period" in item for item in data["critical_ticket_resolution_trends"])

    # Other jurisdiction sees only its own (empty) real data.
    other_data = client.get("/api/v1/analytics/authority", headers=other).get_json()["data"]
    assert other_data["repair_completion_rate"]["total_tickets"] == 0
    assert other_data["repair_completion_rate"]["rate_percent"] is None
    assert client.get("/api/v1/analytics/authority", headers=citizen).status_code == 403
