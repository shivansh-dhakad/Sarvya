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
    TicketPriority,
    TicketReport,
    TicketScoreSnapshot,
    TicketStatus,
    utcnow,
)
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
)
REPAIRED_TICKET_STATUSES = (TicketStatus.RESOLVED, TicketStatus.CLOSED)

# Road health penalties per active ticket priority point value.
HEALTH_PENALTY = {
    TicketPriority.LOW: 4.0,
    TicketPriority.MEDIUM: 8.0,
    TicketPriority.HIGH: 14.0,
    TicketPriority.CRITICAL: 25.0,
}
SEVERITY_ORDER = ("low", "medium", "high", "critical")


# --------------------------------------------------------------------------- configuration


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
            if value <= 0:
                raise ValidationError(f"Setting '{key}' must be greater than zero.", details=[{"field": f"settings.{key}", "message": "Must be greater than zero."}])
            settings[key] = value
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

    factors: list[dict] = []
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
                entry["parameters"] = parameters
            if label is not None:
                entry["label"] = label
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


def recalculate_open_tickets(*, trigger: str = "recalculation", config: ScoringConfiguration | None = None,
                             jurisdiction_id=None) -> dict:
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


def calculate_road_health(segment: RoadSegment, *, config: ScoringConfiguration | None = None,
                          save: bool = True) -> dict:
    """Score C: condition of a whole road segment (0 = poor, 100 = healthy)."""
    tickets = db.session.scalars(
        select(DamageTicket).where(
            DamageTicket.road_segment_id == segment.id,
            DamageTicket.deleted_at.is_(None),
        )
    ).all()
    active = [ticket for ticket in tickets if ticket.status in ACTIVE_TICKET_STATUSES]
    repaired = [ticket for ticket in tickets if ticket.status in REPAIRED_TICKET_STATUSES]
    now = utcnow()

    penalty = 0.0
    per_ticket: list[dict] = []
    for ticket in active:
        value = HEALTH_PENALTY.get(ticket.priority, HEALTH_PENALTY[TicketPriority.MEDIUM])
        penalty += value
        per_ticket.append({"ticket_id": str(ticket.id), "priority": ticket.priority.value, "penalty": value})

    recent_repairs = 0
    for ticket in repaired:
        resolved = ticket.resolved_at
        if resolved is not None and resolved.tzinfo is None:
            resolved = resolved.replace(tzinfo=timezone.utc)
        if resolved is None or (now - resolved).days <= 365:
            recent_repairs += 1
    repair_bonus = min(10.0, recent_repairs * 2.0)

    inspection_status = "unavailable"
    inspection_adjustment = 0.0
    inspection_age_days = None
    if segment.last_inspection_at is not None:
        inspected = segment.last_inspection_at
        if inspected.tzinfo is None:
            inspected = inspected.replace(tzinfo=timezone.utc)
        inspection_age_days = max((now - inspected).days, 0)
        if inspection_age_days <= 180:
            inspection_status = "recent"
            inspection_adjustment = 5.0
        elif inspection_age_days <= 365:
            inspection_status = "aging"
        else:
            inspection_status = "stale"
            inspection_adjustment = -5.0
    else:
        inspection_adjustment = 0.0

    condition = max(0.0, min(100.0, 100.0 - penalty + repair_bonus + inspection_adjustment))
    condition = round(condition, 2)

    result = {
        "road_segment_id": str(segment.id),
        "condition_score": condition,
        "active_ticket_count": len(active),
        "repaired_ticket_count": len(repaired),
        "recent_verified_repairs": recent_repairs,
        "factors": {
            "base_health": 100.0,
            "active_damage_penalty": round(penalty, 2),
            "active_ticket_breakdown": per_ticket,
            "verified_repair_bonus": round(repair_bonus, 2),
            "inspection_status": inspection_status,
            "inspection_age_days": inspection_age_days,
            "inspection_adjustment": inspection_adjustment,
        },
        "notes": [
            "Active damage lowers segment health by ticket priority.",
            "Verified repairs in the last year add a capped bonus.",
            "Inspection recency is explicit; missing inspection data is never fabricated.",
        ],
        "calculated_at": iso(now),
    }
    if save:
        segment.condition_score = Decimal(str(condition))
        segment.active_ticket_count = len(active)
        segment.last_condition_calculated_at = now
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
