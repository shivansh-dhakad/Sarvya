import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { InboxIcon, SearchIcon, TicketIcon } from "../../components/Icons";
import { DetailRow, ReportStatusBadge, SeverityBadge } from "../../components/DomainBadges";
import { Alert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { EmptyState, PageHeader, Pagination } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { TBody, TD, TH, THead, TR, Table } from "../../components/ui/Table";
import { useApi } from "../../hooks/useApi";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage, resolveMediaUrl } from "../../services/api";
import { reportsService } from "../../services/reports.service";
import { ticketsService } from "../../services/tickets.service";
import { DAMAGE_TYPE_LABELS, REPORT_STATUS_LABELS } from "../../utils/constants";
import { formatCoords, formatDateTime } from "../../utils/format";
import type { ReportStatus } from "../../types";

export function AuthorityReportsPage() {
  const navigate = useNavigate();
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
    void run("ticket", async () => {
      const ticket = await ticketsService.create({
        title: `${DAMAGE_TYPE_LABELS[report.damage_type]} · ${report.reference_code}`,
        description: report.description ?? undefined,
        damage_type: report.damage_type,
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

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Intake"
        title="Citizen reports"
        description="Review incoming reports and turn verified damage into maintenance tickets."
      />

      <Card>
        <CardBody className="grid gap-3 md:grid-cols-[1fr_220px]">
          <div className="relative">
            <SearchIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              value={searchInput}
              onChange={(event) => {
                setSearchInput(event.target.value);
                setPage(1);
              }}
              placeholder="Search reference or description"
              aria-label="Search reports"
              className="block h-10 w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 shadow-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/25"
            />
          </div>
          <select
            aria-label="Filter reports by status"
            value={status}
            onChange={(event) => {
              setStatus(event.target.value);
              setPage(1);
            }}
            className="block h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-900 shadow-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/25"
          >
            <option value="">All statuses</option>
            {(Object.keys(REPORT_STATUS_LABELS) as ReportStatus[]).map((value) => (
              <option key={value} value={value}>
                {REPORT_STATUS_LABELS[value]}
              </option>
            ))}
          </select>
        </CardBody>
      </Card>

      {list.error && <Alert tone="error">{list.error}</Alert>}

      <div className="grid gap-5 xl:grid-cols-[1.35fr_1fr]">
        <div className="space-y-4">
          {list.loading ? (
            <InlineLoader label="Loading reports…" />
          ) : !list.data || list.data.items.length === 0 ? (
            <EmptyState
              icon={<InboxIcon className="h-5 w-5" />}
              title="No reports found"
              description="Reports submitted by citizens in your jurisdiction appear here."
            />
          ) : (
            <>
              <Table>
                <THead>
                  <TR>
                    <TH>Reference</TH>
                    <TH>Damage</TH>
                    <TH>Reporter</TH>
                    <TH>Submitted</TH>
                    <TH>Status</TH>
                  </TR>
                </THead>
                <TBody>
                  {list.data.items.map((item) => (
                    <TR
                      key={item.id}
                      onClick={() => setSelectedId(item.id)}
                      className={selectedId === item.id ? "bg-brand-50/60" : ""}
                    >
                      <TD className="whitespace-nowrap font-semibold text-slate-900">{item.reference_code}</TD>
                      <TD>
                        <p className="text-sm">{DAMAGE_TYPE_LABELS[item.damage_type]}</p>
                        {item.severity_claim && <SeverityBadge severity={item.severity_claim} />}
                      </TD>
                      <TD className="whitespace-nowrap text-sm">{item.reporter?.full_name ?? "—"}</TD>
                      <TD className="whitespace-nowrap text-xs text-slate-500">{formatDateTime(item.submitted_at)}</TD>
                      <TD>
                        <ReportStatusBadge status={item.status} />
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
              <Pagination
                page={list.data.pagination.page}
                pages={list.data.pagination.pages}
                total={list.data.pagination.total}
                onChange={setPage}
              />
            </>
          )}
        </div>

        <div className="xl:sticky xl:top-6 xl:self-start">
          {!selectedId ? (
            <Card>
              <CardBody>
                <EmptyState
                  icon={<InboxIcon className="h-5 w-5" />}
                  title="Select a report"
                  description="Choose a report from the list to review its evidence and take action."
                />
              </CardBody>
            </Card>
          ) : detail.loading ? (
            <InlineLoader label="Loading report…" />
          ) : detail.error || !report ? (
            <Alert tone="error">{detail.error ?? "Report not found."}</Alert>
          ) : (
            <Card>
              <CardHeader
                title={`Report ${report.reference_code}`}
                description={`${report.reporter?.full_name ?? "Citizen"} · ${report.reporter?.email ?? ""}`}
                action={<ReportStatusBadge status={report.status} />}
              />
              <CardBody className="space-y-4">
                <p className="text-sm leading-relaxed text-slate-800">{report.description}</p>
                <dl className="divide-y divide-slate-100">
                  <DetailRow label="Damage type">{DAMAGE_TYPE_LABELS[report.damage_type]}</DetailRow>
                  <DetailRow label="Claimed severity">{report.severity_claim ?? "Not stated"}</DetailRow>
                  <DetailRow label="Area">{report.jurisdiction ? `${report.jurisdiction.name} (${report.jurisdiction.code})` : "—"}</DetailRow>
                  <DetailRow label="Address">{report.address_text || "—"}</DetailRow>
                  <DetailRow label="Coordinates">{formatCoords(report.location)}</DetailRow>
                  <DetailRow label="Submitted">{formatDateTime(report.submitted_at)}</DetailRow>
                  {report.ticket && (
                    <DetailRow label="Ticket">
                      <span className="font-medium text-brand-700">{report.ticket.ticket_number}</span>
                    </DetailRow>
                  )}
                </dl>

                {report.images.length > 0 && (
                  <div className="grid grid-cols-2 gap-2">
                    {report.images.map((image) => (
                      <a
                        key={image.id}
                        href={resolveMediaUrl(image.url)}
                        target="_blank"
                        rel="noreferrer"
                        className="block h-28 overflow-hidden rounded-lg border border-slate-200 bg-slate-100"
                      >
                        <img src={resolveMediaUrl(image.url)} alt={image.original_filename ?? "Report evidence"} className="h-full w-full object-cover" loading="lazy" />
                      </a>
                    ))}
                  </div>
                )}

                {report.ticket ? (
                  <Alert tone="info">This report is linked to ticket {report.ticket.ticket_number}. Update the ticket instead.</Alert>
                ) : (
                  <div className="space-y-3 border-t border-slate-100 pt-4">
                    {report.status !== "withdrawn" && report.status !== "rejected" && report.status !== "resolved" && (
                      <Button fullWidth loading={busy === "ticket"} onClick={createTicketFromReport}>
                        <TicketIcon className="h-4 w-4" />
                        Create ticket from report
                      </Button>
                    )}
                    <div className="flex flex-wrap gap-2">
                      {report.status === "submitted" && (
                        <Button variant="secondary" size="sm" loading={busy === "under_review"} onClick={() => review("under_review")}>
                          Mark under review
                        </Button>
                      )}
                      {report.status !== "rejected" && report.status !== "resolved" && report.status !== "withdrawn" && (
                        <Button variant="secondary" size="sm" onClick={() => setShowReject((value) => !value)}>
                          Reject
                        </Button>
                      )}
                    </div>
                    {showReject && (
                      <form onSubmit={submitRejection} className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <label htmlFor="reject-reason" className="block text-xs font-medium text-slate-700">
                          Reason for rejection
                        </label>
                        <textarea
                          id="reject-reason"
                          rows={2}
                          value={rejectReason}
                          onChange={(event) => setRejectReason(event.target.value)}
                          maxLength={255}
                          className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/25"
                          placeholder="Example: The photo does not show road damage."
                        />
                        <Button type="submit" variant="danger" size="sm" loading={busy === "rejected"}>
                          Confirm rejection
                        </Button>
                      </form>
                    )}
                  </div>
                )}
              </CardBody>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
