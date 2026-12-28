import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { CheckCircleIcon, SearchIcon, WarningIcon } from "../../components/Icons";
import { PredictionDetails } from "../../components/authority/PredictionDetails";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { EmptyState } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage, resolveMediaUrl } from "../../services/api";
import { ticketsService } from "../../services/tickets.service";
import {
  DAMAGE_TYPE_LABELS,
  PRIORITY_LABELS,
  SEVERITY_LABELS,
  TICKET_STATUS_LABELS,
} from "../../utils/constants";
import { formatCoords, formatDateTime, labelize } from "../../utils/format";
import type { InvestigationReport, TicketPriority } from "../../types";

const NOTE_TYPE_LABELS: Record<string, string> = {
  finding: "Finding",
  note: "Note",
  inspection_request: "Inspection request",
};

function priorityPill(priority: TicketPriority): { code: string; classes: string } {
  if (priority === "critical") return { code: "P1", classes: "bg-light-error-container text-light-on-error-container" };
  if (priority === "high") return { code: "P2", classes: "bg-warning-container text-on-warning-container" };
  if (priority === "medium") return { code: "P3", classes: "bg-light-secondary-container text-light-on-secondary-container" };
  return { code: "P4", classes: "bg-light-surface-container text-light-on-surface-variant" };
}

function resolveImage(url: string | null): string {
  const resolved = resolveMediaUrl(url);
  return resolved ?? "";
}

export function InvestigationPage() {
  const { success, error: toastError } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedTicketId = searchParams.get("ticket");
  const [searchInput, setSearchInput] = useState("");
  const search = useDebouncedValue(searchInput.trim());
  const [refreshTick, setRefreshTick] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [noteType, setNoteType] = useState<"finding" | "note" | "inspection_request">("finding");
  const [noteBody, setNoteBody] = useState("");
  const [noteReportId, setNoteReportId] = useState("");

  const queue = useApi(
    () => ticketsService.list({ per_page: 50, sort: "priority", order: "desc", search: search || undefined }),
    [search, refreshTick],
  );

  const investigation = useApi(
    () => (selectedTicketId ? ticketsService.investigation(selectedTicketId) : Promise.resolve(null)),
    [selectedTicketId, refreshTick],
  );

  useEffect(() => {
    const onRealtime = () => setRefreshTick((value) => value + 1);
    window.addEventListener("authority:realtime", onRealtime);
    return () => window.removeEventListener("authority:realtime", onRealtime);
  }, []);

  useEffect(() => {
    setReasons({});
    setNoteReportId("");
  }, [selectedTicketId]);

  const selectTicket = (id: string) => {
    setSearchParams({ ticket: id });
  };

  const items = queue.data?.items ?? [];
  const data = investigation.data;
  const ticket = data?.ticket;

  const photoStrip = useMemo(() => {
    if (!data) return [];
    const photos: { reportId: string; reference: string; url: string; label: string }[] = [];
    data.reports.forEach((report) => {
      report.images.forEach((image, index) => {
        photos.push({
          reportId: report.id,
          reference: report.reference_code,
          url: resolveImage(image.url),
          label: `${report.reference_code} image ${index + 1}`,
        });
      });
    });
    return photos;
  }, [data]);

  const run = async (key: string, action: () => Promise<unknown>, onDone?: () => void) => {
    setBusy(key);
    try {
      await action();
      onDone?.();
      setRefreshTick((value) => value + 1);
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const review = (report: InvestigationReport, decision: "approve" | "reject") => {
    const reason = (reasons[report.id] ?? "").trim();
    if (decision === "reject" && reason.length < 2) {
      toastError("Write a reason before rejecting this report.");
      return;
    }
    if (!selectedTicketId) return;
    void run(`review-${report.id}-${decision}`, async () => {
      await ticketsService.reviewReport(selectedTicketId, report.id, decision, reason || undefined);
      success(
        decision === "approve"
          ? `Report ${report.reference_code} approved.`
          : `Report ${report.reference_code} rejected with a reason.`,
      );
      setReasons((current) => ({ ...current, [report.id]: "" }));
    });
  };

  const submitFinding = (event: FormEvent) => {
    event.preventDefault();
    if (!selectedTicketId) return;
    if (noteBody.trim().length < 2) {
      toastError("Write a short finding or instruction.");
      return;
    }
    void run("note", async () => {
      await ticketsService.addInvestigationNote(selectedTicketId, {
        note_type: noteType,
        body: noteBody.trim(),
        report_id: noteReportId || undefined,
      });
      success(noteType === "inspection_request" ? "Further inspection requested." : "Finding saved to the investigation.");
      setNoteBody("");
      setNoteReportId("");
    });
  };

  const manualReviewCount = useMemo(
    () => items.filter((item) => item.status === "open" || item.status === "triaged").length,
    [items],
  );

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Dark-Teal Header Strip */}
      <section className="flex flex-col gap-gutter-sm rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-0.5">
          <span className="font-mono text-mono-sm uppercase text-light-on-primary-container">
            INVESTIGATION · EVIDENCE REVIEW
          </span>
          <h1 className="font-headline text-headline-lg text-light-on-primary">Investigation workspace</h1>
          <p className="font-body text-body-md text-light-on-primary-container">
            Compare citizen imagery, AI checks, GPS coordinates, and duplicate signals before deciding.
          </p>
        </div>
        <span className="self-start rounded-full bg-light-primary-container px-3 py-1 font-mono text-mono-sm text-light-on-primary md:self-center">
          {manualReviewCount} pending review · {items.length} in queue
        </span>
      </section>

      {/* Master-Detail Split */}
      <section className="grid grid-cols-1 items-start gap-gutter-md md:grid-cols-12">
        {/* Left: Ticket Queue (4 cols) */}
        <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm md:col-span-4 md:sticky md:top-6">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-headline text-title-md text-light-on-surface">Review queue</h2>
            <span className="font-label text-label-sm text-light-on-surface-variant">Urgent first</span>
          </div>

          <div className="relative flex items-center">
            <span
              className="material-symbols-outlined pointer-events-none absolute left-3 text-title-md text-light-on-surface-variant"
              aria-hidden="true"
            >
              search
            </span>
            <input
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder="Search ticket number..."
              aria-label="Search tickets for investigation"
              className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-low py-1.5 pl-9 pr-3 font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary/20"
            />
          </div>

          {queue.error && <Alert tone="error">{queue.error}</Alert>}
          {queue.loading && !queue.data ? (
            <InlineLoader label="Loading queue…" />
          ) : items.length === 0 ? (
            <p className="py-4 text-center font-body text-body-md text-light-on-surface-variant">No tickets found.</p>
          ) : (
            <div className="flex max-h-[620px] flex-col gap-2 overflow-y-auto pr-0.5">
              {items.map((item) => {
                const active = item.id === selectedTicketId;
                const pill = priorityPill(item.priority);
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => selectTicket(item.id)}
                    className={
                      active
                        ? "flex w-full flex-col gap-1.5 rounded-md bg-light-primary p-3 text-left text-light-on-primary shadow-sm"
                        : "flex w-full flex-col gap-1 rounded-md border border-light-outline-variant bg-light-surface-container-low p-3 text-left transition-colors hover:bg-light-surface-container"
                    }
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className={`font-mono text-mono-sm ${active ? "text-light-on-primary" : "text-light-on-surface"}`}>
                        {item.ticket_number}
                      </span>
                      <span className={`rounded-full px-2 py-0.5 font-label text-label-sm ${pill.classes}`}>
                        {pill.code}
                        {item.priority_score != null ? ` · ${item.priority_score.toFixed(1)}` : ""}
                      </span>
                    </div>
                    <span className={`truncate font-title text-label-lg ${active ? "text-light-on-primary" : "text-light-on-surface"}`}>
                      {item.title}
                    </span>
                    <div className="flex items-center justify-between gap-2 pt-0.5">
                      <span className={`font-label text-label-sm ${active ? "text-light-on-primary-container" : "text-light-on-surface-variant"}`}>
                        {item.report_count} report{item.report_count === 1 ? "" : "s"} · {DAMAGE_TYPE_LABELS[item.damage_type]}
                      </span>
                      {active && (
                        <span className="rounded-full bg-warning-container px-2 py-0.5 font-label text-label-sm text-on-warning-container">
                          Active
                        </span>
                      )}
                      {!active && item.is_overdue && (
                        <span className="rounded-full bg-light-error-container px-2 py-0.5 font-label text-label-sm text-light-on-error-container">
                          Overdue
                        </span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Right: Active Evidence & Decision Panel (8 cols) */}
        <div className="flex min-w-0 flex-col gap-gutter-md md:col-span-8">
          {!selectedTicketId ? (
            <div className="rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-lg shadow-sm">
              <EmptyState
                icon={<SearchIcon className="h-5 w-5" />}
                title="Select a ticket to investigate"
                description="Choose a ticket from the review queue to compare imagery, AI checks, GPS coordinates, and duplicate signals."
              />
            </div>
          ) : investigation.loading && !data ? (
            <div className="rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-lg shadow-sm">
              <InlineLoader label="Loading investigation…" />
            </div>
          ) : investigation.error ? (
            <Alert tone="error">
              {investigation.error}{" "}
              <button type="button" onClick={investigation.reload} className="font-semibold underline">
                Try again
              </button>
            </Alert>
          ) : !data || !ticket ? (
            <div className="rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-lg shadow-sm">
              <EmptyState title="Investigation not found" description="Select another ticket from the queue." />
            </div>
          ) : (
            <>
              {/* Active Ticket Header & Evidence Summary Card */}
              <div className="flex flex-col gap-gutter-md rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-light-outline-variant pb-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-headline text-headline-md text-light-on-surface">{ticket.ticket_number}</span>
                    <span className={`rounded-full px-2.5 py-0.5 font-label text-label-sm ${priorityPill(ticket.priority).classes}`}>
                      {priorityPill(ticket.priority).code} {PRIORITY_LABELS[ticket.priority]}
                    </span>
                    <span className="rounded-full bg-light-secondary-container px-2.5 py-0.5 font-label text-label-sm text-light-on-secondary-container">
                      {TICKET_STATUS_LABELS[ticket.status]}
                    </span>
                  </div>
                  <Link
                    to={`/authority/tickets/${ticket.id}`}
                    className="rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3.5 py-1.5 font-label text-label-sm text-light-on-surface hover:bg-light-surface-container-low"
                  >
                    Open full ticket →
                  </Link>
                </div>

                {/* Evidence Photo + AI & Signal Breakdown */}
                <div className="grid grid-cols-1 items-start gap-gutter-md lg:grid-cols-12">
                  <div className="flex flex-col gap-2 lg:col-span-5">
                    {photoStrip.length > 0 ? (
                      <a href={photoStrip[0].url} target="_blank" rel="noreferrer" className="block overflow-hidden rounded-md border border-light-outline-variant">
                        <img
                          src={photoStrip[0].url}
                          alt={photoStrip[0].label}
                          className="h-44 w-full object-cover"
                        />
                      </a>
                    ) : (
                      <div className="flex h-44 items-center justify-center rounded-md border border-dashed border-light-outline-variant bg-light-surface-container-low font-body text-body-md text-light-on-surface-variant">
                        No photos attached
                      </div>
                    )}
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-mono-sm text-light-on-surface-variant">
                        {photoStrip.length > 0 ? `${photoStrip[0].reference} · ${photoStrip.length} image${photoStrip.length === 1 ? "" : "s"}` : "0 images"}
                      </span>
                      <span className="font-label text-label-sm text-success">Evidence view</span>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2 lg:col-span-7">
                    <div className="flex flex-col rounded-md border border-light-outline-variant bg-light-surface-container-low p-2.5">
                      <span className="font-label text-label-sm text-light-on-surface-variant">Damage Class</span>
                      <span className="font-headline text-title-md text-light-on-surface">
                        {DAMAGE_TYPE_LABELS[ticket.damage_type]}
                      </span>
                      <span className="font-label text-label-sm text-light-tertiary-container">
                        {ticket.verified_severity ? SEVERITY_LABELS[ticket.verified_severity] : "Needs verification"}
                      </span>
                    </div>
                    <div className="flex flex-col rounded-md border border-light-outline-variant bg-light-surface-container-low p-2.5">
                      <span className="font-label text-label-sm text-light-on-surface-variant">Severity &amp; Priority</span>
                      <span className="font-headline text-title-md tabular-nums text-light-error">
                        {ticket.priority_score != null ? `Score ${ticket.priority_score.toFixed(1)}` : "Unscored"}
                      </span>
                      <span className="font-label text-label-sm text-light-on-surface-variant">
                        Severity: {ticket.severity_score != null ? `${ticket.severity_score}/100` : "—"}
                      </span>
                    </div>
                    <div className="flex flex-col rounded-md border border-light-outline-variant bg-light-surface-container-low p-2.5">
                      <span className="font-label text-label-sm text-light-on-surface-variant">Coordinates</span>
                      <span className="truncate font-mono text-mono-sm tabular-nums text-light-on-surface">
                        {formatCoords(ticket.location)}
                      </span>
                      <span className="truncate font-label text-label-sm text-success">
                        {ticket.jurisdiction?.name ?? "Ward not set"}
                      </span>
                    </div>
                    <div className="flex flex-col rounded-md border border-light-outline-variant bg-light-surface-container-low p-2.5">
                      <span className="font-label text-label-sm text-light-on-surface-variant">Citizen Signals</span>
                      <span className="font-headline text-title-md tabular-nums text-light-on-surface">
                        {ticket.unique_reporter_count} unique
                      </span>
                      <span className="font-label text-label-sm text-light-on-surface-variant">
                        {ticket.report_count} linked report{ticket.report_count === 1 ? "" : "s"}
                      </span>
                    </div>
                  </div>
                </div>

                {ticket.description && (
                  <p className="font-body text-body-md text-light-on-surface-variant">{ticket.description}</p>
                )}

                {data.hotspots.length > 0 && (
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-label text-label-sm uppercase text-light-on-surface-variant">Hotspots:</span>
                    {data.hotspots.map((hotspot) => (
                      <Badge key={hotspot.id} tone={hotspot.severity === "high" ? "danger" : "info"}>
                        {hotspot.name}{hotspot.status ? ` · ${hotspot.status}` : ""}
                      </Badge>
                    ))}
                  </div>
                )}

                {photoStrip.length > 1 && (
                  <div className="grid grid-cols-3 gap-2 sm:grid-cols-4">
                    {photoStrip.map((photo, index) => (
                      <a
                        key={`${photo.reportId}-${index}`}
                        href={photo.url}
                        target="_blank"
                        rel="noreferrer"
                        className="overflow-hidden rounded-md border border-light-outline-variant bg-light-surface-container-low"
                      >
                        <img src={photo.url} alt={photo.label} className="h-20 w-full object-cover" loading="lazy" />
                        <p className="truncate px-2 py-1 font-mono text-[11px] text-light-on-surface">{photo.reference}</p>
                      </a>
                    ))}
                  </div>
                )}
              </div>

              {/* Duplicate Policy & Signals */}
              <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-headline text-title-md text-light-on-surface">Duplicate signals</h2>
                  {data.suspect_duplicates.length > 0 ? (
                    <Badge tone="warning">{data.suspect_duplicates.length} to review</Badge>
                  ) : (
                    <Badge tone="success">No duplicate signals</Badge>
                  )}
                </div>
                <p className="font-body text-body-md text-light-on-surface-variant">{data.duplicate_policy}</p>
                {data.suspect_duplicates.length > 0 && (
                  <ul className="space-y-2 pt-1">
                    {data.suspect_duplicates.map((group) => (
                      <li key={group.report_id} className="rounded-md border border-warning/30 bg-warning-container/60 px-3 py-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <WarningIcon className="h-4 w-4 text-warning" />
                          <span className="font-mono text-mono-sm text-light-on-surface">{group.reference_code}</span>
                        </div>
                        <ul className="mt-1 list-disc space-y-0.5 pl-5 font-body text-body-md text-light-on-surface">
                          {group.reasons.map((reason, index) => (
                            <li key={index}>{reason}</li>
                          ))}
                        </ul>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              {/* Per-Report Evidence Review & Decisions */}
              {data.reports.map((report) => (
                <div
                  key={report.id}
                  className="flex flex-col gap-3 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-light-outline-variant pb-2">
                    <div className="flex flex-col">
                      <span className="font-headline text-title-md text-light-on-surface">
                        Evidence review · {report.reference_code}
                      </span>
                      <span className="font-label text-label-sm text-light-on-surface-variant">
                        Status: {labelize(report.status)} · {formatCoords(report.location)}
                        {report.gps_accuracy_m != null ? ` (±${report.gps_accuracy_m}m)` : ""}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {report.duplicate_suspicion && <Badge tone="warning">Review suggested</Badge>}
                      {report.requires_manual_review && <Badge tone="warning">Manual review</Badge>}
                      {report.distance_from_ticket_m != null && (
                        <Badge tone={report.distance_from_ticket_m > 25 ? "warning" : "neutral"}>
                          {report.distance_from_ticket_m} m from ticket
                        </Badge>
                      )}
                    </div>
                  </div>

                  <PredictionDetails report={report} />

                  {report.duplicate_signals.length > 0 && (
                    <div className="rounded-md border border-warning/30 bg-warning-container/40 px-3 py-2">
                      <p className="font-label text-label-sm uppercase text-warning">Advisory duplicate signals</p>
                      <ul className="mt-1 list-disc space-y-0.5 pl-5 font-body text-body-md text-light-on-surface">
                        {report.duplicate_signals.map((signal, index) => (
                          <li key={`${signal.code}-${index}`}>{signal.message}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Authority Decision Controls */}
                  <div className="flex flex-col gap-2.5 rounded-md border border-light-outline-variant bg-light-surface-container-low p-3">
                    <label
                      htmlFor={`reason-${report.id}`}
                      className="font-label text-label-sm text-light-on-surface"
                    >
                      Decision reason (required to reject)
                    </label>
                    <input
                      id={`reason-${report.id}`}
                      type="text"
                      value={reasons[report.id] ?? ""}
                      onChange={(event) => setReasons((current) => ({ ...current, [report.id]: event.target.value }))}
                      placeholder="Add verification note or rejection reason..."
                      maxLength={255}
                      className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3.5 py-1.5 font-body text-body-md text-light-on-surface placeholder:text-light-outline"
                    />
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
                      <span className="font-label text-label-sm text-light-on-surface-variant">
                        Every decision is saved in the audit log.
                      </span>
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          disabled={busy === `review-${report.id}-reject`}
                          onClick={() => review(report, "reject")}
                          className="rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-4 py-1.5 font-label text-label-sm text-light-error hover:bg-light-error-container disabled:opacity-60"
                        >
                          {busy === `review-${report.id}-reject` ? "Rejecting…" : "Reject report"}
                        </button>
                        <button
                          type="button"
                          disabled={busy === `review-${report.id}-approve`}
                          onClick={() => review(report, "approve")}
                          className="rounded-full bg-light-primary px-4 py-1.5 font-label text-label-sm text-light-on-primary transition-opacity hover:opacity-90 disabled:opacity-60"
                        >
                          {busy === `review-${report.id}-approve` ? "Approving…" : "Approve report"}
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              ))}

              {/* Findings Form + Recent Findings */}
              <div className="grid grid-cols-1 gap-gutter-md lg:grid-cols-2">
                <form
                  onSubmit={submitFinding}
                  className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm"
                >
                  <h2 className="font-headline text-title-md text-light-on-surface">Record finding</h2>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    <select
                      aria-label="Record type"
                      value={noteType}
                      onChange={(event) => setNoteType(event.target.value as "finding" | "note" | "inspection_request")}
                      className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md text-light-on-surface"
                    >
                      <option value="finding">Investigation finding</option>
                      <option value="note">General note</option>
                      <option value="inspection_request">Request inspection</option>
                    </select>
                    <select
                      aria-label="Related report"
                      value={noteReportId}
                      onChange={(event) => setNoteReportId(event.target.value)}
                      className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md text-light-on-surface"
                    >
                      <option value="">Whole ticket</option>
                      {data.reports.map((report) => (
                        <option key={report.id} value={report.id}>{report.reference_code}</option>
                      ))}
                    </select>
                  </div>
                  <textarea
                    rows={3}
                    value={noteBody}
                    onChange={(event) => setNoteBody(event.target.value)}
                    placeholder="Field note, crack measurements, or inspection instructions..."
                    maxLength={3000}
                    required
                    className="w-full rounded-md border border-light-outline-variant bg-light-surface-container-lowest px-3 py-2 font-body text-body-md text-light-on-surface placeholder:text-light-outline"
                  />
                  <button
                    type="submit"
                    disabled={busy === "note"}
                    className="self-end rounded-full bg-light-primary px-5 py-1.5 font-label text-label-sm text-light-on-primary transition-opacity hover:opacity-90 disabled:opacity-60"
                  >
                    {busy === "note"
                      ? "Saving…"
                      : noteType === "inspection_request"
                        ? "Request inspection"
                        : "Save finding"}
                  </button>
                </form>

                <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="font-headline text-title-md text-light-on-surface">Findings log</h2>
                    <span className="rounded-full bg-light-surface-container px-2 py-0.5 font-mono text-mono-sm text-light-on-surface-variant">
                      {data.findings.length}
                    </span>
                  </div>
                  {data.findings.length === 0 ? (
                    <p className="py-4 text-center font-body text-body-md text-light-on-surface-variant">
                      No findings recorded yet.
                    </p>
                  ) : (
                    <ul className="space-y-2">
                      {[...data.findings].reverse().map((finding) => (
                        <li
                          key={finding.id}
                          className="rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <Badge tone={finding.note_type === "inspection_request" ? "warning" : "brand"}>
                              {NOTE_TYPE_LABELS[finding.note_type] ?? labelize(finding.note_type)}
                            </Badge>
                            <span className="font-mono text-[11px] text-light-on-surface-variant">
                              {formatDateTime(finding.created_at)}
                            </span>
                          </div>
                          <p className="mt-1 whitespace-pre-wrap font-body text-body-md text-light-on-surface">
                            {finding.body}
                          </p>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              {/* Ticket History */}
              <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="font-headline text-title-md text-light-on-surface">Ticket history</h2>
                  <span className="rounded-full bg-light-surface-container px-2 py-0.5 font-mono text-mono-sm text-light-on-surface-variant">
                    {data.history.length}
                  </span>
                </div>
                {data.history.length === 0 ? (
                  <p className="font-body text-body-md text-light-on-surface-variant">No status changes recorded yet.</p>
                ) : (
                  <ol className="space-y-2">
                    {[...data.history].reverse().map((entry) => (
                      <li key={entry.id} className="flex gap-2.5">
                        <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-light-secondary-container text-light-on-secondary-container">
                          <CheckCircleIcon className="h-4 w-4" />
                        </span>
                        <div className="min-w-0">
                          <p className="font-title text-label-lg text-light-on-surface">
                            {entry.from_status
                              ? `${TICKET_STATUS_LABELS[entry.from_status]} → ${TICKET_STATUS_LABELS[entry.to_status]}`
                              : `Created as ${TICKET_STATUS_LABELS[entry.to_status]}`}
                          </p>
                          <p className="font-label text-label-sm text-light-on-surface-variant">
                            {formatDateTime(entry.changed_at)} · {entry.changed_by_user?.full_name ?? "System"}
                          </p>
                          {entry.reason && (
                            <p className="mt-0.5 font-body text-body-md text-light-on-surface-variant">{entry.reason}</p>
                          )}
                        </div>
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            </>
          )}
        </div>
      </section>
    </div>
  );
}
