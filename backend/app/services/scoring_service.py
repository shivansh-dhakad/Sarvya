"""Independent, reusable, explainable scoring engine (Phase 4).

Three scores are produced from one versioned configuration:

A. Damage Severity  - damage category base score combined with assessed extent.
B. Repair Priority  - weighted, normalized factors:
       damage severity 40%, road importance / critical locality 25%,
       unique reports 15%, pending duration 10%, traffic exposure 10%.
C. Road Health      - condition of a whole road segment from active damage,
                      verified repairs and inspection recency.

Rules kept explicit here:
* Weights must total 100% (validated on write).
* Each factor is normalized to 0..1 before the weighted sum.
* Unavailable factor data is never fabricated: the factor is marked
  unavailable and its weight is renormalized over the available factors.
* Model confidence never influences damage severity.
* Bounding-box pixel area is never treated as physical dimensions.
* Every calculation saves factor values, weights, final score, priority,
  configuration version and timestamp so authorities can explain a score.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    DamageTicket,
    RoadSegment,
    factor_sort_key,
    ScoringConfiguration,
    ScoringFactor,
    RepairEvidence,
    RoadHealthSnapshot,
    TicketPriority,
    TicketReport,
    TicketScoreSnapshot,
    TicketStatus,
    utcnow,
)
from app.services import audit_service
from app.utils.errors import ConflictError, NotFoundError, ValidationError
from app.utils.serializers import iso
from app.utils.validators import Validator, coerce_uuid

KNOWN_FACTOR_KEYS = (
    "damage_severity",
    "road_importance",
    "unique_reports",
    "pending_duration",
    "traffic_exposure",
    "priority_thresholds",
)
WEIGHTED_FACTOR_KEYS = (
    "damage_severity",
    "road_importance",
    "unique_reports",
    "pending_duration",
    "traffic_exposure",
)

DEFAULT_PRIORITY_THRESHOLDS = {"critical": 75, "high": 55, "medium": 35}

DEFAULT_SETTINGS: dict[str, float | int] = {
    "spatial_matching_radius_m": 25,
    "matching_time_window_days": 30,
    "hotspot_radius_m": 60,
    "hotspot_time_window_days": 30,
    "hotspot_min_reporters": 10,
    "hotspot_min_cluster_reporters": 3,
    "road_segment_max_distance_m": 30,
    # Repair verification settings.
    "evidence_max_distance_m": 30,
    "reporter_feedback_window_hours": 72,
    "photo_duplicate_similarity_threshold": 0.92,
    "photo_similarity_review_threshold": 0.82,
    # Road health formula and grade boundaries.
    "health_healthy_min": 85,
    "health_good_min": 70,
    "health_needs_attention_min": 50,
    "health_poor_min": 30,
    "health_penalty_low": 4,
    "health_penalty_medium": 8,
    "health_penalty_high": 14,
    "health_penalty_critical": 25,
    "health_severity_weight": 10,
    "health_reopened_penalty": 15,
    "health_repair_bonus_per_ticket": 2,
    "health_repair_bonus_max": 10,
    "health_inspection_recent_days": 180,
    "health_inspection_stale_days": 365,
    "health_inspection_recent_bonus": 5,
    "health_inspection_stale_penalty": 5,
    "health_evidence_coverage_target": 1.0,
    "health_missing_evidence_penalty": 6,
    "health_uninspected_cap": 84,
}

DEFAULT_SCORING_FACTORS: list[dict[str, Any]] = [
    {
        "factor_key": "damage_severity",
        "label": "Damage severity",
        "weight": 0.40,
        "description": "Damage category base score combined with assessed physical extent.",
        "parameters": {
            "category_scores": {"D00": 35, "D10": 40, "D20": 65, "D40": 80, "unknown": 50},
            "extent_multipliers": {"low": 0.6, "medium": 0.8, "high": 1.0, "critical": 1.25},
            "critical_score_threshold": 80,
        },
    },
    {
        "factor_key": "road_importance",
        "label": "Road importance / critical locality",
        "weight": 0.25,
        "description": "Road class importance plus a bonus for school/hospital proximity.",
        "parameters": {
            "road_class_scores": {"arterial": 1.0, "collector": 0.7, "local": 0.4},
            "critical_locality_bonus": 0.2,
        },
    },
    {
        "factor_key": "unique_reports",
        "label": "Unique corroborating reports",
        "weight": 0.15,
        "description": "Distinct reporters linked to the ticket, normalized against a saturation count.",
        "parameters": {"saturation_reports": 10},
    },
    {
        "factor_key": "pending_duration",
        "label": "Pending duration",
        "weight": 0.10,
        "description": "Days the ticket has been pending, normalized against a saturation window.",
        "parameters": {"saturation_days": 30},
    },
    {
        "factor_key": "traffic_exposure",
        "label": "Traffic exposure",
        "weight": 0.10,
        "description": "Traffic exposure score supplied for the road segment (1-5).",
        "parameters": {"scale_max": 5},
    },
    {
        "factor_key": "priority_thresholds",
        "label": "Priority thresholds",
        "weight": 0.0,
        "description": "Lower score bound for critical, high and medium priority.",
        "parameters": dict(DEFAULT_PRIORITY_THRESHOLDS),
    },
]

ACTIVE_TICKET_STATUSES = (
    TicketStatus.OPEN,
    TicketStatus.TRIAGED,
    TicketStatus.ASSIGNED,
    TicketStatus.IN_PROGRESS,
    TicketStatus.REPAIR_SUBMITTED,
    TicketStatus.UNDER_VERIFICATION,
    TicketStatus.REOPENED,
)
REPAIRED_TICKET_STATUSES = (TicketStatus.APPROVED, TicketStatus.RESOLVED, TicketStatus.CLOSED)
VERIFIED_EVIDENCE_STATUSES = ("passed", "verified")
HEALTH_GRADES = ("healthy", "good", "needs_attention", "poor", "critical", "not_assessed")

# Default road health penalties per active ticket priority point value.
HEALTH_PENALTY = {
    TicketPriority.LOW: 4.0,
    TicketPriority.MEDIUM: 8.0,
    TicketPriority.HIGH: 14.0,
    TicketPriority.CRITICAL: 25.0,
}
SEVERITY_ORDER = ("low", "medium", "high", "critical")


# --------------------------------------------------------------------------- configuration


SETTING_LIMITS: dict[str, tuple[float, float]] = {
    "spatial_matching_radius_m": (1, 500),
    "matching_time_window_days": (1, 365),
    "hotspot_radius_m": (10, 1000),
    "hotspot_time_window_days": (1, 365),
    "hotspot_min_reporters": (1, 500),
    "hotspot_min_cluster_reporters": (1, 200),
    "road_segment_max_distance_m": (1, 500),
    "evidence_max_distance_m": (1, 1000),
    "reporter_feedback_window_hours": (1, 8760),
    "photo_duplicate_similarity_threshold": (0.5, 1.0),
    "photo_similarity_review_threshold": (0.5, 1.0),
    "health_healthy_min": (0, 100),
    "health_good_min": (0, 100),
    "health_needs_attention_min": (0, 100),
    "health_poor_min": (0, 100),
    "health_penalty_low": (0, 100),
    "health_penalty_medium": (0, 100),
    "health_penalty_high": (0, 100),
    "health_penalty_critical": (0, 100),
    "health_severity_weight": (0, 100),
    "health_reopened_penalty": (0, 100),
    "health_repair_bonus_per_ticket": (0, 50),
    "health_repair_bonus_max": (0, 100),
    "health_inspection_recent_days": (1, 3650),
    "health_inspection_stale_days": (1, 3650),
    "health_inspection_recent_bonus": (0, 50),
    "health_inspection_stale_penalty": (0, 50),
    "health_evidence_coverage_target": (0, 1),
    "health_missing_evidence_penalty": (0, 100),
    "health_uninspected_cap": (0, 100),
}

DEFAULT_SAMPLE_TICKETS: list[dict[str, Any]] = [
    {
        "label": "Deep pothole on arterial near school",
        "damage_type": "D40",
        "severity_claim": "high",
        "unique_reports": 6,
        "pending_days": 5,
        "road_class": "arterial",
        "near_school_hospital": True,
        "traffic_exposure": 5,
    },
    {
        "label": "Alligator crack on collector road",
        "damage_type": "D20",
        "severity_claim": "medium",
        "unique_reports": 3,
        "pending_days": 12,
        "road_class": "collector",
        "near_school_hospital": False,
        "traffic_exposure": 3,
    },
    {
        "label": "Longitudinal crack on local street",
        "damage_type": "D00",
        "severity_claim": "low",
        "unique_reports": 1,
        "pending_days": 2,
        "road_class": "local",
        "near_school_hospital": False,
        "traffic_exposure": 1,
    },
]


def _default_factor(key: str) -> dict[str, Any]:
    return next(item for item in DEFAULT_SCORING_FACTORS if item["factor_key"] == key)


def merge_settings(raw: dict | None) -> dict[str, Any]:
    settings = dict(DEFAULT_SETTINGS)
    if isinstance(raw, dict):
        for key, value in raw.items():
            if key not in DEFAULT_SETTINGS:
                raise ValidationError(f"Unknown setting '{key}'.", details=[{"field": f"settings.{key}", "message": "Unsupported setting."}])
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValidationError(f"Setting '{key}' must be a number.", details=[{"field": f"settings.{key}", "message": "Must be a number."}])
            min_v, max_v = SETTING_LIMITS.get(key, (0.001, 10000))
            if value < min_v or value > max_v:
                raise ValidationError(
                    f"Setting '{key}' must be between {min_v:g} and {max_v:g}.",
                    details=[{"field": f"settings.{key}", "message": f"Must be between {min_v:g} and {max_v:g}."}],
                )
            settings[key] = value
    if settings["hotspot_min_cluster_reporters"] > settings["hotspot_min_reporters"]:
        raise ValidationError(
            "hotspot_min_cluster_reporters cannot exceed hotspot_min_reporters.",
            details=[{"field": "settings.hotspot_min_cluster_reporters", "message": "Must be <= hotspot_min_reporters."}],
        )
    if not (
        settings["health_healthy_min"]
        > settings["health_good_min"]
        > settings["health_needs_attention_min"]
        > settings["health_poor_min"]
    ):
        raise ValidationError(
            "Road health boundaries must be ordered: healthy > good > needs_attention > poor.",
            details=[{
                "field": "settings.health_healthy_min",
                "message": "Health grade boundaries must be strictly decreasing.",
            }],
        )
    if settings["photo_similarity_review_threshold"] > settings["photo_duplicate_similarity_threshold"]:
        raise ValidationError(
            "photo_similarity_review_threshold cannot exceed photo_duplicate_similarity_threshold.",
            details=[{
                "field": "settings.photo_similarity_review_threshold",
                "message": "Must be <= photo_duplicate_similarity_threshold.",
            }],
        )
    return settings


def configuration_settings(config: ScoringConfiguration | None) -> dict[str, Any]:
    return merge_settings(config.settings if config is not None else None)


def get_active_settings() -> dict[str, Any]:
    return configuration_settings(ensure_default_configuration())


def ensure_default_configuration(created_by: uuid.UUID | None = None) -> ScoringConfiguration:
    config = get_active_configuration()
    if config is not None:
        return config
    config = ScoringConfiguration(
        name="Default severity model",
        version=1,
        description="Initial rule-based scoring and geospatial model. Every change creates a new version.",
        is_active=True,
        settings=dict(DEFAULT_SETTINGS),
        effective_from=utcnow(),
        created_by=created_by,
    )
    for factor in DEFAULT_SCORING_FACTORS:
        config.factors.append(
            ScoringFactor(
                factor_key=factor["factor_key"],
                label=factor["label"],
                weight=Decimal(str(factor["weight"])),
                parameters=factor["parameters"],
                description=factor["description"],
            )
        )
    db.session.add(config)
    db.session.commit()
    return get_active_configuration() or config


def get_active_configuration() -> ScoringConfiguration | None:
    return db.session.scalar(
        select(ScoringConfiguration)
        .options(selectinload(ScoringConfiguration.factors))
        .where(ScoringConfiguration.is_active.is_(True), ScoringConfiguration.deleted_at.is_(None))
    )


def list_configurations() -> list[ScoringConfiguration]:
    return list(
        db.session.scalars(
            select(ScoringConfiguration)
            .options(selectinload(ScoringConfiguration.factors))
            .where(ScoringConfiguration.deleted_at.is_(None))
            .order_by(ScoringConfiguration.name, ScoringConfiguration.version.desc())
        ).all()
    )


def get_configuration(config_id) -> ScoringConfiguration:
    config = db.session.scalar(
        select(ScoringConfiguration)
        .options(selectinload(ScoringConfiguration.factors))
        .where(
            ScoringConfiguration.id == coerce_uuid(config_id, "config_id"),
            ScoringConfiguration.deleted_at.is_(None),
        )
    )
    if config is None:
        raise NotFoundError("Scoring configuration not found.")
    return config


def _validate_factor_parameters(factor_key: str, parameters: dict) -> None:
    if not isinstance(parameters, dict):
        raise ValidationError(f"Parameters for '{factor_key}' must be a JSON object.")
    if factor_key == "priority_thresholds":
        critical = parameters.get("critical")
        high = parameters.get("high")
        medium = parameters.get("medium")
        for label, value in (("critical", critical), ("high", high), ("medium", medium)):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValidationError(
                    f"Threshold '{label}' must be a number between 1 and 100.",
                    details=[{"field": f"priority_thresholds.{label}", "message": "Must be a number (1-100)."}],
                )
            if value <= 0 or value > 100:
                raise ValidationError(
                    f"Threshold '{label}' must be between 1 and 100.",
                    details=[{"field": f"priority_thresholds.{label}", "message": "Must be between 1 and 100."}],
                )
        if not (float(critical) > float(high) > float(medium)):
            raise ValidationError(
                "Priority thresholds must be ordered: critical > high > medium.",
                details=[{"field": "priority_thresholds", "message": "Must satisfy critical > high > medium."}],
            )
    elif factor_key == "damage_severity":
        cat_scores = parameters.get("category_scores")
        if cat_scores is not None:
            if not isinstance(cat_scores, dict):
                raise ValidationError("category_scores must be an object.")
            for code, val in cat_scores.items():
                if isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0 or val > 100:
                    raise ValidationError(
                        f"Damage category score for '{code}' must be between 0 and 100.",
                        details=[{"field": f"damage_severity.category_scores.{code}", "message": "Must be 0-100."}],
                    )
        multipliers = parameters.get("extent_multipliers")
        if multipliers is not None:
            if not isinstance(multipliers, dict):
                raise ValidationError("extent_multipliers must be an object.")
            for ext, val in multipliers.items():
                if isinstance(val, bool) or not isinstance(val, (int, float)) or val <= 0 or val > 3.0:
                    raise ValidationError(
                        f"Extent multiplier for '{ext}' must be between 0 and 3.0.",
                        details=[{"field": f"damage_severity.extent_multipliers.{ext}", "message": "Must be (0, 3.0]."}],
                    )
        crit_thresh = parameters.get("critical_score_threshold")
        if crit_thresh is not None:
            if isinstance(crit_thresh, bool) or not isinstance(crit_thresh, (int, float)) or crit_thresh <= 0 or crit_thresh > 100:
                raise ValidationError("critical_score_threshold must be between 1 and 100.")
    elif factor_key == "unique_reports":
        sat = parameters.get("saturation_reports")
        if sat is not None and (isinstance(sat, bool) or not isinstance(sat, (int, float)) or sat < 1 or sat > 500):
            raise ValidationError("saturation_reports must be between 1 and 500.")
    elif factor_key == "pending_duration":
        sat = parameters.get("saturation_days")
        if sat is not None and (isinstance(sat, bool) or not isinstance(sat, (int, float)) or sat < 1 or sat > 365):
            raise ValidationError("saturation_days must be between 1 and 365.")
    elif factor_key == "traffic_exposure":
        scale = parameters.get("scale_max")
        if scale is not None and (isinstance(scale, bool) or not isinstance(scale, (int, float)) or scale < 1 or scale > 100):
            raise ValidationError("scale_max must be between 1 and 100.")


def _validate_factor(raw, index: int) -> dict:
    if not isinstance(raw, dict):
        raise ValidationError(f"Factor at position {index} must be an object.")
    validator = Validator(raw)
    factor_key = validator.string("factor_key", required=True, max_len=64, choices=list(KNOWN_FACTOR_KEYS))
    label = validator.string("label", max_len=120)
    weight = validator.number("weight", required=False, default=0.0, min_value=0.0, max_value=1.0)
    parameters = validator.dict_field("parameters", default={})
    description = validator.string("description", max_len=255)
    validator.validate()
    if factor_key == "priority_thresholds" and not parameters:
        parameters = dict(_default_factor("priority_thresholds")["parameters"])
    _validate_factor_parameters(factor_key, parameters or {})
    return {
        "factor_key": factor_key,
        "label": label,
        "weight": float(weight or 0.0),
        "parameters": parameters or {},
        "description": description,
    }


def validate_weight_total(factors: list[dict]) -> None:
    """Weighted factors must total 100% (tolerance for decimal storage)."""
    total = sum(float(item["weight"]) for item in factors if item["factor_key"] in WEIGHTED_FACTOR_KEYS)
    if abs(total - 1.0) > 0.001:
        raise ValidationError(
            f"Scoring factor weights must total 100% (currently {round(total * 100, 2)}%).",
            details=[{"field": "factors", "message": "Weighted factor weights must total 1.0."}],
        )


def _apply_factor_payload(config: ScoringConfiguration, factor: dict) -> None:
    defaults = _default_factor(factor["factor_key"])
    config.factors.append(
        ScoringFactor(
            factor_key=factor["factor_key"],
            label=factor.get("label") or defaults["label"],
            weight=Decimal(str(factor["weight"])),
            parameters=factor["parameters"],
            description=factor.get("description") or defaults["description"],
        )
    )


def _next_version(name: str) -> int:
    max_version = db.session.scalar(
        select(func.max(ScoringConfiguration.version)).where(ScoringConfiguration.name == name)
    ) or 0
    return int(max_version) + 1


def create_configuration(payload: dict, *, created_by: uuid.UUID | None = None) -> ScoringConfiguration:
    """Create a NEW configuration version. Historical versions are never modified."""
    validator = Validator(payload)
    name = validator.string("name", required=True, min_len=3, max_len=100)
    description = validator.string("description", max_len=1000)
    activate = bool(validator.boolean("activate", default=True))
    raw_factors = payload.get("factors")
    if raw_factors is not None and not isinstance(raw_factors, list):
        validator._error("factors", "Must be a list.")
    validator.validate()

    if raw_factors:
        factors = [_validate_factor(raw, index) for index, raw in enumerate(raw_factors)]
    else:
        factors = [
            {
                "factor_key": item["factor_key"],
                "label": item["label"],
                "weight": float(item["weight"]),
                "parameters": item["parameters"],
                "description": item["description"],
            }
            for item in DEFAULT_SCORING_FACTORS
        ]
    keys = [factor["factor_key"] for factor in factors]
    if len(keys) != len(set(keys)):
        raise ValidationError("Each factor_key may only appear once.")
    validate_weight_total(factors)
    # Store factors in the canonical order so API output is deterministic.
    factors = sorted(factors, key=lambda item: factor_sort_key(item["factor_key"]))
    settings = merge_settings(payload.get("settings") if isinstance(payload.get("settings"), dict) else None)

    previous = get_active_configuration()
    previous_snapshot = (
        {
            "id": str(previous.id),
            "name": previous.name,
            "version": previous.version,
            "weights": {f.factor_key: float(f.weight) for f in previous.factors if f.factor_key in WEIGHTED_FACTOR_KEYS},
            "settings": merge_settings(previous.settings),
        }
        if previous is not None
        else None
    )

    version = _next_version(name)
    if activate:
        db.session.execute(update(ScoringConfiguration).where(ScoringConfiguration.is_active.is_(True)).values(is_active=False))
        db.session.flush()

    config = ScoringConfiguration(
        name=name,
        version=version,
        description=description,
        is_active=activate,
        settings=settings,
        effective_from=utcnow(),
        created_by=created_by,
    )
    for factor in factors:
        _apply_factor_payload(config, factor)
    db.session.add(config)
    db.session.flush()
    audit_service.log(
        "scoring.create",
        entity_type="scoring_configuration",
        entity_id=str(config.id),
        actor_id=created_by,
        details={
            "name": name,
            "version": version,
            "activated": activate,
            "old_values": previous_snapshot,
            "new_values": {
                "weights": {f["factor_key"]: f["weight"] for f in factors if f["factor_key"] in WEIGHTED_FACTOR_KEYS},
                "settings": settings,
            },
        },
    )
    db.session.commit()
    return get_configuration(config.id)


def activate_configuration(config_id: str, *, actor_id: uuid.UUID | None = None) -> ScoringConfiguration:
    config = get_configuration(config_id)
    if config.is_active:
        return config
    previous = get_active_configuration()
    db.session.execute(update(ScoringConfiguration).where(ScoringConfiguration.is_active.is_(True)).values(is_active=False))
    db.session.flush()
    config.is_active = True
    config.effective_from = utcnow()
    config.effective_to = None
    audit_service.log(
        "scoring.activate",
        entity_type="scoring_configuration",
        entity_id=str(config.id),
        actor_id=actor_id,
        details={
            "old_version": previous.version if previous else None,
            "old_id": str(previous.id) if previous else None,
            "new_version": config.version,
            "new_name": config.name,
        },
    )
    db.session.commit()
    return get_configuration(config_id)


def update_factor(factor_id, payload: dict, *, created_by: uuid.UUID | None = None) -> ScoringFactor:
    """Change one factor by creating a new configuration version (copy-on-write)."""
    factor = db.session.get(ScoringFactor, coerce_uuid(factor_id, "factor_id"))
    if factor is None:
        raise NotFoundError("Scoring factor not found.")
    source = get_configuration(factor.configuration_id)
    validator = Validator(payload)
    weight = validator.number("weight", required=False, min_value=0.0, max_value=1.0)
    parameters = validator.dict_field("parameters", required=False)
    label = validator.string("label", max_len=120)
    publish = bool(validator.boolean("activate", default=True))
    validator.validate()

    old_entry = {
        "weight": float(factor.weight),
        "parameters": dict(factor.parameters or {}),
        "label": factor.label,
    }
    factors: list[dict] = []
    new_entry: dict | None = None
    for item in source.factors:
        entry = {
            "factor_key": item.factor_key,
            "label": item.label,
            "weight": float(item.weight),
            "parameters": dict(item.parameters or {}),
            "description": item.description,
        }
        if item.id == factor.id:
            if weight is not None:
                entry["weight"] = float(weight)
            if parameters is not None:
                _validate_factor_parameters(item.factor_key, parameters)
                entry["parameters"] = parameters
            if label is not None:
                entry["label"] = label
            new_entry = {"weight": entry["weight"], "parameters": entry["parameters"], "label": entry["label"]}
        factors.append(entry)
    validate_weight_total(factors)
    factors = sorted(factors, key=lambda item: factor_sort_key(item["factor_key"]))

    version = _next_version(source.name)
    if publish:
        db.session.execute(update(ScoringConfiguration).where(ScoringConfiguration.is_active.is_(True)).values(is_active=False))
        db.session.flush()
    config = ScoringConfiguration(
        name=source.name,
        version=version,
        description=f"{source.description or ''} (factor {factor.factor_key} updated)".strip(),
        is_active=publish,
        settings=merge_settings(source.settings),
        effective_from=utcnow(),
        created_by=created_by,
    )
    for entry in factors:
        _apply_factor_payload(config, entry)
    db.session.add(config)
    db.session.flush()
    audit_service.log(
        "scoring.update_factor",
        entity_type="scoring_configuration",
        entity_id=str(config.id),
        actor_id=created_by,
        details={
            "factor_key": factor.factor_key,
            "old_version": source.version,
            "new_version": version,
            "old_values": old_entry,
            "new_values": new_entry,
        },
    )
    db.session.commit()
    created = get_configuration(config.id)
    return next(item for item in created.factors if item.factor_key == factor.factor_key)


# --------------------------------------------------------------------------- factor helpers


def _factor_map(config: ScoringConfiguration) -> dict[str, ScoringFactor]:
    return {factor.factor_key: factor for factor in config.factors}


def _factor_params(factors: dict[str, ScoringFactor], key: str) -> dict:
    factor = factors.get(key)
    if factor is not None and factor.parameters:
        return factor.parameters
    return _default_factor(key)["parameters"]


def _factor_weight(factors: dict[str, ScoringFactor], key: str) -> float:
    factor = factors.get(key)
    if factor is None:
        return float(_default_factor(key)["weight"])
    return max(float(factor.weight), 0.0)


def _normalised(value: float, scale_max: float) -> float:
    if scale_max <= 0:
        return 0.0
    return max(0.0, min(1.0, value / scale_max))


def highest_severity(severities: list[str | None]) -> str | None:
    best = None
    best_index = -1
    for value in severities:
        if value in SEVERITY_ORDER:
            index = SEVERITY_ORDER.index(value)
            if index > best_index:
                best, best_index = value, index
    return best


# --------------------------------------------------------------------------- scoring


def calculate_damage_severity(damage_type: str, severity_claim: str | None,
                              config: ScoringConfiguration | None = None) -> dict:
    """Score A: damage category base score x assessed physical extent (0-100)."""
    config = config or ensure_default_configuration()
    params = _factor_params(_factor_map(config), "damage_severity")
    category_scores = params.get("category_scores") or _default_factor("damage_severity")["parameters"]["category_scores"]
    multipliers = params.get("extent_multipliers") or _default_factor("damage_severity")["parameters"]["extent_multipliers"]
    threshold = float(params.get("critical_score_threshold", 80))

    base = float(category_scores.get(damage_type or "unknown", category_scores.get("unknown", 50)))
    extent_key = severity_claim if severity_claim in multipliers else "medium"
    multiplier = float(multipliers.get(extent_key, 0.8))
    score = round(min(100.0, base * multiplier), 2)
    if score >= threshold:
        level = "critical"
    elif score >= threshold * 0.75:
        level = "high"
    elif score >= threshold * 0.45:
        level = "medium"
    else:
        level = "low"
    return {
        "score": score,
        "normalized": round(score / 100.0, 4),
        "level": level,
        "category_base": base,
        "extent": extent_key,
        "extent_multiplier": multiplier,
    }


def _pending_since(ticket: DamageTicket | None, first_reported_at: datetime | None) -> datetime:
    reference = first_reported_at or (ticket.first_reported_at if ticket else None) or (
        ticket.created_at if ticket else None
    ) or utcnow()
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    return reference


def calculate_priority(
    *,
    damage_type: str,
    severity_claim: str | None,
    unique_reports: int = 1,
    pending_since: datetime | None = None,
    road_class: str | None = None,
    near_school_hospital: bool | None = None,
    traffic_exposure: float | None = None,
    config: ScoringConfiguration | None = None,
    now: datetime | None = None,
) -> dict:
    """Score B: explainable 0-100 weighted repair priority."""
    config = config or ensure_default_configuration()
    factors = _factor_map(config)
    checks_at = now or utcnow()
    severity = calculate_damage_severity(damage_type, severity_claim, config)

    entries: list[dict[str, Any]] = []

    def add(key: str, raw_value: Any, normalized: float | None, detail: str, available: bool = True) -> None:
        entries.append(
            {
                "factor_key": key,
                "label": factors[key].label if key in factors and factors[key].label else _default_factor(key)["label"],
                "weight": round(_factor_weight(factors, key), 4),
                "raw_value": raw_value,
                "normalized": round(normalized, 4) if normalized is not None else None,
                "available": available,
                "detail": detail,
                "effective_weight": None,
            }
        )

    # 1. damage severity
    add(
        "damage_severity",
        severity["score"],
        severity["normalized"],
        f"Category {damage_type or 'unknown'} base {severity['category_base']} x extent '{severity['extent']}' ({severity['extent_multiplier']}).",
    )

    # 2. road importance / critical locality
    if road_class and road_class in (_factor_params(factors, "road_importance").get("road_class_scores") or {}):
        params = _factor_params(factors, "road_importance")
        road_scores = params.get("road_class_scores", {})
        base = float(road_scores.get(road_class, 0.0))
        bonus = float(params.get("critical_locality_bonus", 0.2)) if near_school_hospital is True else 0.0
        locality_note = (
            "near school/hospital" if near_school_hospital is True
            else "not near a critical locality" if near_school_hospital is False
            else "critical locality data unavailable"
        )
        add(
            "road_importance",
            round(base + bonus, 4),
            min(1.0, base + bonus),
            f"Road class '{road_class}' score {base}; {locality_note}.",
        )
    else:
        add(
            "road_importance",
            None,
            None,
            "Road segment or road class is unavailable, so road importance was not scored.",
            available=False,
        )

    # 3. unique reports
    params = _factor_params(factors, "unique_reports")
    saturation = max(float(params.get("saturation_reports", 10)), 1.0)
    add(
        "unique_reports",
        max(int(unique_reports), 0),
        _normalised(max(int(unique_reports), 0), saturation),
        f"{max(int(unique_reports), 0)} distinct reporter(s), saturation {saturation:g}.",
    )

    # 4. pending duration
    params = _factor_params(factors, "pending_duration")
    saturation_days = max(float(params.get("saturation_days", 30)), 0.1)
    reference = _pending_since(None, pending_since)
    age_days = max((checks_at - reference).total_seconds() / 86400.0, 0.0)
    add(
        "pending_duration",
        round(age_days, 2),
        _normalised(age_days, saturation_days),
        f"Pending {age_days:.2f} day(s), saturation {saturation_days:g} day(s).",
    )

    # 5. traffic exposure
    params = _factor_params(factors, "traffic_exposure")
    if traffic_exposure is not None:
        scale_max = max(float(params.get("scale_max", 5)), 0.1)
        add(
            "traffic_exposure",
            round(float(traffic_exposure), 2),
            _normalised(float(traffic_exposure), scale_max),
            f"Traffic exposure {float(traffic_exposure):g} on a 1-{scale_max:g} scale.",
        )
    else:
        add(
            "traffic_exposure",
            None,
            None,
            "Traffic exposure is not recorded for this road segment, so it was excluded.",
            available=False,
        )

    available_weight = sum(entry["weight"] for entry in entries if entry["available"] and entry["weight"] > 0) or 1.0
    weighted_sum = 0.0
    for entry in entries:
        if entry["available"] and entry["weight"] > 0:
            effective = entry["weight"] / available_weight
            entry["effective_weight"] = round(effective, 4)
            weighted_sum += effective * float(entry["normalized"])
        else:
            entry["effective_weight"] = 0.0
    score = round(100.0 * weighted_sum, 2)
    score = max(0.0, min(100.0, score))

    thresholds = {**DEFAULT_PRIORITY_THRESHOLDS, **_factor_params(factors, "priority_thresholds")}
    escalated = False
    escalation_reason = None
    if severity["level"] == "critical":
        priority = TicketPriority.CRITICAL
        escalated = True
        escalation_reason = (
            f"Damage severity {severity['score']} is critical; the ticket is escalated immediately "
            "without waiting for additional reports or a hotspot."
        )
    elif score >= float(thresholds["critical"]):
        priority = TicketPriority.CRITICAL
    elif score >= float(thresholds["high"]):
        priority = TicketPriority.HIGH
    elif score >= float(thresholds["medium"]):
        priority = TicketPriority.MEDIUM
    else:
        priority = TicketPriority.LOW

    return {
        "score": score,
        "priority": priority,
        "damage_severity": severity,
        "factors": entries,
        "weights": {key: round(_factor_weight(factors, key), 4) for key in WEIGHTED_FACTOR_KEYS},
        "effective_weights": {entry["factor_key"]: entry["effective_weight"] for entry in entries},
        "thresholds": thresholds,
        "escalated": escalated,
        "escalation_reason": escalation_reason,
        "unavailable_factors": [entry["factor_key"] for entry in entries if not entry["available"]],
        "configuration_id": str(config.id),
        "configuration_version": config.version,
        "calculated_at": iso(checks_at),
        "method": "weighted_sum_of_normalized_factors",
    }


def calculate_score(*, damage_type: str, severity_claim: str | None, report_count: int = 1,
                    last_reported_at: datetime | None = None,
                    config: ScoringConfiguration | None = None,
                    unique_reports: int | None = None,
                    pending_since: datetime | None = None,
                    road_class: str | None = None,
                    near_school_hospital: bool | None = None,
                    traffic_exposure: float | None = None) -> dict:
    """Compatibility wrapper returning the historical summary keys plus full explanation."""
    result = calculate_priority(
        damage_type=damage_type,
        severity_claim=severity_claim,
        unique_reports=unique_reports if unique_reports is not None else report_count,
        pending_since=pending_since or last_reported_at,
        road_class=road_class,
        near_school_hospital=near_school_hospital,
        traffic_exposure=traffic_exposure,
        config=config,
    )
    return {
        "score": result["score"],
        "priority": result["priority"],
        "components": {entry["factor_key"]: entry["normalized"] for entry in result["factors"]},
        "explanation": result,
        "configuration_id": result["configuration_id"],
        "configuration_version": result["configuration_version"],
    }


# --------------------------------------------------------------------------- ticket persistence


def _ticket_reports(ticket: DamageTicket) -> list:
    return [link.report for link in ticket.report_links if link.report is not None and link.report.deleted_at is None]


def unique_reporter_ids(ticket: DamageTicket) -> set:
    return {
        report.reporter_id
        for report in _ticket_reports(ticket)
        if report.status.value not in ("rejected", "withdrawn")
    }


def apply_score_to_ticket(
    ticket: DamageTicket,
    *,
    trigger: str = "calculation",
    config: ScoringConfiguration | None = None,
    verified_severity: str | None = None,
) -> dict:
    """Calculate and SAVE the explainable score on the ticket plus an immutable snapshot."""
    config = config or ensure_default_configuration()
    # Report links may have been added just before scoring; always read the committed set.
    if ticket in db.session:
        db.session.flush()
        db.session.expire(ticket, ["report_links"])
    reports = _ticket_reports(ticket)
    claim = verified_severity or (ticket.verified_severity.value if ticket.verified_severity else None)
    claim = claim or highest_severity([r.severity_claim.value if r.severity_claim else None for r in reports])
    segment = db.session.get(RoadSegment, ticket.road_segment_id) if ticket.road_segment_id else None

    result = calculate_priority(
        damage_type=ticket.damage_type.value if ticket.damage_type else "unknown",
        severity_claim=claim,
        unique_reports=len(unique_reporter_ids(ticket)) or (ticket.report_count or 1),
        pending_since=ticket.first_reported_at or ticket.created_at,
        road_class=segment.road_class if segment is not None else None,
        near_school_hospital=segment.near_school_hospital if segment is not None else None,
        traffic_exposure=float(segment.traffic_exposure) if (segment is not None and segment.traffic_exposure is not None) else None,
        config=config,
    )

    ticket.priority_score = Decimal(str(result["score"]))
    ticket.severity_score = Decimal(str(result["damage_severity"]["score"]))
    ticket.priority = result["priority"]
    ticket.priority_factors = result
    ticket.scoring_configuration_id = config.id
    ticket.scoring_config_version = config.version
    ticket.scored_at = utcnow()
    ticket.unique_reporter_count = len(unique_reporter_ids(ticket)) or (ticket.report_count or 0)
    db.session.add(
        TicketScoreSnapshot(
            ticket_id=ticket.id,
            configuration_id=config.id,
            configuration_version=config.version,
            score=ticket.priority_score,
            priority=result["priority"].value,
            damage_severity_score=ticket.severity_score,
            factors=result["factors"],
            explanation=result,
            trigger=trigger,
            calculated_at=ticket.scored_at,
        )
    )
    return result


def _transient_config(raw_factors: list[dict] | None, raw_settings: dict | None) -> ScoringConfiguration:
    """Build an unsaved ScoringConfiguration for live previews without mutating DB state."""
    if raw_factors is not None:
        validated = [_validate_factor(item, index) for index, item in enumerate(raw_factors)]
        keys = [item["factor_key"] for item in validated]
        if len(keys) != len(set(keys)):
            raise ValidationError("Each factor_key may only appear once.")
        validate_weight_total(validated)
        factor_dicts = validated
    else:
        active = ensure_default_configuration()
        factor_dicts = [
            {
                "factor_key": f.factor_key,
                "label": f.label,
                "weight": float(f.weight),
                "parameters": dict(f.parameters or {}),
                "description": f.description,
            }
            for f in active.factors
        ]
    settings = merge_settings(raw_settings)
    temp = ScoringConfiguration(
        id=uuid.uuid4(),
        name="Draft preview",
        version=0,
        is_active=False,
        settings=settings,
    )
    for item in factor_dicts:
        temp.factors.append(
            ScoringFactor(
                factor_key=item["factor_key"],
                label=item.get("label") or _default_factor(item["factor_key"])["label"],
                weight=Decimal(str(item["weight"])),
                parameters=item["parameters"],
                description=item.get("description") or "",
            )
        )
    return temp


def preview_scores(payload: dict) -> dict:
    """Score sample tickets against a draft or active configuration without saving."""
    raw_factors = payload.get("factors")
    raw_settings = payload.get("settings")
    if raw_factors is not None or raw_settings is not None:
        config = _transient_config(raw_factors, raw_settings)
    else:
        config = ensure_default_configuration()
    samples = payload.get("samples") if isinstance(payload.get("samples"), list) and payload.get("samples") else DEFAULT_SAMPLE_TICKETS
    now = utcnow()
    results = []
    for idx, sample in enumerate(samples[:10]):
        if not isinstance(sample, dict):
            continue
        pending_days = float(sample.get("pending_days", 1) or 0)
        pending_since = datetime.fromtimestamp(now.timestamp() - max(pending_days, 0) * 86400, tz=timezone.utc)
        calc = calculate_priority(
            damage_type=str(sample.get("damage_type") or "unknown"),
            severity_claim=sample.get("severity_claim"),
            unique_reports=int(sample.get("unique_reports", 1) or 0),
            pending_since=pending_since,
            road_class=sample.get("road_class"),
            near_school_hospital=sample.get("near_school_hospital"),
            traffic_exposure=sample.get("traffic_exposure"),
            config=config,
            now=now,
        )
        results.append(
            {
                "label": sample.get("label") or f"Sample ticket {idx + 1}",
                "damage_type": str(sample.get("damage_type") or "unknown"),
                "severity_claim": sample.get("severity_claim"),
                "unique_reports": int(sample.get("unique_reports", 1) or 0),
                "pending_days": pending_days,
                "score": calc["score"],
                "priority": calc["priority"].value,
                "damage_severity_score": calc["damage_severity"]["score"],
                "escalated": calc["escalated"],
                "thresholds": calc["thresholds"],
            }
        )
    return {"configuration_version": config.version, "samples": results}


def preview_recalculation(*, config: ScoringConfiguration | None = None, jurisdiction_id=None) -> dict:
    """Preview priority score changes on open tickets without modifying any rows."""
    config = config or ensure_default_configuration()
    conditions = [DamageTicket.deleted_at.is_(None), DamageTicket.status.in_(ACTIVE_TICKET_STATUSES)]
    if jurisdiction_id:
        conditions.append(DamageTicket.jurisdiction_id == coerce_uuid(jurisdiction_id, "jurisdiction_id"))
    tickets = db.session.scalars(
        select(DamageTicket)
        .options(
            selectinload(DamageTicket.report_links).selectinload(TicketReport.report),
            selectinload(DamageTicket.road_segment),
        )
        .where(*conditions)
        .order_by(DamageTicket.priority_score.desc().nullslast(), DamageTicket.created_at.desc())
    ).all()
    items = []
    changed_count = 0
    for ticket in tickets:
        reports = _ticket_reports(ticket)
        claim = (ticket.verified_severity.value if ticket.verified_severity else None) or highest_severity(
            [r.severity_claim.value if r.severity_claim else None for r in reports]
        )
        segment = ticket.road_segment
        calc = calculate_priority(
            damage_type=ticket.damage_type.value if ticket.damage_type else "unknown",
            severity_claim=claim,
            unique_reports=len(unique_reporter_ids(ticket)) or (ticket.report_count or 1),
            pending_since=ticket.first_reported_at or ticket.created_at,
            road_class=segment.road_class if segment is not None else None,
            near_school_hospital=segment.near_school_hospital if segment is not None else None,
            traffic_exposure=float(segment.traffic_exposure) if (segment is not None and segment.traffic_exposure is not None) else None,
            config=config,
        )
        prev_score = float(ticket.priority_score) if ticket.priority_score is not None else None
        new_score = float(calc["score"])
        prev_priority = ticket.priority.value if ticket.priority else None
        new_priority = calc["priority"].value
        delta = round(new_score - prev_score, 2) if prev_score is not None else None
        if prev_score != new_score or prev_priority != new_priority:
            changed_count += 1
        items.append(
            {
                "ticket_id": str(ticket.id),
                "ticket_number": ticket.ticket_number,
                "title": ticket.title,
                "status": ticket.status.value,
                "previous_score": prev_score,
                "new_score": new_score,
                "delta": delta,
                "previous_priority": prev_priority,
                "new_priority": new_priority,
            }
        )
    return {
        "configuration_id": str(config.id),
        "configuration_name": config.name,
        "configuration_version": config.version,
        "affected_count": len(items),
        "changed_count": changed_count,
        "tickets": items,
    }


def recalculate_open_tickets(*, trigger: str = "recalculation", config: ScoringConfiguration | None = None,
                             jurisdiction_id=None, actor_id: uuid.UUID | None = None) -> dict:
    """Recalculate scores for open tickets after a configuration change. Idempotent."""
    config = config or ensure_default_configuration()
    conditions = [DamageTicket.deleted_at.is_(None), DamageTicket.status.in_(ACTIVE_TICKET_STATUSES)]
    if jurisdiction_id:
        conditions.append(DamageTicket.jurisdiction_id == coerce_uuid(jurisdiction_id, "jurisdiction_id"))
    tickets = db.session.scalars(
        select(DamageTicket)
        .options(
            selectinload(DamageTicket.report_links).selectinload(TicketReport.report),
            selectinload(DamageTicket.road_segment),
        )
        .where(*conditions)
    ).all()
    updated = 0
    for ticket in tickets:
        apply_score_to_ticket(ticket, trigger=trigger, config=config)
        updated += 1
    if updated:
        db.session.flush()
        refresh_road_segments_for_tickets(tickets)
    audit_service.log(
        "scoring.recalculate",
        entity_type="scoring_configuration",
        entity_id=str(config.id),
        actor_id=actor_id,
        details={
            "configuration_version": config.version,
            "recalculated": updated,
            "trigger": trigger,
            "jurisdiction_id": str(jurisdiction_id) if jurisdiction_id else None,
        },
    )
    db.session.commit()
    return {
        "recalculated": updated,
        "configuration_id": str(config.id),
        "configuration_version": config.version,
        "factor_order": list(WEIGHTED_FACTOR_KEYS),
    }


def ticket_explanation(ticket: DamageTicket) -> dict:
    """Latest saved explanation for an authority dashboard."""
    latest = db.session.scalar(
        select(TicketScoreSnapshot)
        .where(TicketScoreSnapshot.ticket_id == ticket.id)
        .order_by(TicketScoreSnapshot.calculated_at.desc())
        .limit(1)
    )
    if latest is not None:
        return latest.to_dict()
    return {
        "ticket_id": str(ticket.id),
        "score": float(ticket.priority_score) if ticket.priority_score is not None else None,
        "priority": ticket.priority.value if ticket.priority else None,
        "damage_severity_score": float(ticket.severity_score) if ticket.severity_score is not None else None,
        "configuration_version": ticket.scoring_config_version,
        "calculated_at": iso(ticket.scored_at),
        "factors": (ticket.priority_factors or {}).get("factors", []),
        "explanation": ticket.priority_factors or {},
    }


# --------------------------------------------------------------------------- road health


def health_grade(score: float | None, settings: dict | None = None) -> str:
    """Map a numeric health score to a configurable grade label."""
    if score is None:
        return "not_assessed"
    resolved = settings or DEFAULT_SETTINGS
    if score >= float(resolved["health_healthy_min"]):
        return "healthy"
    if score >= float(resolved["health_good_min"]):
        return "good"
    if score >= float(resolved["health_needs_attention_min"]):
        return "needs_attention"
    if score >= float(resolved["health_poor_min"]):
        return "poor"
    return "critical"


def _health_has_verified_evidence(ticket: DamageTicket) -> bool:
    return any(
        not item.is_deleted and item.verification_status in VERIFIED_EVIDENCE_STATUSES
        for item in (ticket.evidence or [])
    )


def calculate_road_health(segment: RoadSegment, *, config: ScoringConfiguration | None = None,
                          save: bool = True, trigger: str = "calculation") -> dict:
    """Score C: condition of a whole road segment (0 = poor, 100 = healthy).

    Transparent formula with configurable weights and grade boundaries:
      score = 100 - active damage penalties - reopened penalties
              - evidence coverage penalty - inspection penalty (if stale)
              + verified repair bonus + inspection bonus (if recent)

    A road with no tickets, no inspection and no evidence is `not_assessed` (no score).
    A road without an inspection can never receive a perfect score (configurable cap).
    """
    settings = configuration_settings(config or ensure_default_configuration())
    tickets = list(db.session.scalars(
        select(DamageTicket)
        .options(selectinload(DamageTicket.evidence))
        .where(
            DamageTicket.road_segment_id == segment.id,
            DamageTicket.deleted_at.is_(None),
        )
    ).all())
    active = [ticket for ticket in tickets if ticket.status in ACTIVE_TICKET_STATUSES]
    repaired = [ticket for ticket in tickets if ticket.status in REPAIRED_TICKET_STATUSES]
    considered = [ticket for ticket in tickets if ticket.status != TicketStatus.REJECTED]
    now = utcnow()

    assessed = bool(tickets) or segment.last_inspection_at is not None

    priority_penalty = {
        TicketPriority.LOW: float(settings["health_penalty_low"]),
        TicketPriority.MEDIUM: float(settings["health_penalty_medium"]),
        TicketPriority.HIGH: float(settings["health_penalty_high"]),
        TicketPriority.CRITICAL: float(settings["health_penalty_critical"]),
    }
    severity_weight = float(settings["health_severity_weight"])

    penalty = 0.0
    severity_penalty = 0.0
    per_ticket: list[dict] = []
    for ticket in active:
        base = priority_penalty.get(ticket.priority, priority_penalty[TicketPriority.MEDIUM])
        severity_component = 0.0
        if ticket.severity_score is not None:
            severity_component = round(float(ticket.severity_score) / 100.0 * severity_weight, 2)
        penalty += base + severity_component
        severity_penalty += severity_component
        per_ticket.append({
            "ticket_id": str(ticket.id),
            "priority": ticket.priority.value if ticket.priority else "medium",
            "penalty": round(base + severity_component, 2),
            "priority_penalty": round(base, 2),
            "severity_penalty": round(severity_component, 2),
            "severity_score": float(ticket.severity_score) if ticket.severity_score is not None else None,
        })

    reopen_penalty = 0.0
    reopened_tickets = [ticket for ticket in considered if (ticket.reopen_count or 0) > 0]
    if reopened_tickets:
        reopen_penalty = sum(
            min(int(ticket.reopen_count or 0), 3) * float(settings["health_reopened_penalty"])
            for ticket in reopened_tickets
        )

    recent_repairs = 0
    for ticket in repaired:
        finished = ticket.approved_at or ticket.resolved_at or ticket.closed_at
        if finished is not None and finished.tzinfo is None:
            finished = finished.replace(tzinfo=timezone.utc)
        recent = finished is None or (now - finished).days <= 365
        if not recent:
            continue
        # A repaired ticket counts as verified when it has passed evidence checks,
        # or when it was resolved through the legacy status flow without evidence.
        if _health_has_verified_evidence(ticket) or not (ticket.evidence or []):
            recent_repairs += 1
    repair_bonus = min(
        float(settings["health_repair_bonus_max"]),
        recent_repairs * float(settings["health_repair_bonus_per_ticket"]),
    )

    inspection_status = "unavailable"
    inspection_adjustment = 0.0
    inspection_age_days = None
    if segment.last_inspection_at is not None:
        inspected = segment.last_inspection_at
        if inspected.tzinfo is None:
            inspected = inspected.replace(tzinfo=timezone.utc)
        inspection_age_days = max((now - inspected).days, 0)
        if inspection_age_days <= int(settings["health_inspection_recent_days"]):
            inspection_status = "recent"
            inspection_adjustment = float(settings["health_inspection_recent_bonus"])
        elif inspection_age_days <= int(settings["health_inspection_stale_days"]):
            inspection_status = "aging"
            inspection_adjustment = 0.0
        else:
            inspection_status = "stale"
            inspection_adjustment = -float(settings["health_inspection_stale_penalty"])
    else:
        inspection_adjustment = 0.0

    # Evidence coverage: share of non-rejected tickets with verified after-repair evidence.
    total_considered = len(considered)
    covered = sum(1 for ticket in considered if _health_has_verified_evidence(ticket))
    evidence_coverage = round(covered / total_considered, 4) if total_considered else 1.0
    target = float(settings["health_evidence_coverage_target"])
    coverage_gap = max(0.0, target - evidence_coverage) / target if target > 0 else 0.0
    evidence_penalty = round(coverage_gap * float(settings["health_missing_evidence_penalty"]), 2)

    raw_score = 100.0 - penalty - reopen_penalty - evidence_penalty + repair_bonus + inspection_adjustment
    capped_by_inspection = False
    if not assessed:
        condition = None
    else:
        condition = max(0.0, min(100.0, raw_score))
        if segment.last_inspection_at is None:
            cap = float(settings["health_uninspected_cap"])
            if condition > cap:
                condition = cap
                capped_by_inspection = True
        condition = round(condition, 2)
    grade = health_grade(condition, settings)

    result = {
        "road_segment_id": str(segment.id),
        "condition_score": condition,
        "health_grade": grade,
        "assessed": assessed,
        "active_ticket_count": len(active),
        "repaired_ticket_count": len(repaired),
        "recent_verified_repairs": recent_repairs,
        "reopened_ticket_count": len(reopened_tickets),
        "evidence_coverage": evidence_coverage,
        "grade_boundaries": {
            "healthy": float(settings["health_healthy_min"]),
            "good": float(settings["health_good_min"]),
            "needs_attention": float(settings["health_needs_attention_min"]),
            "poor": float(settings["health_poor_min"]),
        },
        "formula": (
            "100 - active_damage_penalty - reopened_penalty - evidence_penalty "
            "+ verified_repair_bonus + inspection_adjustment"
        ),
        "factors": {
            "base_health": 100.0,
            "active_damage_penalty": round(penalty, 2),
            "severity_penalty": round(severity_penalty, 2),
            "active_ticket_breakdown": per_ticket,
            "reopened_penalty": round(reopen_penalty, 2),
            "reopened_ticket_count": len(reopened_tickets),
            "evidence_coverage": evidence_coverage,
            "evidence_coverage_target": target,
            "evidence_penalty": evidence_penalty,
            "verified_repair_bonus": round(repair_bonus, 2),
            "inspection_status": inspection_status,
            "inspection_age_days": inspection_age_days,
            "inspection_adjustment": inspection_adjustment,
            "uninspected_cap_applied": capped_by_inspection,
        },
        "notes": [
            "Active damage lowers segment health by ticket priority and damage severity.",
            "Reopened tickets add a penalty for each reopen (capped at three).",
            "Verified repairs in the last year add a capped bonus.",
            "Missing verified evidence lowers the score through evidence coverage.",
            "Inspection recency is explicit; missing inspection data is never fabricated.",
            "A road with no tickets and no inspection is not assessed, and an uninspected road cannot score above the configured cap.",
        ],
        "calculated_at": iso(now),
    }
    if save:
        segment.condition_score = Decimal(str(condition)) if condition is not None else None
        segment.active_ticket_count = len(active)
        segment.last_condition_calculated_at = now
        db.session.add(
            RoadHealthSnapshot(
                road_segment_id=segment.id,
                condition_score=segment.condition_score,
                health_grade=grade,
                active_ticket_count=len(active),
                factors=result["factors"],
                trigger=trigger,
                calculated_at=now,
            )
        )
    return result


def refresh_road_segments_for_tickets(tickets) -> None:
    segment_ids = {ticket.road_segment_id for ticket in tickets if ticket.road_segment_id}
    for segment_id in segment_ids:
        segment = db.session.get(RoadSegment, segment_id)
        if segment is not None and segment.deleted_at is None:
            calculate_road_health(segment)


def refresh_road_segment_by_id(segment_id) -> RoadSegment | None:
    if segment_id is None:
        return None
    segment = db.session.get(RoadSegment, segment_id)
    if segment is None or segment.deleted_at is not None:
        return None
    calculate_road_health(segment)
    return segment
