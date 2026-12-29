import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { InboxIcon } from "../../components/Icons";
import { Alert } from "../../components/ui/Alert";
import { EmptyState, Pagination } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage, resolveMediaUrl } from "../../services/api";
import { reportsService } from "../../services/reports.service";
import { ticketsService } from "../../services/tickets.service";
import { DAMAGE_TYPE_LABELS, REPORT_STATUS_LABELS, SEVERITY_LABELS } from "../../utils/constants";
import { formatCoords, formatDateTime } from "../../utils/format";
import type { ReportStatus } from "../../types";

function reportStatusClasses(status: ReportStatus): string {
  if (status === "under_review" || status === "submitted") {
    return "bg-warning-container text-on-warning-container";
  }
  if (status === "linked_to_ticket") {
    return "bg-light-secondary-container text-light-on-secondary-container";
  }
  if (status === "resolved") {
    return "bg-success-container text-on-success-container";
  }
  if (status === "rejected") {
    return "bg-light-error-container text-light-on-error-container";
  }
  return "bg-light-surface-container text-light-on-surface-variant";
}

export function AuthorityReportsPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { success, error: toastError } = useToast();

  const [searchInput, setSearchInput] = useState("");
  const search = useDebouncedValue(searchInput.trim());
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [showReject, setShowReject] = useState(false);

  const list = useApi(
    () => reportsService.list({ page, per_page: 10, search: search || undefined, status: status || undefined }),
    [page, search, status],
  );
  const detail = useApi(
    () => (selectedId ? reportsService.get(selectedId) : Promise.resolve(null)),
    [selectedId],
  );

  const report = detail.data;
  const items = list.data?.items ?? [];
  const totalReports = list.data?.pagination.total ?? 0;

  const run = async (key: string, action: () => Promise<unknown>) => {
    setBusy(key);
    try {
      await action();
      list.reload();
      detail.reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const review = (nextStatus: ReportStatus, reason?: string) => {
    if (!report) return;
    void run(nextStatus, async () => {
      await reportsService.review(report.id, nextStatus, reason);
      success(`Report marked as ${REPORT_STATUS_LABELS[nextStatus].toLowerCase()}.`);
      setShowReject(false);
      setRejectReason("");
    });
  };

  const createTicketFromReport = () => {
    if (!report) return;
    if (!report.jurisdiction_id) {
      toastError("This report has no jurisdiction, so it cannot be converted into a ticket.");
      return;
    }
    if (!report.location) {
      toastError("This report has no usable location, so it cannot be converted into a ticket.");
      return;
    }
    const jurisdictionId = report.jurisdiction_id;
    const { latitude, longitude } = report.location;
    void run("ticket", async () => {
      const ticket = await ticketsService.create({
        title: `${DAMAGE_TYPE_LABELS[report.damage_type]} · ${report.reference_code}`,
        description: report.description ?? undefined,
        damage_type: report.damage_type,
        verified_severity: report.severity_claim ?? undefined,
        jurisdiction_id: jurisdictionId,
        road_segment_id: report.road_segment_id,
        latitude,
        longitude,
        report_ids: [report.id],
      });
      success(`Ticket ${ticket.ticket_number} created from ${report.reference_code}.`);
      navigate(`/authority/tickets/${ticket.id}`);
    });
  };

  const submitRejection = (event: FormEvent) => {
    event.preventDefault();
    review("rejected", rejectReason.trim() || undefined);
  };

  const wardLabel = user?.jurisdiction ? user.jurisdiction.name.toUpperCase() : "ALL WARDS";
  const needsVerifyCount = items.filter((item) => item.requires_manual_review || item.status === "submitted").length;

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Dark-Teal Header Strip */}
      <section className="flex flex-col gap-gutter-sm rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-0.5">
          <span className="font-mono text-mono-sm uppercase text-light-on-primary-container">
            INTAKE · {wardLabel}
          </span>
          <h1 className="font-headline text-headline-lg text-light-on-primary">Citizen reports</h1>
          <p className="font-body text-body-md text-light-on-primary-container">
            Review incoming submissions and inspect AI-verified damage linked to maintenance tickets.
          </p>
        </div>
        <span className="self-start rounded-full bg-light-primary-container px-3 py-1 font-mono text-mono-sm text-light-on-primary md:self-center">
          {totalReports} report{totalReports === 1 ? "" : "s"} · {needsVerifyCount} need verify
        </span>
      </section>

      {/* Compact Search & Filter Bar */}
      <section className="grid grid-cols-1 items-center gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm md:grid-cols-12">
        <div className="relative flex items-center md:col-span-9">
          <span
            className="material-symbols-outlined pointer-events-none absolute left-3 text-title-md text-light-on-surface-variant"
            aria-hidden="true"
          >
            search
          </span>
          <input
            type="search"
            value={searchInput}
            onChange={(event) => {
              setSearchInput(event.target.value);
              setPage(1);
            }}
            placeholder="Search reference ID, road, or description..."
            aria-label="Search reports"
            className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-low py-1.5 pl-9 pr-3 font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary/20"
          />
        </div>
        <div className="md:col-span-3">
          <select
            aria-label="Status filter"
            value={status}
            onChange={(event) => {
              setStatus(event.target.value);
              setPage(1);
            }}
            className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md text-light-on-surface focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary/20"
          >
            <option value="">All statuses</option>
            {(Object.keys(REPORT_STATUS_LABELS) as ReportStatus[]).map((value) => (
              <option key={value} value={value}>
                {REPORT_STATUS_LABELS[value]}
              </option>
            ))}
          </select>
        </div>
      </section>

      {list.error && <Alert tone="error">{list.error}</Alert>}

      {/* Master-Detail Split: Reports Table (7 cols) + Compact Report Inspector (5 cols) */}
      <section className="grid grid-cols-1 items-start gap-gutter-md lg:grid-cols-12">
        {/* Left: Compact Reports Table (7 cols) */}
        <div className="flex flex-col overflow-hidden rounded-lg border border-light-outline-variant bg-light-surface-container-lowest shadow-sm lg:col-span-7">
          {list.loading ? (
            <div className="p-6">
              <InlineLoader label="Loading reports…" />
            </div>
          ) : !list.data || items.length === 0 ? (
            <div className="p-6">
              <EmptyState
                icon={<InboxIcon className="h-5 w-5" />}
                title="No reports found"
                description="Reports submitted by citizens in your jurisdiction appear here."
              />
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left">
                  <thead>
                    <tr className="border-b border-light-outline-variant bg-light-surface-container-low">
                      <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Reference</th>
                      <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">AI Detection</th>
                      <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Location</th>
                      <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Submitted</th>
                      <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-light-outline-variant">
                    {items.map((item) => {
                      const active = selectedId === item.id;
                      const badgeLabel = item.ticket
                        ? `Linked · ${item.ticket.ticket_number}`
                        : item.requires_manual_review
                          ? "Needs verify"
                          : REPORT_STATUS_LABELS[item.status];
                      return (
                        <tr
                          key={item.id}
                          onClick={() => {
                            setSelectedId(item.id);
                            setShowReject(false);
                          }}
                          className={`cursor-pointer transition-colors ${active ? "bg-light-surface-container-low" : "hover:bg-light-surface-container-low/70"}`}
                        >
                          <td className={`whitespace-nowrap px-3 py-2.5 font-mono text-mono-sm tabular-nums ${active ? "text-light-primary" : "text-light-on-surface"}`}>
                            {item.reference_code}
                          </td>
                          <td className="px-3 py-2.5 font-label text-label-sm text-light-on-surface">
                            {DAMAGE_TYPE_LABELS[item.damage_type]}
                          </td>
                          <td className="max-w-[160px] truncate px-3 py-2.5 font-label text-label-sm text-light-on-surface">
                            {item.road_segment?.name ?? item.address_text ?? item.jurisdiction?.name ?? "—"}
                          </td>
                          <td className="whitespace-nowrap px-3 py-2.5 font-mono text-mono-sm tabular-nums text-light-on-surface-variant">
                            {formatDateTime(item.submitted_at)}
                          </td>
                          <td className="whitespace-nowrap px-3 py-2.5">
                            <span className={`inline-block whitespace-nowrap rounded-full px-2 py-0.5 font-label text-label-sm ${reportStatusClasses(item.status)}`}>
                              {badgeLabel}
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <div className="border-t border-light-outline-variant bg-light-surface-container-low px-3 py-2">
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  Showing {items.length} of {totalReports} report{totalReports === 1 ? "" : "s"}
                </span>
              </div>
            </>
          )}
        </div>

        {/* Right: Compact Inspector Card (5 cols) */}
        <aside className="flex flex-col gap-3 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm lg:sticky lg:top-6 lg:col-span-5">
          {!selectedId ? (
            <div className="py-8">
              <EmptyState
                icon={<InboxIcon className="h-5 w-5" />}
                title="Select a report"
                description="Choose a report from the list to inspect AI details, photos, and take action."
              />
            </div>
          ) : detail.loading ? (
            <div className="py-8">
              <InlineLoader label="Loading report…" />
            </div>
          ) : detail.error || !report ? (
            <Alert tone="error">{detail.error ?? "Report not found."}</Alert>
          ) : (
            <>
              <div className="flex items-start justify-between gap-2 border-b border-light-outline-variant pb-2">
                <div className="flex min-w-0 flex-col">
                  <span className="font-headline text-title-md text-light-on-surface">
                    Report {report.reference_code}
                  </span>
                  <span className="truncate font-label text-label-sm text-light-on-surface-variant">
                    {report.address_text || report.jurisdiction?.name || "Location not recorded"}
                  </span>
                </div>
                <span className={`shrink-0 rounded-full px-2 py-0.5 font-label text-label-sm ${reportStatusClasses(report.status)}`}>
                  {REPORT_STATUS_LABELS[report.status]}
                </span>
              </div>

              {/* 2-Column Compact Metadata Grid */}
              <div className="grid grid-cols-2 gap-2">
                <div className="flex flex-col rounded-md bg-light-surface-container-low p-2">
                  <span className="font-label text-label-sm text-light-on-surface-variant">Damage Type</span>
                  <span className="truncate font-title text-label-lg text-light-on-surface">
                    {DAMAGE_TYPE_LABELS[report.damage_type]}
                  </span>
                </div>
                <div className="flex flex-col rounded-md bg-light-surface-container-low p-2">
                  <span className="font-label text-label-sm text-light-on-surface-variant">Claimed Severity</span>
                  <span className="font-title text-label-lg text-light-tertiary-container">
                    {report.severity_claim ? SEVERITY_LABELS[report.severity_claim] : "Not stated"}
                  </span>
                </div>
                <div className="flex flex-col rounded-md bg-light-surface-container-low p-2">
                  <span className="font-label text-label-sm text-light-on-surface-variant">Reporter</span>
                  <span className="truncate font-title text-label-lg text-light-on-surface">
                    {report.reporter?.full_name ?? "Citizen"}
                  </span>
                </div>
                <div className="flex flex-col rounded-md bg-light-surface-container-low p-2">
                  <span className="font-label text-label-sm text-light-on-surface-variant">Coordinates</span>
                  <span className="truncate font-mono text-mono-sm tabular-nums text-light-on-surface">
                    {formatCoords(report.location)}
                  </span>
                </div>
              </div>

              {report.description && (
                <p className="font-body text-body-md text-light-on-surface-variant">{report.description}</p>
              )}

              {report.images.length > 0 && (
                <div className={report.images.length === 1 ? "grid grid-cols-1" : "grid grid-cols-2 gap-2"}>
                  {report.images.map((image) => (
                    <a
                      key={image.id}
                      href={resolveMediaUrl(image.url)}
                      target="_blank"
                      rel="noreferrer"
                      className="block overflow-hidden rounded-md border border-light-outline-variant bg-light-surface-container-low"
                    >
                      <img
                        src={resolveMediaUrl(image.url)}
                        alt={image.original_filename ?? "Report evidence"}
                        className={`${report.images.length === 1 ? "h-40" : "h-28"} w-full object-cover`}
                        loading="lazy"
                      />
                    </a>
                  ))}
                </div>
              )}

              {report.ticket ? (
                <div className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low p-2.5">
                  <div className="flex flex-col">
                    <span className="font-label text-label-sm text-light-on-surface-variant">Linked ticket</span>
                    <span className="font-mono text-mono-sm text-light-primary">{report.ticket.ticket_number}</span>
                  </div>
                  <Link
                    to={`/authority/tickets/${report.ticket.id}`}
                    className="shrink-0 rounded-full bg-light-primary px-3.5 py-1.5 font-label text-label-sm text-light-on-primary transition-opacity hover:opacity-90"
                  >
                    Open ticket
                  </Link>
                </div>
              ) : (
                <div className="flex flex-col gap-2 border-t border-light-outline-variant pt-2.5">
                  {report.status !== "withdrawn" && report.status !== "rejected" && report.status !== "resolved" && (
                    <button
                      type="button"
                      disabled={busy === "ticket"}
                      onClick={createTicketFromReport}
                      className="w-full rounded-full bg-light-primary px-4 py-2 font-label text-label-sm text-light-on-primary transition-opacity hover:opacity-90 disabled:opacity-60"
                    >
                      {busy === "ticket" ? "Creating ticket…" : "Create ticket from report"}
                    </button>
                  )}
                  <div className="flex flex-wrap gap-2">
                    {report.status === "submitted" && (
                      <button
                        type="button"
                        disabled={busy === "under_review"}
                        onClick={() => review("under_review")}
                        className="rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3.5 py-1.5 font-label text-label-sm text-light-on-surface hover:bg-light-surface-container-low"
                      >
                        Mark under review
                      </button>
                    )}
                    {report.status !== "rejected" && report.status !== "resolved" && report.status !== "withdrawn" && (
                      <button
                        type="button"
                        onClick={() => setShowReject((value) => !value)}
                        className="rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3.5 py-1.5 font-label text-label-sm text-light-error hover:bg-light-error-container"
                      >
                        Reject
                      </button>
                    )}
                  </div>
                  {showReject && (
                    <form
                      onSubmit={submitRejection}
                      className="flex flex-col gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low p-2.5"
                    >
                      <label htmlFor="reject-reason" className="font-label text-label-sm text-light-on-surface">
                        Reason for rejection
                      </label>
                      <textarea
                        id="reject-reason"
                        rows={2}
                        value={rejectReason}
                        onChange={(event) => setRejectReason(event.target.value)}
                        maxLength={255}
                        className="w-full rounded-md border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md text-light-on-surface"
                        placeholder="Example: Photo does not show road damage."
                      />
                      <button
                        type="submit"
                        disabled={busy === "rejected"}
                        className="self-end rounded-full bg-light-error px-3.5 py-1 font-label text-label-sm text-light-on-error disabled:opacity-60"
                      >
                        {busy === "rejected" ? "Rejecting…" : "Confirm rejection"}
                      </button>
                    </form>
                  )}
                </div>
              )}
            </>
          )}
        </aside>
      </section>

      {list.data && list.data.pagination.pages > 1 && (
        <Pagination
          page={list.data.pagination.page}
          pages={list.data.pagination.pages}
          total={list.data.pagination.total}
          onChange={setPage}
        />
      )}
    </div>
  );
}
