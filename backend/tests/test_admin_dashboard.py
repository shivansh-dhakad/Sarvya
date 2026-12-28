"""Tests for the administrator-facing system management dashboard and APIs."""
from __future__ import annotations

from decimal import Decimal

from app.extensions import db
from app.middleware.rate_limit import reset_rate_limiter
from app.models import (
    DamageTicket,
    DamageType,
    Hotspot,
    HotspotStatus,
    InferenceJob,
    InferenceJobStatus,
    InferencePrediction,
    PredictionDecision,
    PredictionStatus,
    Report,
    ReportImage,
    TicketPriority,
    TicketStatus,
    User,
    UserRole,
)
from app.services import scoring_service
from app.utils.geo import make_point
from tests.conftest import auth_headers


def _valid_factors():
    return [
        {
            "factor_key": "damage_severity",
            "weight": 0.40,
            "parameters": {
                "category_scores": {"D00": 35, "D10": 40, "D20": 65, "D40": 80, "unknown": 50},
                "extent_multipliers": {"low": 0.6, "medium": 0.8, "high": 1.0, "critical": 1.25},
                "critical_score_threshold": 80,
            },
        },
        {
            "factor_key": "road_importance",
            "weight": 0.25,
            "parameters": {
                "road_class_scores": {"arterial": 1.0, "collector": 0.7, "local": 0.4},
                "critical_locality_bonus": 0.2,
            },
        },
        {"factor_key": "unique_reports", "weight": 0.15, "parameters": {"saturation_reports": 10}},
        {"factor_key": "pending_duration", "weight": 0.10, "parameters": {"saturation_days": 30}},
        {"factor_key": "traffic_exposure", "weight": 0.10, "parameters": {"scale_max": 5}},
        {"factor_key": "priority_thresholds", "weight": 0.0, "parameters": {"critical": 75, "high": 55, "medium": 35}},
    ]


def test_admin_dashboard_and_monitoring_authorization(client, world):
    auth = auth_headers(client, "authority.a@example.com")
    assert client.get("/api/v1/dashboard/admin", headers=auth).status_code == 403
    assert client.get("/api/v1/dashboard/admin/monitoring", headers=auth).status_code == 403
    assert client.get("/api/v1/scoring/configurations", headers=auth).status_code == 403

    admin = auth_headers(client, "admin@example.com")
    dash = client.get("/api/v1/dashboard/admin", headers=admin)
    assert dash.status_code == 200
    summary = dash.get_json()["data"]["summary"]
    assert summary["total_citizens"] >= 2
    assert summary["total_authority_users"] >= 2
    assert summary["active_jurisdictions"] == 2
    assert summary["current_scoring_version"] == 1
    assert "failed_inference_jobs" in summary
    assert "system_health" in dash.get_json()["data"]


def test_scoring_validation_rejects_invalid_configs(client, world):
    admin = auth_headers(client, "admin@example.com")

    # Weights not totaling 100%.
    bad_weights = _valid_factors()
    bad_weights[0]["weight"] = 0.50
    res = client.post(
        "/api/v1/scoring/configurations",
        json={"name": "Bad weights", "factors": bad_weights},
        headers=admin,
    )
    assert res.status_code == 422
    assert "100%" in res.get_json()["error"]["message"]

    # Unordered priority thresholds.
    bad_thresholds = _valid_factors()
    bad_thresholds[5]["parameters"] = {"critical": 50, "high": 60, "medium": 35}
    res = client.post(
        "/api/v1/scoring/configurations",
        json={"name": "Bad thresholds", "factors": bad_thresholds},
        headers=admin,
    )
    assert res.status_code == 422
    assert "ordered" in res.get_json()["error"]["message"]

    # Out-of-range damage category score.
    bad_scores = _valid_factors()
    bad_scores[0]["parameters"]["category_scores"]["D40"] = 150
    res = client.post(
        "/api/v1/scoring/configurations",
        json={"name": "Bad scores", "factors": bad_scores},
        headers=admin,
    )
    assert res.status_code == 422

    # Out-of-range hotspot setting.
    res = client.post(
        "/api/v1/scoring/configurations",
        json={"name": "Bad settings", "factors": _valid_factors(), "settings": {"spatial_matching_radius_m": 5000}},
        headers=admin,
    )
    assert res.status_code == 422

    # Cluster reporters cannot exceed min reporters.
    res = client.post(
        "/api/v1/scoring/configurations",
        json={
            "name": "Bad hotspot",
            "factors": _valid_factors(),
            "settings": {"hotspot_min_cluster_reporters": 20, "hotspot_min_reporters": 5},
        },
        headers=admin,
    )
    assert res.status_code == 422


def test_scoring_version_history_preview_and_recalculation(client, world, app):
    admin = auth_headers(client, "admin@example.com")

    with app.app_context():
        open_ticket = DamageTicket(
            ticket_number="TKT-ADMIN-OPEN",
            title="Open pothole",
            damage_type=DamageType.D40,
            status=TicketStatus.OPEN,
            priority=TicketPriority.MEDIUM,
            priority_score=Decimal("40.00"),
            jurisdiction_id=world["jurisdiction_a"].id,
            report_count=2,
            unique_reporter_count=2,
        )
        closed_ticket = DamageTicket(
            ticket_number="TKT-ADMIN-CLOSED",
            title="Closed crack",
            damage_type=DamageType.D00,
            status=TicketStatus.CLOSED,
            priority=TicketPriority.LOW,
            priority_score=Decimal("12.34"),
            jurisdiction_id=world["jurisdiction_a"].id,
            report_count=1,
            unique_reporter_count=1,
        )
        db.session.add_all([open_ticket, closed_ticket])
        db.session.commit()
        open_id = open_ticket.id
        closed_id = closed_ticket.id

    # Live scoring preview with draft weights.
    draft_factors = _valid_factors()
    draft_factors[0]["weight"] = 0.50
    draft_factors[1]["weight"] = 0.15
    prev_res = client.post(
        "/api/v1/scoring/preview",
        json={"factors": draft_factors},
        headers=admin,
    )
    assert prev_res.status_code == 200
    assert len(prev_res.get_json()["data"]["samples"]) == 3

    # Publish new configuration version (v2).
    create_res = client.post(
        "/api/v1/scoring/configurations",
        json={
            "name": "Default severity model",
            "description": "Prioritize damage severity more strongly.",
            "factors": draft_factors,
            "activate": True,
        },
        headers=admin,
    )
    assert create_res.status_code == 201
    new_cfg = create_res.get_json()["data"]
    assert new_cfg["version"] == 2
    assert new_cfg["is_active"] is True

    # Historical version is preserved.
    list_res = client.get("/api/v1/scoring/configurations", headers=admin)
    assert list_res.status_code == 200
    versions = [c["version"] for c in list_res.get_json()["data"]]
    assert 1 in versions and 2 in versions

    # Preview recalculation shows ONLY open ticket, not closed ticket.
    recalc_preview = client.post(
        f"/api/v1/scoring/configurations/{new_cfg['id']}/recalculate/preview",
        json={},
        headers=admin,
    )
    assert recalc_preview.status_code == 200
    pdata = recalc_preview.get_json()["data"]
    ticket_numbers = [t["ticket_number"] for t in pdata["tickets"]]
    assert "TKT-ADMIN-OPEN" in ticket_numbers
    assert "TKT-ADMIN-CLOSED" not in ticket_numbers

    # Execute recalculation.
    recalc_res = client.post(
        f"/api/v1/scoring/configurations/{new_cfg['id']}/recalculate",
        json={},
        headers=admin,
    )
    assert recalc_res.status_code == 200
    assert recalc_res.get_json()["data"]["recalculated"] == 1

    with app.app_context():
        open_after = db.session.get(DamageTicket, open_id)
        closed_after = db.session.get(DamageTicket, closed_id)
        assert open_after.scoring_config_version == 2
        assert closed_after.priority_score == Decimal("12.34")

    # Audit logs recorded create & recalculate.
    audit_create = client.get("/api/v1/audit-logs?action=scoring.create", headers=admin)
    assert audit_create.status_code == 200
    assert audit_create.get_json()["meta"]["pagination"]["total"] >= 1

    audit_recalc = client.get("/api/v1/audit-logs?action=scoring.recalculate", headers=admin)
    assert audit_recalc.status_code == 200
    assert audit_recalc.get_json()["meta"]["pagination"]["total"] >= 1


def test_role_management_and_privilege_escalation_guard(client, world, app):
    admin = auth_headers(client, "admin@example.com")

    # Create authority account assigned to jurisdiction A.
    create_res = client.post(
        "/api/v1/users",
        json={
            "full_name": "New Officer",
            "email": "officer.new@example.com",
            "password": "Password123",
            "role": "authority",
            "jurisdiction_id": str(world["jurisdiction_a"].id),
        },
        headers=admin,
    )
    assert create_res.status_code == 201
    new_user = create_res.get_json()["data"]
    assert new_user["role"] == "authority"

    # Reassign jurisdiction & disable account.
    upd_res = client.patch(
        f"/api/v1/users/{new_user['id']}",
        json={"jurisdiction_id": str(world["jurisdiction_b"].id), "is_active": False},
        headers=admin,
    )
    assert upd_res.status_code == 200
    assert upd_res.get_json()["data"]["is_active"] is False
    assert upd_res.get_json()["data"]["jurisdiction_id"] == str(world["jurisdiction_b"].id)

    # Admin cannot change own role or deactivate self.
    self_res = client.patch(
        f"/api/v1/users/{world['admin'].id}",
        json={"role": "authority"},
        headers=admin,
    )
    assert self_res.status_code == 422

    # Authority cannot create users.
    auth = auth_headers(client, "authority.a@example.com")
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Rogue",
                "email": "rogue@example.com",
                "password": "Password123",
                "role": "admin",
            },
            headers=auth,
        ).status_code
        == 403
    )

    # Restricted admin cannot grant permissions they don't hold.
    with app.app_context():
        la = db.session.get(User, world["limited_admin"].id)
        la.permissions = ["users.manage", "audit.read"]
        db.session.commit()
    limited = auth_headers(client, "limited.admin@example.com")
    esc = client.patch(
        f"/api/v1/users/{new_user['id']}",
        json={"role": "admin", "permissions": None},
        headers=limited,
    )
    assert esc.status_code == 403


def test_jurisdiction_boundary_and_road_segment(client, world):
    admin = auth_headers(client, "admin@example.com")
    polygon = {
        "type": "Polygon",
        "coordinates": [[[77.40, 23.20], [77.45, 23.20], [77.45, 23.25], [77.40, 23.25], [77.40, 23.20]]],
    }
    create_j = client.post(
        "/api/v1/jurisdictions",
        json={"name": "East Zone", "code": "EAST", "center_latitude": 23.225, "center_longitude": 77.425, "boundary": polygon},
        headers=admin,
    )
    assert create_j.status_code == 201
    jid = create_j.get_json()["data"]["id"]

    # Create associated road segment.
    seg_res = client.post(
        "/api/v1/road-segments",
        json={
            "name": "East Arterial Rd",
            "road_code": "EA-01",
            "road_class": "arterial",
            "jurisdiction_id": jid,
            "traffic_exposure": 4,
            "near_school_hospital": True,
        },
        headers=admin,
    )
    assert seg_res.status_code == 201
    assert seg_res.get_json()["data"]["jurisdiction_id"] == jid

    # Update jurisdiction status and check audit log.
    upd = client.patch(f"/api/v1/jurisdictions/{jid}", json={"description": "Updated zone"}, headers=admin)
    assert upd.status_code == 200
    logs = client.get("/api/v1/audit-logs?action=jurisdiction.update", headers=admin)
    assert logs.status_code == 200
    assert logs.get_json()["meta"]["pagination"]["total"] >= 1


def test_admin_monitoring_metrics_and_honest_evaluation(client, world, app):
    admin = auth_headers(client, "admin@example.com")

    with app.app_context():
        report = Report(
            reference_code="RPT-MON-1",
            reporter_id=world["citizen"].id,
            jurisdiction_id=world["jurisdiction_a"].id,
            damage_type=DamageType.D40,
            location=make_point(23.22, 77.43),
        )
        db.session.add(report)
        db.session.flush()
        img = ReportImage(
            report_id=report.id,
            storage_provider="local",
            storage_path="test/mon.jpg",
        )
        db.session.add(img)
        db.session.flush()
        job = InferenceJob(
            job_key="job-mon-completed",
            report_id=report.id,
            report_image_id=img.id,
            status=InferenceJobStatus.SUCCEEDED,
            attempts=1,
        )
        db.session.add(job)
        db.session.flush()
        pred = InferencePrediction(
            job_id=job.id,
            report_id=report.id,
            report_image_id=img.id,
            status=PredictionStatus.COMPLETED,
            decision=PredictionDecision.MANUAL_REVIEW,
            detected_damage=True,
            detected_damage_type="D40",
            damage_categories=["D40"],
            inference_duration_ms=420.5,
            requires_manual_review=True,
            model_versions={"main": "yolo26s(1024).pt"},
        )
        hotspot = Hotspot(
            name="Monitor Hotspot",
            jurisdiction_id=world["jurisdiction_a"].id,
            status=HotspotStatus.ACTIVE,
        )
        db.session.add_all([pred, hotspot])
        db.session.commit()

    res = client.get("/api/v1/dashboard/admin/monitoring", headers=admin)
    assert res.status_code == 200
    data = res.get_json()["data"]
    assert data["metrics"]["total_predictions"] == 1
    assert data["metrics"]["manual_review_rate"] == 100.0
    assert data["metrics"]["avg_latency_ms"] == 420.5
    assert data["class_distribution"]["D40"] == 1
    assert data["evaluation_metrics"]["available"] is False
    assert "never calculated from unverified citizen submissions" in data["evaluation_metrics"]["note"]


def test_rate_limiter_enforced_when_enabled(client, world, app):
    reset_rate_limiter()
    app.config["ENABLE_RATE_LIMIT_IN_TESTS"] = True
    app.config["ADMIN_RATE_LIMIT_PER_MINUTE"] = 2
    try:
        admin = auth_headers(client, "admin@example.com")
        assert client.post("/api/v1/scoring/recalculate", json={}, headers=admin).status_code == 200
        assert client.post("/api/v1/scoring/recalculate", json={}, headers=admin).status_code == 200
        limited = client.post("/api/v1/scoring/recalculate", json={}, headers=admin)
        assert limited.status_code == 429
    finally:
        app.config["ENABLE_RATE_LIMIT_IN_TESTS"] = False
        app.config.pop("ADMIN_RATE_LIMIT_PER_MINUTE", None)
        reset_rate_limiter()
