import { useState } from "react";
import { Link } from "react-router-dom";
import { ClipboardIcon, PlusIcon } from "../../components/Icons";
import { ReportStatusBadge } from "../../components/DomainBadges";
import { Alert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { EmptyState, Pagination } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { reportsService } from "../../services/reports.service";
import { DAMAGE_TYPE_LABELS, REPORT_STATUS_LABELS } from "../../utils/constants";
import { formatDate, formatDateTime } from "../../utils/format";
import type { ReportStatus } from "../../types";

const FILTERS: { value: string; label: string }[] = [
  { value: "", label: "All" },
  ...(Object.keys(REPORT_STATUS_LABELS) as ReportStatus[]).map((status) => ({
    value: status,
    label: REPORT_STATUS_LABELS[status],
  })),
];

export function MyReportsPage() {
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const { data, loading, error, reload } = useApi(
    () => reportsService.list({ status: status || undefined, page, per_page: 10 }),
    [status, page],
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.12em] text-brand-700">My reports</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">Your complaints</h1>
        </div>
        <Link to="/citizen/report">
          <Button size="sm">
            <PlusIcon className="h-4 w-4" />
            New report
          </Button>
        </Link>
      </div>

      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Filter reports by status">
        {FILTERS.map((filter) => (
          <button
            key={filter.value || "all"}
            type="button"
            onClick={() => {
              setStatus(filter.value);
              setPage(1);
            }}
            className={`rounded-full border px-3 py-1.5 text-xs font-medium transition-colors ${
              status === filter.value
                ? "border-brand-700 bg-brand-700 text-white"
                : "border-slate-300 bg-white text-slate-600 hover:bg-slate-100"
            }`}
          >
            {filter.label}
          </button>
        ))}
      </div>

      {error && (
        <Alert tone="error">
          {error}{" "}
          <button type="button" onClick={reload} className="font-semibold underline">
            Try again
          </button>
        </Alert>
      )}

      {loading ? (
        <InlineLoader label="Loading reports…" />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          icon={<ClipboardIcon className="h-5 w-5" />}
          title="No reports found"
          description={status ? "Try a different status filter." : "Submit your first road damage report."}
          action={
            <Link to="/citizen/report">
              <Button size="sm">
                <PlusIcon className="h-4 w-4" />
                Report damage
              </Button>
            </Link>
          }
        />
      ) : (
        <>
          <ul className="space-y-3">
            {data.items.map((report) => (
              <li key={report.id}>
                <Link
                  to={`/citizen/reports/${report.id}`}
                  className="block rounded-xl border border-slate-200 bg-white p-4 shadow-card transition-colors hover:border-brand-300"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-semibold text-slate-900">{report.reference_code}</span>
                      <ReportStatusBadge status={report.status} />
                    </div>
                    <span className="text-xs text-slate-500">{formatDate(report.submitted_at)}</span>
                  </div>
                  <p className="mt-2 line-clamp-2 text-sm text-slate-700">{report.description}</p>
                  <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-slate-500">
                    <span>{DAMAGE_TYPE_LABELS[report.damage_type]}</span>
                    {report.jurisdiction && <span>{report.jurisdiction.name}</span>}
                    {report.ticket && (
                      <span className="font-medium text-brand-700">
                        Ticket {report.ticket.ticket_number} · {report.ticket.status.replace("_", " ")}
                      </span>
                    )}
                    {report.images.length > 0 && <span>{report.images.length} photo{report.images.length > 1 ? "s" : ""}</span>}
                  </div>
                </Link>
              </li>
            ))}
          </ul>
          <Pagination
            page={data.pagination.page}
            pages={data.pagination.pages}
            total={data.pagination.total}
            onChange={setPage}
          />
        </>
      )}

      <p className="text-xs text-slate-500">Last refreshed {formatDateTime(new Date().toISOString())}</p>
    </div>
  );
}
