import { useEffect, useMemo, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { CameraIcon, CheckCircleIcon, WrenchIcon } from "../../components/Icons";
import {
  AssignmentStatusBadge,
  DetailRow,
  PriorityBadge,
  SeverityBadge,
  TicketStatusBadge,
} from "../../components/DomainBadges";
import { Alert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Input, Select, Textarea } from "../../components/ui/Input";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage, resolveMediaUrl } from "../../services/api";
import { reportsService } from "../../services/reports.service";
import { ticketsService } from "../../services/tickets.service";
import { usersService } from "../../services/admin.service";
import {
  DAMAGE_TYPE_LABELS,
  DAMAGE_TYPE_OPTIONS,
  EVIDENCE_TYPE_LABELS,
  PRIORITY_LABELS,
  SEVERITY_LABELS,
  TICKET_STATUS_LABELS,
  TICKET_STATUS_TRANSITIONS,
} from "../../utils/constants";
import { formatCoords, formatDateTime } from "../../utils/format";
import type { EvidenceType, SeverityLevel, TicketPriority, TicketStatus, UserSummary } from "../../types";

export function TicketDetailPage() {
  const { ticketId } = useParams<{ ticketId: string }>();
  const { user } = useAuth();
  const { success, error: toastError } = useToast();

  const { data: ticket, loading, error, reload } = useApi(
    () => ticketsService.get(ticketId ?? ""),
    [ticketId],
  );

  const [assignable, setAssignable] = useState<UserSummary[]>([]);
  const [busy, setBusy] = useState<string | null>(null);

  const [nextStatus, setNextStatus] = useState("");
  const [statusReason, setStatusReason] = useState("");
  const [assigneeId, setAssigneeId] = useState("");
  const [assignNotes, setAssignNotes] = useState("");

  const [showEdit, setShowEdit] = useState(false);
  const [editTitle, setEditTitle] = useState("");
  const [editDamageType, setEditDamageType] = useState("unknown");
  const [editPriority, setEditPriority] = useState<TicketPriority>("medium");
  const [editSeverity, setEditSeverity] = useState("");

  const [evidenceType, setEvidenceType] = useState<EvidenceType>("completion");
  const [evidenceNote, setEvidenceNote] = useState("");
  const evidenceInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!ticket) return;
    setEditTitle(ticket.title);
    setEditDamageType(ticket.damage_type);
    setEditPriority(ticket.priority);
    setEditSeverity(ticket.verified_severity ?? "");
    setNextStatus(TICKET_STATUS_TRANSITIONS[ticket.status][0] ?? "");
    usersService
      .assignable(user?.role === "admin" ? ticket.jurisdiction_id : undefined)
      .then(setAssignable)
      .catch(() => setAssignable([]));
  }, [ticket?.id, ticket?.updated_at, user?.role, ticket]);

  const allowedTransitions = useMemo<TicketStatus[]>(
    () => (ticket ? TICKET_STATUS_TRANSITIONS[ticket.status] : []),
    [ticket],
  );

  if (loading) return <InlineLoader label="Loading ticket…" />;
  if (error || !ticket) {
    return (
      <div className="space-y-4">
        <Alert tone="error">{error ?? "Ticket not found."}</Alert>
        <Link to="/authority/tickets">
          <Button variant="secondary">Back to tickets</Button>
        </Link>
      </div>
    );
  }

  const activeAssignment = ticket.assignments.find(
    (assignment) => assignment.status === "assigned" || assignment.status === "accepted",
  );
  const terminal = ticket.status === "resolved" || ticket.status === "closed" || ticket.status === "rejected";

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
    void run("status", async () => {
      await ticketsService.changeStatus(ticket.id, nextStatus, statusReason.trim() || undefined);
      success(`Ticket moved to ${TICKET_STATUS_LABELS[nextStatus as TicketStatus]}.`);
      setStatusReason("");
    });
  };

  const handleAssign = (event: FormEvent) => {
    event.preventDefault();
    if (!assigneeId) {
      toastError("Select an officer to assign this ticket to.");
      return;
    }
    void run("assign", async () => {
      await ticketsService.assign(ticket.id, assigneeId, assignNotes.trim() || undefined);
      success("Ticket assigned.");
      setAssigneeId("");
      setAssignNotes("");
    });
  };

  const handleAssignmentAction = (assignmentId: string, status: "accepted" | "completed" | "cancelled") => {
    void run(`assignment-${status}`, async () => {
      await ticketsService.updateAssignment(ticket.id, assignmentId, status);
      success(`Assignment marked as ${status}.`);
    });
  };

  const handleEdit = (event: FormEvent) => {
    event.preventDefault();
    void run("edit", async () => {
      await ticketsService.update(ticket.id, {
        title: editTitle.trim(),
        damage_type: editDamageType,
        priority: editPriority,
        verified_severity: editSeverity || null,
        recalculate_priority: false,
      });
      success("Ticket updated.");
      setShowEdit(false);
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

  return (
    <div className="space-y-5">
      <Link to="/authority/tickets" className="inline-block text-sm font-medium text-brand-700 hover:text-brand-800">
        ← Back to tickets
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-[0.12em] text-brand-700">{ticket.ticket_number}</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">{ticket.title}</h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <TicketStatusBadge status={ticket.status} />
          <PriorityBadge priority={ticket.priority} />
          {ticket.verified_severity && <SeverityBadge severity={ticket.verified_severity} />}
        </div>
      </div>

      <div className="grid gap-5 xl:grid-cols-3">
        <div className="space-y-5 xl:col-span-2">
          <Card>
            <CardHeader title="Ticket details" />
            <CardBody>
              {ticket.description && <p className="text-sm leading-relaxed text-slate-800">{ticket.description}</p>}
              <dl className="mt-3 grid gap-x-8 divide-y divide-slate-100 sm:grid-cols-2 sm:divide-y-0">
                <div className="divide-y divide-slate-100">
                  <DetailRow label="Jurisdiction">{ticket.jurisdiction?.name ?? "—"}</DetailRow>
                  <DetailRow label="Road segment">{ticket.road_segment?.name ?? "—"}</DetailRow>
                  <DetailRow label="Damage type">{DAMAGE_TYPE_LABELS[ticket.damage_type]}</DetailRow>
                  <DetailRow label="Location">{formatCoords(ticket.location)}</DetailRow>
                  <DetailRow label="Linked reports">{ticket.report_count}</DetailRow>
                </div>
                <div className="divide-y divide-slate-100">
                  <DetailRow label="Priority score">
                    {ticket.priority_score != null ? `${ticket.priority_score} / 100` : "—"}
                  </DetailRow>
                  <DetailRow label="Verified severity">
                    {ticket.verified_severity ? SEVERITY_LABELS[ticket.verified_severity] : "Not verified"}
                  </DetailRow>
                  <DetailRow label="First reported">{formatDateTime(ticket.first_reported_at)}</DetailRow>
                  <DetailRow label="Last reported">{formatDateTime(ticket.last_reported_at)}</DetailRow>
                  <DetailRow label="Created">{formatDateTime(ticket.created_at)}</DetailRow>
                </div>
              </dl>
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Why this score"
              description="Explainable repair-priority breakdown saved when the ticket was scored."
              action={
                ticket.scoring_config_version != null ? (
                  <span className="font-mono text-[11px] text-slate-500">Config v{ticket.scoring_config_version}</span>
                ) : undefined
              }
            />
            <CardBody className="space-y-4">
              {!ticket.priority_explanation ? (
                <p className="text-sm text-slate-500">No score explanation is saved for this ticket yet.</p>
              ) : (
                <>
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Repair priority score</p>
                      <p className="mt-1 text-xl font-semibold text-slate-900">
                        {ticket.priority_explanation.score} <span className="text-sm font-normal text-slate-500">/ 100</span>
                      </p>
                    </div>
                    <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Priority category</p>
                      <div className="mt-1.5">
                        <PriorityBadge priority={ticket.priority_explanation.priority} />
                      </div>
                    </div>
                    <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Damage severity</p>
                      <p className="mt-1 text-sm font-semibold text-slate-900">
                        {ticket.priority_explanation.damage_severity.score} / 100
                        <span className="ml-1.5 font-normal text-slate-500">
                          ({ticket.priority_explanation.damage_severity.level})
                        </span>
                      </p>
                    </div>
                    <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Calculated</p>
                      <p className="mt-1 text-xs text-slate-700">{formatDateTime(ticket.priority_explanation.calculated_at)}</p>
                    </div>
                  </div>

                  {ticket.priority_explanation.escalated && (
                    <Alert tone="warning">
                      <span className="font-semibold">Immediate escalation. </span>
                      {ticket.priority_explanation.escalation_reason ??
                        "Critical damage severity escalates this ticket without waiting for more reports."}
                    </Alert>
                  )}

                  {ticket.priority_explanation.unavailable_factors.length > 0 && (
                    <Alert tone="info">
                      Missing data for these factors was not invented:{" "}
                      {ticket.priority_explanation.unavailable_factors.join(", ")}. Their weight is shared across the
                      available factors.
                    </Alert>
                  )}

                  <div className="overflow-x-auto">
                    <table className="min-w-full text-left text-xs">
                      <thead className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
                        <tr>
                          <th className="py-2 pr-3 font-semibold">Factor</th>
                          <th className="py-2 pr-3 font-semibold">Raw value</th>
                          <th className="py-2 pr-3 font-semibold">Normalized</th>
                          <th className="py-2 pr-3 font-semibold">Weight</th>
                          <th className="py-2 pr-3 font-semibold">Applied weight</th>
                          <th className="py-2 pr-3 font-semibold">Status</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {ticket.priority_explanation.factors.map((factor) => (
                          <tr key={factor.factor_key} className="align-top">
                            <td className="py-2.5 pr-3">
                              <p className="font-medium text-slate-800">{factor.label}</p>
                              <p className="mt-0.5 text-[11px] leading-relaxed text-slate-500">{factor.detail}</p>
                            </td>
                            <td className="whitespace-nowrap py-2.5 pr-3 font-mono text-slate-700">
                              {factor.raw_value == null ? "—" : String(factor.raw_value)}
                            </td>
                            <td className="whitespace-nowrap py-2.5 pr-3 text-slate-700">
                              {factor.normalized == null ? "—" : `${Math.round(factor.normalized * 100)}%`}
                            </td>
                            <td className="whitespace-nowrap py-2.5 pr-3 text-slate-700">
                              {Math.round(factor.weight * 100)}%
                            </td>
                            <td className="whitespace-nowrap py-2.5 pr-3 text-slate-700">
                              {factor.effective_weight != null ? `${Math.round(factor.effective_weight * 100)}%` : "—"}
                            </td>
                            <td className="whitespace-nowrap py-2.5 pr-3">
                              {factor.available ? (
                                <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700">
                                  Used
                                </span>
                              ) : (
                                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600">
                                  Unavailable
                                </span>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {ticket.scored_at && (
                    <p className="text-[11px] text-slate-500">Saved {formatDateTime(ticket.scored_at)}</p>
                  )}
                </>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Linked citizen reports" description="Each report keeps its own evidence, reporter and history." />
            <CardBody>
              {ticket.reports.length === 0 ? (
                <p className="text-sm text-slate-500">No citizen reports are linked to this ticket.</p>
              ) : (
                <ul className="space-y-4">
                  {ticket.reports.map((report) => (
                    <li key={report.id} className="rounded-xl border border-slate-200 p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-semibold text-slate-900">{report.reference_code}</span>
                          {report.is_primary && (
                            <span className="rounded-full bg-brand-50 px-2 py-0.5 text-[11px] font-semibold text-brand-800">
                              Primary report
                            </span>
                          )}
                        </div>
                        <span className="text-xs text-slate-500">{formatDateTime(report.submitted_at)}</span>
                      </div>
                      <p className="mt-2 text-sm text-slate-700">{report.description}</p>
                      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
                        <span>Reporter: {report.reporter ? `${report.reporter.full_name} (${report.reporter.email})` : "—"}</span>
                        <span>{DAMAGE_TYPE_LABELS[report.damage_type]}</span>
                        {report.severity_claim && <span>Claimed severity: {SEVERITY_LABELS[report.severity_claim]}</span>}
                        <span>{formatCoords(report.location)}</span>
                      </div>
                      {report.images.length > 0 && (
                        <div className="mt-3 flex flex-wrap gap-2">
                          {report.images.map((image) => (
                            <a
                              key={image.id}
                              href={resolveMediaUrl(image.url)}
                              target="_blank"
                              rel="noreferrer"
                              className="block h-20 w-28 overflow-hidden rounded-lg border border-slate-200 bg-slate-100"
                            >
                              <img
                                src={resolveMediaUrl(image.url)}
                                alt={image.original_filename ?? "Report evidence"}
                                className="h-full w-full object-cover"
                                loading="lazy"
                              />
                            </a>
                          ))}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Repair evidence"
              description="Photos of completed work or verification visits."
              action={
                <>
                  <input
                    ref={evidenceInputRef}
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    className="sr-only"
                    onChange={handleEvidenceSelected}
                  />
                  <Button
                    variant="secondary"
                    size="sm"
                    loading={busy === "evidence"}
                    onClick={() => evidenceInputRef.current?.click()}
                  >
                    <CameraIcon className="h-4 w-4" />
                    Upload photo
                  </Button>
                </>
              }
            />
            <CardBody className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-[200px_1fr]">
                <Select
                  label="Evidence type"
                  value={evidenceType}
                  onChange={(event) => setEvidenceType(event.target.value as EvidenceType)}
                >
                  {(Object.keys(EVIDENCE_TYPE_LABELS) as EvidenceType[]).map((value) => (
                    <option key={value} value={value}>
                      {EVIDENCE_TYPE_LABELS[value]}
                    </option>
                  ))}
                </Select>
                <Input
                  label="Note"
                  placeholder="Example: Pothole filled with hot mix and compacted."
                  value={evidenceNote}
                  onChange={(event) => setEvidenceNote(event.target.value)}
                  maxLength={1000}
                />
              </div>
              {ticket.evidence.length === 0 ? (
                <p className="text-sm text-slate-500">No repair evidence uploaded yet.</p>
              ) : (
                <div className="grid gap-3 sm:grid-cols-2">
                  {ticket.evidence.map((item) => (
                    <div key={item.id} className="overflow-hidden rounded-xl border border-slate-200">
                      <a href={resolveMediaUrl(item.url)} target="_blank" rel="noreferrer" className="block h-36 bg-slate-100">
                        <img src={resolveMediaUrl(item.url)} alt={item.original_filename ?? "Repair evidence"} className="h-full w-full object-cover" loading="lazy" />
                      </a>
                      <div className="px-3 py-2">
                        <p className="text-xs font-semibold text-slate-800">{EVIDENCE_TYPE_LABELS[item.evidence_type]}</p>
                        {item.note && <p className="mt-0.5 text-xs text-slate-600">{item.note}</p>}
                        <p className="mt-0.5 text-[11px] text-slate-500">{formatDateTime(item.created_at)}</p>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Status history" description="Every status change is recorded." />
            <CardBody>
              <ol className="space-y-4">
                {[...ticket.status_history].reverse().map((entry) => (
                  <li key={entry.id} className="flex gap-3">
                    <span className="mt-1 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-slate-100 text-slate-500">
                      <CheckCircleIcon className="h-4 w-4" />
                    </span>
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-slate-800">
                        {entry.from_status ? `${TICKET_STATUS_LABELS[entry.from_status]} → ` : "Created as "}
                        {TICKET_STATUS_LABELS[entry.to_status]}
                      </p>
                      <p className="mt-0.5 text-xs text-slate-500">
                        {formatDateTime(entry.changed_at)}
                        {entry.changed_by_user ? ` · ${entry.changed_by_user.full_name}` : ""}
                      </p>
                      {entry.reason && <p className="mt-1 text-sm text-slate-600">{entry.reason}</p>}
                      {entry.details && typeof entry.details.priority_score === "number" && (
                        <p className="mt-0.5 text-xs text-slate-500">
                          Priority score {String(entry.details.priority_score)} · model version{" "}
                          {String(entry.details.scoring_configuration_version ?? "—")}
                        </p>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
            </CardBody>
          </Card>
        </div>

        <div className="space-y-5">
          <Card>
            <CardHeader title="Update status" description="Only allowed transitions are listed." />
            <CardBody>
              {allowedTransitions.length === 0 ? (
                <p className="text-sm text-slate-500">This ticket is closed. No further status changes are possible.</p>
              ) : (
                <form onSubmit={handleStatusChange} className="space-y-3">
                  <Select label="New status" value={nextStatus} onChange={(event) => setNextStatus(event.target.value)}>
                    {allowedTransitions.map((status) => (
                      <option key={status} value={status}>
                        {TICKET_STATUS_LABELS[status]}
                      </option>
                    ))}
                  </Select>
                  <Textarea
                    label="Reason (optional)"
                    rows={2}
                    value={statusReason}
                    onChange={(event) => setStatusReason(event.target.value)}
                    placeholder="Example: Repair completed and inspected."
                    maxLength={255}
                  />
                  <Button type="submit" fullWidth loading={busy === "status"}>
                    Update status
                  </Button>
                </form>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Assignment" />
            <CardBody className="space-y-4">
              {activeAssignment ? (
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-semibold text-slate-900">{activeAssignment.assignee?.full_name}</p>
                      <p className="text-xs text-slate-500">{activeAssignment.assignee?.email}</p>
                    </div>
                    <AssignmentStatusBadge status={activeAssignment.status} />
                  </div>
                  <p className="text-xs text-slate-500">Assigned {formatDateTime(activeAssignment.assigned_at)}</p>
                  {activeAssignment.notes && <p className="text-sm text-slate-600">{activeAssignment.notes}</p>}
                  <div className="flex flex-wrap gap-2">
                    {activeAssignment.status === "assigned" && (
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={busy === "assignment-accepted"}
                        onClick={() => handleAssignmentAction(activeAssignment.id, "accepted")}
                      >
                        Accept
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="subtle"
                      loading={busy === "assignment-completed"}
                      onClick={() => handleAssignmentAction(activeAssignment.id, "completed")}
                    >
                      Mark completed
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      loading={busy === "assignment-cancelled"}
                      onClick={() => {
                        if (window.confirm("Cancel this assignment? The ticket returns to triaged.")) {
                          handleAssignmentAction(activeAssignment.id, "cancelled");
                        }
                      }}
                    >
                      Cancel
                    </Button>
                  </div>
                </div>
              ) : terminal ? (
                <p className="text-sm text-slate-500">Closed tickets cannot be assigned.</p>
              ) : (
                <form onSubmit={handleAssign} className="space-y-3">
                  <Select label="Officer" value={assigneeId} onChange={(event) => setAssigneeId(event.target.value)}>
                    <option value="">Select an officer</option>
                    {assignable.map((officer) => (
                      <option key={officer.id} value={officer.id}>
                        {officer.full_name}
                      </option>
                    ))}
                  </Select>
                  <Textarea
                    label="Notes (optional)"
                    rows={2}
                    value={assignNotes}
                    onChange={(event) => setAssignNotes(event.target.value)}
                    placeholder="Example: Please inspect before Friday."
                    maxLength={1000}
                  />
                  <Button type="submit" fullWidth loading={busy === "assign"}>
                    <WrenchIcon className="h-4 w-4" />
                    Assign ticket
                  </Button>
                </form>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Edit ticket"
              action={
                <Button size="sm" variant="ghost" onClick={() => setShowEdit((value) => !value)}>
                  {showEdit ? "Close" : "Edit"}
                </Button>
              }
            />
            {showEdit && (
              <CardBody>
                <form onSubmit={handleEdit} className="space-y-3">
                  <Input label="Title" value={editTitle} onChange={(event) => setEditTitle(event.target.value)} maxLength={200} required />
                  <Select label="Damage type" value={editDamageType} onChange={(event) => setEditDamageType(event.target.value)}>
                    {DAMAGE_TYPE_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </Select>
                  <Select label="Priority" value={editPriority} onChange={(event) => setEditPriority(event.target.value as TicketPriority)}>
                    {(Object.keys(PRIORITY_LABELS) as TicketPriority[]).map((value) => (
                      <option key={value} value={value}>
                        {PRIORITY_LABELS[value]}
                      </option>
                    ))}
                  </Select>
                  <Select label="Verified severity" value={editSeverity} onChange={(event) => setEditSeverity(event.target.value)}>
                    <option value="">Not verified</option>
                    {(Object.keys(SEVERITY_LABELS) as SeverityLevel[]).map((value) => (
                      <option key={value} value={value}>
                        {SEVERITY_LABELS[value]}
                      </option>
                    ))}
                  </Select>
                  <Button type="submit" fullWidth loading={busy === "edit"}>
                    Save changes
                  </Button>
                </form>
              </CardBody>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
