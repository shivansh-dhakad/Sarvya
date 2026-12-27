import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRightIcon, ClipboardIcon, MapPinIcon, PlusIcon, SearchIcon } from "../../components/Icons";
import { ReportStatusBadge } from "../../components/DomainBadges";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { EmptyState, Pagination } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { useTranslation } from "../../i18n/I18nContext";
import { resolveMediaUrl } from "../../services/api";
import { reportsService } from "../../services/reports.service";
import { formatCoords, formatDateTime } from "../../utils/format";

export function MyReportsPage() {
  const { dict } = useTranslation();
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const debouncedSearch = useDebouncedValue(search, 300);

  const filters = [
    { value: "", label: dict.reports.filterAll },
    { value: "pending", label: dict.reports.filterPending },
    { value: "under_review", label: dict.reports.filterUnderReview },
    { value: "active", label: dict.reports.filterActive },
    { value: "resolved", label: dict.reports.filterResolved },
  ];

  const { data, loading, error, reload } = useApi(
    () =>
      reportsService.list({
        status: status || undefined,
        search: debouncedSearch.trim() || undefined,
        page,
        per_page: 10,
      }),
    [status, debouncedSearch, page],
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.12em] text-brand-700">
            {dict.reports.eyebrow}
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">
            {dict.reports.title}
          </h1>
          <p className="mt-1 text-sm text-slate-600">{dict.reports.subtitle}</p>
        </div>
        <Link to="/citizen/report">
          <Button size="md" className="min-h-[44px]">
            <PlusIcon className="h-4 w-4" />
            {dict.reports.newReport}
          </Button>
        </Link>
      </div>

      {/* Filters & search */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap gap-2" role="tablist" aria-label="Filter reports by status">
          {filters.map((filter) => (
            <button
              key={filter.value || "all"}
              type="button"
              role="tab"
              aria-selected={status === filter.value}
              onClick={() => {
                setStatus(filter.value);
                setPage(1);
              }}
              className={`min-h-[38px] rounded-full border px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                status === filter.value
                  ? "border-brand-700 bg-brand-700 text-white"
                  : "border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
              }`}
            >
              {filter.label}
            </button>
          ))}
        </div>

        <div className="relative w-full sm:w-64">
          <SearchIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setPage(1);
            }}
            placeholder={dict.reports.searchPlaceholder}
            aria-label={dict.reports.searchPlaceholder}
            className="h-10 w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/20"
          />
        </div>
      </div>

      {error && (
        <Alert tone="error">
          {error}{" "}
          <button type="button" onClick={reload} className="font-semibold underline">
            {dict.common.tryAgain}
          </button>
        </Alert>
      )}

      {loading ? (
        <InlineLoader label={dict.common.loading} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          icon={<ClipboardIcon className="h-5 w-5" />}
          title={dict.reports.emptyTitle}
          description={status || debouncedSearch ? dict.reports.emptyFiltered : dict.reports.emptyAll}
          action={
            <Link to="/citizen/report">
              <Button size="md">
                <PlusIcon className="h-4 w-4" />
                {dict.dashboard.reportCta}
              </Button>
            </Link>
          }
        />
      ) : (
        <>
          <ul className="space-y-3">
            {data.items.map((report) => {
              const thumb = report.thumbnail_url ?? report.images[0]?.redacted_url ?? report.images[0]?.url;
              return (
                <li
                  key={report.id}
                  className="rounded-xl border border-slate-200 bg-white p-4 shadow-card transition-colors hover:border-brand-300"
                >
                  <div className="flex items-start gap-3.5">
                    {thumb ? (
                      <div className="h-16 w-16 shrink-0 overflow-hidden rounded-lg border border-slate-200 bg-slate-100 sm:h-20 sm:w-20">
                        <img
                          src={resolveMediaUrl(thumb)}
                          alt={dict.reports.redactedBadge}
                          className="h-full w-full object-cover"
                          loading="lazy"
                        />
                      </div>
                    ) : (
                      <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 text-slate-400 sm:h-20 sm:w-20">
                        <MapPinIcon className="h-5 w-5" />
                      </div>
                    )}

                    <div className="min-w-0 flex-1 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <Link
                            to={`/citizen/reports/${report.id}`}
                            className="font-mono text-sm font-semibold text-slate-900 hover:text-brand-700"
                          >
                            {report.reference_code}
                          </Link>
                          <ReportStatusBadge status={report.status} />
                          {report.requires_manual_review && (
                            <Badge tone="warning">{dict.reports.manualReviewTag}</Badge>
                          )}
                          {report.ticket?.is_merged && (
                            <Badge tone="brand">{dict.reports.mergedTag}</Badge>
                          )}
                        </div>
                        <span className="text-xs text-slate-500">
                          {dict.reports.submitted}: {formatDateTime(report.submitted_at)}
                        </span>
                      </div>

                      <dl className="grid grid-cols-1 gap-x-4 gap-y-1 text-xs text-slate-600 sm:grid-cols-2 lg:grid-cols-4">
                        <div>
                          <dt className="font-medium text-slate-400">{dict.reports.category}</dt>
                          <dd className="text-slate-800">
                            {dict.status.damage[report.damage_type] ?? report.damage_type}
                          </dd>
                        </div>
                        <div>
                          <dt className="font-medium text-slate-400">{dict.reports.ticket}</dt>
                          <dd>
                            {report.ticket ? (
                              <Link
                                to={`/citizen/tickets/${report.ticket.id}`}
                                className="font-semibold text-brand-700 hover:underline"
                              >
                                {report.ticket.ticket_number}
                              </Link>
                            ) : (
                              <span className="text-slate-500">{dict.reports.noTicket}</span>
                            )}
                          </dd>
                        </div>
                        <div>
                          <dt className="font-medium text-slate-400">{dict.reports.location}</dt>
                          <dd className="truncate text-slate-800">
                            {report.address_text || formatCoords(report.location)}{" "}
                            {report.location_verified === false && (
                              <span className="text-amber-700">({dict.common.unverifiedLocation})</span>
                            )}
                          </dd>
                        </div>
                        <div>
                          <dt className="font-medium text-slate-400">{dict.reports.lastUpdate}</dt>
                          <dd className="text-slate-800">{formatDateTime(report.updated_at)}</dd>
                        </div>
                      </dl>

                      <div className="flex flex-wrap items-center gap-4 pt-1">
                        <Link
                          to={`/citizen/reports/${report.id}`}
                          className="inline-flex items-center gap-0.5 text-xs font-semibold text-brand-700 hover:text-brand-800"
                        >
                          {dict.dashboard.viewReport}
                          <ChevronRightIcon className="h-3.5 w-3.5" />
                        </Link>
                        {report.ticket && (
                          <Link
                            to={`/citizen/tickets/${report.ticket.id}`}
                            className="inline-flex items-center gap-0.5 text-xs font-semibold text-slate-700 hover:text-brand-700"
                          >
                            {dict.dashboard.trackTicket}
                            <ChevronRightIcon className="h-3.5 w-3.5" />
                          </Link>
                        )}
                      </div>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>

          <Pagination
            page={data.pagination.page}
            pages={data.pagination.pages}
            total={data.pagination.total}
            onChange={setPage}
          />
        </>
      )}
    </div>
  );
}
