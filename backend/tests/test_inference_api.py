"""Phase 2 API, worker, durability and concurrency tests.

A lightweight stub engine replaces the real YOLO models here (real-model checks live in
`test_inference_models.py`). Job functions are called directly; the memory queue records
enqueues so dispatch and retry behaviour can be asserted.
"""
from __future__ import annotations

import io
import threading
import uuid
from datetime import timedelta

import pytest
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from app import create_app
from app.extensions import db
from app.models import (
    AuditLog,
    InferenceJob,
    InferenceJobStatus,
    InferencePrediction,
    InferenceWorker,
    Jurisdiction,
    Notification,
    PredictionDecision,
    PredictionStatus,
    Report,
    ReportImage,
    ReportProcessingStatus,
    UserRole,
    utcnow,
)
from app.services import inference_service, scoring_service
from app.services.inference import engine as engine_module
from app.services.inference import jobs
from app.services.inference import queue as inference_queue
from tests.conftest import _make_user, auth_headers

# --------------------------------------------------------------------------- helpers


def _image_bytes(kind: str = "good") -> bytes:
    import numpy as np

    if kind == "poor":
        image = Image.new("RGB", (160, 120), (8, 8, 8))  # too small, too dark, flat
    else:
        rng = np.random.default_rng(7)
        pixels = rng.integers(60, 200, size=(480, 640, 3), dtype=np.uint8)
        image = Image.fromarray(pixels, "RGB")
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=92)
    return buffer.getvalue()


class StubEngine:
    """Deterministic stand-in for EnsembleDetector."""

    def __init__(self, detections=None):
        self.loaded = True
        self.device = "cpu"
        self.detections = list(detections or [])
        self.fail_first = False
        self.fail_always = False
        self.calls = 0

    model_versions = {"main": "stub-main@1088+tta", "secondary": "stub-secondary@640"}
    ensemble_metadata = {
        "preset": "final",
        "strategy": "stub ensemble",
        "fusion": {"method": "weighted_box_fusion", "iou_threshold": 0.55, "model_weights": [1.0, 1.0]},
    }

    def predict(self, rgb):
        self.calls += 1
        if self.fail_always or (self.fail_first and self.calls == 1):
            raise RuntimeError("simulated inference runtime failure")
        height, width = rgb.shape[:2]
        rows = []
        for cls_id, score, x1, y1, x2, y2 in self.detections:
            rows.append((cls_id, score, min(x1, width - 1.0), min(y1, height - 1.0), min(x2, float(width)), min(y2, float(height))))
        return {
            "detections": rows,
            "raw_counts": {"main": len(rows), "secondary": len(rows), "fused": len(rows)},
            "timings": {"main_ms": 8.0, "secondary_ms": 4.0, "fusion_ms": 0.5, "total_ms": 12.5},
            "ensemble_metadata": self.ensemble_metadata,
            "model_versions": self.model_versions,
        }


DETECTION = (3, 0.91, 100.0, 120.0, 300.0, 260.0)  # D40 pothole, confident


@pytest.fixture()
def stub_engine():
    stub = StubEngine([])
    engine_module.set_engine(stub)
    yield stub
    engine_module.reset_engine()


@pytest.fixture()
def memory_queue(app):
    queue = inference_queue.get_queue()
    assert isinstance(queue, inference_queue.MemoryQueue)
    queue.reset()
    yield queue
    queue.reset()


def _submit(
    client,
    headers,
    jurisdiction_id,
    image: bytes | None = None,
    *,
    key: str | None = None,
    filename: str = "road.jpg",
    description: str = "Deep pothole near the school gate on Main Road.",
    headers_extra: dict | None = None,
):
    data = {
        "description": description,
        "damage_type": "D40",
        "severity_claim": "high",
        "latitude": "12.9716",
        "longitude": "77.5946",
        "jurisdiction_id": str(jurisdiction_id),
        "address_text": "Main Road, near school gate",
    }
    if image is not None:
        data["images"] = (io.BytesIO(image), filename)
    request_headers = {**headers, "Idempotency-Key": key} if key else dict(headers)
    if headers_extra:
        request_headers.update(headers_extra)
    return client.post(
        "/api/v1/reports", headers=request_headers, data=data, content_type="multipart/form-data"
    )


def _count(model, *where) -> int:
    statement = select(func.count()).select_from(model)
    for condition in where:
        statement = statement.where(condition)
    return int(db.session.scalar(statement) or 0)


def _job_for(report_id: str) -> InferenceJob:
    db.session.expire_all()
    return db.session.scalar(select(InferenceJob).where(InferenceJob.report_id == uuid.UUID(report_id)))


def _run_job(report_id: str, worker_id: str = "test-worker") -> str:
    job = _job_for(report_id)
    outcome = jobs.process_inference_job(str(job.id), worker_id=worker_id)
    db.session.expire_all()
    return outcome


def _predictions(client, headers, report_id: str) -> dict:
    response = client.get(f"/api/v1/reports/{report_id}/predictions", headers=headers)
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


def _status(client, headers, report_id: str) -> dict:
    response = client.get(f"/api/v1/reports/{report_id}/status", headers=headers)
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


REQUIRED_KEYS = {
    "report_id",
    "processing_status",
    "detected_damage",
    "damage_categories",
    "bounding_boxes",
    "class_labels",
    "confidence_scores",
    "ensemble_metadata",
    "model_versions",
    "inference_duration",
    "image_quality_warnings",
    "requires_manual_review",
}


# --------------------------------------------------------------------------- happy path (A)


def test_multipart_submission_returns_immediately_and_enqueues_job(client, world, stub_engine, memory_queue):
    citizen = auth_headers(client, "citizen@example.com")
    response = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes(), key="submit-key-1")
    assert response.status_code == 201, response.get_json()
    report = response.get_json()["data"]

    # The HTTP response is immediate: queued status, no prediction yet.
    assert report["processing_status"] == "queued"
    assert report["prediction"] is None
    assert len(report["images"]) == 1
    assert report["images"][0]["is_primary"] is True
    assert report["status"] == "linked_to_ticket"
    assert report["ticket"] is not None  # Phase 4: first report links a ticket

    status = _status(client, citizen, report["id"])
    assert status["processing_status"] == "queued"
    assert status["images_total"] == 1
    assert len(status["jobs"]) == 1
    assert status["jobs"][0]["status"] == "queued"
    assert status["jobs"][0]["attempts"] == 0

    # The outbox row was handed to the queue exactly once.
    assert len(memory_queue.enqueued) == 1
    assert memory_queue.enqueued[0]["job_id"] == status["jobs"][0]["id"]
    assert memory_queue.enqueued[0]["attempt"] == 1

    pending = _predictions(client, citizen, report["id"])
    assert REQUIRED_KEYS <= set(pending)
    assert pending["detected_damage"] is None
    assert pending["bounding_boxes"] == []
    assert pending["decision"] is None
    assert stub_engine.calls == 0  # inference did not run in the request


def test_worker_persists_predictions_preview_and_notifies(client, world, stub_engine, memory_queue):
    stub_engine.detections = [DETECTION]
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes()).get_json()["data"]

    assert _run_job(report["id"]) == "succeeded"

    job = _job_for(report["id"])
    assert job.status == InferenceJobStatus.SUCCEEDED
    assert job.attempts == 1
    assert job.finished_at is not None
    assert job.worker_id == "test-worker"

    data = _predictions(client, citizen, report["id"])
    assert REQUIRED_KEYS <= set(data)
    assert data["report_id"] == report["id"]
    assert data["processing_status"] == "completed"
    assert data["decision"] == PredictionDecision.DAMAGE_DETECTED.value
    assert data["detected_damage"] is True
    assert data["detected_damage_type"] == "D40"
    assert data["damage_categories"] == ["D40"]
    assert data["class_labels"] == ["Pothole"]
    assert data["confidence_scores"] == [0.91]
    assert len(data["bounding_boxes"]) == 1
    box = data["bounding_boxes"][0]
    assert box["class_code"] == "D40" and box["confidence"] == 0.91
    assert box["x_min"] == 100.0 and box["y_max"] == 260.0
    assert data["ensemble_metadata"]["fusion"]["iou_threshold"] == 0.55
    assert data["model_versions"]["main"].startswith("stub-main")
    assert data["inference_duration"]["milliseconds"] == 12.5
    assert data["image_quality_warnings"] == []
    assert data["requires_manual_review"] is False
    assert data["manual_review"]["requested"] is False

    # Annotated preview exists and is served as JPEG; the original evidence is unchanged.
    assert data["annotated_preview_url"]
    preview = client.get(data["annotated_preview_url"])
    assert preview.status_code == 200 and preview.mimetype == "image/jpeg"
    assert preview.data[:2] == b"\xff\xd8"
    original_url = report["images"][0]["url"]
    original = client.get(original_url)
    assert original.status_code == 200 and original.data == _image_bytes()

    # Aggregates and notifications.
    assert _status(client, citizen, report["id"])["processing_status"] == "completed"
    detail = client.get(f"/api/v1/reports/{report['id']}", headers=citizen).get_json()["data"]
    assert detail["processing_status"] == "completed"
    assert detail["prediction"]["decision"] == "damage_detected"
    assert detail["prediction"]["annotated_preview_url"] == data["annotated_preview_url"]
    # Model output never changes the citizen's claim or the ticket scoring data.
    assert detail["status"] == "linked_to_ticket"
    assert detail["severity_claim"] == "high"
    assert detail["ticket"] is not None
    assert detail["ticket"]["priority"] == report["ticket"]["priority"]

    notifications = db.session.scalars(
        select(Notification).where(Notification.user_id == world["citizen"].id)
    ).all()
    assert any("Image analysis complete" in item.title for item in notifications)
    assert _count(AuditLog, AuditLog.action == "inference.completed") == 1
    assert stub_engine.calls == 1


# --------------------------------------------------------------------------- no damage (B)


def test_no_damage_case_allows_manual_review_without_claiming_road_is_clean(
    client, world, stub_engine, memory_queue
):
    stub_engine.detections = []
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes()).get_json()["data"]
    assert _run_job(report["id"]) == "succeeded"

    data = _predictions(client, citizen, report["id"])
    assert REQUIRED_KEYS <= set(data)
    assert data["processing_status"] == "completed"
    assert data["decision"] == "no_damage_detected"
    assert data["decision_message"] == "No damage detected in this image."
    assert data["detected_damage"] is False
    assert data["detected_damage_type"] is None
    assert data["bounding_boxes"] == [] and data["damage_categories"] == []
    assert data["annotated_preview_url"] is None
    assert data["requires_manual_review"] is False
    assert "damage-free" not in (data["decision_message"] or "").lower()

    notification = db.session.scalar(
        select(Notification).where(
            Notification.user_id == world["citizen"].id,
            Notification.event_type == "ai_processing_completed",
        )
    )
    assert "No damage detected in this image." in notification.body
    assert "does not confirm that the road is damage-free" in notification.body

    # The citizen can ask for a manual review.
    review = client.post(
        f"/api/v1/reports/{report['id']}/manual-review", headers=citizen, json={"reason": "The photo shows a small crack."}
    )
    assert review.status_code == 200, review.get_json()
    payload = review.get_json()["data"]
    assert payload["requires_manual_review"] is True
    assert payload["manual_review"]["requested"] is True
    assert payload["manual_review"]["reason"] == "The photo shows a small crack."
    assert payload["already_requested"] is False

    # Repeating the request is idempotent (no duplicate notifications).
    again = client.post(f"/api/v1/reports/{report['id']}/manual-review", headers=citizen, json={})
    assert again.status_code == 200
    assert again.get_json()["data"]["already_requested"] is True

    db.session.expire_all()
    authority_notifications = db.session.scalars(
        select(Notification).where(
            Notification.user_id == world["authority_a"].id,
            Notification.event_type == "manual_review_requested",
        )
    ).all()
    assert len(authority_notifications) == 1
    assert "Manual review requested" in authority_notifications[0].title
    # Authority in the other jurisdiction is not notified.
    assert _count(Notification, Notification.user_id == world["authority_b"].id) == 0

    detail = client.get(f"/api/v1/reports/{report['id']}", headers=citizen).get_json()["data"]
    assert detail["requires_manual_review"] is True
    assert detail["manual_review"]["requested"] is True
    assert detail["status"] == "linked_to_ticket"
    assert _predictions(client, citizen, report["id"])["requires_manual_review"] is True
    assert _count(AuditLog, AuditLog.action == "report.manual_review_requested") == 1


def test_manual_review_is_reporter_only_and_for_open_reports(client, world, stub_engine, memory_queue):
    stub_engine.detections = []
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes()).get_json()["data"]

    other_citizen = auth_headers(client, "citizen2@example.com")
    other = client.post(f"/api/v1/reports/{report['id']}/manual-review", headers=other_citizen, json={})
    assert other.status_code in (403, 404)

    authority = auth_headers(client, "authority.a@example.com")
    by_authority = client.post(f"/api/v1/reports/{report['id']}/manual-review", headers=authority, json={})
    assert by_authority.status_code == 403

    ticket_id = report["ticket"]["id"]
    client.post(f"/api/v1/tickets/{ticket_id}/status", headers=authority, json={"status": "triaged"})
    client.post(f"/api/v1/tickets/{ticket_id}/status", headers=authority, json={"status": "rejected"})
    withdrawn = client.post(f"/api/v1/reports/{report['id']}/manual-review", headers=citizen, json={})
    assert withdrawn.status_code == 409


# --------------------------------------------------------------------------- poor quality / uncertain (C)


def test_poor_quality_image_goes_to_manual_review_with_reasons(client, world, stub_engine, memory_queue):
    stub_engine.detections = [DETECTION]  # even a confident box cannot bypass quality gates
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes("poor")).get_json()["data"]
    assert _run_job(report["id"]) == "succeeded"

    data = _predictions(client, citizen, report["id"])
    assert data["processing_status"] == "completed"
    assert data["decision"] == "manual_review"
    assert data["requires_manual_review"] is True
    assert "manual review" in data["decision_message"].lower()
    warning_codes = {item["code"] for item in data["image_quality_warnings"]}
    assert {"low_resolution", "too_dark"} <= warning_codes
    assert all(item["image_id"] == report["images"][0]["id"] for item in data["image_quality_warnings"])

    detail = client.get(f"/api/v1/reports/{report['id']}", headers=citizen).get_json()["data"]
    assert detail["processing_status"] == "completed"
    assert detail["requires_manual_review"] is True
    assert detail["status"] == "linked_to_ticket"

    notification = db.session.scalar(
        select(Notification).where(
            Notification.user_id == world["citizen"].id,
            Notification.event_type == "ai_processing_completed",
        )
    )
    assert "Manual review needed" in notification.title


def test_low_confidence_detection_is_uncertain_and_needs_manual_review(client, world, stub_engine, memory_queue):
    stub_engine.detections = [(3, 0.15, 100.0, 120.0, 300.0, 260.0)]  # between 0.10 and 0.25
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes()).get_json()["data"]
    assert _run_job(report["id"]) == "succeeded"

    data = _predictions(client, citizen, report["id"])
    assert data["decision"] == "manual_review"
    assert data["detected_damage"] is False
    assert data["requires_manual_review"] is True
    assert data["bounding_boxes"] == []
    stored = db.session.scalar(select(InferencePrediction).where(InferencePrediction.report_id == uuid.UUID(report["id"])))
    assert any(reason["code"] == "low_confidence_detections" for reason in stored.decision_reasons)
    assert data["damage_categories"] == []


# --------------------------------------------------------------------------- idempotency


def test_idempotency_key_prevents_duplicate_reports_jobs_and_uploads(client, world, stub_engine, memory_queue):
    citizen = auth_headers(client, "citizen@example.com")
    image = _image_bytes()
    first = _submit(client, citizen, world["jurisdiction_a"].id, image, key="dup-key-1")
    second = _submit(client, citizen, world["jurisdiction_a"].id, image, key="dup-key-1")
    assert first.status_code == 201 and second.status_code == 201
    assert first.get_json()["data"]["id"] == second.get_json()["data"]["id"]

    db.session.expire_all()
    assert _count(Report) == 1
    assert _count(ReportImage) == 1
    assert _count(InferenceJob) == 1
    assert len(memory_queue.enqueued) == 1

    # Same key from a different citizen is a conflict, not a data leak.
    other = auth_headers(client, "citizen2@example.com")
    conflict = _submit(client, other, world["jurisdiction_a"].id, image, key="dup-key-1")
    assert conflict.status_code == 409

    # Header and body keys must agree; over-long keys are rejected.
    mismatch = _submit(client, citizen, world["jurisdiction_a"].id, image, key="key-a", headers_extra={"X-Test": "1"})
    assert mismatch.status_code == 201
    long_key = _submit(client, citizen, world["jurisdiction_a"].id, image, key="k" * 65)
    assert long_key.status_code == 422
    bad_mismatch = client.post(
        "/api/v1/reports",
        headers={**citizen, "Idempotency-Key": "header-key"},
        data={
            "description": "Mismatch between header and form key.",
            "latitude": "12.9716",
            "longitude": "77.5946",
            "jurisdiction_id": str(world["jurisdiction_a"].id),
            "client_uuid": "form-key",
        },
        content_type="multipart/form-data",
    )
    assert bad_mismatch.status_code == 422


def test_json_report_idempotency_keeps_existing_contract(client, world, stub_engine, memory_queue):
    citizen = auth_headers(client, "citizen@example.com")
    payload = {
        "description": "No photo yet, just the form submission.",
        "latitude": 12.9716,
        "longitude": 77.5946,
        "jurisdiction_id": str(world["jurisdiction_a"].id),
        "client_uuid": "json-key-1",
    }
    first = client.post("/api/v1/reports", headers=citizen, json=payload)
    second = client.post("/api/v1/reports", headers=citizen, json=payload)
    assert first.status_code == 201 and second.status_code == 201
    assert first.get_json()["data"]["id"] == second.get_json()["data"]["id"]
    report = first.get_json()["data"]
    assert report["processing_status"] == "no_images"
    assert report["prediction"] is None
    assert _count(Report) == 1 and _count(InferenceJob) == 0
    assert len(memory_queue.enqueued) == 0

    data = _predictions(client, citizen, report["id"])
    assert REQUIRED_KEYS <= set(data)
    assert data["processing_status"] == "no_images"
    assert data["detected_damage"] is None
    assert data["decision"] is None
    assert data["bounding_boxes"] == []
    assert data["inference_duration"] is None
    assert data["ensemble_metadata"]["fusion"]["method"] == "weighted_box_fusion"
    assert data["model_versions"]["main"]


def test_add_image_after_json_report_creates_job(client, world, stub_engine, memory_queue):
    citizen = auth_headers(client, "citizen@example.com")
    report = client.post(
        "/api/v1/reports",
        headers=citizen,
        json={
            "description": "Report submitted first, photo added later.",
            "latitude": 12.9716,
            "longitude": 77.5946,
            "jurisdiction_id": str(world["jurisdiction_a"].id),
        },
    ).get_json()["data"]
    assert report["processing_status"] == "no_images"

    uploaded = client.post(
        f"/api/v1/reports/{report['id']}/images",
        headers=citizen,
        data={"file": (io.BytesIO(_image_bytes()), "road.jpg")},
    )
    assert uploaded.status_code == 201, uploaded.get_json()
    data = uploaded.get_json()["data"]
    assert data["processing_status"] == "queued"
    assert len(memory_queue.enqueued) == 1
    assert _count(InferenceJob, InferenceJob.report_id == uuid.UUID(report["id"])) == 1


# --------------------------------------------------------------------------- concurrency


def test_concurrent_submissions_with_same_idempotency_key_create_one_report(tmp_path):
    application = create_app(
        "testing",
        {
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'concurrent.db').as_posix()}",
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
        _make_user("citizen@example.com", UserRole.CITIZEN, "Citizen One")
        jurisdiction_id = str(jurisdiction.id)

        client = application.test_client()
        headers = auth_headers(client, "citizen@example.com")
        image = _image_bytes()
        key = "concurrent-key-0001"
        barrier = threading.Barrier(4)
        results: list[tuple[int, dict]] = []
        errors: list[BaseException] = []
        lock = threading.Lock()

        def submit() -> None:
            local_client = application.test_client()
            try:
                barrier.wait(timeout=15)
                response = _submit(local_client, headers, jurisdiction_id, image, key=key)
                with lock:
                    results.append((response.status_code, response.get_json()))
            except BaseException as exc:  # noqa: BLE001
                with lock:
                    errors.append(exc)

        threads = [threading.Thread(target=submit) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=90)
        assert not errors, errors
        assert len(results) == 4
        assert all(status == 201 for status, _ in results), results
        ids = {body["data"]["id"] for _, body in results}
        assert len(ids) == 1, ids

        db.session.expire_all()
        assert _count(Report) == 1
        assert _count(ReportImage) == 1
        assert _count(InferenceJob) == 1
        queue = inference_queue.get_queue()
        assert len(queue.enqueued) == 1

        db.session.remove()
        db.engine.dispose()


# --------------------------------------------------------------------------- worker crash / retries


def test_worker_crash_recovery_reprocesses_stale_running_job(client, world, stub_engine, memory_queue):
    stub_engine.detections = [DETECTION]
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes()).get_json()["data"]

    # A worker claims the job, then dies before finishing.
    job = _job_for(report["id"])
    claimed = jobs.claim_job(job.id, "dead-worker")
    assert claimed is not None and claimed.status == InferenceJobStatus.RUNNING
    assert claimed.attempts == 1
    claimed.started_at = utcnow() - timedelta(hours=2)
    db.session.commit()

    recovered = jobs.recover_stale_jobs()
    assert recovered["recovered_running"] == 1
    assert recovered["dispatched"] == 1
    db.session.expire_all()
    job = _job_for(report["id"])
    assert job.status == InferenceJobStatus.QUEUED
    assert job.worker_id is None
    assert "worker_lost" in (job.last_error or "")
    assert len(memory_queue.enqueued) == 2
    assert memory_queue.enqueued[-1]["attempt"] == 2

    assert _run_job(report["id"], worker_id="new-worker") == "succeeded"
    db.session.expire_all()
    job = _job_for(report["id"])
    assert job.status == InferenceJobStatus.SUCCEEDED
    assert job.attempts == 2 and job.worker_id == "new-worker"
    assert _count(InferencePrediction, InferencePrediction.report_id == uuid.UUID(report["id"])) == 1


def test_worker_crash_with_exhausted_attempts_marks_failed(client, world, stub_engine, memory_queue):
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes()).get_json()["data"]
    job = _job_for(report["id"])
    claimed = jobs.claim_job(job.id, "dead-worker")
    claimed.attempts = claimed.max_attempts
    claimed.started_at = utcnow() - timedelta(hours=2)
    db.session.commit()

    recovered = jobs.recover_stale_jobs()
    assert recovered["failed"] == 1
    db.session.expire_all()
    job = _job_for(report["id"])
    assert job.status == InferenceJobStatus.FAILED
    assert "worker_lost" in (job.last_error or "")

    prediction = db.session.scalar(
        select(InferencePrediction).where(InferencePrediction.report_id == uuid.UUID(report["id"]))
    )
    assert prediction.status == PredictionStatus.FAILED
    assert prediction.decision == PredictionDecision.FAILED
    assert prediction.requires_manual_review is True
    detail = _predictions(client, citizen, report["id"])
    assert detail["processing_status"] == "failed"
    assert detail["decision"] == "failed"
    assert detail["requires_manual_review"] is True
    assert detail["detected_damage"] is None


def test_lost_queue_entry_is_requeued_after_stale_timeout(client, world, stub_engine, memory_queue):
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes()).get_json()["data"]
    job = _job_for(report["id"])
    # The queue forgot the job (Redis restart): simulate by forgetting it in the memory queue.
    memory_queue.reset()
    job.enqueued_at = utcnow() - timedelta(hours=2)
    db.session.commit()

    recovered = jobs.recover_stale_jobs()
    assert recovered["requeued_missing"] == 1
    assert recovered["dispatched"] == 1
    db.session.expire_all()
    job = _job_for(report["id"])
    assert job.status == InferenceJobStatus.QUEUED
    assert "queue_entry_lost" in (job.last_error or "")
    assert len(memory_queue.enqueued) == 1


def test_retryable_failure_requeues_then_succeeds_without_duplicates(client, world, stub_engine, memory_queue):
    stub_engine.detections = [DETECTION]
    stub_engine.fail_first = True
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes()).get_json()["data"]

    with pytest.raises(jobs.RetryableInferenceError):
        _run_job(report["id"], worker_id="worker-1")

    db.session.expire_all()
    job = _job_for(report["id"])
    assert job.status == InferenceJobStatus.PENDING
    assert job.attempts == 1
    assert job.worker_id is None
    assert job.next_attempt_at is not None
    assert "inference_failed" in (job.last_error or "")
    assert _count(InferencePrediction) == 0
    assert _count(Notification, Notification.event_type == "ai_processing_completed") == 0
    detail = client.get(f"/api/v1/reports/{report['id']}", headers=citizen).get_json()["data"]
    assert detail["processing_status"] == "queued"

    # Backoff has not elapsed: dispatch does nothing yet.
    assert jobs.dispatch_pending_jobs()["dispatched"] == 0

    # Make the retry due and dispatch it: attempt 2 gets its own queue message.
    job.next_attempt_at = utcnow() - timedelta(seconds=1)
    db.session.commit()
    dispatched = jobs.dispatch_pending_jobs()
    assert dispatched["dispatched"] == 1
    db.session.expire_all()
    job = _job_for(report["id"])
    assert job.status == InferenceJobStatus.QUEUED
    assert len(memory_queue.enqueued) == 2
    assert memory_queue.enqueued[-1]["attempt"] == 2

    assert _run_job(report["id"], worker_id="worker-2") == "succeeded"
    db.session.expire_all()
    job = _job_for(report["id"])
    assert job.status == InferenceJobStatus.SUCCEEDED and job.attempts == 2
    assert _count(InferencePrediction, InferencePrediction.report_id == uuid.UUID(report["id"])) == 1
    assert _count(AuditLog, AuditLog.action == "inference.completed") == 1
    notifications = db.session.scalars(
        select(Notification).where(
            Notification.user_id == world["citizen"].id,
            Notification.event_type == "ai_processing_completed",
        )
    ).all()
    assert len(notifications) == 1


def test_exhausted_attempts_mark_job_failed_and_request_manual_review(client, world, stub_engine, memory_queue):
    stub_engine.fail_always = True
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes()).get_json()["data"]

    outcomes = []
    for attempt in range(1, 4):
        job = _job_for(report["id"])
        job.next_attempt_at = None
        db.session.commit()
        try:
            outcomes.append(_run_job(report["id"], worker_id=f"worker-{attempt}"))
        except jobs.RetryableInferenceError:
            outcomes.append("retry")
            continue
    assert outcomes == ["retry", "retry", "failed"]

    db.session.expire_all()
    job = _job_for(report["id"])
    assert job.status == InferenceJobStatus.FAILED
    assert job.attempts == job.max_attempts == 3
    prediction = db.session.scalar(
        select(InferencePrediction).where(InferencePrediction.report_id == uuid.UUID(report["id"])))
    assert prediction.status == PredictionStatus.FAILED
    assert prediction.requires_manual_review is True
    data = _predictions(client, citizen, report["id"])
    assert data["processing_status"] == "failed"
    assert data["decision"] == "failed"
    assert data["requires_manual_review"] is True
    notifications = db.session.scalars(
        select(Notification).where(
            Notification.user_id == world["citizen"].id,
            Notification.event_type == "ai_processing_completed",
        )
    ).all()
    assert len(notifications) == 1


def test_permanent_failure_unreadable_image_marks_failed_for_manual_review(
    app, client, world, stub_engine, memory_queue
):
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes()).get_json()["data"]

    # Corrupt the stored original after upload to simulate an unreadable file.
    image_row = db.session.scalar(select(ReportImage).where(ReportImage.report_id == uuid.UUID(report["id"])))
    stored_path = (app.config["UPLOAD_FOLDER"]).rstrip("/\\") + "/" + image_row.storage_path
    with open(stored_path, "wb") as handle:
        handle.write(b"this is not a decodable image")

    assert _run_job(report["id"]) == "failed"
    db.session.expire_all()
    job = _job_for(report["id"])
    assert job.status == InferenceJobStatus.FAILED
    assert job.attempts == 1  # permanent errors are not retried
    assert "image_unreadable" in (job.last_error or "")
    prediction = db.session.scalar(
        select(InferencePrediction).where(InferencePrediction.report_id == uuid.UUID(report["id"])))
    assert prediction.status == PredictionStatus.FAILED
    assert prediction.requires_manual_review is True
    data = _predictions(client, citizen, report["id"])
    assert data["processing_status"] == "failed"
    assert data["requires_manual_review"] is True
    assert "manual review" in data["decision_message"].lower()


def test_duplicate_job_execution_is_ignored(client, world, stub_engine, memory_queue):
    stub_engine.detections = [DETECTION]
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes()).get_json()["data"]

    assert _run_job(report["id"], worker_id="worker-1") == "succeeded"
    assert _run_job(report["id"], worker_id="worker-2") == "duplicate"

    db.session.expire_all()
    assert _count(InferencePrediction, InferencePrediction.report_id == uuid.UUID(report["id"])) == 1
    assert _count(AuditLog, AuditLog.action == "inference.completed") == 1
    assert _count(Notification, Notification.event_type == "ai_processing_completed") == 1
    assert stub_engine.calls == 1  # the duplicate never reached the model


def test_database_commit_failure_rolls_back_and_retries_without_duplicates(
    client, world, stub_engine, memory_queue, monkeypatch
):
    stub_engine.detections = [DETECTION]
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes()).get_json()["data"]

    original_commit = db.session.commit
    state = {"calls": 0}

    def flaky_commit():
        state["calls"] += 1
        # commit 1 = claim_job, commit 2 = persist prediction/job/report/notification
        if state["calls"] == 2:
            raise OperationalError("COMMIT", {}, Exception("simulated database failure"))
        return original_commit()

    monkeypatch.setattr(db.session, "commit", flaky_commit)
    with pytest.raises(jobs.RetryableInferenceError):
        _run_job(report["id"], worker_id="worker-1")
    monkeypatch.setattr(db.session, "commit", original_commit)

    db.session.expire_all()
    job = _job_for(report["id"])
    assert job.status == InferenceJobStatus.PENDING
    assert job.attempts == 1
    assert job.next_attempt_at is not None
    assert "database_error" in (job.last_error or "")
    # The failed transaction left nothing behind.
    assert _count(InferencePrediction) == 0
    assert _count(Notification, Notification.event_type == "ai_processing_completed") == 0
    assert _count(AuditLog, AuditLog.action == "inference.completed") == 0

    job.next_attempt_at = None
    db.session.commit()
    assert _run_job(report["id"], worker_id="worker-2") == "succeeded"
    db.session.expire_all()
    job = _job_for(report["id"])
    assert job.status == InferenceJobStatus.SUCCEEDED and job.attempts == 2
    assert _count(InferencePrediction, InferencePrediction.report_id == uuid.UUID(report["id"])) == 1
    assert _count(AuditLog, AuditLog.action == "inference.completed") == 1
    assert _count(Notification, Notification.event_type == "ai_processing_completed") == 1


def test_failed_enqueue_returns_job_to_pending_for_the_relay(client, world, stub_engine, memory_queue, monkeypatch):
    citizen = auth_headers(client, "citizen@example.com")

    def broken_enqueue(job_id, attempt):
        raise ConnectionError("simulated Redis outage")

    monkeypatch.setattr(memory_queue, "enqueue", broken_enqueue)
    response = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes())
    assert response.status_code == 201  # the report is still accepted
    report = response.get_json()["data"]
    assert report["processing_status"] == "queued"

    job = _job_for(report["id"])
    assert job.status == InferenceJobStatus.PENDING  # durable outbox row remains
    assert "enqueue_failed" in (job.last_error or "")

    # Redis is back: the relay/worker sweep dispatches the pending outbox row.
    monkeypatch.undo()
    result = jobs.dispatch_pending_jobs()
    assert result["dispatched"] == 1
    db.session.expire_all()
    assert _job_for(report["id"]).status == InferenceJobStatus.QUEUED
    assert len(memory_queue.enqueued) == 1


# --------------------------------------------------------------------------- access control and health


def test_status_and_predictions_follow_existing_authorization(client, world, stub_engine, memory_queue):
    citizen = auth_headers(client, "citizen@example.com")
    report = _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes()).get_json()["data"]

    anonymous = client.get(f"/api/v1/reports/{report['id']}/status")
    assert anonymous.status_code == 401
    anonymous_pred = client.get(f"/api/v1/reports/{report['id']}/predictions")
    assert anonymous_pred.status_code == 401

    other_citizen = auth_headers(client, "citizen2@example.com")
    assert client.get(f"/api/v1/reports/{report['id']}/status", headers=other_citizen).status_code == 403
    assert client.get(f"/api/v1/reports/{report['id']}/predictions", headers=other_citizen).status_code == 403

    other_jurisdiction = auth_headers(client, "authority.b@example.com")
    assert client.get(f"/api/v1/reports/{report['id']}/status", headers=other_jurisdiction).status_code == 403

    same_jurisdiction = auth_headers(client, "authority.a@example.com")
    assert client.get(f"/api/v1/reports/{report['id']}/status", headers=same_jurisdiction).status_code == 200
    assert client.get(f"/api/v1/reports/{report['id']}/predictions", headers=same_jurisdiction).status_code == 200

    admin = auth_headers(client, "admin@example.com")
    assert client.get(f"/api/v1/reports/{report['id']}/status", headers=admin).status_code == 200

    limited_admin = auth_headers(client, "limited.admin@example.com")
    assert client.get(f"/api/v1/reports/{report['id']}/status", headers=limited_admin).status_code == 403


def test_health_endpoints_report_inference_and_worker_state(app, client, world, stub_engine, memory_queue):
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    payload = health.get_json()["data"]
    assert payload["status"] == "ok"
    inference = payload["inference"]
    assert inference["queue_backend"] == "memory"
    assert inference["queue_reachable"] is True
    assert inference["status"] == "ok"

    detail = client.get("/api/v1/health/inference").get_json()["data"]
    assert detail["status"] == "ok"
    assert detail["queue"]["backend"] == "memory"
    assert detail["settings"]["wbf_iou"] == 0.55
    assert detail["settings"]["confidence_threshold"] == 0.25
    assert detail["engine"]["main_weights"] == "yolo26s(1024).pt"
    assert detail["engine"]["engine_loaded_in_this_process"] is True
    assert detail["jobs"]["total"] == 0

    # A worker heartbeat marks the worker healthy; a stale heartbeat marks it unhealthy.
    jobs.register_worker("test-worker-1", device="cpu", queue_backend="memory", engine_loaded=True)
    detail = client.get("/api/v1/health/inference").get_json()["data"]
    assert detail["workers"]["active"] == 1 and detail["workers"]["total"] == 1
    worker = db.session.scalar(select(InferenceWorker).where(InferenceWorker.worker_id == "test-worker-1"))
    assert worker.is_healthy(stale_after_seconds=60) is True

    worker.last_heartbeat_at = utcnow() - timedelta(minutes=10)
    db.session.commit()
    detail = client.get("/api/v1/health/inference").get_json()["data"]
    assert detail["workers"]["active"] == 0 and detail["workers"]["stale"] == 1
    assert detail["workers"]["items"][0]["healthy"] is False

    # With a queued job and no healthy worker, the summary reports degradation.
    citizen = auth_headers(client, "citizen@example.com")
    _submit(client, citizen, world["jurisdiction_a"].id, _image_bytes())
    summary = client.get("/api/v1/health").get_json()["data"]["inference"]
    assert summary["status"] == "degraded"
    assert "no_active_worker" in summary["degraded_reasons"]
    assert summary["jobs_queued"] == 1
