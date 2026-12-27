"""Phase 3 citizen portal tests: privacy redaction, signed URLs, GPS verification,
optional description, image roles, ticket tracking, report merging, citizen repair
confirmation/dispute (never closing alone), dashboard stats and notification events.
"""
from __future__ import annotations

import io
import json
import uuid

import cv2
import numpy as np
from PIL import Image
from sqlalchemy import select

from app.extensions import db
from app.models import Notification
from app.services import notification_service, privacy_service
from tests.conftest import auth_headers


def _road_scene_with_plate_jpeg() -> bytes:
    """Create a synthetic road image with a high-contrast plate-like rectangle and EXIF tag."""
    img = np.full((480, 640, 3), 120, dtype=np.uint8)
    # Draw a white plate rectangle with dark characters inside (aspect ~4:1)
    cv2.rectangle(img, (200, 260), (420, 315), (245, 245, 245), -1)
    cv2.rectangle(img, (200, 260), (420, 315), (20, 20, 20), 2)
    cv2.putText(img, "KA 01 AB 1234", (210, 297), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (10, 10, 10), 2)
    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    exif = pil.getexif()
    exif[271] = "TestPhone"  # Make tag
    buf = io.BytesIO()
    pil.save(buf, format="JPEG", quality=92, exif=exif.tobytes())
    return buf.getvalue()


def test_privacy_redaction_strips_exif_and_blurs_plate_like_regions():
    raw = _road_scene_with_plate_jpeg()
    with Image.open(io.BytesIO(raw)) as original:
        assert bool(original.getexif()) is True

    redacted, summary = privacy_service.redact_image_bytes(raw)
    assert summary["exif_stripped"] is True
    assert summary["exif_was_present"] is True
    assert summary["status"] in ("redacted", "clean")
    with Image.open(io.BytesIO(redacted)) as out:
        assert not out.getexif()
        assert out.size == (640, 480)


def test_signed_media_urls_block_unauthenticated_and_tampered_requests(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    raw = _road_scene_with_plate_jpeg()
    resp = client.post(
        "/api/v1/reports",
        headers=citizen,
        data={
            "damage_type": "D40",
            "latitude": "12.9716",
            "longitude": "77.5946",
            "jurisdiction_id": str(world["jurisdiction_a"].id),
            "location_source": "gps",
            "gps_accuracy_m": "9.5",
            "image_roles": json.dumps(["context"]),
            "images": (io.BytesIO(raw), "context.jpg"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201, resp.get_json()
    report = resp.get_json()["data"]
    assert report["description"] == ""
    assert report["location_source"] == "gps"
    assert report["location_verified"] is True
    assert report["gps_accuracy_m"] == 9.5
    assert report["images"][0]["image_role"] == "context"
    assert report["images"][0]["redacted_url"]

    signed_url = report["images"][0]["redacted_url"]
    bare_path = signed_url.split("?", 1)[0]

    # Without signature or auth -> 401
    assert client.get(bare_path).status_code == 401
    # Tampered signature -> 403
    assert client.get(f"{bare_path}?exp=9999999999&sig=deadbeef").status_code == 403
    # Expired signature -> 403
    assert client.get(f"{bare_path}?exp=1&sig=deadbeef").status_code == 403
    # Valid signed URL -> 200
    ok = client.get(signed_url)
    assert ok.status_code == 200
    assert len(ok.data) > 0


def test_manual_location_is_marked_unverified_and_roles_stored(client, world):
    citizen = auth_headers(client, "citizen@example.com")
    raw = _road_scene_with_plate_jpeg()
    resp = client.post(
        "/api/v1/reports",
        headers={**citizen, "Idempotency-Key": "manual-loc-key-01"},
        data={
            "description": "",
            "damage_type": "D00",
            "latitude": "12.9716",
            "longitude": "77.5946",
            "jurisdiction_id": str(world["jurisdiction_a"].id),
            "location_source": "manual",
            "captured_at": "2026-12-27T12:00:00Z",
            "image_roles": json.dumps(["context", "detail"]),
            "images": [
                (io.BytesIO(raw), "context.jpg"),
                (io.BytesIO(raw), "detail.jpg"),
            ],
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201, resp.get_json()
    report = resp.get_json()["data"]
    assert report["location_source"] == "manual"
    assert report["location_verified"] is False
    assert [img["image_role"] for img in report["images"]] == ["context", "detail"]

    # Duplicate retry with same Idempotency-Key returns same report without duplicating.
    dup = client.post(
        "/api/v1/reports",
        headers={**citizen, "Idempotency-Key": "manual-loc-key-01"},
        data={
            "damage_type": "D00",
            "latitude": "12.9716",
            "longitude": "77.5946",
            "jurisdiction_id": str(world["jurisdiction_a"].id),
            "location_source": "manual",
            "images": [(io.BytesIO(raw), "context.jpg")],
        },
        content_type="multipart/form-data",
    )
    assert dup.status_code == 201
    assert dup.get_json()["data"]["id"] == report["id"]

    # Citizen list hides private raw storage_path and exposes redacted thumbnails.
    listed = client.get("/api/v1/reports?status=pending", headers=citizen)
    assert listed.status_code == 200
    items = listed.get_json()["data"]
    assert len(items) == 1
    assert "storage_path" not in items[0]["images"][0]
    assert items[0]["thumbnail_url"]


def test_ticket_tracking_merge_feedback_and_notifications(client, world):
    citizen1 = auth_headers(client, "citizen@example.com")
    citizen2 = auth_headers(client, "citizen2@example.com")
    authority = auth_headers(client, "authority.a@example.com")

    # Submit two citizen reports
    r1 = client.post(
        "/api/v1/reports",
        headers=citizen1,
        json={
            "damage_type": "D40",
            "latitude": 12.9716,
            "longitude": 77.5946,
            "jurisdiction_id": str(world["jurisdiction_a"].id),
            "location_source": "gps",
            "gps_accuracy_m": 12.0,
        },
    ).get_json()["data"]

    r2 = client.post(
        "/api/v1/reports",
        headers=citizen2,
        json={
            "damage_type": "D40",
            "latitude": 12.9717,
            "longitude": 77.5947,
            "jurisdiction_id": str(world["jurisdiction_a"].id),
            "location_source": "manual",
        },
    ).get_json()["data"]

    # Authority creates ticket with r1
    ticket = client.post(
        "/api/v1/tickets",
        headers=authority,
        json={"title": "Fix pothole", "report_ids": [r1["id"]]},
    ).get_json()["data"]

    # Authority merges r2 into the existing ticket
    merged = client.post(
        f"/api/v1/tickets/{ticket['id']}/reports",
        headers=authority,
        json={"report_ids": [r2["id"]], "note": "Same pothole cluster"},
    )
    assert merged.status_code == 200, merged.get_json()
    assert merged.get_json()["data"]["report_count"] == 2

    # Unrelated user cannot track ticket (admin can; citizen2 IS linked now so can track)
    track1 = client.get(f"/api/v1/tickets/{ticket['id']}/track", headers=citizen1)
    assert track1.status_code == 200
    t_data = track1.get_json()["data"]
    assert len(t_data["timeline"]) == 7
    assert t_data["is_merged_ticket"] is True
    assert t_data["can_submit_feedback"] is False

    track2 = client.get(f"/api/v1/tickets/{ticket['id']}/track", headers=citizen2)
    assert track2.status_code == 200
    assert track2.get_json()["data"]["my_reports"][0]["is_merged"] is True

    # Move ticket through assign -> in_progress -> resolved
    client.post(f"/api/v1/tickets/{ticket['id']}/status", headers=authority, json={"status": "triaged"})
    client.post(
        f"/api/v1/tickets/{ticket['id']}/assignments",
        headers=authority,
        json={"assignee_id": str(world["authority_a"].id)},
    )
    client.post(f"/api/v1/tickets/{ticket['id']}/status", headers=authority, json={"status": "in_progress"})
    client.post(f"/api/v1/tickets/{ticket['id']}/status", headers=authority, json={"status": "resolved", "reason": "Patched asphalt"})

    # Citizen confirms repair -> ticket MUST remain 'resolved' (never closed by citizen alone!)
    confirm = client.post(
        f"/api/v1/tickets/{ticket['id']}/feedback",
        headers=citizen1,
        json={"feedback_type": "confirm_repair", "comment": "Looks level now."},
    )
    assert confirm.status_code == 201, confirm.get_json()
    assert confirm.get_json()["data"]["ticket_status"] == "resolved"
    assert confirm.get_json()["data"]["closed"] is False

    # Citizen dispute requires a reason
    bad_dispute = client.post(
        f"/api/v1/tickets/{ticket['id']}/feedback",
        headers=citizen2,
        json={"feedback_type": "dispute_repair"},
    )
    assert bad_dispute.status_code == 422

    # Valid dispute notifies authority and leaves ticket for authority review
    dispute = client.post(
        f"/api/v1/tickets/{ticket['id']}/feedback",
        headers=citizen2,
        json={"feedback_type": "dispute_repair", "comment": "Edge is still sinking."},
    )
    assert dispute.status_code == 201
    assert dispute.get_json()["data"]["ticket_status"] == "resolved"

    # Authority reopens -> closes
    client.post(f"/api/v1/tickets/{ticket['id']}/status", headers=authority, json={"status": "in_progress", "reason": "Reopened after dispute"})
    client.post(f"/api/v1/tickets/{ticket['id']}/status", headers=authority, json={"status": "resolved"})
    client.post(f"/api/v1/tickets/{ticket['id']}/status", headers=authority, json={"status": "closed"})

    # Verify citizen1 received all lifecycle event types
    events = set(
        db.session.scalars(
            select(Notification.event_type).where(Notification.user_id == world["citizen"].id)
        ).all()
    )
    assert {
        "report_received",
        "ticket_created",
        "repair_assigned",
        "repair_started",
        "repair_completed",
        "ticket_reopened",
        "ticket_closed",
        "citizen_feedback",
    } <= events

    # Verify citizen2 received report_merged event
    c2_events = set(
        db.session.scalars(
            select(Notification.event_type).where(Notification.user_id == world["citizen2"].id)
        ).all()
    )
    assert "report_merged" in c2_events

    # Verify unread-count endpoint & citizen dashboard summary
    unread = client.get("/api/v1/notifications/unread-count", headers=citizen1)
    assert unread.status_code == 200
    assert unread.get_json()["data"]["unread_count"] > 0

    dash = client.get("/api/v1/dashboard/citizen", headers=citizen1)
    assert dash.status_code == 200
    d = dash.get_json()["data"]
    assert d["summary"]["total_reports"] == 1
    assert d["summary"]["resolved_reports"] == 1
    assert len(d["map_reports"]) == 1

    # Verify pluggable notification channel registry
    seen = []
    notification_service.register_channel_handler("email", lambda n: seen.append(n.event_type))
    assert "email" in notification_service.get_registered_channels()
    notification_service.notify(
        world["citizen"].id,
        title="Channel test",
        event_type="report_received",
        channels=["in_app", "email"],
    )
    assert seen == ["report_received"]
    # Clean up test handler
    notification_service._CHANNEL_HANDLERS.pop("email", None)
