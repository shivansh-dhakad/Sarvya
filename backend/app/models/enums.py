"""Domain enums.

Enums are stored as VARCHAR with CHECK constraints (`native_enum=False`) so
the same models run on Supabase PostgreSQL (with PostGIS) and on SQLite
during tests without custom enum type migrations.
"""
from __future__ import annotations

import enum

import sqlalchemy as sa


class UserRole(str, enum.Enum):
    CITIZEN = "citizen"
    AUTHORITY = "authority"
    ADMIN = "admin"


class DamageType(str, enum.Enum):
    """Damage classes from the YOLO26s road-damage ensemble (see docs/ML_MODEL_INSPECTION.md)."""

    D00 = "D00"  # longitudinal crack
    D10 = "D10"  # transverse crack
    D20 = "D20"  # alligator crack
    D40 = "D40"  # pothole
    UNKNOWN = "unknown"


class SeverityLevel(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ReportStatus(str, enum.Enum):
    SUBMITTED = "submitted"
    UNDER_REVIEW = "under_review"
    LINKED_TO_TICKET = "linked_to_ticket"
    RESOLVED = "resolved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class TicketStatus(str, enum.Enum):
    OPEN = "open"
    TRIAGED = "triaged"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    # Repair verification workflow states.
    REPAIR_SUBMITTED = "repair_submitted"
    UNDER_VERIFICATION = "under_verification"
    APPROVED = "approved"
    REOPENED = "reopened"
    # Legacy states kept for backward compatibility.
    RESOLVED = "resolved"
    CLOSED = "closed"
    REJECTED = "rejected"


class TicketPriority(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AssignmentStatus(str, enum.Enum):
    ASSIGNED = "assigned"
    ACCEPTED = "accepted"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class EvidenceType(str, enum.Enum):
    COMPLETION = "completion"
    VERIFICATION = "verification"
    INSPECTION = "inspection"


class HotspotStatus(str, enum.Enum):
    ACTIVE = "active"
    MONITORING = "monitoring"
    RESOLVED = "resolved"


class NotificationType(str, enum.Enum):
    REPORT_UPDATE = "report_update"
    TICKET_UPDATE = "ticket_update"
    ASSIGNMENT = "assignment"
    SYSTEM = "system"


class InferenceJobStatus(str, enum.Enum):
    """Lifecycle of one inference job (also the transactional outbox record)."""

    PENDING = "pending"      # committed with the report, not yet handed to the queue
    QUEUED = "queued"        # handed to the queue backend, waiting for a worker
    RUNNING = "running"      # claimed by one worker (atomic compare-and-set)
    SUCCEEDED = "succeeded"  # prediction persisted
    FAILED = "failed"        # permanent failure, marked for manual review


class ReportProcessingStatus(str, enum.Enum):
    """Aggregate image-analysis status shown for a report."""

    NO_IMAGES = "no_images"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class PredictionStatus(str, enum.Enum):
    COMPLETED = "completed"
    FAILED = "failed"


class PredictionDecision(str, enum.Enum):
    DAMAGE_DETECTED = "damage_detected"
    NO_DAMAGE_DETECTED = "no_damage_detected"
    MANUAL_REVIEW = "manual_review"
    FAILED = "failed"


class WorkerStatus(str, enum.Enum):
    STARTING = "starting"
    IDLE = "idle"
    BUSY = "busy"
    STOPPED = "stopped"


DAMAGE_TYPE_LABELS: dict[str, str] = {
    "D00": "Longitudinal crack",
    "D10": "Transverse crack",
    "D20": "Alligator crack",
    "D40": "Pothole",
    "unknown": "Unknown",
}

TICKET_STATUS_TRANSITIONS: dict[TicketStatus, tuple[TicketStatus, ...]] = {
    TicketStatus.OPEN: (TicketStatus.TRIAGED, TicketStatus.REJECTED),
    TicketStatus.TRIAGED: (TicketStatus.ASSIGNED, TicketStatus.IN_PROGRESS, TicketStatus.REJECTED),
    TicketStatus.ASSIGNED: (TicketStatus.IN_PROGRESS, TicketStatus.TRIAGED),
    TicketStatus.IN_PROGRESS: (
        TicketStatus.REPAIR_SUBMITTED,
        TicketStatus.RESOLVED,
        TicketStatus.ASSIGNED,
    ),
    TicketStatus.REPAIR_SUBMITTED: (
        TicketStatus.UNDER_VERIFICATION,
        TicketStatus.REPAIR_SUBMITTED,
        TicketStatus.IN_PROGRESS,
        TicketStatus.REJECTED,
    ),
    TicketStatus.UNDER_VERIFICATION: (
        TicketStatus.APPROVED,
        TicketStatus.REPAIR_SUBMITTED,
        TicketStatus.IN_PROGRESS,
        TicketStatus.REJECTED,
    ),
    TicketStatus.APPROVED: (TicketStatus.CLOSED, TicketStatus.REOPENED),
    TicketStatus.REOPENED: (TicketStatus.IN_PROGRESS, TicketStatus.ASSIGNED, TicketStatus.REPAIR_SUBMITTED),
    TicketStatus.RESOLVED: (
        TicketStatus.CLOSED,
        TicketStatus.IN_PROGRESS,
        TicketStatus.REOPENED,
        TicketStatus.REPAIR_SUBMITTED,
    ),
    TicketStatus.CLOSED: (TicketStatus.REOPENED,),
    TicketStatus.REJECTED: (TicketStatus.REOPENED,),
}


def enum_column(enum_cls: type[enum.Enum], length: int = 32) -> sa.Enum:
    """Portable enum column: VARCHAR + CHECK constraint using enum values."""
    return sa.Enum(
        enum_cls,
        native_enum=False,
        length=length,
        validate_strings=True,
        values_callable=lambda members: [member.value for member in members],
        name=enum_cls.__name__.lower(),
    )
