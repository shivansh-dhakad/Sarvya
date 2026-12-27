"""Model and algorithm tests for the Phase 2 inference service.

The real-model tests load both YOLO26s models once per module (CPU inference takes a few
seconds). Algorithm tests (WBF, preprocessing, quality, decision logic, RQ queue contract)
use small synthetic inputs.
"""
from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.config.settings import BASE_DIR
from app.services.inference import engine as engine_module
from app.services.inference.config import InferenceSettings
from app.services.inference.detector import EnsembleDetector, sha256_file
from app.services.inference.predictions import (
    NO_DAMAGE_MESSAGE,
    decide,
    normalize_detections,
)
from app.services.inference.preprocess import decode_rgb, prepare_working_copy
from app.services.inference.quality import assess_image_quality
from app.services.inference.wbf import wbf_image

FIXTURES = Path(__file__).parent / "fixtures"
MAIN_WEIGHTS = BASE_DIR / "models" / "yolo26s(1024).pt"
SECOND_WEIGHTS = BASE_DIR / "models" / "yolo26s(640).pt"

# Hashes recorded from the delivered weights; the tests prove the weights were not modified.
MAIN_SHA256 = "70f3f8e9684ca0f9d1142d5d73856c3e4e4b651f8877c8e8e90937992d074c9f"
SECOND_SHA256 = "fca632480f4c3dace6a4f9a3f5932c4ed356a18138cd5a6f096e5073b05da39b"


def _settings(**overrides) -> InferenceSettings:
    base = dict(
        device="cpu",
        main_weights=str(MAIN_WEIGHTS),
        secondary_weights=str(SECOND_WEIGHTS),
        warmup_enabled=False,
        preview_enabled=False,
    )
    base.update(overrides)
    return InferenceSettings(**base)


@pytest.fixture(scope="module")
def detector():
    instance = EnsembleDetector(_settings(warmup_enabled=True)).load()
    instance.warmup()
    yield instance


@pytest.fixture(scope="module")
def sample_rgb():
    raw = (FIXTURES / "img_000012.jpg").read_bytes()
    rgb, _ = decode_rgb(raw)
    return rgb


# --------------------------------------------------------------------------- weights and loading


def test_model_weights_are_present_and_unchanged():
    assert MAIN_WEIGHTS.is_file() and SECOND_WEIGHTS.is_file()
    assert sha256_file(MAIN_WEIGHTS) == MAIN_SHA256
    assert sha256_file(SECOND_WEIGHTS) == SECOND_SHA256


def test_both_models_load_with_reference_configuration(detector):
    assert detector.loaded is True
    assert detector.main is not None and detector.second is not None
    assert detector.device == "cpu"  # no GPU assumed
    # Classes come from the model's own class mapping, in model order.
    assert detector.class_codes == ("D00", "D10", "D20", "D40")
    assert detector.class_names_from_model["D00"] == "Longitudinal crack"
    assert detector.class_names_from_model["D40"] == "Pothole"

    meta = detector.ensemble_metadata
    assert meta["main"]["imgsz"] == 1088 and meta["main"]["tta"] is True
    assert meta["secondary"]["imgsz"] == 640 and meta["secondary"]["tta"] is False
    assert meta["main"]["nms_iou"] == 0.45 and meta["secondary"]["nms_iou"] == 0.45
    assert meta["main"]["raw_conf"] == 0.001
    assert meta["fusion"]["method"] == "weighted_box_fusion"
    assert meta["fusion"]["iou_threshold"] == 0.55
    assert meta["fusion"]["model_weights"] == [1.0, 1.0]
    assert meta["fusion"]["max_detections"] == 100
    assert meta["class_mapping"] == {"0": "D00", "1": "D10", "2": "D20", "3": "D40"}

    versions = detector.model_versions
    assert versions["main"].startswith("yolo26s(1024).pt@imgsz1088+tta")
    assert versions["secondary"].startswith("yolo26s(640).pt@imgsz640")
    assert versions["weights_sha256"] == {"main": MAIN_SHA256, "secondary": SECOND_SHA256}


def test_warmup_ran(detector):
    assert detector.warmed_up is True
    assert detector.warmup_seconds is not None and detector.warmup_seconds > 0
    assert detector.load_seconds is not None and detector.load_seconds > 0


def test_engine_loads_models_once_per_process():
    engine_module.reset_engine()
    try:
        first = engine_module.get_engine(_settings())
        second = engine_module.get_engine(_settings())
        assert first is second
        assert engine_module.engine_loaded() is True
        assert first.main is first.main and first.second is first.second
    finally:
        engine_module.reset_engine()
    assert engine_module.engine_loaded() is False


# --------------------------------------------------------------------------- ensemble output


def test_ensemble_output_is_valid_on_sample_image(detector, sample_rgb):
    height, width = sample_rgb.shape[:2]
    output = detector.predict(sample_rgb)
    assert set(output) >= {"detections", "raw_counts", "timings", "ensemble_metadata", "model_versions"}
    detections = output["detections"]
    assert isinstance(detections, list)
    assert len(detections) > 0, "the delivered road-damage sample should produce detections"
    assert len(detections) <= 100
    assert output["raw_counts"]["main"] > 0
    assert output["raw_counts"]["secondary"] > 0
    assert output["raw_counts"]["fused"] == len(detections)
    assert output["timings"]["total_ms"] > 0
    assert output["timings"]["main_ms"] > 0 and output["timings"]["secondary_ms"] > 0

    previous_score = None
    for row in detections:
        assert len(row) == 6
        cls_id, score, x1, y1, x2, y2 = row
        assert isinstance(cls_id, int) and 0 <= cls_id <= 3
        assert 0.0 <= score <= 1.0
        assert all(np.isfinite(value) for value in (score, x1, y1, x2, y2))
        assert x2 > x1 and y2 > y1
        assert -1.0 <= x1 and x2 <= width + 1.0
        assert -1.0 <= y1 and y2 <= height + 1.0
        if previous_score is not None:
            assert score <= previous_score + 1e-9
        previous_score = score


def test_normalized_boxes_and_decision_use_model_classes(detector, sample_rgb):
    height, width = sample_rgb.shape[:2]
    output = detector.predict(sample_rgb)
    settings = _settings()
    boxes = normalize_detections(
        output["detections"], settings=settings, image_width=width, image_height=height
    )
    assert len(boxes) > 0
    codes = {"D00", "D10", "D20", "D40"}
    for box in boxes:
        assert box["class_code"] in codes
        assert box["class_label"] and box["class_label"] != box["class_code"]
        assert 0 <= box["x_min"] < box["x_max"] <= width
        assert 0 <= box["y_min"] < box["y_max"] <= height

    decision = decide(boxes, [], settings=settings)
    assert decision["decision"].value in {"damage_detected", "manual_review"}
    assert decision["detected_damage"] is True
    assert set(decision["damage_categories"]) <= codes
    assert decision["class_labels"] and decision["confidence_scores"]
    # Model confidence is not a physical severity: no severity field is produced.
    assert "severity" not in decision and "severity_score" not in decision


# --------------------------------------------------------------------------- WBF structure


def test_wbf_fuses_matching_boxes_from_both_models():
    box = (3, 0.8, 10.0, 20.0, 110.0, 120.0)
    other = (3, 0.6, 10.0, 20.0, 110.0, 120.0)
    fused = wbf_image([[box], [other]], [1.0, 1.0], 0.55, 100, n_classes=4)
    assert len(fused) == 1
    cls_id, score, x1, y1, x2, y2 = fused[0]
    assert cls_id == 3
    assert score == pytest.approx(0.7, abs=1e-6)  # mean(0.8, 0.6) * 2/2
    assert (x1, y1, x2, y2) == pytest.approx((10.0, 20.0, 110.0, 120.0))


def test_wbf_halves_score_of_single_model_box():
    fused = wbf_image([[(0, 0.9, 0.0, 0.0, 50.0, 50.0)], []], [1.0, 1.0], 0.55, 100, n_classes=4)
    assert len(fused) == 1
    assert fused[0][0] == 0
    assert fused[0][1] == pytest.approx(0.45, abs=1e-6)  # mean(0.9) * 1/2


def test_wbf_keeps_classes_separate_and_respects_iou_threshold():
    rows_a = [
        (0, 0.9, 0.0, 0.0, 100.0, 100.0),    # D00
        (1, 0.8, 0.0, 0.0, 100.0, 100.0),    # D10 at the same place: different class
        (2, 0.7, 0.0, 0.0, 40.0, 100.0),     # D20 overlaps the first by IoU 0.4 (< 0.55)
    ]
    fused = wbf_image([rows_a, []], [1.0, 1.0], 0.55, 100, n_classes=4)
    assert len(fused) == 3
    assert {row[0] for row in fused} == {0, 1, 2}
    scores = sorted(row[1] for row in fused)
    assert scores == pytest.approx([0.35, 0.4, 0.45], abs=1e-6)


def test_wbf_merges_boxes_above_iou_threshold():
    # IoU([0,0,100,100], [0,0,100,80]) = 0.8 > 0.55 -> one fused box.
    fused = wbf_image(
        [[(3, 0.8, 0.0, 0.0, 100.0, 100.0)], [(3, 0.8, 0.0, 0.0, 100.0, 80.0)]],
        [1.0, 1.0], 0.55, 100, n_classes=4,
    )
    assert len(fused) == 1
    # tuple = (class, score, x1, y1, x2, y2): x2 stays 100, y2 is the weighted mean of 100 and 80.
    assert fused[0][4] == pytest.approx(100.0)
    assert fused[0][5] == pytest.approx(90.0)
    assert fused[0][1] == pytest.approx(0.8)


def test_wbf_truncates_to_max_det_and_sorts_by_score():
    rows = [(3, 0.01 + index * 0.001, float(index * 200), 0.0, float(index * 200 + 60), 60.0) for index in range(20)]
    fused = wbf_image([rows, rows], [1.0, 1.0], 0.55, 10, n_classes=4)
    assert len(fused) == 10
    scores = [row[1] for row in fused]
    assert scores == sorted(scores, reverse=True)
    assert scores[0] == pytest.approx(0.01 + 19 * 0.001, abs=1e-6)


# --------------------------------------------------------------------------- preprocessing, quality


def test_decode_rgb_applies_exif_orientation():
    image = Image.new("RGB", (40, 20), (120, 120, 120))
    exif = image.getexif()
    exif[274] = 6  # rotate 90 degrees
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif.tobytes())

    rgb, info = decode_rgb(buffer.getvalue())
    assert info["exif_orientation_applied"] is True
    assert info["source_width"] == 40 and info["source_height"] == 20
    assert info["width"] == 20 and info["height"] == 40
    assert rgb.shape == (40, 20, 3) and rgb.dtype == np.uint8


def test_working_copy_downscales_large_images_and_maps_back():
    rgb = np.zeros((1200, 2400, 3), dtype=np.uint8)
    working, info = prepare_working_copy(rgb, 2048)
    assert info["resized"] is True
    assert info["working_width"] == 2048
    assert info["working_height"] == 1024
    assert working.shape == (1024, 2048, 3)
    assert info["scale_x"] == pytest.approx(2048 / 2400)
    assert info["scale_y"] == pytest.approx(1024 / 1200)

    small, small_info = prepare_working_copy(np.zeros((480, 640, 3), dtype=np.uint8), 2048)
    assert small_info["resized"] is False
    assert small_info["scale_x"] == 1.0 and small_info["scale_y"] == 1.0
    assert small.shape == (480, 640, 3)

    # A box in working-copy coordinates maps back to the original pixel space.
    settings = _settings()
    boxes = normalize_detections(
        [(3, 0.9, 1024.0, 512.0, 2048.0, 1024.0)],
        settings=settings, image_width=2400, image_height=1200,
        scale_x=info["scale_x"], scale_y=info["scale_y"],
    )
    assert boxes[0]["x_min"] == pytest.approx(1200.0, abs=0.02)
    assert boxes[0]["y_min"] == pytest.approx(600.0, abs=0.02)
    assert boxes[0]["x_max"] == pytest.approx(2400.0, abs=0.02)
    assert boxes[0]["y_max"] == pytest.approx(1200.0, abs=0.02)


def test_quality_assessment_flags_poor_images():
    settings = _settings()
    rng = np.random.default_rng(11)
    good = rng.integers(60, 200, size=(480, 640, 3), dtype=np.uint8)
    warnings, stats = assess_image_quality(good, settings)
    severe = [item["code"] for item in warnings if item["severity"] == "severe"]
    assert severe == []
    assert stats["width"] == 640 and stats["height"] == 480

    tiny_dark = np.full((120, 160, 3), 5, dtype=np.uint8)
    warnings, _ = assess_image_quality(tiny_dark, settings)
    codes = {item["code"] for item in warnings}
    assert {"low_resolution", "too_dark", "blurry_image"} <= codes
    assert all(item["severity"] == "severe" for item in warnings if item["code"] in {"low_resolution", "too_dark", "blurry_image"})

    bright = np.full((480, 640, 3), 250, dtype=np.uint8)
    warnings, _ = assess_image_quality(bright, settings)
    bright_codes = {item["code"] for item in warnings}
    assert "too_bright" in bright_codes
    assert "low_contrast" in bright_codes


# --------------------------------------------------------------------------- decision logic


def _box(score: float, class_id: int = 3, code: str = "D40") -> dict:
    return {
        "class_id": class_id,
        "class_code": code,
        "class_label": "Pothole" if code == "D40" else code,
        "confidence": score,
        "x_min": 10.0, "y_min": 10.0, "x_max": 110.0, "y_max": 110.0, "width": 100.0, "height": 100.0,
    }


def test_decision_no_damage_message_is_exact():
    settings = _settings()
    decision = decide([], [], settings=settings)
    assert decision["decision"].value == "no_damage_detected"
    assert decision["decision_message"] == NO_DAMAGE_MESSAGE == "No damage detected in this image."
    assert decision["detected_damage"] is False
    assert decision["requires_manual_review"] is False
    assert decision["bounding_boxes"] == []


def test_decision_low_confidence_detection_goes_to_manual_review():
    settings = _settings()
    decision = decide([_box(0.15)], [], settings=settings)
    assert decision["decision"].value == "manual_review"
    assert decision["requires_manual_review"] is True
    assert decision["detected_damage"] is False
    assert decision["bounding_boxes"] == []  # below the acceptance threshold
    assert any(reason["code"] == "low_confidence_detections" for reason in decision["decision_reasons"])


def test_decision_poor_quality_beats_high_confidence():
    settings = _settings()
    warnings = [{"code": "blurry_image", "severity": "severe", "message": "Blurry."}]
    decision = decide([_box(0.95)], warnings, settings=settings)
    assert decision["decision"].value == "manual_review"
    assert decision["requires_manual_review"] is True
    assert any(reason["code"] == "blurry_image" for reason in decision["decision_reasons"])
    assert decision["decision_message"].startswith("This image needs a manual review.")


def test_decision_warning_only_does_not_force_manual_review():
    settings = _settings()
    warnings = [{"code": "low_contrast", "severity": "warning", "message": "Low contrast."}]
    decision = decide([_box(0.95)], warnings, settings=settings)
    assert decision["decision"].value == "damage_detected"
    assert decision["requires_manual_review"] is False
    assert decision["detected_damage_type"] == "D40"
    assert decision["damage_categories"] == ["D40"]
    assert decision["class_labels"] == ["Pothole"]


# --------------------------------------------------------------------------- RQ queue contract


def test_rq_queue_enqueues_idempotent_jobs_on_fake_redis():
    import fakeredis
    from rq import Queue
    from rq.job import Job

    from app.services.inference.queue import RQQueue

    # RQ speaks to Redis through the redis-py connection; an in-process fakeredis
    # connection exercises the real RQ enqueue/fetch code without a Redis server.
    queue = RQQueue("redis://127.0.0.1:6379/0", "pavexa-test", 30)
    connection = fakeredis.FakeRedis()
    queue.connection = connection
    queue.queue = Queue("pavexa-test", connection=connection)
    job_id = "11111111-1111-1111-1111-111111111111"

    first = queue.enqueue(job_id, 1)
    second = queue.enqueue(job_id, 1)
    assert first == second == f"infer-{job_id}-a1"
    assert queue.is_active(first) is True

    health = queue.health()
    assert health["backend"] == "rq" and health["reachable"] is True
    assert health["queue_name"] == "pavexa-test"
    assert health["queued_messages"] == 1

    fetched = Job.fetch(first, connection=connection)
    assert fetched.args == (job_id,)
    assert fetched.func_name == "app.services.inference.worker_entry.run_inference_job"

    # A retry uses a new RQ job id, so the earlier attempt does not block it.
    third = queue.enqueue(job_id, 2)
    assert third == f"infer-{job_id}-a2"
    assert third != first
    assert queue.is_active(third) is True
    assert queue.is_active("infer-00000000-0000-0000-0000-000000000000-a1") is False
