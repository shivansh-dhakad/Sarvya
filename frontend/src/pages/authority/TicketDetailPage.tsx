import { useEffect, useMemo, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AssignmentStatusBadge,
  PriorityBadge,
} from "../../components/DomainBadges";
import { PredictionDetails } from "../../components/authority/PredictionDetails";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage, resolveMediaUrl } from "../../services/api";
import { teamsService, usersService } from "../../services/admin.service";
import { ticketsService } from "../../services/tickets.service";
import {
  DAMAGE_TYPE_LABELS,
  DAMAGE_TYPE_OPTIONS,
  EVIDENCE_TYPE_LABELS,
  PRIORITY_LABELS,
  SEVERITY_LABELS,
  TICKET_STATUS_LABELS,
  TICKET_STATUS_TRANSITIONS,
  VERIFICATION_STATUS_LABELS,
  VERIFICATION_STATUS_TONES,
} from "../../utils/constants";
import { formatCoords, formatDateTime, formatDuration, labelize } from "../../utils/format";
import type {
  AuditLogEntry,
  DamageType,
  EvidenceType,
  RepairTeam,
  RepairEvidence,
  SeverityLevel,
  TicketPriority,
  TicketStatus,
  UserSummary,
  VerificationStatus,
} from "../../types";

function auditSummary(entry: AuditLogEntry): string {
  const details = entry.details ?? {};
  if (details.changes && typeof details.changes === "object") {
    const parts = Object.entries(details.changes as Record<string, { from?: unknown; to?: unknown }>).map(
      ([field, change]) => `${field.replace(/_/g, " ")}: ${String(change.from ?? "—")} → ${String(change.to ?? "—")}`,
    );
    if (parts.length > 0) return parts.join("; ");
  }
  if (typeof details.reason === "string" && details.reason) return details.reason;
  if (typeof details.body === "string" && details.body) return details.body;
  if (typeof details.changed_fields === "string") return details.changed_fields;
  if (Array.isArray(details.changed_fields)) return `Changed: ${(details.changed_fields as string[]).join(", ")}`;
  const keys = Object.keys(details).filter((key) => details[key] != null && details[key] !== "");
  if (keys.length === 0) return "";
  return keys
    .slice(0, 3)
    .map((key) => `${key.replace(/_/g, " ")}: ${typeof details[key] === "object" ? JSON.stringify(details[key]) : String(details[key])}`)
    .join("; ");
}

function priorityHeaderPill(priority: TicketPriority): string {
  if (priority === "critical") return "bg-light-error-container text-light-on-error-container";
  if (priority === "high") return "bg-warning-container text-on-warning-container";
  if (priority === "medium") return "bg-light-secondary-container text-light-on-secondary-container";
  return "bg-warning-container text-on-warning-container";
}

function historyKindPill(kind: string): string {
  if (kind === "Audit") return "bg-light-surface-container text-light-on-surface-variant";
  if (kind === "Inspection") return "bg-warning-container text-on-warning-container";
  return "bg-light-secondary-container text-light-on-secondary-container";
}

const fieldClass =
  "w-full rounded-md border border-light-outline-variant bg-light-surface-container-lowest px-3 py-2 font-body text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary/20";

export function TicketDetailPage() {
  const { ticketId } = useParams<{ ticketId: string }>();
  const { success, error: toastError } = useToast();

  const { data: ticket, loading, error, reload } = useApi(
    () => ticketsService.get(ticketId ?? ""),
    [ticketId],
  );

  const [teams, setTeams] = useState<RepairTeam[]>([]);
  const [assignable, setAssignable] = useState<UserSummary[]>([]);
  const [busy, setBusy] = useState<string | null>(null);

  const [nextStatus, setNextStatus] = useState("");
  const [statusReason, setStatusReason] = useState("");
  const [editTitle, setEditTitle] = useState("");
  const [editDamageType, setEditDamageType] = useState<DamageType>("unknown");
  const [editPriority, setEditPriority] = useState<TicketPriority>("medium");
  const [editSeverity, setEditSeverity] = useState("");
  const [showEdit, setShowEdit] = useState(false);
  const [teamId, setTeamId] = useState("");
  const [expectedDate, setExpectedDate] = useState("");
  const [assignNotes, setAssignNotes] = useState("");
  const [assignReason, setAssignReason] = useState("");
  const [showEscalate, setShowEscalate] = useState(false);
  const [escalateReason, setEscalateReason] = useState("");
  const [noteType, setNoteType] = useState<"finding" | "note" | "inspection_request">("finding");
  const [noteBody, setNoteBody] = useState("");
  const [noteReportId, setNoteReportId] = useState("");
  const [reportReasons, setReportReasons] = useState<Record<string, string>>({});
  const [rejectOpenId, setRejectOpenId] = useState<string | null>(null);
  const [evidenceType, setEvidenceType] = useState<EvidenceType>("completion");
  const [evidenceNote, setEvidenceNote] = useState("");
  const evidenceInputRef = useRef<HTMLInputElement | null>(null);

  // After-repair evidence and verification workflow.
  const [afterFile, setAfterFile] = useState<File | null>(null);
  const [afterLat, setAfterLat] = useState("");
  const [afterLng, setAfterLng] = useState("");
  const [afterAccuracy, setAfterAccuracy] = useState("");
  const [afterNote, setAfterNote] = useState("");
  const [afterBusy, setAfterBusy] = useState(false);
  const [geoBusy, setGeoBusy] = useState(false);
  const [decisionReason, setDecisionReason] = useState("");
  const [timeoutChoice, setTimeoutChoice] = useState<"approve" | "reject" | "close">("close");
  const [reopenReason, setReopenReason] = useState("");
  const afterInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!ticket) return;
    setEditTitle(ticket.title);
    setEditDamageType(ticket.damage_type);
    setEditPriority(ticket.priority);
    setEditSeverity(ticket.verified_severity ?? "");
    setNextStatus(TICKET_STATUS_TRANSITIONS[ticket.status][0] ?? "");
    teamsService.list().then(setTeams).catch(() => setTeams([]));
    usersService.assignable().then(setAssignable).catch(() => setAssignable([]));
  }, [ticket?.id, ticket?.updated_at, ticket?.status]);

  useEffect(() => {
    if (!ticketId) return;
    const onRealtime = (event: Event) => {
      const detail = (event as CustomEvent<{ ticket_id?: string | null; entity_id?: string | null }>).detail;
      if (detail && (detail.ticket_id === ticketId || detail.entity_id === ticketId)) reload();
    };
    window.addEventListener("authority:realtime", onRealtime);
    return () => window.removeEventListener("authority:realtime", onRealtime);
  }, [ticketId, reload]);

  const allowedTransitions = useMemo<TicketStatus[]>(
    () =>
      (ticket ? TICKET_STATUS_TRANSITIONS[ticket.status] : []).filter(
        (status) => !["repair_submitted", "under_verification", "approved"].includes(status),
      ),
    [ticket],
  );

  const historyItems = useMemo(() => {
    if (!ticket) return [];
    const items: { key: string; at: string; kind: string; actor: string; title: string; body?: string }[] = [];
    ticket.status_history.forEach((entry) => {
      items.push({
        key: `status-${entry.id}`,
        at: entry.changed_at,
        kind: "Status",
        actor: entry.changed_by_user?.full_name ?? "System",
        title: entry.from_status
          ? `${TICKET_STATUS_LABELS[entry.from_status]} → ${TICKET_STATUS_LABELS[entry.to_status]}`
          : `Created as ${TICKET_STATUS_LABELS[entry.to_status]}`,
        body: entry.reason ?? undefined,
      });
    });
    (ticket.investigation_notes ?? []).forEach((note) => {
      items.push({
        key: `note-${note.id}`,
        at: note.created_at,
        kind: note.note_type === "inspection_request" ? "Inspection" : labelize(note.note_type),
        actor: note.author?.full_name ?? "Authority",
        title:
          note.note_type === "inspection_request"
            ? "Further inspection requested"
            : note.note_type === "finding"
              ? "Investigation finding"
              : "Investigation note",
        body: note.body,
      });
    });
    (ticket.audit_history ?? []).forEach((entry) => {
      items.push({
        key: `audit-${entry.id}`,
        at: entry.created_at,
        kind: "Audit",
        actor: entry.actor?.full_name ?? "System",
        title: labelize(entry.action),
        body: auditSummary(entry) || undefined,
      });
    });
    return items.sort((a, b) => new Date(b.at).getTime() - new Date(a.at).getTime());
  }, [ticket]);

  if (loading) return <InlineLoader label="Loading ticket…" />;
  if (error || !ticket) {
    return (
      <div className="flex flex-col gap-gutter-md">
        <Alert tone="error">{error ?? "Ticket not found."}</Alert>
        <Link
          to="/authority/tickets"
          className="inline-flex self-start rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-4 py-2 font-label text-label-sm text-light-on-surface hover:bg-light-surface-container-low"
        >
          ← Back to priority queue
        </Link>
      </div>
    );
  }

  const activeAssignment = ticket.assignments.find(
    (assignment) => assignment.status === "assigned" || assignment.status === "accepted",
  );
  const terminal = ticket.status === "resolved" || ticket.status === "closed" || ticket.status === "rejected";
  const explanation = ticket.priority_explanation ?? null;
  const sortedReports = [...ticket.reports].sort((a, b) => Number(b.is_primary) - Number(a.is_primary));
  const primaryGpsAccuracy = ticket.reports.find((report) => report.is_primary)?.gps_accuracy_m;
  const afterEvidence = [...ticket.evidence]
    .filter((item) => item.evidence_type === "completion" && (item.verification_status || item.location_verified !== undefined || item.gps_accuracy_m != null))
    .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
  const latestAfter: RepairEvidence | undefined = afterEvidence[0];
  const canUploadAfter = ["open", "triaged", "assigned", "in_progress", "reopened"].includes(ticket.status);
  const canStartVerification = ticket.status === "repair_submitted";
  const canDecide = ticket.status === "under_verification";
  const canClose = ticket.status === "approved" || ticket.status === "resolved";
  const canReopen = ticket.status === "closed" || ticket.status === "rejected" || ticket.status === "resolved";
  const reporterFeedback = ticket.feedback ?? [];
  const latestYolo = (latestAfter?.yolo_result ?? null) as Record<string, unknown> | null;
  const latestChecks = latestAfter?.verification_checks?.checks ?? [];

  const run = async (key: string, action: () => Promise<unknown>, onDone?: () => void) => {
    setBusy(key);
    try {
      await action();
      onDone?.();
      reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const handleStatusChange = (event: FormEvent) => {
    event.preventDefault();
    if (!nextStatus) return;
    if (nextStatus === "reopened") {
      if (statusReason.trim().length < 3) {
        toastError("Write a short reason to reopen this ticket.");
        return;
      }
      void run("status", async () => {
        await ticketsService.reopenTicket(ticket.id, statusReason.trim());
        success("Ticket reopened.");
        setStatusReason("");
      });
      return;
    }
    if (nextStatus === "under_verification" || nextStatus === "approved" || nextStatus === "closed" || nextStatus === "repair_submitted") {
      toastError("Use the repair verification actions below for this step.");
      return;
    }
    void run("status", async () => {
      await ticketsService.changeStatus(ticket.id, nextStatus, statusReason.trim() || undefined);
      success(`Ticket moved to ${TICKET_STATUS_LABELS[nextStatus as TicketStatus]}.`);
      setStatusReason("");
    });
  };

  const captureAfterGps = () => {
    if (!navigator.geolocation) {
      toastError("GPS is not available in this browser. Enter coordinates manually.");
      return;
    }
    setGeoBusy(true);
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setAfterLat(position.coords.latitude.toFixed(6));
        setAfterLng(position.coords.longitude.toFixed(6));
        setAfterAccuracy(position.coords.accuracy ? position.coords.accuracy.toFixed(1) : "");
        setGeoBusy(false);
      },
      (geoError) => {
        setGeoBusy(false);
        toastError(geoError.message || "Could not read GPS location. Enter coordinates manually.");
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
    );
  };

  const submitAfterEvidence = async () => {
    if (!afterFile) {
      toastError("Choose an after-repair photo first.");
      return;
    }
    const lat = Number(afterLat);
    const lng = Number(afterLng);
    const accuracy = Number(afterAccuracy);
    if (!afterLat || !afterLng || Number.isNaN(lat) || Number.isNaN(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180) {
      toastError("Enter or capture valid GPS coordinates for the after photo.");
      return;
    }
    if (!afterAccuracy || Number.isNaN(accuracy) || accuracy < 0) {
      toastError("GPS accuracy in metres is required for after-repair evidence.");
      return;
    }
    setAfterBusy(true);
    try {
      const form = new FormData();
      form.append("file", afterFile);
      form.append("latitude", String(lat));
      form.append("longitude", String(lng));
      form.append("gps_accuracy_m", String(accuracy));
      form.append("captured_at", new Date().toISOString());
      if (afterNote.trim()) form.append("note", afterNote.trim());
      const result = await ticketsService.uploadAfterEvidence(ticket.id, form);
      const status = result.verification_status ?? "pending";
      if (status === "passed") {
        success("After-repair photo uploaded. Automatic checks passed; authority approval is still required.");
      } else if (status === "failed") {
        toastError(result.review_reason || "Automatic checks failed. Review the findings and return the ticket or request another photo.");
      } else {
        toastError(result.review_reason || "Evidence needs manual review. Check the verification findings before deciding.");
      }
      setAfterFile(null);
      setAfterNote("");
      if (afterInputRef.current) afterInputRef.current.value = "";
      reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setAfterBusy(false);
    }
  };

  const runVerificationAction = async (key: string, action: () => Promise<unknown>, onDone: () => void) => {
    setBusy(key);
    try {
      await action();
      onDone();
      reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const handleEdit = (event: FormEvent) => {
    event.preventDefault();
    void run("edit", async () => {
      await ticketsService.update(ticket.id, {
        title: editTitle.trim(),
        damage_type: editDamageType,
        priority: editPriority,
        verified_severity: editSeverity || null,
        recalculate_priority: true,
      });
      success("Classification and severity saved. The audit log has the change.");
      setShowEdit(false);
    });
  };

  const handleAssignTeam = (event: FormEvent) => {
    event.preventDefault();
    if (!teamId) {
      toastError("Select a repair team first.");
      return;
    }
    if (activeAssignment && !assignReason.trim()) {
      toastError("Enter a reason to reassign this ticket.");
      return;
    }
    void run("assign", async () => {
      await ticketsService.assignTeam(ticket.id, {
        team_id: teamId,
        expected_completion_date: expectedDate || undefined,
        notes: assignNotes.trim() || undefined,
        reason: activeAssignment ? assignReason.trim() : undefined,
      });
      success(activeAssignment ? "Ticket reassigned. The reason was saved." : "Repair team assigned.");
      setTeamId("");
      setExpectedDate("");
      setAssignNotes("");
      setAssignReason("");
    });
  };

  const handleAssignOfficer = (event: FormEvent) => {
    event.preventDefault();
    if (!teamId) {
      toastError("Select an officer first.");
      return;
    }
    if (activeAssignment && !assignReason.trim()) {
      toastError("Enter a reason to reassign this ticket.");
      return;
    }
    void run("assign", async () => {
      await ticketsService.assignTeam(ticket.id, {
        assignee_id: teamId,
        expected_completion_date: expectedDate || undefined,
        notes: assignNotes.trim() || undefined,
        reason: activeAssignment ? assignReason.trim() : undefined,
      });
      success(activeAssignment ? "Ticket reassigned." : "Ticket assigned.");
      setTeamId("");
      setExpectedDate("");
      setAssignNotes("");
      setAssignReason("");
    });
  };

  const handleAssignmentAction = (assignmentId: string, status: "accepted" | "completed" | "cancelled") => {
    void run(`assignment-${status}`, async () => {
      const confirmText =
        status === "cancelled"
          ? "Cancel this assignment? The ticket returns to triaged."
          : status === "completed"
            ? "Mark this repair assignment as completed?"
            : undefined;
      if (confirmText && !window.confirm(confirmText)) return;
      await ticketsService.updateAssignment(ticket.id, assignmentId, status);
      success(`Assignment marked as ${status}.`);
    });
  };

  const handleEscalate = (event: FormEvent) => {
    event.preventDefault();
    if (escalateReason.trim().length < 3) {
      toastError("Write a short reason for escalation.");
      return;
    }
    void run("escalate", async () => {
      await ticketsService.escalate(ticket.id, escalateReason.trim());
      success("Ticket escalated to critical priority.");
      setEscalateReason("");
      setShowEscalate(false);
    });
  };

  const handleNote = (event: FormEvent) => {
    event.preventDefault();
    if (noteBody.trim().length < 2) {
      toastError("Write a short finding or note.");
      return;
    }
    void run("note", async () => {
      await ticketsService.addInvestigationNote(ticket.id, {
        note_type: noteType,
        body: noteBody.trim(),
        report_id: noteReportId || undefined,
      });
      success(noteType === "inspection_request" ? "Inspection request recorded." : "Finding saved to the ticket history.");
      setNoteBody("");
      setNoteReportId("");
    });
  };

  const reviewReport = (reportId: string, decision: "approve" | "reject") => {
    const reason = (reportReasons[reportId] ?? "").trim();
    if (decision === "reject" && reason.length < 2) {
      toastError("Write a reason before rejecting this report.");
      return;
    }
    void run(`report-${reportId}-${decision}`, async () => {
      await ticketsService.reviewReport(ticket.id, reportId, decision, reason || undefined);
      success(decision === "approve" ? "Report approved and recorded." : "Report rejected with a reason.");
      setReportReasons((current) => ({ ...current, [reportId]: "" }));
      setRejectOpenId(null);
    });
  };

  const handleEvidenceSelected = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    void run("evidence", async () => {
      await ticketsService.addEvidence(ticket.id, file, evidenceType, evidenceNote.trim() || undefined);
      success("Repair evidence uploaded.");
      setEvidenceNote("");
    });
  };

  const teamOptions = teams.map((team) => ({
    id: team.id,
    label: `${team.name} · ${team.lead_user?.full_name ?? "No lead"}`,
  }));
  const officerOptions = assignable.map((officer) => ({ id: officer.id, label: officer.full_name }));
  const wardLabel = ticket.jurisdiction ? `${ticket.jurisdiction.name} (${ticket.jurisdiction.code})` : "—";

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Contextual Dark-Teal Header */}
      <section className="flex flex-col gap-gutter-sm rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
          <Link
            to="/authority/tickets"
            className="inline-flex items-center gap-1.5 font-label text-label-sm text-light-on-primary-container hover:text-light-on-primary"
          >
            <span className="material-symbols-outlined text-body-md" aria-hidden="true">arrow_back</span>
            <span>Back to priority queue</span>
          </Link>
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-light-primary-container px-2.5 py-0.5 font-mono text-mono-sm text-light-on-primary">
              {TICKET_STATUS_LABELS[ticket.status]}
            </span>
            <span className={`rounded-full px-2.5 py-0.5 font-mono text-mono-sm ${priorityHeaderPill(ticket.priority)}`}>
              {PRIORITY_LABELS[ticket.priority]}
              {ticket.priority_score != null ? ` · ${ticket.priority_score}` : ""}
            </span>
            {ticket.is_overdue && (
              <span className="rounded-full bg-light-error-container px-2.5 py-0.5 font-mono text-mono-sm text-light-on-error-container">
                Overdue
              </span>
            )}
            <Link
              to={`/authority/investigations?ticket=${ticket.id}`}
              className="inline-flex items-center gap-1.5 rounded-full bg-light-surface-container-lowest px-3 py-1.5 font-label text-label-sm text-light-primary hover:bg-light-surface-container-low"
            >
              <span className="material-symbols-outlined text-body-md" aria-hidden="true">manage_search</span>
              <span>Open investigation workspace</span>
            </Link>
          </div>
        </div>

        <div className="flex flex-col gap-1">
          <span className="font-mono text-mono-sm tabular-nums text-light-on-primary-container">
            {ticket.ticket_number}
            {ticket.jurisdiction ? ` · ${wardLabel}` : ""}
          </span>
          <h1 className="text-balance font-headline text-headline-lg text-light-on-primary">
            {ticket.title}
          </h1>
        </div>
      </section>

      {/* Two-Column Workspace */}
      <div className="grid grid-cols-1 items-start gap-gutter-md xl:grid-cols-12">
        {/* Left Column: Details, Evidence, Scoring (8 cols) */}
        <div className="flex flex-col gap-gutter-md xl:col-span-8">
          {/* Ticket Details */}
          <section className="flex flex-col gap-gutter-sm rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div className="flex items-center justify-between gap-2 border-b border-light-outline-variant pb-gutter-xs">
              <h2 className="font-headline text-headline-md text-light-on-surface">Ticket details</h2>
              <span className="font-mono text-mono-sm tabular-nums text-light-on-surface-variant">
                Pending {formatDuration(ticket.pending_duration_hours)}
              </span>
            </div>

            {ticket.description && (
              <p className="font-body text-body-md text-light-on-surface">{ticket.description}</p>
            )}

            <div className="grid grid-cols-1 gap-x-gutter-lg gap-y-2 sm:grid-cols-2">
              <div className="flex items-center justify-between gap-2 border-b border-light-surface-container py-1">
                <span className="font-label text-label-sm text-light-on-surface-variant">Ward</span>
                <span className="text-right font-body text-body-md text-light-on-surface">{wardLabel}</span>
              </div>
              <div className="flex items-center justify-between gap-2 border-b border-light-surface-container py-1">
                <span className="font-label text-label-sm text-light-on-surface-variant">GPS location</span>
                <span className="text-right font-mono text-mono-sm tabular-nums text-light-on-surface">
                  {formatCoords(ticket.location)}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 border-b border-light-surface-container py-1">
                <span className="font-label text-label-sm text-light-on-surface-variant">Road segment</span>
                <span className={`text-right font-body text-body-md ${ticket.road_segment ? "text-light-on-surface" : "text-light-on-surface-variant"}`}>
                  {ticket.road_segment?.name ?? "Not linked"}
                  {ticket.road_segment?.road_code ? ` (${ticket.road_segment.road_code})` : ""}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 border-b border-light-surface-container py-1">
                <span className="font-label text-label-sm text-light-on-surface-variant">GPS accuracy</span>
                <span className="text-right font-mono text-mono-sm tabular-nums text-light-on-surface">
                  {primaryGpsAccuracy != null ? `±${primaryGpsAccuracy} m` : "Not recorded"}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 border-b border-light-surface-container py-1">
                <span className="font-label text-label-sm text-light-on-surface-variant">Damage category</span>
                <span className="text-right font-body text-body-md text-light-on-surface">
                  {DAMAGE_TYPE_LABELS[ticket.damage_type]}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 border-b border-light-surface-container py-1">
                <span className="font-label text-label-sm text-light-on-surface-variant">Expected completion</span>
                <span className={`text-right font-body text-body-md ${ticket.expected_completion_at ? "text-light-on-surface" : "text-light-on-surface-variant"}`}>
                  {ticket.expected_completion_at ? formatDateTime(ticket.expected_completion_at) : "Not set"}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 border-b border-light-surface-container py-1">
                <span className="font-label text-label-sm text-light-on-surface-variant">Severity score</span>
                <span className="text-right font-mono text-mono-sm tabular-nums text-light-on-surface">
                  {ticket.severity_score != null ? `${ticket.severity_score} / 100` : "—"}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 border-b border-light-surface-container py-1">
                <span className="font-label text-label-sm text-light-on-surface-variant">First reported</span>
                <span className="text-right font-mono text-mono-sm tabular-nums text-light-on-surface">
                  {formatDateTime(ticket.first_reported_at)}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 border-b border-light-surface-container py-1">
                <span className="font-label text-label-sm text-light-on-surface-variant">Priority score</span>
                <span className="text-right font-mono text-mono-sm tabular-nums text-light-on-surface">
                  {ticket.priority_score != null ? `${ticket.priority_score} / 100` : "—"}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 border-b border-light-surface-container py-1">
                <span className="font-label text-label-sm text-light-on-surface-variant">Last reported</span>
                <span className="text-right font-mono text-mono-sm tabular-nums text-light-on-surface">
                  {formatDateTime(ticket.last_reported_at)}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 py-1">
                <span className="font-label text-label-sm text-light-on-surface-variant">Unique / related reports</span>
                <span className="text-right font-mono text-mono-sm tabular-nums text-light-on-surface">
                  {ticket.unique_reporter_count ?? 0} unique · {ticket.report_count} related
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 py-1">
                <span className="font-label text-label-sm text-light-on-surface-variant">SLA due</span>
                <span className={`text-right font-body text-body-md ${ticket.sla_due_at ? "text-light-on-surface" : "text-light-on-surface-variant"}`}>
                  {ticket.sla_due_at ? formatDateTime(ticket.sla_due_at) : "Not set"}
                </span>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2">
              <span className="font-mono text-mono-sm uppercase text-light-on-surface-variant">Hotspot association</span>
              {(ticket.hotspots ?? []).length === 0 ? (
                <span className="font-body text-body-md text-light-on-surface">
                  This ticket is not inside a hotspot zone.
                </span>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {(ticket.hotspots ?? []).map((hotspot) => (
                    <span
                      key={hotspot.id}
                      className={`rounded-full px-2.5 py-0.5 font-mono text-mono-sm ${
                        hotspot.severity === "high"
                          ? "bg-light-error-container text-light-on-error-container"
                          : "bg-light-secondary-container text-light-on-secondary-container"
                      }`}
                    >
                      {hotspot.name}
                      {hotspot.status ? ` · ${hotspot.status}` : ""}
                      {hotspot.distance_m != null ? ` · ${hotspot.distance_m}m` : ""}
                    </span>
                  ))}
                </div>
              )}
            </div>

            {(ticket.feedback ?? []).length > 0 && (
              <div className="space-y-2">
                {(ticket.feedback ?? []).map((item) => (
                  <Alert key={item.id} tone={item.feedback_type === "dispute_repair" ? "warning" : "info"}>
                    <span className="font-semibold">
                      {item.feedback_type === "dispute_repair"
                        ? "Citizen says the repair is not complete"
                        : "Citizen confirmed the repair"}
                    </span>
                    {item.user_name ? ` · ${item.user_name}` : ""} · {formatDateTime(item.created_at)}
                    {item.comment ? <span className="block">{item.comment}</span> : null}
                  </Alert>
                ))}
              </div>
            )}
          </section>

          {/* Evidence, Reports and AI Checks */}
          <section className="flex flex-col gap-gutter-md rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h2 className="font-headline text-headline-md text-light-on-surface">Evidence, reports and AI checks</h2>
                <p className="text-pretty font-body text-body-md text-light-on-surface-variant">
                  Original citizen images, annotated AI detections, model versions, and GPS metadata for every linked report.
                </p>
              </div>
              <span className="rounded-full bg-light-secondary-container px-2.5 py-0.5 font-mono text-mono-sm text-light-on-secondary-container">
                {ticket.reports.length} linked report{ticket.reports.length === 1 ? "" : "s"}
              </span>
            </div>

            {sortedReports.length === 0 ? (
              <p className="font-body text-body-md text-light-on-surface-variant">
                No citizen reports are linked to this ticket.
              </p>
            ) : (
              sortedReports.map((report) => (
                <article
                  key={report.id}
                  className="flex flex-col gap-gutter-sm rounded-md border border-light-outline-variant p-gutter-sm"
                >
                  <PredictionDetails report={report} />

                  <div className="flex flex-col items-stretch gap-2 sm:flex-row sm:items-center">
                    <button
                      type="button"
                      disabled={busy === `report-${report.id}-approve`}
                      onClick={() => reviewReport(report.id, "approve")}
                      className="shrink-0 rounded-full bg-success-container px-3 py-1.5 font-label text-label-sm text-on-success-container transition-opacity hover:opacity-90 disabled:opacity-60"
                    >
                      {busy === `report-${report.id}-approve` ? "Approving…" : "Approve report"}
                    </button>
                    <button
                      type="button"
                      onClick={() => setRejectOpenId((current) => (current === report.id ? null : report.id))}
                      className="shrink-0 rounded-full bg-light-error-container px-3 py-1.5 font-label text-label-sm text-light-on-error-container transition-opacity hover:opacity-90"
                    >
                      {rejectOpenId === report.id ? "Cancel reject" : "Reject report"}
                    </button>
                    <input
                      type="text"
                      aria-label={`Review reason for ${report.reference_code}`}
                      placeholder="Reason for approval or rejection"
                      value={reportReasons[report.id] ?? ""}
                      onChange={(event) =>
                        setReportReasons((current) => ({ ...current, [report.id]: event.target.value }))
                      }
                      maxLength={255}
                      className="flex-1 rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md text-light-on-surface placeholder:text-light-on-surface-variant"
                    />
                    {rejectOpenId === report.id && (
                      <button
                        type="button"
                        disabled={busy === `report-${report.id}-reject`}
                        onClick={() => reviewReport(report.id, "reject")}
                        className="shrink-0 rounded-full bg-light-error px-3 py-1.5 font-label text-label-sm text-light-on-error disabled:opacity-60"
                      >
                        {busy === `report-${report.id}-reject` ? "Rejecting…" : "Confirm"}
                      </button>
                    )}
                  </div>
                </article>
              ))
            )}

            <p className="font-label text-label-sm text-light-on-surface-variant">
              A report is never rejected automatically because its image is similar to another report. Every decision is written to the audit log.
            </p>
          </section>

          {/* Why This Score */}
          <section className="flex flex-col gap-gutter-sm rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-headline text-headline-md text-light-on-surface">Why this score</h2>
                <p className="font-body text-body-md text-light-on-surface-variant">
                  Repair priority breakdown saved when the ticket was last scored.
                </p>
              </div>
              {ticket.scoring_config_version != null && (
                <span className="rounded-full bg-light-surface-container px-2.5 py-0.5 font-mono text-mono-sm text-light-on-surface-variant">
                  Scoring: v{ticket.scoring_config_version}
                </span>
              )}
            </div>

            {!explanation ? (
              <p className="font-body text-body-md text-light-on-surface-variant">
                No score explanation is saved for this ticket yet.
              </p>
            ) : (
              <>
                <div className="grid grid-cols-2 gap-gutter-sm sm:grid-cols-4">
                  <div className="flex flex-col gap-0.5 rounded-md bg-light-surface-container-low p-gutter-sm">
                    <span className="font-mono text-mono-sm uppercase text-light-on-surface-variant">Priority score</span>
                    <span className="font-headline text-headline-md tabular-nums text-light-on-surface">
                      {explanation.score} / 100
                    </span>
                  </div>
                  <div className="flex flex-col gap-0.5 rounded-md bg-light-surface-container-low p-gutter-sm">
                    <span className="font-mono text-mono-sm uppercase text-light-on-surface-variant">Priority band</span>
                    <div className="mt-0.5">
                      <PriorityBadge priority={explanation.priority} />
                    </div>
                  </div>
                  <div className="flex flex-col gap-0.5 rounded-md bg-light-surface-container-low p-gutter-sm">
                    <span className="font-mono text-mono-sm uppercase text-light-on-surface-variant">Damage severity</span>
                    <span className="font-headline text-title-md tabular-nums text-light-on-surface">
                      {explanation.damage_severity.score} / 100 ({explanation.damage_severity.level})
                    </span>
                  </div>
                  <div className="flex flex-col gap-0.5 rounded-md bg-light-surface-container-low p-gutter-sm">
                    <span className="font-mono text-mono-sm uppercase text-light-on-surface-variant">Calculated</span>
                    <span className="font-title text-label-lg tabular-nums text-light-on-surface">
                      {formatDateTime(explanation.calculated_at)}
                    </span>
                  </div>
                </div>

                {explanation.escalated && (
                  <Alert tone="warning">
                    <span className="font-semibold">Immediate escalation. </span>
                    {explanation.escalation_reason ?? "Critical damage severity escalates this ticket without waiting for more reports."}
                  </Alert>
                )}

                {explanation.unavailable_factors.length > 0 && (
                  <div className="flex items-center gap-2 rounded-md bg-light-secondary-container px-3 py-2">
                    <span className="material-symbols-outlined shrink-0 text-title-md text-light-on-secondary-container" aria-hidden="true">
                      info
                    </span>
                    <span className="font-label text-label-sm text-light-on-secondary-container">
                      Missing data was not guessed for {explanation.unavailable_factors.join(", ")}. That weight is shared across the available factors.
                    </span>
                  </div>
                )}

                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left">
                    <thead>
                      <tr className="border-b border-light-outline-variant">
                        <th className="py-2 pr-3 font-mono text-mono-sm uppercase text-light-on-surface-variant">Factor</th>
                        <th className="py-2 pr-3 font-mono text-mono-sm uppercase text-light-on-surface-variant">Raw value</th>
                        <th className="py-2 pr-3 font-mono text-mono-sm uppercase text-light-on-surface-variant">Normalized</th>
                        <th className="py-2 pr-3 font-mono text-mono-sm uppercase text-light-on-surface-variant">Weight</th>
                        <th className="py-2 pr-3 font-mono text-mono-sm uppercase text-light-on-surface-variant">Applied</th>
                        <th className="py-2 font-mono text-mono-sm uppercase text-light-on-surface-variant">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-light-outline-variant">
                      {explanation.factors.map((factor) => (
                        <tr key={factor.factor_key}>
                          <td className="py-2 pr-3">
                            <span className="block font-label text-label-sm text-light-on-surface">{factor.label}</span>
                            <span className="block font-label text-label-sm text-light-on-surface-variant">{factor.detail}</span>
                          </td>
                          <td className="whitespace-nowrap py-2 pr-3 font-mono text-mono-sm tabular-nums text-light-on-surface">
                            {factor.raw_value == null ? "—" : String(factor.raw_value)}
                          </td>
                          <td className="whitespace-nowrap py-2 pr-3 font-mono text-mono-sm tabular-nums text-light-on-surface">
                            {factor.normalized == null ? "—" : `${Math.round(factor.normalized * 100)}%`}
                          </td>
                          <td className="whitespace-nowrap py-2 pr-3 font-mono text-mono-sm tabular-nums text-light-on-surface">
                            {Math.round(factor.weight * 100)}%
                          </td>
                          <td className="whitespace-nowrap py-2 pr-3 font-mono text-mono-sm tabular-nums text-light-on-surface">
                            {factor.effective_weight != null ? `${Math.round(factor.effective_weight * 100)}%` : "—"}
                          </td>
                          <td className="whitespace-nowrap py-2">
                            {factor.available ? (
                              <span className="rounded-full bg-success-container px-2 py-0.5 font-mono text-mono-sm text-on-success-container">
                                Used
                              </span>
                            ) : (
                              <span className="rounded-full bg-light-surface-container px-2 py-0.5 font-mono text-mono-sm text-light-on-surface-variant">
                                Unavailable
                              </span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </section>
        </div>

        {/* Right Column: Authority Actions (4 cols) */}
        <aside className="flex flex-col gap-gutter-md xl:col-span-4">
          {/* Update Ticket Status */}
          <section className="flex flex-col gap-gutter-sm rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div>
              <h2 className="font-headline text-title-md text-light-on-surface">Update ticket status</h2>
              <p className="font-label text-label-sm text-light-on-surface-variant">Only allowed next steps are shown.</p>
            </div>
            {allowedTransitions.length === 0 ? (
              <p className="rounded-md bg-light-surface-container-low px-3 py-2 font-body text-body-md text-light-on-surface-variant">
                This ticket is closed. No further status changes are possible.
              </p>
            ) : (
              <form onSubmit={handleStatusChange} className="flex flex-col gap-gutter-sm">
                <div className="flex flex-col gap-1.5">
                  <label htmlFor="new-status" className="font-label text-label-sm text-light-on-surface">
                    New status
                  </label>
                  <select
                    id="new-status"
                    value={nextStatus}
                    onChange={(event) => setNextStatus(event.target.value)}
                    className={fieldClass}
                  >
                    {allowedTransitions.map((status) => (
                      <option key={status} value={status}>{TICKET_STATUS_LABELS[status]}</option>
                    ))}
                  </select>
                </div>
                <div className="flex flex-col gap-1.5">
                  <label htmlFor="status-reason" className="font-label text-label-sm text-light-on-surface">
                    Reason (optional)
                  </label>
                  <input
                    id="status-reason"
                    type="text"
                    value={statusReason}
                    onChange={(event) => setStatusReason(event.target.value)}
                    placeholder="Example: Repair completed and inspected."
                    maxLength={255}
                    className={fieldClass}
                  />
                </div>
                <button
                  type="submit"
                  disabled={busy === "status"}
                  className="inline-flex w-full items-center justify-center rounded-full bg-light-primary px-4 py-2.5 font-label text-label-lg text-light-on-primary transition-opacity hover:opacity-90 disabled:opacity-60"
                >
                  {busy === "status" ? "Updating…" : "Update status"}
                </button>
              </form>
            )}
          </section>

          {/* Repair Verification Workflow */}
          <section className="flex flex-col gap-gutter-sm rounded-lg border border-light-primary/40 bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div>
              <h2 className="font-headline text-title-md text-light-on-surface">Repair evidence &amp; verification</h2>
              <p className="font-label text-label-sm text-light-on-surface-variant">
                Upload GPS-tagged after photos, review automatic checks and record the authority decision.
              </p>
            </div>

            {canUploadAfter && (
              <div className="flex flex-col gap-2.5 rounded-md border border-light-outline-variant bg-light-surface-container-low p-3">
                <p className="font-label text-label-sm font-semibold text-light-on-surface">Upload after-repair evidence</p>
                <input
                  ref={afterInputRef}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  onChange={(event) => setAfterFile(event.target.files?.[0] ?? null)}
                  className="w-full font-label text-label-sm text-light-on-surface"
                />
                <button
                  type="button"
                  onClick={captureAfterGps}
                  disabled={geoBusy}
                  className="self-start rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1 font-label text-label-sm text-light-on-surface hover:bg-light-surface-container disabled:opacity-60"
                >
                  {geoBusy ? "Reading GPS…" : "Capture current GPS location"}
                </button>
                <div className="grid grid-cols-2 gap-2">
                  <input
                    type="number"
                    step="any"
                    placeholder="Latitude"
                    value={afterLat}
                    onChange={(event) => setAfterLat(event.target.value)}
                    className={fieldClass}
                  />
                  <input
                    type="number"
                    step="any"
                    placeholder="Longitude"
                    value={afterLng}
                    onChange={(event) => setAfterLng(event.target.value)}
                    className={fieldClass}
                  />
                </div>
                <input
                  type="number"
                  step="any"
                  min="0"
                  placeholder="GPS accuracy in metres"
                  value={afterAccuracy}
                  onChange={(event) => setAfterAccuracy(event.target.value)}
                  className={fieldClass}
                />
                <input
                  type="text"
                  placeholder="Note (optional)"
                  value={afterNote}
                  onChange={(event) => setAfterNote(event.target.value)}
                  maxLength={1000}
                  className={fieldClass}
                />
                <button
                  type="button"
                  disabled={afterBusy}
                  onClick={() => void submitAfterEvidence()}
                  className="w-full rounded-full bg-light-primary px-4 py-2 font-label text-label-sm text-light-on-primary disabled:opacity-60"
                >
                  {afterBusy ? "Uploading and checking…" : "Submit after-repair photo"}
                </button>
              </div>
            )}

            {!latestAfter ? (
              <p className="font-label text-label-sm text-light-on-surface-variant">
                No GPS-tagged after-repair evidence has been submitted yet.
              </p>
            ) : (
              <div className="flex flex-col gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low p-3">
                <div className="flex items-start justify-between gap-2">
                  <p className="font-label text-label-sm font-semibold text-light-on-surface">Latest after-repair evidence</p>
                  <Badge tone={VERIFICATION_STATUS_TONES[(latestAfter.verification_status ?? "pending") as VerificationStatus]}>
                    {VERIFICATION_STATUS_LABELS[(latestAfter.verification_status ?? "pending") as VerificationStatus]}
                  </Badge>
                </div>
                {latestAfter.url && (
                  <a href={resolveMediaUrl(latestAfter.url)} target="_blank" rel="noreferrer" className="block overflow-hidden rounded-md border border-light-outline-variant">
                    <img src={resolveMediaUrl(latestAfter.url)} alt="After-repair evidence" className="h-36 w-full object-cover" />
                  </a>
                )}
                <dl className="grid grid-cols-2 gap-x-3 gap-y-1 font-mono text-[11px] text-light-on-surface-variant">
                  <div><dt className="inline">Uploaded by: </dt><dd className="inline text-light-on-surface">{latestAfter.uploader?.full_name ?? "Authority"}</dd></div>
                  <div><dt className="inline">Captured: </dt><dd className="inline text-light-on-surface">{formatDateTime(latestAfter.captured_at ?? latestAfter.created_at)}</dd></div>
                  <div><dt className="inline">Location: </dt><dd className="inline text-light-on-surface">{latestAfter.location_verified ? "Verified" : "Not verified"}{latestAfter.location_distance_m != null ? ` (${latestAfter.location_distance_m.toFixed(1)} m)` : ""}</dd></div>
                  <div><dt className="inline">GPS accuracy: </dt><dd className="inline text-light-on-surface">{latestAfter.gps_accuracy_m != null ? `±${latestAfter.gps_accuracy_m} m` : "—"}</dd></div>
                  <div><dt className="inline">Similarity: </dt><dd className="inline text-light-on-surface">{latestAfter.similarity_score != null ? `${Math.round(latestAfter.similarity_score * 100)}%` : "—"}</dd></div>
                  <div><dt className="inline">Duplicate: </dt><dd className="inline text-light-on-surface">{latestAfter.duplicate_detected ? "Flagged" : "No"}</dd></div>
                </dl>
                {latestAfter.review_reason && (
                  <p className="rounded bg-warning-container px-2 py-1.5 font-label text-label-sm text-on-warning-container">
                    {latestAfter.review_reason}
                  </p>
                )}
                {latestChecks.length > 0 && (
                  <ul className="flex flex-col gap-1">
                    {latestChecks.map((check) => (
                      <li key={check.code} className="flex items-start gap-2 rounded bg-light-surface-container-lowest px-2 py-1.5 text-xs">
                        <span className={`mt-0.5 font-mono ${check.passed ? "text-emerald-700" : "text-red-700"}`}>
                          {check.passed ? "PASS" : "FAIL"}
                        </span>
                        <div>
                          <p className="font-semibold text-light-on-surface">{check.label ?? check.code.replace(/_/g, " ")}</p>
                          {check.message && <p className="text-light-on-surface-variant">{check.message}</p>}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
                {latestYolo && (
                  <p className="font-mono text-[11px] text-light-on-surface-variant">
                    YOLO re-analysis: {String(latestYolo.decision ?? latestYolo.status ?? "unknown")}
                    {latestYolo.detected_damage === true ? " · remaining damage detected" : ""}
                    {latestYolo.requires_manual_review === true ? " · manual review required" : ""}
                  </p>
                )}
              </div>
            )}

            {reporterFeedback.length > 0 && (
              <div className="flex flex-col gap-1.5">
                <p className="font-label text-label-sm font-semibold text-light-on-surface">Reporter feedback</p>
                {reporterFeedback.map((item) => (
                  <div key={item.id} className="rounded-md bg-light-surface-container-low px-2.5 py-2 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold capitalize text-light-on-surface">
                        {item.feedback_type.replace(/_/g, " ")} · {item.user_name ?? "Reporter"}
                      </span>
                      <span className="font-mono text-[10px] text-light-on-surface-variant">{formatDateTime(item.created_at)}</span>
                    </div>
                    {item.comment && <p className="mt-0.5 text-light-on-surface-variant">{item.comment}</p>}
                  </div>
                ))}
              </div>
            )}

            {(canStartVerification || canDecide || canClose || canReopen || ticket.status === "repair_submitted" || ticket.status === "under_verification" || ticket.status === "approved") && (
              <div className="flex flex-col gap-2.5 border-t border-light-outline-variant pt-2.5">
                <label htmlFor="verification-reason" className="font-label text-label-sm text-light-on-surface">
                  Decision / verification reason *
                </label>
                <textarea
                  id="verification-reason"
                  rows={2}
                  value={decisionReason}
                  onChange={(event) => setDecisionReason(event.target.value)}
                  placeholder="Example: GPS matches the report, duplicate check clean, no remaining damage detected."
                  maxLength={1000}
                  className={fieldClass}
                />
                <div className="flex flex-wrap gap-2">
                  {canStartVerification && (
                    <button
                      type="button"
                      disabled={busy === "start-verification"}
                      onClick={() =>
                        void runVerificationAction(
                          "start-verification",
                          () => ticketsService.startVerification(ticket.id, decisionReason.trim() || "Verification started by authority"),
                          () => {
                            success("Ticket moved to under verification.");
                            setDecisionReason("");
                          },
                        )
                      }
                      className="rounded-full bg-light-primary px-3.5 py-1.5 font-label text-label-sm text-light-on-primary disabled:opacity-60"
                    >
                      {busy === "start-verification" ? "Starting…" : "Start verification"}
                    </button>
                  )}
                  {canDecide && (
                    <>
                      <button
                        type="button"
                        disabled={busy === "approve"}
                        onClick={() => {
                          if (decisionReason.trim().length < 3) {
                            toastError("Write a short reason for approval.");
                            return;
                          }
                          void runVerificationAction(
                            "approve",
                            () => ticketsService.verificationDecision(ticket.id, "approve", decisionReason.trim()),
                            () => {
                              success("Repair approved. The ticket can now be closed.");
                              setDecisionReason("");
                            },
                          );
                        }}
                        className="rounded-full bg-success-container px-3.5 py-1.5 font-label text-label-sm text-on-success-container disabled:opacity-60"
                      >
                        {busy === "approve" ? "Approving…" : "Approve repair"}
                      </button>
                      <button
                        type="button"
                        disabled={busy === "reject"}
                        onClick={() => {
                          if (decisionReason.trim().length < 3) {
                            toastError("Write a short reason for rejection.");
                            return;
                          }
                          void runVerificationAction(
                            "reject",
                            () => ticketsService.verificationDecision(ticket.id, "reject", decisionReason.trim()),
                            () => {
                              success("Repair rejected. Ticket returned to in progress.");
                              setDecisionReason("");
                            },
                          );
                        }}
                        className="rounded-full bg-light-error px-3.5 py-1.5 font-label text-label-sm text-light-on-error disabled:opacity-60"
                      >
                        {busy === "reject" ? "Rejecting…" : "Reject repair"}
                      </button>
                    </>
                  )}
                  {canClose && (
                    <button
                      type="button"
                      disabled={busy === "close"}
                      onClick={() => {
                        if (decisionReason.trim().length < 3) {
                          toastError("Write a short reason for final closure.");
                          return;
                        }
                        void runVerificationAction(
                          "close",
                          () => ticketsService.closeTicket(ticket.id, decisionReason.trim()),
                          () => {
                            success("Ticket closed after verified repair.");
                            setDecisionReason("");
                          },
                        );
                      }}
                      className="rounded-full bg-light-primary px-3.5 py-1.5 font-label text-label-sm text-light-on-primary disabled:opacity-60"
                    >
                      {busy === "close" ? "Closing…" : "Close ticket"}
                    </button>
                  )}
                </div>

                {(ticket.status === "repair_submitted" || ticket.status === "under_verification" || ticket.status === "approved") && (
                  <details className="rounded-md border border-light-outline-variant bg-light-surface-container-low px-2.5 py-2">
                    <summary className="cursor-pointer font-label text-label-sm text-light-on-surface">
                      Reporter did not respond — timeout decision
                    </summary>
                    <div className="mt-2 flex flex-col gap-2">
                      <select value={timeoutChoice} onChange={(event) => setTimeoutChoice(event.target.value as "approve" | "reject" | "close")} className={fieldClass}>
                        <option value="close">Approve and close</option>
                        <option value="approve">Approve only</option>
                        <option value="reject">Reject repair</option>
                      </select>
                      <button
                        type="button"
                        disabled={busy === "timeout"}
                        onClick={() => {
                          if (decisionReason.trim().length < 3) {
                            toastError("Write a documented reason for the timeout decision.");
                            return;
                          }
                          void runVerificationAction(
                            "timeout",
                            () => ticketsService.timeoutDecision(ticket.id, timeoutChoice, decisionReason.trim()),
                            () => {
                              success("Documented reviewer decision recorded.");
                              setDecisionReason("");
                            },
                          );
                        }}
                        className="self-start rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1 font-label text-label-sm text-light-on-surface disabled:opacity-60"
                      >
                        {busy === "timeout" ? "Recording…" : "Record timeout decision"}
                      </button>
                      <p className="font-mono text-[10px] text-light-on-surface-variant">
                        Allowed only after the configured reporter feedback window ends.
                      </p>
                    </div>
                  </details>
                )}

                {canReopen && (
                  <div className="flex flex-col gap-1.5 rounded-md border border-light-error/40 bg-light-surface-container-low px-2.5 py-2">
                    <label htmlFor="reopen-reason" className="font-label text-label-sm text-light-on-surface">
                      Reopen ticket (unresolved damage found) *
                    </label>
                    <input
                      id="reopen-reason"
                      type="text"
                      value={reopenReason}
                      onChange={(event) => setReopenReason(event.target.value)}
                      placeholder="Example: Pothole reappeared after rain."
                      maxLength={500}
                      className={fieldClass}
                    />
                    <button
                      type="button"
                      disabled={busy === "reopen"}
                      onClick={() => {
                        if (reopenReason.trim().length < 3) {
                          toastError("Write a short reason to reopen this ticket.");
                          return;
                        }
                        void runVerificationAction(
                          "reopen",
                          () => ticketsService.reopenTicket(ticket.id, reopenReason.trim()),
                          () => {
                            success("Ticket reopened for further repair.");
                            setReopenReason("");
                          },
                        );
                      }}
                      className="self-start rounded-full bg-light-error px-3 py-1 font-label text-label-sm text-light-on-error disabled:opacity-60"
                    >
                      {busy === "reopen" ? "Reopening…" : "Reopen ticket"}
                    </button>
                  </div>
                )}
              </div>
            )}
          </section>

          {/* Repair Team Assignment */}
          <section className="flex flex-col gap-gutter-sm rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div>
              <h2 className="font-headline text-title-md text-light-on-surface">Repair team assignment</h2>
              <p className="font-label text-label-sm text-light-on-surface-variant">
                Assign or reassign a team in {ticket.jurisdiction?.name ?? "your ward"}.
              </p>
            </div>

            {activeAssignment ? (
              <div className="flex flex-col gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low p-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate font-title text-label-lg text-light-on-surface">
                      {activeAssignment.team?.name ?? activeAssignment.assignee?.full_name ?? "Assigned officer"}
                    </p>
                    <p className="truncate font-label text-label-sm text-light-on-surface-variant">
                      Lead: {activeAssignment.assignee?.full_name ?? "—"}
                    </p>
                  </div>
                  <AssignmentStatusBadge status={activeAssignment.status} />
                </div>
                <dl className="space-y-1 text-xs">
                  <div className="flex justify-between gap-2">
                    <dt className="text-light-on-surface-variant">Assigned</dt>
                    <dd className="font-mono text-light-on-surface">{formatDateTime(activeAssignment.assigned_at)}</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-light-on-surface-variant">Expected</dt>
                    <dd className="font-mono text-light-on-surface">
                      {activeAssignment.expected_completion_at ? formatDateTime(activeAssignment.expected_completion_at) : "Not set"}
                    </dd>
                  </div>
                  {activeAssignment.team?.contact_phone && (
                    <div className="flex justify-between gap-2">
                      <dt className="text-light-on-surface-variant">Phone</dt>
                      <dd className="font-mono text-light-on-surface">{activeAssignment.team.contact_phone}</dd>
                    </div>
                  )}
                </dl>
                {activeAssignment.reason && (
                  <p className="font-label text-label-sm text-light-on-surface-variant">Reason: {activeAssignment.reason}</p>
                )}
                {activeAssignment.notes && (
                  <p className="font-label text-label-sm text-light-on-surface-variant">Notes: {activeAssignment.notes}</p>
                )}
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {activeAssignment.status === "assigned" && (
                    <button
                      type="button"
                      disabled={busy === "assignment-accepted"}
                      onClick={() => handleAssignmentAction(activeAssignment.id, "accepted")}
                      className="rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1 font-label text-label-sm text-light-on-surface hover:bg-light-surface-container"
                    >
                      Accept
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy === "assignment-completed"}
                    onClick={() => handleAssignmentAction(activeAssignment.id, "completed")}
                    className="rounded-full bg-success-container px-3 py-1 font-label text-label-sm text-on-success-container"
                  >
                    Mark completed
                  </button>
                  <button
                    type="button"
                    disabled={busy === "assignment-cancelled"}
                    onClick={() => handleAssignmentAction(activeAssignment.id, "cancelled")}
                    className="rounded-full px-3 py-1 font-label text-label-sm text-light-on-surface-variant hover:bg-light-surface-container"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            ) : (
              <div className="rounded-md bg-light-surface-container-low px-3 py-2">
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  {terminal ? "Closed tickets cannot be assigned." : "No team is assigned yet."}
                </span>
              </div>
            )}

            {!terminal && (
              <form onSubmit={handleAssignTeam} className="flex flex-col gap-gutter-sm">
                <div className="flex flex-col gap-1.5">
                  <label htmlFor="assign-team" className="font-label text-label-sm text-light-on-surface">
                    Repair team
                  </label>
                  <select
                    id="assign-team"
                    value={teamId && teamOptions.some((item) => item.id === teamId) ? teamId : ""}
                    onChange={(event) => setTeamId(event.target.value)}
                    className={fieldClass}
                  >
                    <option value="">Select a repair team</option>
                    {teamOptions.map((team) => (
                      <option key={team.id} value={team.id}>{team.label}</option>
                    ))}
                  </select>
                  <Link to="/authority/teams" className="font-label text-label-sm text-light-primary underline">
                    Manage or create repair teams
                  </Link>
                </div>

                <div className="flex flex-col gap-1.5">
                  <label htmlFor="expected-date" className="font-label text-label-sm text-light-on-surface">
                    Expected completion date
                  </label>
                  <input
                    id="expected-date"
                    type="date"
                    value={expectedDate}
                    onChange={(event) => setExpectedDate(event.target.value)}
                    className={fieldClass}
                  />
                </div>

                <div className="flex flex-col gap-1.5">
                  <label htmlFor="work-notes" className="font-label text-label-sm text-light-on-surface">
                    Work notes (optional)
                  </label>
                  <input
                    id="work-notes"
                    type="text"
                    value={assignNotes}
                    onChange={(event) => setAssignNotes(event.target.value)}
                    placeholder="Example: Inspect and fix before Friday"
                    maxLength={1000}
                    className={fieldClass}
                  />
                </div>

                {activeAssignment && (
                  <div className="flex flex-col gap-1.5">
                    <label htmlFor="reassign-reason" className="font-label text-label-sm text-light-on-surface">
                      Reason for reassignment *
                    </label>
                    <input
                      id="reassign-reason"
                      type="text"
                      value={assignReason}
                      onChange={(event) => setAssignReason(event.target.value)}
                      placeholder="Example: Team busy with emergency repair."
                      maxLength={255}
                      className={fieldClass}
                    />
                  </div>
                )}

                <button
                  type="submit"
                  disabled={busy === "assign" || !teamId || (Boolean(activeAssignment) && !assignReason.trim())}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-full bg-light-secondary-container px-4 py-2.5 font-label text-label-lg text-light-on-secondary-container transition-opacity hover:opacity-90 disabled:opacity-60"
                >
                  <span className="material-symbols-outlined text-title-md" aria-hidden="true">group_add</span>
                  <span>{busy === "assign" ? "Assigning…" : activeAssignment ? "Reassign ticket" : "Assign repair team"}</span>
                </button>
              </form>
            )}

            {!terminal && officerOptions.length > 0 && (
              <details className="rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2">
                <summary className="cursor-pointer font-label text-label-sm text-light-on-surface">
                  Assign to one officer instead
                </summary>
                <form onSubmit={handleAssignOfficer} className="mt-2.5 flex flex-col gap-2">
                  <select
                    aria-label="Officer"
                    value={officerOptions.some((item) => item.id === teamId) ? teamId : ""}
                    onChange={(event) => setTeamId(event.target.value)}
                    className={fieldClass}
                  >
                    <option value="">Select an officer</option>
                    {officerOptions.map((officer) => (
                      <option key={officer.id} value={officer.id}>{officer.label}</option>
                    ))}
                  </select>
                  <button
                    type="submit"
                    disabled={busy === "assign" || !officerOptions.some((item) => item.id === teamId) || (Boolean(activeAssignment) && !assignReason.trim())}
                    className="self-start rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3.5 py-1.5 font-label text-label-sm text-light-on-surface disabled:opacity-60"
                  >
                    Assign officer
                  </button>
                </form>
              </details>
            )}

            {ticket.assignments.length > 0 && (
              <div className="border-t border-light-outline-variant pt-2.5">
                <p className="mb-1.5 font-label text-label-sm uppercase text-light-on-surface-variant">Assignment history</p>
                <ul className="space-y-1.5">
                  {[...ticket.assignments].reverse().map((assignment) => (
                    <li key={assignment.id} className="rounded-md bg-light-surface-container-low px-2.5 py-2 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-light-on-surface">
                          {assignment.team?.name ?? assignment.assignee?.full_name ?? "Officer"}
                        </span>
                        <AssignmentStatusBadge status={assignment.status} />
                      </div>
                      <p className="mt-0.5 font-mono text-[11px] text-light-on-surface-variant">
                        Assigned {formatDateTime(assignment.assigned_at)}
                      </p>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>

          {/* Correct Classification & Severity */}
          <section className="flex flex-col gap-gutter-sm rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 className="font-headline text-title-md text-light-on-surface">Correct classification &amp; severity</h2>
                <p className="font-label text-label-sm text-light-on-surface-variant">
                  Authority corrections are saved to the audit log.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowEdit((value) => !value)}
                className="shrink-0 rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-label text-label-sm text-light-on-surface hover:bg-light-surface-container-low"
              >
                {showEdit ? "Close" : "Edit"}
              </button>
            </div>

            {showEdit && (
              <form onSubmit={handleEdit} className="flex flex-col gap-2.5 border-t border-light-outline-variant pt-2.5">
                <div className="flex flex-col gap-1">
                  <label htmlFor="edit-title" className="font-label text-label-sm text-light-on-surface">Title</label>
                  <input
                    id="edit-title"
                    type="text"
                    value={editTitle}
                    onChange={(event) => setEditTitle(event.target.value)}
                    maxLength={200}
                    required
                    className={fieldClass}
                  />
                </div>
                <div className="flex flex-col gap-1">
                  <label htmlFor="edit-damage" className="font-label text-label-sm text-light-on-surface">Damage category</label>
                  <select
                    id="edit-damage"
                    value={editDamageType}
                    onChange={(event) => setEditDamageType(event.target.value as DamageType)}
                    className={fieldClass}
                  >
                    {DAMAGE_TYPE_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>{option.label}</option>
                    ))}
                  </select>
                </div>
                <div className="flex flex-col gap-1">
                  <label htmlFor="edit-severity" className="font-label text-label-sm text-light-on-surface">Assessed severity</label>
                  <select
                    id="edit-severity"
                    value={editSeverity}
                    onChange={(event) => setEditSeverity(event.target.value)}
                    className={fieldClass}
                  >
                    <option value="">Not verified</option>
                    {(Object.keys(SEVERITY_LABELS) as SeverityLevel[]).map((value) => (
                      <option key={value} value={value}>{SEVERITY_LABELS[value]}</option>
                    ))}
                  </select>
                </div>
                <div className="flex flex-col gap-1">
                  <label htmlFor="edit-priority" className="font-label text-label-sm text-light-on-surface">Repair priority</label>
                  <select
                    id="edit-priority"
                    value={editPriority}
                    onChange={(event) => setEditPriority(event.target.value as TicketPriority)}
                    className={fieldClass}
                  >
                    {(Object.keys(PRIORITY_LABELS) as TicketPriority[]).map((value) => (
                      <option key={value} value={value}>{PRIORITY_LABELS[value]}</option>
                    ))}
                  </select>
                </div>
                <button
                  type="submit"
                  disabled={busy === "edit"}
                  className="w-full rounded-full bg-light-primary px-4 py-2 font-label text-label-sm text-light-on-primary disabled:opacity-60"
                >
                  {busy === "edit" ? "Saving…" : "Save corrections"}
                </button>
              </form>
            )}
          </section>

          {/* Investigation Note or Inspection */}
          <section className="flex flex-col gap-gutter-sm rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div>
              <h2 className="font-headline text-title-md text-light-on-surface">Investigation note or inspection</h2>
              <p className="font-label text-label-sm text-light-on-surface-variant">
                Add a finding, note, or request further inspection.
              </p>
            </div>
            <form onSubmit={handleNote} className="flex flex-col gap-gutter-sm">
              <div className="flex flex-col gap-1.5">
                <label htmlFor="record-type" className="font-label text-label-sm text-light-on-surface">
                  Record type
                </label>
                <select
                  id="record-type"
                  value={noteType}
                  onChange={(event) => setNoteType(event.target.value as "finding" | "note" | "inspection_request")}
                  className={fieldClass}
                >
                  <option value="finding">Investigation finding</option>
                  <option value="note">Internal note</option>
                  <option value="inspection_request">Site inspection request</option>
                </select>
              </div>
              <div className="flex flex-col gap-1.5">
                <label htmlFor="related-report" className="font-label text-label-sm text-light-on-surface">
                  Related report (optional)
                </label>
                <select
                  id="related-report"
                  value={noteReportId}
                  onChange={(event) => setNoteReportId(event.target.value)}
                  className={fieldClass}
                >
                  <option value="">Whole ticket</option>
                  {ticket.reports.map((report) => (
                    <option key={report.id} value={report.id}>{report.reference_code}</option>
                  ))}
                </select>
              </div>
              <div className="flex flex-col gap-1.5">
                <label htmlFor="finding-text" className="font-label text-label-sm text-light-on-surface">
                  Finding or instruction *
                </label>
                <textarea
                  id="finding-text"
                  rows={2}
                  value={noteBody}
                  onChange={(event) => setNoteBody(event.target.value)}
                  placeholder="Example: Site photo shows the pothole is wider than first reported."
                  maxLength={3000}
                  required
                  className={fieldClass}
                />
              </div>
              <button
                type="submit"
                disabled={busy === "note"}
                className="inline-flex w-full items-center justify-center rounded-full bg-light-primary px-4 py-2.5 font-label text-label-lg text-light-on-primary transition-opacity hover:opacity-90 disabled:opacity-60"
              >
                {busy === "note"
                  ? "Saving…"
                  : noteType === "inspection_request"
                    ? "Request inspection"
                    : "Save to ticket history"}
              </button>
            </form>
          </section>

          {/* Ticket History */}
          <section className="flex flex-col gap-gutter-sm rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 className="font-headline text-title-md text-light-on-surface">Ticket history</h2>
                <p className="font-label text-label-sm text-light-on-surface-variant">Status changes and audit trail.</p>
              </div>
              <span className="rounded-full bg-light-surface-container px-2.5 py-0.5 font-mono text-mono-sm text-light-on-surface-variant">
                {historyItems.length} entr{historyItems.length === 1 ? "y" : "ies"}
              </span>
            </div>

            {historyItems.length === 0 ? (
              <p className="font-body text-body-md text-light-on-surface-variant">No history recorded yet.</p>
            ) : (
              <div className="flex max-h-[420px] flex-col gap-2 overflow-y-auto pr-0.5">
                {historyItems.map((item) => (
                  <div key={item.key} className="flex flex-col gap-1 rounded-md bg-light-surface-container-low p-gutter-sm">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-title text-label-lg text-light-on-surface">{item.title}</span>
                      <span className={`shrink-0 rounded-full px-2 py-0.5 font-mono text-mono-sm ${historyKindPill(item.kind)}`}>
                        {item.kind}
                      </span>
                    </div>
                    <span className="font-mono text-mono-sm tabular-nums text-light-on-surface-variant">
                      {formatDateTime(item.at)} · {item.actor}
                    </span>
                    {item.body && (
                      <span className="break-words font-label text-label-sm text-light-on-surface-variant">
                        {item.body}
                      </span>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Repair Evidence */}
          <section className="flex flex-col gap-gutter-sm rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 className="font-headline text-title-md text-light-on-surface">Repair evidence</h2>
                <p className="text-balance font-label text-label-sm text-light-on-surface-variant">
                  Photos of completed work or verification.
                </p>
              </div>
              <input
                ref={evidenceInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                className="sr-only"
                onChange={handleEvidenceSelected}
              />
              <button
                type="button"
                disabled={busy === "evidence"}
                onClick={() => evidenceInputRef.current?.click()}
                className="inline-flex shrink-0 items-center gap-1 rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-2.5 py-1 font-label text-label-sm text-light-on-surface hover:bg-light-surface-container-low disabled:opacity-60"
              >
                <span className="material-symbols-outlined text-body-md" aria-hidden="true">upload</span>
                <span>{busy === "evidence" ? "Uploading…" : "Upload"}</span>
              </button>
            </div>
            <div className="flex flex-col gap-1.5">
              <label htmlFor="evidence-type" className="font-label text-label-sm text-light-on-surface">
                Evidence type
              </label>
              <select
                id="evidence-type"
                value={evidenceType}
                onChange={(event) => setEvidenceType(event.target.value as EvidenceType)}
                className={fieldClass}
              >
                {(Object.keys(EVIDENCE_TYPE_LABELS) as EvidenceType[]).map((value) => (
                  <option key={value} value={value}>{EVIDENCE_TYPE_LABELS[value]}</option>
                ))}
              </select>
            </div>
            <div className="flex flex-col gap-1.5">
              <label htmlFor="evidence-note" className="font-label text-label-sm text-light-on-surface">
                Note
              </label>
              <input
                id="evidence-note"
                type="text"
                placeholder="Example: Pothole filled with hot mix."
                value={evidenceNote}
                onChange={(event) => setEvidenceNote(event.target.value)}
                maxLength={1000}
                className={fieldClass}
              />
            </div>

            {ticket.evidence.length === 0 ? (
              <span className="font-label text-label-sm text-light-on-surface-variant">
                No repair evidence uploaded yet.
              </span>
            ) : (
              <div className="grid grid-cols-2 gap-2">
                {ticket.evidence.map((item) => (
                  <a
                    key={item.id}
                    href={resolveMediaUrl(item.url)}
                    target="_blank"
                    rel="noreferrer"
                    className="overflow-hidden rounded-md border border-light-outline-variant bg-light-surface-container-low"
                  >
                    <img
                      src={resolveMediaUrl(item.url)}
                      alt={item.original_filename ?? "Repair evidence"}
                      className="h-24 w-full object-cover"
                      loading="lazy"
                    />
                    <div className="px-2 py-1">
                      <p className="truncate font-label text-[11px] text-light-on-surface">
                        {EVIDENCE_TYPE_LABELS[item.evidence_type]}
                      </p>
                      <p className="font-mono text-[10px] text-light-on-surface-variant">
                        {formatDateTime(item.created_at)}
                      </p>
                    </div>
                  </a>
                ))}
              </div>
            )}
          </section>

          {/* Escalate Ticket */}
          {!terminal && (
            <section className="flex flex-col gap-gutter-sm rounded-lg border border-light-error bg-light-surface-container-lowest p-gutter-md shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h2 className="font-headline text-title-md text-light-error">Escalate ticket</h2>
                  <p className="text-balance font-label text-label-sm text-light-on-surface-variant">
                    Moves ticket to critical priority and alerts the ward lead.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowEscalate((value) => !value)}
                  className="shrink-0 rounded-full bg-light-error-container px-3.5 py-1.5 font-label text-label-sm text-light-on-error-container transition-opacity hover:opacity-90"
                >
                  {showEscalate ? "Close" : "Escalate"}
                </button>
              </div>
              {showEscalate && (
                <form onSubmit={handleEscalate} className="flex flex-col gap-2.5 border-t border-light-outline-variant pt-2.5">
                  <Alert tone="warning">This sets severity and priority to critical.</Alert>
                  <textarea
                    rows={2}
                    value={escalateReason}
                    onChange={(event) => setEscalateReason(event.target.value)}
                    placeholder="Example: Water main leak is making the road cave in."
                    maxLength={255}
                    required
                    className={fieldClass}
                  />
                  <button
                    type="submit"
                    disabled={busy === "escalate"}
                    className="w-full rounded-full bg-light-error px-4 py-2 font-label text-label-sm text-light-on-error disabled:opacity-60"
                  >
                    {busy === "escalate" ? "Escalating…" : "Confirm escalation"}
                  </button>
                </form>
              )}
            </section>
          )}
        </aside>
      </div>
    </div>
  );
}
