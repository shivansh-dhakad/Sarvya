import type { ReactNode } from "react";
import type {
  AssignmentStatus,
  ReportStatus,
  SeverityLevel,
  TicketPriority,
  TicketStatus,
  UserRole,
} from "../types";
import { Badge } from "./ui/Badge";
import {
  ASSIGNMENT_STATUS_LABELS,
  ASSIGNMENT_STATUS_TONES,
  PRIORITY_LABELS,
  PRIORITY_TONES,
  REPORT_STATUS_LABELS,
  REPORT_STATUS_TONES,
  ROLE_LABELS,
  SEVERITY_LABELS,
  SEVERITY_TONES,
  TICKET_STATUS_LABELS,
  TICKET_STATUS_TONES,
} from "../utils/constants";

export function ReportStatusBadge({ status }: { status: ReportStatus }) {
  return <Badge tone={REPORT_STATUS_TONES[status] ?? "neutral"}>{REPORT_STATUS_LABELS[status] ?? status}</Badge>;
}

export function TicketStatusBadge({ status }: { status: TicketStatus }) {
  return <Badge tone={TICKET_STATUS_TONES[status] ?? "neutral"}>{TICKET_STATUS_LABELS[status] ?? status}</Badge>;
}

export function PriorityBadge({ priority }: { priority: TicketPriority }) {
  return <Badge tone={PRIORITY_TONES[priority] ?? "neutral"}>{PRIORITY_LABELS[priority] ?? priority}</Badge>;
}

export function SeverityBadge({ severity }: { severity: SeverityLevel }) {
  return <Badge tone={SEVERITY_TONES[severity] ?? "neutral"}>{SEVERITY_LABELS[severity] ?? severity}</Badge>;
}

export function AssignmentStatusBadge({ status }: { status: AssignmentStatus }) {
  return (
    <Badge tone={ASSIGNMENT_STATUS_TONES[status] ?? "neutral"}>
      {ASSIGNMENT_STATUS_LABELS[status] ?? status}
    </Badge>
  );
}

export function RoleBadge({ role }: { role: UserRole }) {
  const tone = role === "admin" ? "brand" : role === "authority" ? "info" : "neutral";
  return <Badge tone={tone}>{ROLE_LABELS[role] ?? role}</Badge>;
}

export function DetailRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5 py-2 sm:flex-row sm:items-start sm:justify-between sm:gap-6">
      <dt className="shrink-0 text-xs font-medium uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="min-w-0 break-words text-sm text-slate-800 sm:text-right">{children}</dd>
    </div>
  );
}
