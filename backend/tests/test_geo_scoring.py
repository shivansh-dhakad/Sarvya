"""Phase 4 tests: geospatial matching, hotspots, explainable scoring, road health, concurrency."""
from __future__ import annotations

import threading
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app import create_app
from app.extensions import db
from app.models import (
    DamageTicket,
    Hotspot,
    Jurisdiction,
    Report,
    RoadSegment,
    ScoringConfiguration,
    TicketPriority,
    TicketReport,
    TicketScoreSnapshot,
    UserRole,
    utcnow,
)
from app.services import geo_matching_service, hotspot_service, scoring_service
from tests.conftest import _make_user, auth_headers

COORDS = (12.9716, 77.5946)


def _submit(client, headers, jurisdiction_id, *, damage_type="D40", severity="medium", lat=COORDS[0],
            lng=COORDS[1], **extra):
    payload = {
        "description": "Road damage reported by a citizen.",
        "damage_type": damage_type,
        "severity_claim": severity,
        "latitude": lat,
        "longitude": lng,
        "jurisdiction_id": str(jurisdiction_id),
        **extra,
    }
    response = client.post("/api/v1/reports", headers=headers, json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


def _ticket_count() -> int:
    return int(db.session.scalar(select(func.count(DamageTicket.id))) or 0)


# --------------------------------------------------------------------------- first report / duplicates


def test_first_valid_report_creates_ticket_immediately(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id)
    assert report["ticket"] is not None
    assert report["status"] == "linked_to_ticket"
    assert report["match_metadata"]["decision"] == "created_new_ticket"
    ticket = db.session.get(DamageTicket, uuid.UUID(report["ticket"]["id"]))
    assert ticket is not None
    assert ticket.report_count == 1
    assert ticket.unique_reporter_count == 1
    assert ticket.status.value == "open"


def test_duplicate_reports_merge_and_keep_identity(client, world):
    citizen1 = auth_headers(client, "citizen@example.com")
    citizen2 = auth_headers(client, "citizen2@example.com")
    r1 = _submit(client, citizen1, world["jurisdiction_a"].id)
    r2 = _submit(client, citizen2, world["jurisdiction_a"].id, lat=COORDS[0] + 0.00005, lng=COORDS[1] + 0.00005)
    assert r1["ticket"]["id"] == r2["ticket"]["id"]
    assert _ticket_count() == 1
    ticket = db.session.get(DamageTicket, uuid.UUID(r1["ticket"]["id"]))
    assert ticket.report_count == 2
    assert ticket.unique_reporter_count == 2
    links = db.session.scalars(select(TicketReport).where(TicketReport.ticket_id == ticket.id)).all()
    assert len(links) == 2
    assert sorted(link.is_primary for link in links) == [False, True]
    # Each report keeps its own reporter and image record.
    reports = db.session.scalars(select(Report).where(Report.id.in_([uuid.UUID(r1["id"]), uuid.UUID(r2["id"])]))).all()
    assert {report.reporter_id for report in reports} == {world["citizen"].id, world["citizen2"].id}


def test_same_reporter_duplicate_does_not_inflate_unique_count(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    r1 = _submit(client, citizen, world["jurisdiction_a"].id)
    r2 = _submit(client, citizen, world["jurisdiction_a"].id, lat=COORDS[0] + 0.00002)
    assert r1["ticket"]["id"] == r2["ticket"]["id"]
    ticket = db.session.get(DamageTicket, uuid.UUID(r1["ticket"]["id"]))
    assert ticket.unique_reporter_count == 1


def test_different_nearby_potholes_stay_separate(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    # ~70 m apart, same category: outside the 25 m matching radius.
    r1 = _submit(client, citizen, world["jurisdiction_a"].id, lat=12.9716, lng=77.5946)
    r2 = _submit(client, citizen, world["jurisdiction_a"].id, lat=12.97223, lng=77.5946)
    assert r1["ticket"]["id"] != r2["ticket"]["id"]
    assert _ticket_count() == 2
    # ~5 m apart but different damage category: not the same physical damage.
    r3 = _submit(client, citizen, world["jurisdiction_a"].id, lat=12.9716, lng=77.5946, damage_type="D20")
    assert r3["ticket"]["id"] not in (r1["ticket"]["id"], r2["ticket"]["id"])


def test_matching_radius_is_configurable(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    admin = auth_headers(client, "admin@example.com")
    # Reduce matching radius to 5 m through a new configuration version.
    created = client.post(
        "/api/v1/scoring/configurations",
        headers=admin,
        json={"name": "Tight matching", "activate": True, "settings": {"spatial_matching_radius_m": 5}},
    )
    assert created.status_code == 201, created.get_json()
    r1 = _submit(client, citizen, world["jurisdiction_a"].id)
    r2 = _submit(client, citizen, world["jurisdiction_a"].id, lat=COORDS[0] + 0.00012)  # ~13 m
    assert r1["ticket"]["id"] != r2["ticket"]["id"]


# --------------------------------------------------------------------------- concurrency


def test_concurrent_matching_creates_one_ticket(tmp_path):
    application = create_app(
        "testing",
        {
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'concurrent_match.db').as_posix()}",
            "SQLALCHEMY_ENGINE_OPTIONS": {
                "connect_args": {"check_same_thread": False, "timeout": 30},
                "pool_pre_ping": True,
            },
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        },
    )
    with application.app_context():
        db.create_all()
        scoring_service.ensure_default_configuration()
        jurisdiction = Jurisdiction(name="North Ward", code="NORTH")
        db.session.add(jurisdiction)
        db.session.commit()
        _make_user("c1@example.com", UserRole.CITIZEN, "Citizen One")
        _make_user("c2@example.com", UserRole.CITIZEN, "Citizen Two")
        jurisdiction_id = str(jurisdiction.id)
        headers1 = auth_headers(application.test_client(), "c1@example.com")
        headers2 = auth_headers(application.test_client(), "c2@example.com")

        barrier = threading.Barrier(2)
        results: list[dict] = []
        errors: list[BaseException] = []
        guard = threading.Lock()

        def worker(headers):
            local = application.test_client()
            try:
                barrier.wait(timeout=15)
                response = local.post(
                    "/api/v1/reports",
                    headers=headers,
                    json={
                        "description": "Simultaneous duplicate report.",
                        "damage_type": "D40",
                        "latitude": 12.9716,
                        "longitude": 77.5946,
                        "jurisdiction_id": jurisdiction_id,
                    },
                )
                with guard:
                    results.append({"status": response.status_code, "body": response.get_json()})
            except BaseException as exc:  # noqa: BLE001
                with guard:
                    errors.append(exc)

        threads = [threading.Thread(target=worker, args=(headers1,)), threading.Thread(target=worker, args=(headers2,))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)

        assert not errors, errors
        assert [item["status"] for item in results] == [201, 201], results
        ticket_ids = {item["body"]["data"]["ticket"]["id"] for item in results}
        assert len(ticket_ids) == 1
        db.session.expire_all()
        assert int(db.session.scalar(select(func.count(DamageTicket.id))) or 0) == 1
        links = db.session.scalars(select(TicketReport)).all()
        assert len(links) == 2
        ticket = db.session.scalars(select(DamageTicket)).one()
        assert ticket.report_count == 2
        # Idempotent re-processing creates nothing new.
        for item in results:
            report_id = item["body"]["data"]["id"]
            geo_matching_service.process_report(report_id)
        assert int(db.session.scalar(select(func.count(DamageTicket.id))) or 0) == 1
        assert len(db.session.scalars(select(TicketReport)).all()) == 2
        db.session.remove()
        db.drop_all()


# --------------------------------------------------------------------------- hotspots and escalation


def test_ten_unique_reporters_trigger_high_severity_hotspot(client, world):
    for index in range(8):
        _make_user(f"extra{index}@example.com", UserRole.CITIZEN, f"Extra Citizen {index}")
    tick = 0
    for index in range(10):
        email = "citizen@example.com" if index == 0 else (
            "citizen2@example.com" if index == 1 else f"extra{index - 2}@example.com"
        )
        headers = auth_headers(client, email)
        # Slight offsets inside the 60 m hotspot radius; same D40 category keeps one ticket.
        tick += 0.00001
        report = _submit(
            client, headers, world["jurisdiction_a"].id,
            lat=COORDS[0] + tick, lng=COORDS[1] + tick,
        )
        if index < 9:
            hotspots = db.session.scalars(select(Hotspot)).all()
            assert all(hotspot.severity != "high" for hotspot in hotspots)
    db.session.expire_all()
    hotspot = db.session.scalars(select(Hotspot).where(Hotspot.severity == "high")).one()
    assert hotspot.unique_reporter_count == 10
    assert hotspot.distinct_ticket_count >= 1
    assert hotspot.active_report_count == 10
    assert hotspot.boundary is not None
    assert hotspot.status.value == "active"
    assert hotspot.config_version == 1
    assert hotspot.avg_priority_score is not None
    assert hotspot.max_priority_score is not None
    assert hotspot.first_detected_at is not None
    payload = hotspot.to_dict()
    assert payload["severity"] == "high"
    assert payload["boundary"]["type"] == "Polygon"
    assert payload["unique_reporter_count"] == 10
    assert report["ticket"] is not None


def test_hotspot_threshold_is_configurable_and_critical_ticket_independent(client, world):
    admin = auth_headers(client, "admin@example.com")
    created = client.post(
        "/api/v1/scoring/configurations",
        headers=admin,
        json={
            "name": "Strict hotspot policy",
            "activate": True,
            "settings": {"hotspot_min_reporters": 2, "hotspot_min_cluster_reporters": 2},
        },
    )
    assert created.status_code == 201, created.get_json()

    citizen1 = auth_headers(client, "citizen@example.com")
    citizen2 = auth_headers(client, "citizen2@example.com")
    # Critical damage in a different area is escalated immediately for ONE report.
    critical = _submit(
        client, citizen1, world["jurisdiction_a"].id, severity="critical",
        lat=13.1000, lng=77.7000,
    )
    assert critical["ticket"]["priority"] == "critical"
    critical_ticket = db.session.get(DamageTicket, uuid.UUID(critical["ticket"]["id"]))
    assert critical_ticket.priority == TicketPriority.CRITICAL
    assert critical_ticket.priority_factors["escalated"] is True
    assert "critical" in (critical_ticket.priority_factors["escalation_reason"] or "").lower()

    # Two distinct reporters inside the configured radius escalate the zone to HIGH.
    _submit(client, citizen1, world["jurisdiction_a"].id, lat=COORDS[0], lng=COORDS[1])
    _submit(client, citizen2, world["jurisdiction_a"].id, lat=COORDS[0] + 0.00003, lng=COORDS[1])
    db.session.expire_all()
    hotspot = db.session.scalars(select(Hotspot).where(Hotspot.severity == "high")).one()
    assert hotspot.unique_reporter_count >= 2
    # The critical ticket stays critical outside the hotspot.
    refreshed = db.session.get(DamageTicket, critical_ticket.id)
    assert refreshed.priority == TicketPriority.CRITICAL


def test_hotspot_counts_distinct_tickets_and_critical_tickets(client, world):
    admin = auth_headers(client, "admin@example.com")
    client.post(
        "/api/v1/scoring/configurations",
        headers=admin,
        json={
            "name": "Cluster policy",
            "activate": True,
            "settings": {"hotspot_min_reporters": 2, "hotspot_min_cluster_reporters": 2},
        },
    )
    citizen1 = auth_headers(client, "citizen@example.com")
    citizen2 = auth_headers(client, "citizen2@example.com")
    # Different damage categories at the same spot create distinct tickets.
    _submit(client, citizen1, world["jurisdiction_a"].id, damage_type="D40", severity="critical")
    _submit(client, citizen2, world["jurisdiction_a"].id, damage_type="D20", severity="high")
    db.session.expire_all()
    hotspot = db.session.scalars(select(Hotspot).where(Hotspot.severity == "high")).one()
    assert hotspot.distinct_ticket_count == 2
    assert hotspot.critical_ticket_count == 1
    assert hotspot.unique_reporter_count == 2


def test_detect_hotspots_endpoint_requires_authority_scope(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    assert client.post("/api/v1/hotspots/detect", headers=citizen, json={}).status_code == 403
    authority = auth_headers(client, "authority.a@example.com")
    response = client.post("/api/v1/hotspots/detect", headers=authority, json={})
    assert response.status_code == 200
    assert response.get_json()["data"]["detected"] == 0


# --------------------------------------------------------------------------- scoring engine


def test_scoring_weight_total_must_be_100_percent(client, world):
    admin = auth_headers(client, "admin@example.com")
    bad_factors = [
        {"factor_key": "damage_severity", "weight": 0.5},
        {"factor_key": "road_importance", "weight": 0.25},
        {"factor_key": "unique_reports", "weight": 0.15},
        {"factor_key": "pending_duration", "weight": 0.10},
        {"factor_key": "traffic_exposure", "weight": 0.10},
    ]
    response = client.post(
        "/api/v1/scoring/configurations",
        headers=admin,
        json={"name": "Broken weights", "activate": False, "factors": bad_factors},
    )
    assert response.status_code == 422
    assert "100%" in response.get_json()["error"]["message"]

    good_factors = [
        {"factor_key": "damage_severity", "weight": 0.40},
        {"factor_key": "road_importance", "weight": 0.25},
        {"factor_key": "unique_reports", "weight": 0.15},
        {"factor_key": "pending_duration", "weight": 0.10},
        {"factor_key": "traffic_exposure", "weight": 0.10},
    ]
    ok = client.post(
        "/api/v1/scoring/configurations",
        headers=admin,
        json={"name": "Balanced weights", "activate": False, "factors": good_factors},
    )
    assert ok.status_code == 201, ok.get_json()


def test_unavailable_factors_are_excluded_and_weights_renormalized(world):
    result = scoring_service.calculate_priority(
        damage_type="D40", severity_claim="high", unique_reports=5,
        road_class=None, traffic_exposure=None,
    )
    factors = {entry["factor_key"]: entry for entry in result["factors"]}
    assert factors["road_importance"]["available"] is False
    assert factors["road_importance"]["normalized"] is None
    assert factors["road_importance"]["effective_weight"] == 0.0
    assert factors["traffic_exposure"]["available"] is False
    assert factors["traffic_exposure"]["effective_weight"] == 0.0
    available = [entry for entry in result["factors"] if entry["available"]]
    assert pytest.approx(sum(entry["effective_weight"] for entry in available), abs=1e-3) == 1.0
    assert result["weights"] == {
        "damage_severity": 0.4, "road_importance": 0.25, "unique_reports": 0.15,
        "pending_duration": 0.1, "traffic_exposure": 0.1,
    }
    assert "road_importance" in result["unavailable_factors"]
    assert "traffic_exposure" in result["unavailable_factors"]

    # Supplying the missing data changes the score noticeably (never fabricated before).
    with_data = scoring_service.calculate_priority(
        damage_type="D40", severity_claim="high", unique_reports=5,
        road_class="arterial", near_school_hospital=True, traffic_exposure=5,
    )
    assert with_data["score"] != result["score"]
    assert all(entry["available"] for entry in with_data["factors"])


def test_damage_severity_is_independent_of_model_confidence(world):
    low = scoring_service.calculate_damage_severity("D00", "low")
    high = scoring_service.calculate_damage_severity("D40", "critical")
    assert high["score"] > low["score"]
    assert high["level"] == "critical"
    # Same inputs always give the same severity result (no model confidence input exists).
    assert scoring_service.calculate_damage_severity("D40", "critical") == high


def test_explainable_scoring_saved_and_versioned(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    authority = auth_headers(client, "authority.a@example.com")
    admin = auth_headers(client, "admin@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, severity="critical")
    ticket_id = report["ticket"]["id"]
    ticket_data = client.get(f"/api/v1/tickets/{ticket_id}", headers=authority).get_json()["data"]
    explanation = ticket_data["priority_explanation"]
    assert explanation["configuration_version"] == 1
    assert explanation["score"] == ticket_data["priority_score"]
    assert explanation["priority"] == ticket_data["priority"]
    assert explanation["calculated_at"]
    assert {entry["factor_key"] for entry in explanation["factors"]} >= {
        "damage_severity", "road_importance", "unique_reports", "pending_duration", "traffic_exposure",
    }
    for entry in explanation["factors"]:
        assert "weight" in entry and "normalized" in entry and "available" in entry

    endpoint = client.get(f"/api/v1/tickets/{ticket_id}/explanation", headers=authority)
    assert endpoint.status_code == 200
    saved = endpoint.get_json()["data"]
    assert saved["configuration_version"] == 1
    assert saved["trigger"] == "ticket_created"

    # Change configuration to a NEW version and recalculate open tickets.
    created = client.post(
        "/api/v1/scoring/configurations",
        headers=admin,
        json={
            "name": "Default severity model",
            "activate": True,
            "settings": {"spatial_matching_radius_m": 20},
            "factors": [
                {"factor_key": "damage_severity", "weight": 0.30},
                {"factor_key": "road_importance", "weight": 0.35},
                {"factor_key": "unique_reports", "weight": 0.15},
                {"factor_key": "pending_duration", "weight": 0.10},
                {"factor_key": "traffic_exposure", "weight": 0.10},
            ],
        },
    )
    assert created.status_code == 201, created.get_json()
    recalc = client.post(f"/api/v1/scoring/configurations/{created.get_json()['data']['id']}/recalculate", headers=admin, json={})
    assert recalc.status_code == 200, recalc.get_json()
    assert recalc.get_json()["data"]["recalculated"] == 1
    snapshots = db.session.scalars(
        select(TicketScoreSnapshot).where(TicketScoreSnapshot.ticket_id == uuid.UUID(ticket_id))
    ).all()
    assert {snapshot.configuration_version for snapshot in snapshots} == {1, 2}
    # Historical snapshot (v1) was not modified.
    first = next(snapshot for snapshot in snapshots if snapshot.configuration_version == 1)
    assert first.score is not None


# --------------------------------------------------------------------------- road segments / health


def test_road_segment_association_and_unassigned_reports(client, world):
    authority = auth_headers(client, "authority.a@example.com")
    citizen = auth_headers(client, "citizen@example.com")
    segment = client.post(
        "/api/v1/road-segments", headers=authority,
        json={
            "name": "Main Road", "road_code": "MR-1", "road_class": "arterial",
            "traffic_exposure": 4, "near_school_hospital": True,
            "geometry": {"type": "LineString", "coordinates": [[77.5940, 12.9716], [77.5952, 12.9716]]},
        },
    )
    assert segment.status_code == 201, segment.get_json()
    segment_data = segment.get_json()["data"]
    # A new road with no tickets, no evidence and no inspection is not assessed (never a perfect score).
    assert segment_data["condition_score"] is None
    assert segment_data["health"]["health_grade"] == "not_assessed"
    assert segment_data["active_ticket_count"] == 0

    near = _submit(client, citizen, world["jurisdiction_a"].id, lat=12.9716, lng=77.5946)
    assert near["road_segment_id"] == segment_data["id"]
    assert near["road_assignment_status"] == "assigned"

    far = _submit(client, citizen, world["jurisdiction_a"].id, lat=13.2000, lng=77.8000)
    assert far["road_segment_id"] is None
    assert far["road_assignment_status"] == "unassigned"

    ticket = client.get(f"/api/v1/tickets/{near['ticket']['id']}", headers=authority).get_json()["data"]
    explanation = ticket["priority_explanation"]
    factors = {entry["factor_key"]: entry for entry in explanation["factors"]}
    assert factors["road_importance"]["available"] is True
    assert factors["traffic_exposure"]["available"] is True


def test_road_health_calculations(client, world):
    authority = auth_headers(client, "authority.a@example.com")
    admin = auth_headers(client, "admin@example.com")
    citizen = auth_headers(client, "citizen@example.com")
    segment_resp = client.post(
        "/api/v1/road-segments", headers=authority,
        json={"name": "Health Road", "road_code": "HR-1", "road_class": "collector",
              "geometry": {"type": "LineString", "coordinates": [[77.5940, 12.9716], [77.5952, 12.9716]]}},
    )
    segment_id = segment_resp.get_json()["data"]["id"]

    # Fresh inspection adds a small inspection bonus; no damage penalty.
    inspected = client.patch(
        f"/api/v1/road-segments/{segment_id}", headers=authority,
        json={"last_inspection_at": utcnow().isoformat()},
    )
    assert inspected.status_code == 200
    health0 = inspected.get_json()["data"]["health"]
    assert health0["factors"]["inspection_status"] == "recent"
    assert health0["condition_score"] == 100.0

    # Active high-priority ticket lowers condition score.
    report = _submit(client, citizen, world["jurisdiction_a"].id, severity="high")
    assert report["road_segment_id"] == segment_id
    client.get(f"/api/v1/tickets/{report['ticket']['id']}", headers=authority)
    updated = client.get(f"/api/v1/road-segments/{segment_id}", headers=authority).get_json()["data"]
    assert updated["active_ticket_count"] == 1
    assert updated["condition_score"] < 100.0
    assert updated["health"]["factors"]["active_damage_penalty"] > 0

    # Verified repair raises health and appears in repair history.
    ticket_id = report["ticket"]["id"]
    assert client.post(f"/api/v1/tickets/{ticket_id}/status", headers=authority, json={"status": "triaged"}).status_code == 200
    assert client.post(f"/api/v1/tickets/{ticket_id}/status", headers=authority, json={"status": "in_progress"}).status_code == 200
    resolved = client.post(f"/api/v1/tickets/{ticket_id}/status", headers=authority, json={"status": "resolved", "reason": "Fixed"})
    assert resolved.status_code == 200, resolved.get_json()
    repaired = client.get(f"/api/v1/road-segments/{segment_id}", headers=authority).get_json()["data"]
    assert repaired["active_ticket_count"] == 0
    assert repaired["health"]["factors"]["verified_repair_bonus"] > 0
    assert repaired["condition_score"] >= 100.0
    assert repaired["repair_history"][0]["ticket_id"] == ticket_id

    # Missing inspection data is reported explicitly, not fabricated.
    client.patch(f"/api/v1/road-segments/{segment_id}", headers=authority, json={"last_inspection_at": None})
    no_inspection = client.get(f"/api/v1/road-segments/{segment_id}", headers=authority).get_json()["data"]
    assert no_inspection["health"]["factors"]["inspection_status"] == "unavailable"
    assert no_inspection["last_inspection_at"] is None

    recalculated = client.post(f"/api/v1/road-segments/{segment_id}/recalculate-health", headers=admin)
    assert recalculated.status_code == 200, recalculated.get_json()
    assert recalculated.get_json()["data"]["condition_score"] is not None


def test_scoring_factor_order_is_canonical_and_hotspot_order_is_deterministic(client, world):
    from app.models import Hotspot, ScoringConfiguration
    from app.services import scoring_service

    admin = auth_headers(client, "admin@example.com")
    # Even when factors are submitted in a scrambled order, the API returns canonical order.
    created = client.post(
        "/api/v1/scoring/configurations",
        headers=admin,
        json={
            "name": "Ordered model",
            "activate": True,
            "factors": [
                {"factor_key": "traffic_exposure", "weight": 0.10},
                {"factor_key": "priority_thresholds", "weight": 0.0},
                {"factor_key": "unique_reports", "weight": 0.15},
                {"factor_key": "damage_severity", "weight": 0.40},
                {"factor_key": "pending_duration", "weight": 0.10},
                {"factor_key": "road_importance", "weight": 0.25},
            ],
        },
    )
    assert created.status_code == 201, created.get_json()
    keys = [factor["factor_key"] for factor in created.get_json()["data"]["factors"]]
    assert keys == list(scoring_service.KNOWN_FACTOR_KEYS)
    active = client.get("/api/v1/scoring/configurations/active", headers=admin).get_json()["data"]
    assert [factor["factor_key"] for factor in active["factors"]] == list(scoring_service.KNOWN_FACTOR_KEYS)

    # Hotspots with identical risk scores are ordered by reporters, critical tickets, then id.
    for index, reporters in enumerate((3, 7, 5)):
        hotspot = Hotspot(
            name=f"Tie hotspot {index}",
            jurisdiction_id=world["jurisdiction_a"].id,
            risk_score=50,
            unique_reporter_count=reporters,
            status="active",
        )
        db.session.add(hotspot)
    db.session.commit()
    authority = auth_headers(client, "authority.a@example.com")
    first = client.get("/api/v1/hotspots", headers=authority).get_json()["data"]
    second = client.get("/api/v1/hotspots", headers=authority).get_json()["data"]
    assert [item["id"] for item in first] == [item["id"] for item in second]
    assert [item["unique_reporter_count"] for item in first] == [7, 5, 3]


def test_open_ticket_recalculation_uses_new_configuration(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    admin = auth_headers(client, "admin@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, severity="medium")
    ticket_before = client.get(f"/api/v1/tickets/{report['ticket']['id']}", headers=admin).get_json()["data"]
    assert ticket_before["scoring_config_version"] == 1

    created = client.post(
        "/api/v1/scoring/configurations",
        headers=admin,
        json={
            "name": "Default severity model",
            "activate": True,
            "factors": [
                {"factor_key": "damage_severity", "weight": 0.50},
                {"factor_key": "road_importance", "weight": 0.20},
                {"factor_key": "unique_reports", "weight": 0.10},
                {"factor_key": "pending_duration", "weight": 0.10},
                {"factor_key": "traffic_exposure", "weight": 0.10},
            ],
        },
    )
    assert created.status_code == 201, created.get_json()
    response = client.post("/api/v1/scoring/recalculate", headers=admin, json={})
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["data"]["recalculated"] == 1
    ticket_after = client.get(f"/api/v1/tickets/{report['ticket']['id']}", headers=admin).get_json()["data"]
    assert ticket_after["scoring_config_version"] == 2
    assert ticket_after["priority_explanation"]["configuration_version"] == 2
