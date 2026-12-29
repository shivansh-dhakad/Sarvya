import type {
  AssignmentStatus,
  DamageType,
  EvidenceType,
  HealthGrade,
  VerificationStatus,
  NotificationType,
  ReportStatus,
  SeverityLevel,
  TicketPriority,
  TicketStatus,
  Tone,
  UserRole,
} from "../types";

export const ROLE_LABELS: Record<UserRole, string> = {
  citizen: "Citizen",
  authority: "Authority",
  admin: "Administrator",
};

export const ROLE_HOME: Record<UserRole, string> = {
  citizen: "/citizen",
  authority: "/authority",
  admin: "/admin",
};

export const DAMAGE_TYPE_LABELS: Record<DamageType, string> = {
  D00: "Longitudinal crack",
  D10: "Transverse crack",
  D20: "Alligator crack",
  D40: "Pothole",
  unknown: "Unknown / not sure",
};

export const DAMAGE_TYPE_OPTIONS: { value: DamageType; label: string }[] = [
  { value: "unknown", label: "Unknown / not sure" },
  { value: "D00", label: "D00 · Longitudinal crack" },
  { value: "D10", label: "D10 · Transverse crack" },
  { value: "D20", label: "D20 · Alligator crack" },
  { value: "D40", label: "D40 · Pothole" },
];

export const SEVERITY_LABELS: Record<SeverityLevel, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  critical: "Critical",
};

export const SEVERITY_TONES: Record<SeverityLevel, Tone> = {
  low: "neutral",
  medium: "info",
  high: "warning",
  critical: "danger",
};

export const REPORT_STATUS_LABELS: Record<ReportStatus, string> = {
  submitted: "Submitted",
  under_review: "Under review",
  linked_to_ticket: "Linked to ticket",
  resolved: "Resolved",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
};

export const REPORT_STATUS_TONES: Record<ReportStatus, Tone> = {
  submitted: "info",
  under_review: "warning",
  linked_to_ticket: "brand",
  resolved: "success",
  rejected: "danger",
  withdrawn: "neutral",
};

export const TICKET_STATUS_LABELS: Record<TicketStatus, string> = {
  open: "Open",
  triaged: "Triaged",
  assigned: "Assigned",
  in_progress: "In progress",
  repair_submitted: "Repair submitted",
  under_verification: "Under verification",
  approved: "Approved",
  reopened: "Reopened",
  resolved: "Resolved",
  closed: "Closed",
  rejected: "Rejected",
};

export const TICKET_STATUS_TONES: Record<TicketStatus, Tone> = {
  open: "info",
  triaged: "warning",
  assigned: "brand",
  in_progress: "warning",
  repair_submitted: "info",
  under_verification: "brand",
  approved: "success",
  reopened: "danger",
  resolved: "success",
  closed: "neutral",
  rejected: "danger",
};

export const TICKET_STATUS_TRANSITIONS: Record<TicketStatus, TicketStatus[]> = {
  open: ["triaged", "rejected"],
  triaged: ["assigned", "in_progress", "rejected"],
  assigned: ["in_progress", "triaged", "rejected"],
  in_progress: ["resolved", "assigned", "repair_submitted"],
  repair_submitted: ["under_verification", "in_progress", "reopened"],
  under_verification: ["approved", "in_progress", "reopened"],
  approved: ["closed", "reopened"],
  reopened: ["in_progress", "repair_submitted", "triaged"],
  resolved: ["closed", "in_progress", "reopened"],
  closed: ["reopened"],
  rejected: ["reopened"],
};

export const HEALTH_GRADE_LABELS: Record<HealthGrade, string> = {
  healthy: "Healthy",
  good: "Good",
  needs_attention: "Needs attention",
  poor: "Poor",
  critical: "Critical",
  not_assessed: "Not assessed",
};

export const HEALTH_GRADE_TONES: Record<HealthGrade, Tone> = {
  healthy: "success",
  good: "success",
  needs_attention: "warning",
  poor: "danger",
  critical: "danger",
  not_assessed: "neutral",
};

export const VERIFICATION_STATUS_LABELS: Record<VerificationStatus, string> = {
  pending: "Pending",
  passed: "Checks passed",
  failed: "Checks failed",
  needs_review: "Needs review",
};

export const VERIFICATION_STATUS_TONES: Record<VerificationStatus, Tone> = {
  pending: "neutral",
  passed: "success",
  failed: "danger",
  needs_review: "warning",
};

export const PRIORITY_LABELS: Record<TicketPriority, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  critical: "Critical",
};

export const PRIORITY_TONES: Record<TicketPriority, Tone> = {
  low: "neutral",
  medium: "info",
  high: "warning",
  critical: "danger",
};

export const ASSIGNMENT_STATUS_LABELS: Record<AssignmentStatus, string> = {
  assigned: "Assigned",
  accepted: "Accepted",
  completed: "Completed",
  cancelled: "Cancelled",
};

export const ASSIGNMENT_STATUS_TONES: Record<AssignmentStatus, Tone> = {
  assigned: "info",
  accepted: "warning",
  completed: "success",
  cancelled: "neutral",
};

export const EVIDENCE_TYPE_LABELS: Record<EvidenceType, string> = {
  completion: "Repair completion",
  verification: "Verification",
  inspection: "Inspection",
};

export const NOTIFICATION_TYPE_LABELS: Record<NotificationType, string> = {
  report_update: "Report update",
  ticket_update: "Ticket update",
  assignment: "Assignment",
  system: "System",
};

export const ADMIN_PERMISSIONS: { key: string; label: string; description: string }[] = [
  { key: "users.manage", label: "Manage users", description: "Create, update and deactivate platform users." },
  { key: "jurisdictions.manage", label: "Manage jurisdictions", description: "Create and edit jurisdictions and road segments." },
  { key: "scoring.manage", label: "Manage scoring", description: "Edit scoring configurations and factors." },
  { key: "audit.read", label: "Read audit log", description: "Read the audit log." },
  { key: "tickets.manage", label: "Manage tickets", description: "Create, assign and update maintenance tickets." },
  { key: "hotspots.manage", label: "Manage hotspots", description: "Create and update hotspots." },
  { key: "reports.read", label: "Read all reports", description: "Read and review citizen reports across all jurisdictions." },
];

// Demo accounts created by `flask --app app seed-demo` (development and demos only).
export const DEMO_ACCOUNTS: {
  role: UserRole;
  label: string;
  description: string;
  email: string;
  password: string;
}[] = [
  {
    role: "citizen",
    label: "Citizen",
    description: "Submit road damage reports and track them.",
    email: "citizen@pavexa.demo",
    password: "Demo@1234",
  },
  {
    role: "authority",
    label: "Authority",
    description: "Review reports and manage maintenance tickets.",
    email: "authority@pavexa.demo",
    password: "Demo@1234",
  },
  {
    role: "admin",
    label: "Administrator",
    description: "Manage users, jurisdictions, scoring and audit.",
    email: "admin@pavexa.demo",
    password: "Demo@1234",
  },
];

export const MAX_REPORT_IMAGES = 5;
export const MAX_IMAGE_MB = 10;
