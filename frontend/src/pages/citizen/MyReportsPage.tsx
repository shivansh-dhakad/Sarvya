import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRightIcon, ClipboardIcon, MapPinIcon, PlusIcon, SearchIcon } from "../../components/Icons";
import { ReportStatusBadge } from "../../components/DomainBadges";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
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

  const total = data?.pagination.total ?? 0;

  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-gutter-md">
      {/* Section header */}
      <section className="flex flex-col gap-gutter-sm">
        <div className="flex items-center justify-between gap-gutter-sm">
          <span className="rounded-full bg-light-secondary-container px-2.5 py-0.5 font-label text-label-sm uppercase text-light-on-secondary-container">
            {dict.reports.eyebrow}
          </span>
          <Link
            to="/citizen/report"
            className="inline-flex items-center gap-1.5 rounded-full bg-light-primary px-4 py-2 font-label text-label-sm text-light-on-primary"
          >
            <PlusIcon className="h-4 w-4" />
            {dict.reports.newReport}
          </Link>
        </div>
        <h1 className="font-headline text-headline-lg text-light-on-surface">{dict.reports.title}</h1>
        <p className="text-pretty font-body text-body-md text-light-on-surface-variant">{dict.reports.subtitle}</p>
      </section>

      {/* Filter pills */}
      <div className="flex flex-wrap items-center gap-gutter-xs" role="group" aria-label="Filter reports by status">
        {filters.map((filter) => (
          <button
            key={filter.value || "all"}
            type="button"
            aria-pressed={status === filter.value}
            onClick={() => {
              setStatus(filter.value);
              setPage(1);
            }}
            className={`rounded-full px-3.5 py-1.5 font-label text-label-sm transition-colors ${
              status === filter.value
                ? "bg-light-primary text-light-on-primary"
                : "border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface-variant hover:text-light-on-surface"
            }`}
          >
            {filter.label}
          </button>
        ))}
      </div>

      {/* Search input */}
      <div className="relative flex items-center">
        <SearchIcon className="pointer-events-none absolute left-3.5 h-4 w-4 text-light-outline" />
        <input
          type="search"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
            setPage(1);
          }}
          placeholder={dict.reports.searchPlaceholder}
          aria-label={dict.reports.searchPlaceholder}
          className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest py-2.5 pl-10 pr-4 font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary"
        />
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
            <Link
              to="/citizen/report"
              className="inline-flex items-center gap-1.5 rounded-full bg-light-primary px-4 py-2 font-label text-label-sm text-light-on-primary"
            >
              <PlusIcon className="h-4 w-4" />
              {dict.dashboard.reportCta}
            </Link>
          }
        />
      ) : (
        <>
          <div className="flex flex-col gap-gutter-md">
            {data.items.map((report) => {
              const thumb = report.thumbnail_url ?? report.images[0]?.redacted_url ?? report.images[0]?.url;
              return (
                <article
                  key={report.id}
                  className="flex flex-col gap-gutter-md rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm"
                >
                  <div className="flex items-start gap-gutter-sm">
                    {thumb ? (
                      <div className="h-20 w-20 shrink-0 overflow-hidden rounded-md border border-light-outline-variant bg-light-surface-container-low">
                        <img
                          src={resolveMediaUrl(thumb)}
                          alt={dict.reports.redactedBadge}
                          className="h-full w-full object-cover"
                          loading="lazy"
                        />
                      </div>
                    ) : (
                      <div className="flex h-20 w-20 shrink-0 items-center justify-center rounded-md border border-light-outline-variant bg-light-surface-container-low text-light-on-surface-variant">
                        <MapPinIcon className="h-5 w-5" />
                      </div>
                    )}
                    <div className="flex min-w-0 flex-1 flex-col gap-gutter-xs">
                      <Link
                        to={`/citizen/reports/${report.id}`}
                        className="truncate font-headline text-title-md text-light-on-surface hover:text-light-primary"
                      >
                        {report.reference_code}
                      </Link>
                      <div className="flex flex-wrap items-center gap-gutter-xs">
                        <ReportStatusBadge status={report.status} />
                        {report.requires_manual_review && (
                          <Badge tone="warning">{dict.reports.manualReviewTag}</Badge>
                        )}
                        {report.ticket?.is_merged && (
                          <Badge tone="brand">{dict.reports.mergedTag}</Badge>
                        )}
                      </div>
                      <span className="font-label text-label-sm tabular-nums text-light-on-surface-variant">
                        {dict.reports.submitted}: {formatDateTime(report.submitted_at)}
                      </span>
                    </div>
                  </div>

                  <dl className="grid grid-cols-2 gap-gutter-sm rounded-md bg-light-surface-container-low p-gutter-sm">
                    <div className="flex min-w-0 flex-col">
                      <dt className="font-label text-label-sm text-light-on-surface-variant">
                        {dict.reports.category}
                      </dt>
                      <dd className="font-body text-body-md text-light-on-surface">
                        {dict.status.damage[report.damage_type] ?? report.damage_type}
                      </dd>
                    </div>
                    <div className="flex min-w-0 flex-col">
                      <dt className="font-label text-label-sm text-light-on-surface-variant">
                        {dict.reports.ticket}
                      </dt>
                      <dd>
                        {report.ticket ? (
                          <Link
                            to={`/citizen/tickets/${report.ticket.id}`}
                            className="inline-block max-w-full truncate font-mono text-mono-sm tabular-nums text-light-primary hover:underline"
                          >
                            {report.ticket.ticket_number}
                          </Link>
                        ) : (
                          <span className="font-body text-body-md text-light-on-surface-variant">
                            {dict.reports.noTicket}
                          </span>
                        )}
                      </dd>
                    </div>
                    <div className="flex min-w-0 flex-col">
                      <dt className="font-label text-label-sm text-light-on-surface-variant">
                        {dict.reports.location}
                      </dt>
                      <dd className="truncate font-mono text-mono-sm tabular-nums text-light-on-surface">
                        {report.location ? formatCoords(report.location) : report.address_text || "—"}
                      </dd>
                      {report.location_verified === false && (
                        <dd className="font-label text-label-sm text-warning">
                          {dict.common.unverifiedLocation}
                        </dd>
                      )}
                    </div>
                    <div className="flex min-w-0 flex-col">
                      <dt className="font-label text-label-sm text-light-on-surface-variant">
                        {dict.reports.lastUpdate}
                      </dt>
                      <dd className="font-body text-body-md tabular-nums text-light-on-surface">
                        {formatDateTime(report.updated_at)}
                      </dd>
                    </div>
                  </dl>

                  <div className="flex flex-wrap items-center justify-between gap-gutter-sm border-t border-light-outline-variant pt-gutter-xs">
                    <Link
                      to={`/citizen/reports/${report.id}`}
                      className="inline-flex items-center gap-1 font-label text-label-lg text-light-primary"
                    >
                      {dict.dashboard.viewReport}
                      <ChevronRightIcon className="h-4 w-4" />
                    </Link>
                    {report.ticket && (
                      <Link
                        to={`/citizen/tickets/${report.ticket.id}`}
                        className="inline-flex items-center gap-1 font-label text-label-lg text-light-tertiary-container"
                      >
                        {dict.dashboard.trackTicket}
                        <ChevronRightIcon className="h-4 w-4" />
                      </Link>
                    )}
                  </div>
                </article>
              );
            })}
          </div>

          <span className="font-label text-label-sm text-light-on-surface-variant">
            {total} {total === 1 ? "result" : "results"}
          </span>

          {data.pagination.pages > 1 && (
            <Pagination
              page={data.pagination.page}
              pages={data.pagination.pages}
              total={data.pagination.total}
              onChange={setPage}
            />
          )}
        </>
      )}
    </div>
  );
}
