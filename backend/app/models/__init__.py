"""SQLAlchemy models.

Importing this package registers every model on `db.metadata`, which is what
Alembic autogeneration and `db.create_all()` rely on.
"""
from app.models.base import SoftDeleteMixin, TimestampMixin, UUIDMixin, utcnow
from app.models.enums import (
    AssignmentStatus,
    DamageType,
    EvidenceType,
    HotspotStatus,
    InferenceJobStatus,
    NotificationType,
    PredictionDecision,
    PredictionStatus,
    ReportProcessingStatus,
    ReportStatus,
    SeverityLevel,
    TicketPriority,
    TicketStatus,
    UserRole,
    WorkerStatus,
)
from app.models.inference import InferenceJob, InferencePrediction, InferenceWorker
from app.models.jurisdiction import Jurisdiction, RoadHealthSnapshot, RoadSegment
from app.models.notification import AuditLog, Notification
from app.models.report import Report, ReportImage
from app.models.scoring import (
    FACTOR_KEY_ORDER,
    Hotspot,
    ScoringConfiguration,
    ScoringFactor,
    TicketScoreSnapshot,
    factor_sort_key,
)
from app.models.ticket import (
    CitizenTicketFeedback,
    DamageTicket,
    RepairEvidence,
    RepairTeam,
    TicketAssignment,
    TicketInvestigationNote,
    TicketReport,
    TicketStatusHistory,
)
from app.models.user import User, UserProfile

__all__ = [
    "AssignmentStatus",
    "AuditLog",
    "CitizenTicketFeedback",
    "DamageTicket",
    "DamageType",
    "EvidenceType",
    "FACTOR_KEY_ORDER",
    "Hotspot",
    "HotspotStatus",
    "InferenceJob",
    "InferenceJobStatus",
    "InferencePrediction",
    "InferenceWorker",
    "Jurisdiction",
    "Notification",
    "PredictionDecision",
    "PredictionStatus",
    "ReportProcessingStatus",
    "NotificationType",
    "RepairEvidence",
    "RepairTeam",
    "Report",
    "ReportImage",
    "ReportStatus",
    "RoadSegment",
    "RoadHealthSnapshot",
    "ScoringConfiguration",
    "ScoringFactor",
    "SeverityLevel",
    "SoftDeleteMixin",
    "TicketAssignment",
    "TicketInvestigationNote",
    "TicketPriority",
    "TicketReport",
    "TicketScoreSnapshot",
    "TicketStatus",
    "TicketStatusHistory",
    "TimestampMixin",
    "User",
    "UserProfile",
    "UserRole",
    "UUIDMixin",
    "WorkerStatus",
    "utcnow",
]
