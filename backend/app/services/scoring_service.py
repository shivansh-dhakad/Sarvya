"""Rule-based severity and priority scoring.

Ticket severity is never derived from a model prediction alone. The score is a
weighted sum of configurable, explainable factors stored in
`scoring_configurations` / `scoring_factors`:

* damage type (claim or verified class)
* citizen reported severity (or authority verified severity)
* corroboration (how many reports are linked to the ticket)
* recency (older reports weigh less)

Phase 2 can add model-based evidence as another factor without changing the
storage model: the resulting score stays explainable and human-overridable.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import ScoringConfiguration, ScoringFactor, TicketPriority, utcnow
from app.utils.errors import ConflictError, NotFoundError, ValidationError
from app.utils.validators import Validator, coerce_uuid

KNOWN_FACTOR_KEYS = ("damage_type", "reported_severity", "corroboration", "recency", "priority_thresholds")

DEFAULT_PRIORITY_THRESHOLDS = {"critical": 75, "high": 55, "medium": 35}

DEFAULT_SCORING_FACTORS = [
    {
        "factor_key": "damage_type",
        "label": "Damage type",
        "weight": 0.40,
        "description": "Severity weight per damage class (D00-D40 come from the YOLO detector classes).",
        "parameters": {
            "scores": {"D00": 2, "D10": 2, "D20": 3, "D40": 4, "unknown": 1},
            "scale_max": 4,
        },
    },
    {
        "factor_key": "reported_severity",
        "label": "Reported severity",
        "weight": 0.30,
        "description": "Highest severity claimed by citizens or verified by an authority.",
        "parameters": {
            "scores": {"low": 1, "medium": 2, "high": 3, "critical": 4},
            "scale_max": 4,
        },
    },
    {
        "factor_key": "corroboration",
        "label": "Report corroboration",
        "weight": 0.20,
        "description": "More independent reports on one ticket raise the score, up to a cap.",
        "parameters": {"per_report": 0.5, "max_score": 4},
    },
    {
        "factor_key": "recency",
        "label": "Recency",
        "weight": 0.10,
        "description": "Score decays with the age of the most recent linked report.",
        "parameters": {"half_life_days": 14},
    },
    {
        "factor_key": "priority_thresholds",
        "label": "Priority thresholds",
        "weight": 0.0,
        "description": "Lower score bound for critical, high and medium priority.",
        "parameters": dict(DEFAULT_PRIORITY_THRESHOLDS),
    },
]

_SEVERITY_ORDER = ("low", "medium", "high", "critical")


# --------------------------------------------------------------------------- configuration


def ensure_default_configuration(created_by: uuid.UUID | None = None) -> ScoringConfiguration:
    """Return the active configuration, seeding the default one when none exists."""
    config = get_active_configuration()
    if config is not None:
        return config
    config = ScoringConfiguration(
        name="Default severity model",
        version=1,
        description="Initial rule-based severity model. Weights are configurable by administrators.",
        is_active=True,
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
    return config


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
    return {
        "factor_key": factor_key,
        "label": label,
        "weight": float(weight or 0.0),
        "parameters": parameters or {},
        "description": description,
    }


def create_configuration(payload: dict, *, created_by: uuid.UUID | None = None) -> ScoringConfiguration:
    validator = Validator(payload)
    name = validator.string("name", required=True, min_len=3, max_len=100)
    description = validator.string("description", max_len=1000)
    activate = bool(validator.boolean("activate", default=True))
    raw_factors = payload.get("factors")
    if raw_factors is not None and not isinstance(raw_factors, list):
        validator._error("factors", "Must be a list.")
    validator.validate()

    factors = [_validate_factor(raw, index) for index, raw in enumerate(raw_factors or [])] if raw_factors else [
        dict(factor, weight=float(factor["weight"])) for factor in DEFAULT_SCORING_FACTORS
    ]
    keys = [factor["factor_key"] for factor in factors]
    if len(keys) != len(set(keys)):
        raise ValidationError("Each factor_key may only appear once.")

    max_version = db.session.scalar(
        select(func.max(ScoringConfiguration.version)).where(ScoringConfiguration.name == name)
    ) or 0

    if activate:
        db.session.execute(update(ScoringConfiguration).values(is_active=False))
        db.session.flush()

    config = ScoringConfiguration(
        name=name,
        version=max_version + 1,
        description=description,
        is_active=activate,
        effective_from=utcnow(),
        created_by=created_by,
    )
    for factor in factors:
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
    return get_configuration(config.id)


def activate_configuration(config_id: str) -> ScoringConfiguration:
    config = get_configuration(config_id)
    if config.is_active:
        return config
    db.session.execute(update(ScoringConfiguration).where(ScoringConfiguration.is_active.is_(True)).values(is_active=False))
    db.session.flush()
    config.is_active = True
    config.effective_from = utcnow()
    config.effective_to = None
    db.session.commit()
    return get_configuration(config_id)


def update_factor(factor_id, payload: dict) -> ScoringFactor:
    factor = db.session.get(ScoringFactor, coerce_uuid(factor_id, "factor_id"))
    if factor is None:
        raise NotFoundError("Scoring factor not found.")
    validator = Validator(payload)
    weight = validator.number("weight", required=False, min_value=0.0, max_value=1.0)
    parameters = validator.dict_field("parameters", required=False)
    label = validator.string("label", max_len=120)
    validator.validate()
    if weight is not None:
        factor.weight = Decimal(str(weight))
    if parameters is not None:
        factor.parameters = parameters
    if label is not None:
        factor.label = label
    db.session.commit()
    return factor


# --------------------------------------------------------------------------- calculation


def _normalised(value: float, scale_max: float) -> float:
    if scale_max <= 0:
        return 0.0
    return max(0.0, min(1.0, value / scale_max))


def calculate_score(*, damage_type: str, severity_claim: str | None, report_count: int = 1,
                    last_reported_at: datetime | None = None,
                    config: ScoringConfiguration | None = None) -> dict:
    """Compute a 0-100 severity score and map it to a priority band."""
    config = config or ensure_default_configuration()
    factors = {factor.factor_key: factor for factor in config.factors}

    def params(key: str) -> dict:
        factor = factors.get(key)
        if factor is not None and factor.parameters:
            return factor.parameters
        return next(item["parameters"] for item in DEFAULT_SCORING_FACTORS if item["factor_key"] == key)

    def weight(key: str) -> float:
        factor = factors.get(key)
        if factor is None:
            fallback = next(item["weight"] for item in DEFAULT_SCORING_FACTORS if item["factor_key"] == key)
            return float(fallback)
        return float(factor.weight)

    # 1. damage type
    damage_params = params("damage_type")
    damage_scores = damage_params.get("scores", {})
    damage_value = float(damage_scores.get(damage_type, damage_scores.get("unknown", 1)))
    damage_norm = _normalised(damage_value, float(damage_params.get("scale_max", 4)))

    # 2. reported / verified severity
    severity_params = params("reported_severity")
    severity_scores = severity_params.get("scores", {})
    severity_value = float(severity_scores.get(severity_claim or "medium", 2))
    severity_norm = _normalised(severity_value, float(severity_params.get("scale_max", 4)))

    # 3. corroboration
    corroboration_params = params("corroboration")
    per_report = float(corroboration_params.get("per_report", 0.5))
    max_score = float(corroboration_params.get("max_score", 4))
    corroboration_norm = _normalised(min(max(report_count, 1) * per_report, max_score), max_score)

    # 4. recency
    recency_params = params("recency")
    half_life = max(float(recency_params.get("half_life_days", 14)), 0.1)
    reference = last_reported_at or utcnow()
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    age_days = max((utcnow() - reference).total_seconds() / 86400.0, 0.0)
    recency_norm = 0.5 ** (age_days / half_life)

    component_weights = {
        "damage_type": max(weight("damage_type"), 0.0),
        "reported_severity": max(weight("reported_severity"), 0.0),
        "corroboration": max(weight("corroboration"), 0.0),
        "recency": max(weight("recency"), 0.0),
    }
    total_weight = sum(component_weights.values()) or 1.0
    score = 100.0 * (
        component_weights["damage_type"] * damage_norm
        + component_weights["reported_severity"] * severity_norm
        + component_weights["corroboration"] * corroboration_norm
        + component_weights["recency"] * recency_norm
    ) / total_weight
    score = round(score, 2)

    thresholds = {**DEFAULT_PRIORITY_THRESHOLDS, **params("priority_thresholds")}
    if score >= float(thresholds["critical"]):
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
        "components": {
            "damage_type": round(damage_norm, 4),
            "reported_severity": round(severity_norm, 4),
            "corroboration": round(corroboration_norm, 4),
            "recency": round(recency_norm, 4),
        },
        "configuration_id": str(config.id),
        "configuration_version": config.version,
    }


def highest_severity(severities: list[str | None]) -> str | None:
    """Return the highest severity level from a list of claim values."""
    best = None
    best_index = -1
    for value in severities:
        if value in _SEVERITY_ORDER:
            index = _SEVERITY_ORDER.index(value)
            if index > best_index:
                best, best_index = value, index
    return best
