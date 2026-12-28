import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Alert } from "../../components/ui/Alert";
import { EmptyState, Pagination } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { TicketIcon } from "../../components/Icons";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { dashboardService } from "../../services/dashboard.service";
import { ticketsService, type TicketListParams } from "../../services/tickets.service";
import {
  DAMAGE_TYPE_LABELS,
  PRIORITY_LABELS,
  SEVERITY_LABELS,
  TICKET_STATUS_LABELS,
} from "../../utils/constants";
import { formatDuration } from "../../utils/format";
import type { DamageType, TicketPriority, TicketStatus, TicketSummary } from "../../types";

const SORT_OPTIONS: { value: string; label: string }[] = [
  { value: "priority", label: "Priority: Highest first" },
  { value: "severity", label: "Severity: Highest first" },
  { value: "pending", label: "SLA / Pending: Longest first" },
  { value: "reports", label: "Reports: Most first" },
  { value: "status", label: "Status" },
  { value: "created", label: "Created date" },
];

function priorityPill(priority: TicketPriority): { code: string; classes: string } {
  if (priority === "critical") {
    return { code: "P1", classes: "bg-light-error-container text-light-on-error-container" };
  }
  if (priority === "high") {
    return { code: "P2", classes: "bg-warning-container text-on-warning-container" };
  }
  if (priority === "medium") {
    return { code: "P3", classes: "bg-light-secondary-container text-light-on-secondary-container" };
  }
  return { code: "P4", classes: "bg-light-surface-container text-light-on-surface-variant" };
}

function statusPillClasses(status: TicketStatus): string {
  if (status === "in_progress" || status === "resolved") {
    return "bg-success-container text-on-success-container";
  }
  if (status === "assigned" || status === "triaged") {
    return "bg-warning-container text-on-warning-container";
  }
  if (status === "rejected") {
    return "bg-light-error-container text-light-on-error-container";
  }
  if (status === "closed") {
    return "bg-light-surface-container text-light-on-surface-variant";
  }
  return "bg-light-secondary-container text-light-on-secondary-container";
}

function formatSlaLeft(ticket: TicketSummary): { text: string; tone: string } {
  if (ticket.is_overdue) {
    return { text: "Overdue", tone: "text-light-error" };
  }
  if (ticket.sla_due_at) {
    const diffMs = new Date(ticket.sla_due_at).getTime() - Date.now();
    if (!Number.isNaN(diffMs)) {
      if (diffMs <= 0) return { text: "Overdue", tone: "text-light-error" };
      const mins = Math.round(diffMs / 60000);
      if (mins < 60) return { text: `${mins}m`, tone: "text-light-error" };
      const hours = Math.floor(mins / 60);
      const remMins = mins % 60;
      if (hours < 4) {
        return { text: `${hours}h ${remMins}m`, tone: "text-light-tertiary-container" };
      }
      if (hours < 24) {
        return { text: `${hours}h ${remMins.toString().padStart(2, "0")}m`, tone: "text-light-on-surface" };
      }
      return { text: `${Math.floor(hours / 24)}d ${hours % 24}h`, tone: "text-light-on-surface-variant" };
    }
  }
  return { text: formatDuration(ticket.pending_duration_hours), tone: "text-light-on-surface-variant" };
}

export function TicketsPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const [searchInput, setSearchInput] = useState("");
  const search = useDebouncedValue(searchInput.trim());
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const [damageType, setDamageType] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [ward, setWard] = useState("");
  const [sort, setSort] = useState("priority");
  const [order, setOrder] = useState<"desc" | "asc">("desc");
  const [page, setPage] = useState(1);

  const ownWard = user?.jurisdiction ?? null;

  const params: TicketListParams = {
    page,
    per_page: 15,
    search: search || undefined,
    status: status || undefined,
    priority: priority || undefined,
    damage_type: damageType || undefined,
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
    ward: ward || undefined,
    sort,
    order,
  };

  const { data, loading, error, reload } = useApi(
    () => ticketsService.list(params),
    [page, search, status, priority, damageType, dateFrom, dateTo, ward, sort, order],
  );
  const { data: dashData, reload: reloadDash } = useApi(() => dashboardService.authority(), []);

  useEffect(() => {
    const onRealtime = () => {
      reload();
      reloadDash();
    };
    window.addEventListener("authority:realtime", onRealtime);
    return () => window.removeEventListener("authority:realtime", onRealtime);
  }, [reload, reloadDash]);

  const resetFilters = () => {
    setSearchInput("");
    setStatus("");
    setPriority("");
    setDamageType("");
    setDateFrom("");
    setDateTo("");
    setWard("");
    setPage(1);
  };

  const applySort = (field: string) => {
    if (sort === field) {
      setOrder((current) => (current === "desc" ? "asc" : "desc"));
    } else {
      setSort(field);
      setOrder("desc");
    }
    setPage(1);
  };

  const sortIndicator = (field: string) => (sort === field ? (order === "desc" ? " ↓" : " ↑") : "");

  const hasFilters = Boolean(searchInput || status || priority || damageType || dateFrom || dateTo || ward);
  const summary = dashData?.summary;
  const openCount = summary?.total_active_tickets ?? summary?.open_tickets ?? data?.pagination.total ?? 0;
  const criticalCount = summary?.critical_tickets ?? 0;
  const overdueCount = summary?.overdue_tickets ?? 0;
  const unassignedCount = summary?.awaiting_assignment ?? 0;
  const visibleItems = data?.items ?? [];

  const headerSubtitle = useMemo(() => {
    if (ownWard) return `${ownWard.name} (${ownWard.code})`;
    return "All assigned wards";
  }, [ownWard]);

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Dark-Teal Command Header + Inline KPI Strip */}
      <section className="flex flex-col gap-gutter-md rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-light-primary-container px-2 py-0.5 font-mono text-mono-sm uppercase text-light-on-primary">
              MAINTENANCE
            </span>
            <span className="font-label text-label-sm text-light-on-primary-container">{headerSubtitle}</span>
          </div>
          <h1 className="font-headline text-headline-lg text-light-on-primary">Priority queue</h1>
          <p className="font-body text-body-md text-light-on-primary-container">
            Ranked by repair priority score, severity, and pending duration.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex flex-col rounded-md bg-light-primary-container px-3 py-2">
            <span className="font-label text-label-sm text-light-on-primary-container">Open tickets</span>
            <span className="font-headline text-headline-md tabular-nums text-light-on-primary">{openCount}</span>
          </div>
          <div className="flex flex-col rounded-md bg-light-primary-container px-3 py-2">
            <span className="font-label text-label-sm text-light-on-primary-container">P1 Critical</span>
            <span className="font-headline text-headline-md tabular-nums text-light-on-tertiary-container">
              {criticalCount}
            </span>
          </div>
          <div className="flex flex-col rounded-md bg-light-primary-container px-3 py-2">
            <span className="font-label text-label-sm text-light-on-primary-container">Overdue SLA</span>
            <span className="font-headline text-headline-md tabular-nums text-light-on-primary">{overdueCount}</span>
          </div>
          <div className="flex flex-col rounded-md bg-light-primary-container px-3 py-2">
            <span className="font-label text-label-sm text-light-on-primary-container">Unassigned</span>
            <span className="font-headline text-headline-md tabular-nums text-light-on-primary">{unassignedCount}</span>
          </div>
          <Link
            to="/authority/map"
            className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-warning-container px-4 py-2 font-label text-label-lg text-on-warning-container transition-opacity hover:opacity-90"
          >
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">map</span>
            <span>View on map</span>
          </Link>
        </div>
      </section>

      {/* Compact Filter Toolbar */}
      <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
        <div className="grid grid-cols-1 gap-2 md:grid-cols-2 lg:grid-cols-6">
          <div className="relative flex items-center lg:col-span-2">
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
              placeholder="Search ticket ID or road..."
              aria-label="Search tickets"
              className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-low py-1.5 pl-9 pr-3 font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary/20"
            />
          </div>

          <select
            aria-label="Priority filter"
            value={priority}
            onChange={(event) => {
              setPriority(event.target.value);
              setPage(1);
            }}
            className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md text-light-on-surface focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary/20"
          >
            <option value="">All priorities</option>
            {(Object.keys(PRIORITY_LABELS) as TicketPriority[]).map((value) => (
              <option key={value} value={value}>
                {PRIORITY_LABELS[value]}
              </option>
            ))}
          </select>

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
            {(Object.keys(TICKET_STATUS_LABELS) as TicketStatus[]).map((value) => (
              <option key={value} value={value}>
                {TICKET_STATUS_LABELS[value]}
              </option>
            ))}
          </select>

          <select
            aria-label="Damage category filter"
            value={damageType}
            onChange={(event) => {
              setDamageType(event.target.value);
              setPage(1);
            }}
            className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md text-light-on-surface focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary/20"
          >
            <option value="">All categories</option>
            {(Object.keys(DAMAGE_TYPE_LABELS) as DamageType[]).map((value) => (
              <option key={value} value={value}>
                {DAMAGE_TYPE_LABELS[value]}
              </option>
            ))}
          </select>

          <select
            aria-label="Sort order"
            value={sort}
            onChange={(event) => {
              setSort(event.target.value);
              setPage(1);
            }}
            className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md text-light-on-surface focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary/20"
          >
            {SORT_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-light-outline-variant pt-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-label text-label-sm text-light-on-surface-variant">Date range:</span>
            <input
              type="date"
              aria-label="From date"
              value={dateFrom}
              onChange={(event) => {
                setDateFrom(event.target.value);
                setPage(1);
              }}
              className="rounded-full border border-light-outline-variant bg-light-surface-container-low px-2.5 py-1 font-mono text-mono-sm text-light-on-surface"
            />
            <span className="font-label text-label-sm text-light-on-surface-variant">to</span>
            <input
              type="date"
              aria-label="To date"
              value={dateTo}
              onChange={(event) => {
                setDateTo(event.target.value);
                setPage(1);
              }}
              className="rounded-full border border-light-outline-variant bg-light-surface-container-low px-2.5 py-1 font-mono text-mono-sm text-light-on-surface"
            />
            {ownWard && (
              <select
                aria-label="Filter by ward"
                value={ward}
                onChange={(event) => {
                  setWard(event.target.value);
                  setPage(1);
                }}
                className="rounded-full border border-light-outline-variant bg-light-surface-container-low px-2.5 py-1 font-label text-label-sm text-light-on-surface"
              >
                <option value="">All wards</option>
                <option value={ownWard.id}>{ownWard.name}</option>
              </select>
            )}
            <button
              type="button"
              onClick={() => {
                setOrder((current) => (current === "desc" ? "asc" : "desc"));
                setPage(1);
              }}
              className="rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-2.5 py-1 font-label text-label-sm text-light-on-surface-variant hover:bg-light-surface-container-low"
            >
              {order === "desc" ? "Desc ↓" : "Asc ↑"}
            </button>
            {hasFilters && (
              <button
                type="button"
                onClick={resetFilters}
                className="font-label text-label-sm text-light-primary hover:underline"
              >
                Clear filters
              </button>
            )}
          </div>
          <span className="font-label text-label-sm text-light-on-surface-variant">
            {data?.pagination.total ?? 0} ticket{(data?.pagination.total ?? 0) === 1 ? "" : "s"} matched
          </span>
        </div>
      </section>

      {error && (
        <Alert tone="error">
          {error}{" "}
          <button type="button" onClick={reload} className="font-semibold underline">
            Try again
          </button>
        </Alert>
      )}

      {/* Priority Queue Data Table */}
      <section className="flex flex-col overflow-hidden rounded-lg border border-light-outline-variant bg-light-surface-container-lowest shadow-sm">
        {loading ? (
          <div className="p-6">
            <InlineLoader label="Loading priority queue…" />
          </div>
        ) : !data || visibleItems.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon={<TicketIcon className="h-5 w-5" />}
              title="No tickets found"
              description="Adjust the filters, or open citizen reports to create a ticket."
            />
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left">
                <thead>
                  <tr className="border-b border-light-outline-variant bg-light-surface-container-low">
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">
                      Ticket ID
                    </th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">
                      Road / Location
                    </th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">
                      <button
                        type="button"
                        onClick={() => applySort("severity")}
                        className="uppercase hover:text-light-on-surface"
                      >
                        Damage &amp; Severity{sortIndicator("severity")}
                      </button>
                    </th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-primary">
                      <button
                        type="button"
                        onClick={() => applySort("priority")}
                        className="uppercase hover:underline"
                      >
                        Priority{sortIndicator("priority")}
                      </button>
                    </th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">
                      <button
                        type="button"
                        onClick={() => applySort("reports")}
                        className="uppercase hover:text-light-on-surface"
                      >
                        Reports{sortIndicator("reports")}
                      </button>
                    </th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">
                      <button
                        type="button"
                        onClick={() => applySort("pending")}
                        className="uppercase hover:text-light-on-surface"
                      >
                        SLA Left{sortIndicator("pending")}
                      </button>
                    </th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">
                      Team
                    </th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">
                      <button
                        type="button"
                        onClick={() => applySort("status")}
                        className="uppercase hover:text-light-on-surface"
                      >
                        Status{sortIndicator("status")}
                      </button>
                    </th>
                    <th className="px-3 py-2.5 text-right font-label text-label-sm uppercase text-light-on-surface-variant">
                      Action
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-light-outline-variant">
                  {visibleItems.map((ticket) => {
                    const pill = priorityPill(ticket.priority);
                    const sla = formatSlaLeft(ticket);
                    const teamName = ticket.team?.name ?? ticket.assignee?.full_name ?? null;
                    const actionLabel =
                      ticket.priority === "critical" && !teamName
                        ? "Inspect"
                        : ticket.status === "in_progress"
                          ? "Track"
                          : ticket.status === "open"
                            ? "Verify"
                            : "View";
                    const isPrimaryAction = actionLabel === "Inspect";

                    return (
                      <tr
                        key={ticket.id}
                        onClick={() => navigate(`/authority/tickets/${ticket.id}`)}
                        className="cursor-pointer transition-colors hover:bg-light-surface-container-low"
                      >
                        <td className="whitespace-nowrap px-3 py-3 font-mono text-mono-sm tabular-nums text-light-on-surface">
                          <div className="flex flex-col">
                            <span>{ticket.ticket_number}</span>
                            {ticket.is_overdue && (
                              <span className="font-label text-[11px] font-bold text-light-error">Overdue</span>
                            )}
                          </div>
                        </td>
                        <td className="max-w-[220px] px-3 py-3">
                          <div className="flex flex-col">
                            <span className="truncate font-title text-label-lg text-light-on-surface">
                              {ticket.title}
                            </span>
                            <span className="truncate font-label text-label-sm text-light-on-surface-variant">
                              {ticket.road_segment?.name ?? ticket.jurisdiction?.name ?? "Location not recorded"}
                            </span>
                          </div>
                        </td>
                        <td className="px-3 py-3">
                          <div className="flex flex-col">
                            <span className="font-label text-label-sm text-light-on-surface">
                              {DAMAGE_TYPE_LABELS[ticket.damage_type] ?? ticket.damage_type}
                            </span>
                            <span className="font-mono text-mono-sm text-light-on-surface-variant">
                              {ticket.verified_severity
                                ? SEVERITY_LABELS[ticket.verified_severity]
                                : "Needs verify"}
                              {ticket.severity_score != null ? ` · ${ticket.severity_score}` : ""}
                            </span>
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-3 py-3">
                          <div className="flex items-center gap-1.5">
                            <span className={`rounded-full px-2 py-0.5 font-label text-label-sm ${pill.classes}`}>
                              {pill.code}
                            </span>
                            <span className="font-mono text-mono-sm tabular-nums text-light-on-surface">
                              {ticket.priority_score != null ? ticket.priority_score.toFixed(1) : "—"}
                            </span>
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 font-mono text-mono-sm tabular-nums text-light-on-surface">
                          {ticket.unique_reporter_count ?? 0} ({ticket.report_count} total)
                        </td>
                        <td className={`whitespace-nowrap px-3 py-3 font-mono text-mono-sm tabular-nums ${sla.tone}`}>
                          {sla.text}
                        </td>
                        <td
                          className={`whitespace-nowrap px-3 py-3 font-label text-label-sm ${
                            teamName ? "text-light-on-surface" : "text-light-error"
                          }`}
                        >
                          {teamName ?? "Unassigned"}
                        </td>
                        <td className="whitespace-nowrap px-3 py-3">
                          <span
                            className={`rounded-full px-2 py-0.5 font-label text-label-sm ${statusPillClasses(ticket.status)}`}
                          >
                            {TICKET_STATUS_LABELS[ticket.status]}
                          </span>
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                          <Link
                            to={`/authority/tickets/${ticket.id}`}
                            className={
                              isPrimaryAction
                                ? "inline-flex items-center gap-1 rounded-full bg-light-primary px-3 py-1 font-label text-label-sm text-light-on-primary transition-opacity hover:opacity-90"
                                : "inline-flex items-center gap-1 rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1 font-label text-label-sm text-light-on-surface hover:bg-light-surface-container"
                            }
                          >
                            {actionLabel}
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-light-outline-variant bg-light-surface-container-low px-3 py-2">
              <span className="font-label text-label-sm text-light-on-surface-variant">
                Showing {visibleItems.length} of {data.pagination.total} tickets · SLA tiers: P1 (&lt;4h) · P2 (&lt;24h) · P3 (&lt;72h)
              </span>
              <Link
                to="/authority/teams"
                className="font-label text-label-sm text-light-primary hover:underline"
              >
                Manage repair teams →
              </Link>
            </div>
          </>
        )}
      </section>

      {data && data.pagination.pages > 1 && (
        <Pagination
          page={data.pagination.page}
          pages={data.pagination.pages}
          total={data.pagination.total}
          onChange={setPage}
        />
      )}
    </div>
  );
}
