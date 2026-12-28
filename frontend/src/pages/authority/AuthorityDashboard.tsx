import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { MapPanel, type MapMarker } from "../../components/MapPanel";
import { Alert } from "../../components/ui/Alert";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { teamsService } from "../../services/admin.service";
import { dashboardService } from "../../services/dashboard.service";
import { recentAuthorityEvents, realtimeEventLabel } from "../../services/realtime.service";
import { ticketsService } from "../../services/tickets.service";
import { DAMAGE_TYPE_LABELS } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";
import type {
  AuthorityRealtimeEvent,
  DamageType,
  RepairTeam,
  TicketPriority,
  TicketSummary,
} from "../../types";

const DAMAGE_BAR_COLORS = [
  "bg-light-primary",
  "bg-light-primary-container",
  "bg-light-tertiary-container",
  "bg-light-error",
  "bg-light-secondary",
];

function priorityBadgeClasses(priority: TicketPriority): string {
  if (priority === "critical") return "bg-light-error-container text-light-on-error-container";
  if (priority === "high") return "bg-warning-container text-on-warning-container";
  if (priority === "medium") return "bg-light-secondary-container text-light-on-secondary-container";
  return "bg-light-surface-container text-light-on-surface-variant";
}

function priorityLabel(priority: TicketPriority): string {
  if (priority === "critical") return "P1 Critical";
  if (priority === "high") return "P2 High";
  if (priority === "medium") return "P3 Medium";
  return "P4 Low";
}

function mapMarkerTone(priority: TicketPriority): MapMarker["tone"] {
  if (priority === "critical") return "danger";
  if (priority === "high") return "warning";
  if (priority === "medium") return "brand";
  return "neutral";
}

function formatSlaHint(ticket: TicketSummary): string {
  if (ticket.is_overdue) return "Overdue SLA";
  if (!ticket.sla_due_at) return "SLA pending";
  const diffMs = new Date(ticket.sla_due_at).getTime() - Date.now();
  if (Number.isNaN(diffMs)) return "SLA pending";
  if (diffMs <= 0) return "Overdue SLA";
  const totalMinutes = Math.round(diffMs / 60000);
  if (totalMinutes < 60) return `SLA ${totalMinutes}m left`;
  const hours = Math.floor(totalMinutes / 60);
  const mins = totalMinutes % 60;
  if (hours < 24) return mins > 0 ? `SLA ${hours}h ${mins}m left` : `SLA ${hours}h left`;
  const days = Math.floor(hours / 24);
  return `SLA ${days}d left`;
}

export function AuthorityDashboard() {
  const { user } = useAuth();
  const { data, loading, error, reload } = useApi(() => dashboardService.authority(), []);
  const { data: topQueueData, reload: reloadQueue } = useApi(
    () =>
      ticketsService.list({
        page: 1,
        per_page: 5,
        sort: "priority_score",
        order: "desc",
      }),
    [],
  );
  const { data: teamsData } = useApi(() => teamsService.list(), []);
  const [liveEvents, setLiveEvents] = useState<AuthorityRealtimeEvent[]>([]);

  useEffect(() => {
    let active = true;
    recentAuthorityEvents()
      .then((events) => {
        if (active) setLiveEvents(events.slice(-4).reverse());
      })
      .catch(() => undefined);

    const onEvent = (event: Event) => {
      const detail = (event as CustomEvent<AuthorityRealtimeEvent>).detail;
      if (!detail) return;
      setLiveEvents((current) => [detail, ...current.filter((item) => item.id !== detail.id)].slice(0, 4));
      reload();
      reloadQueue();
    };
    window.addEventListener("authority:realtime", onEvent);
    return () => {
      active = false;
      window.removeEventListener("authority:realtime", onEvent);
    };
  }, [reload, reloadQueue]);

  const summary = data?.summary;
  const activeCount = summary?.total_active_tickets ?? summary?.open_tickets ?? 0;
  const totalTickets = summary?.total_tickets ?? 0;
  const criticalCount = summary?.critical_tickets ?? 0;
  const highCount = summary?.high_priority_tickets ?? 0;
  const overdueCount = summary?.overdue_tickets ?? 0;
  const pendingVerification = summary?.pending_verification ?? 0;
  const pendingReports = summary?.pending_reports ?? 0;
  const awaitingAssignment = summary?.awaiting_assignment ?? 0;
  const inProgressCount = summary?.repairs_in_progress ?? 0;
  const completedCount = summary?.completed_repairs ?? summary?.resolved_tickets ?? 0;
  const activeHotspots = summary?.active_hotspots ?? 0;
  const unreadAlerts = summary?.unread_notifications ?? 0;
  const avgResolutionDays = data?.resolution_duration?.average_days ?? null;

  const slaCompliancePct = useMemo(() => {
    if (activeCount <= 0) return totalTickets > 0 ? 100 : null;
    const onTime = Math.max(0, activeCount - overdueCount);
    return Math.round((onTime / activeCount) * 1000) / 10;
  }, [activeCount, overdueCount, totalTickets]);

  const priorityTickets = useMemo(() => {
    const fromQueue = (topQueueData?.items ?? []).filter(
      (t) => t.status !== "closed" && t.status !== "resolved" && t.status !== "rejected",
    );
    const source = fromQueue.length > 0 ? fromQueue : data?.recent_tickets ?? [];
    return source.slice(0, 3);
  }, [topQueueData, data]);

  const damageBreakdown = useMemo(() => {
    const raw = data?.tickets_by_damage_category ?? {};
    const entries = (Object.keys(raw) as string[])
      .map((key) => ({
        key,
        label: DAMAGE_TYPE_LABELS[key as DamageType] ?? key,
        count: raw[key] ?? 0,
      }))
      .filter((item) => item.count > 0)
      .sort((a, b) => b.count - a.count);
    const sum = entries.reduce((acc, item) => acc + item.count, 0);
    return {
      total: sum,
      items: entries.map((item, idx) => ({
        ...item,
        pct: sum > 0 ? Math.round((item.count / sum) * 100) : 0,
        barClass: DAMAGE_BAR_COLORS[idx % DAMAGE_BAR_COLORS.length],
      })),
    };
  }, [data]);

  const severityBreakdown = useMemo(() => {
    const byPriority = data?.tickets_by_priority ?? {};
    const p1 = byPriority.critical ?? 0;
    const p2 = byPriority.high ?? 0;
    const p3 = (byPriority.medium ?? 0) + (byPriority.low ?? 0);
    const sum = p1 + p2 + p3;
    return {
      sum,
      p1,
      p2,
      p3,
      p1Pct: sum > 0 ? Math.round((p1 / sum) * 100) : 0,
      p2Pct: sum > 0 ? Math.round((p2 / sum) * 100) : 0,
      p3Pct: sum > 0 ? Math.round((p3 / sum) * 100) : 0,
    };
  }, [data]);

  const mapMarkers: MapMarker[] = useMemo(
    () =>
      (data?.map_points ?? [])
        .filter((point) => point.location && Number.isFinite(point.location.latitude) && Number.isFinite(point.location.longitude))
        .map((point) => ({
          id: point.id,
          latitude: point.location.latitude,
          longitude: point.location.longitude,
          label: `${point.ticket_number} · ${priorityLabel(point.priority)}`,
          description: point.title,
          tone: mapMarkerTone(point.priority),
          href: `/authority/tickets/${point.id}`,
          linkLabel: "Open ticket",
        })),
    [data],
  );

  const teams: RepairTeam[] = teamsData ?? [];
  const activeTeamsCount = useMemo(() => teams.filter((team) => team.is_active).length, [teams]);

  const teamAssignments = useMemo(() => {
    const byTeam = new Map<string, TicketSummary>();
    const allTickets = [...(topQueueData?.items ?? []), ...(data?.recent_tickets ?? [])];
    for (const ticket of allTickets) {
      if (
        ticket.team?.id &&
        (ticket.status === "assigned" || ticket.status === "in_progress") &&
        !byTeam.has(ticket.team.id)
      ) {
        byTeam.set(ticket.team.id, ticket);
      }
    }
    return byTeam;
  }, [topQueueData, data]);

  const topUnassignedCritical = useMemo(
    () => priorityTickets.find((ticket) => !ticket.team && !ticket.assignee && ticket.priority === "critical") ?? priorityTickets.find((ticket) => !ticket.team && !ticket.assignee),
    [priorityTickets],
  );

  const wardLabel = user?.jurisdiction
    ? `${user.jurisdiction.name} (${user.jurisdiction.code})`
    : "All assigned wards";

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Dark-Teal Command Strip */}
      <section className="flex flex-col gap-gutter-md rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-light-primary-container px-2 py-0.5 font-mono text-mono-sm uppercase text-light-on-primary">
              OVERVIEW
            </span>
            <span className="font-label text-label-sm text-light-on-primary-container">
              {wardLabel}
              {avgResolutionDays != null ? ` · Avg fix ${avgResolutionDays}d` : ""}
              {` · ${activeHotspots} hotspot${activeHotspots === 1 ? "" : "s"}`}
            </span>
          </div>
          <h1 className="font-headline text-headline-lg text-light-on-primary">Authority dashboard</h1>
          <p className="font-body text-body-md text-light-on-primary-container">
            Ward-wide road damage exposure, SLA risk, AI verification, and crew dispatch in one sight.
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <Link
            to="/authority/map"
            className="inline-flex items-center gap-1.5 rounded-full bg-light-primary-container px-3.5 py-2 font-label text-label-lg text-light-on-primary transition-opacity hover:opacity-90"
          >
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">map</span>
            <span>GIS hotspots</span>
          </Link>
          <Link
            to="/authority/tickets"
            className="inline-flex items-center gap-1.5 rounded-full bg-warning-container px-4 py-2 font-label text-label-lg text-on-warning-container transition-opacity hover:opacity-90"
          >
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">confirmation_number</span>
            <span>Open priority queue</span>
          </Link>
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

      {/* 4-Column KPI Row */}
      <section aria-label="Ward summary metrics" className="grid grid-cols-2 gap-gutter-sm lg:grid-cols-4">
        <div className="flex items-center justify-between gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
          <div className="flex min-w-0 flex-col">
            <span className="font-label text-label-sm uppercase text-light-on-surface-variant">OPEN TICKETS</span>
            <span className="font-headline text-headline-lg tabular-nums text-light-primary">
              {loading ? "—" : activeCount}
            </span>
            <span className={`font-label text-label-sm ${criticalCount > 0 || overdueCount > 0 ? "text-light-error" : "text-light-on-surface-variant"}`}>
              {criticalCount} P1 critical · {overdueCount} overdue
            </span>
          </div>
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-light-error-container text-light-on-error-container">
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">priority_high</span>
          </span>
        </div>

        <div className="flex items-center justify-between gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
          <div className="flex min-w-0 flex-col">
            <span className="font-label text-label-sm uppercase text-light-on-surface-variant">SLA COMPLIANCE</span>
            <span className="font-headline text-headline-lg tabular-nums text-light-on-surface">
              {loading ? "—" : slaCompliancePct != null ? `${slaCompliancePct}%` : "—"}
            </span>
            <span className="font-label text-label-sm text-success">
              {completedCount} resolved{avgResolutionDays != null ? ` · ${avgResolutionDays}d avg` : ""}
            </span>
          </div>
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-success-container text-on-success-container">
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">verified</span>
          </span>
        </div>

        <div className="flex items-center justify-between gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
          <div className="flex min-w-0 flex-col">
            <span className="font-label text-label-sm uppercase text-light-on-surface-variant">PENDING TRIAGE</span>
            <span className="font-headline text-headline-lg tabular-nums text-light-tertiary-container">
              {loading ? "—" : pendingVerification}
            </span>
            <span className="font-label text-label-sm text-light-on-surface-variant">
              {pendingReports} report{pendingReports === 1 ? "" : "s"} waiting
            </span>
          </div>
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-warning-container text-on-warning-container">
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">manage_search</span>
          </span>
        </div>

        <div className="flex items-center justify-between gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
          <div className="flex min-w-0 flex-col">
            <span className="font-label text-label-sm uppercase text-light-on-surface-variant">ACTIVE CREWS</span>
            <span className="font-headline text-headline-lg tabular-nums text-light-on-surface">
              {loading ? "—" : teams.length > 0 ? `${activeTeamsCount} / ${teams.length}` : summary?.team_members ?? 0}
            </span>
            <span className="font-label text-label-sm text-light-primary">
              {inProgressCount} active · {awaitingAssignment} unassigned
            </span>
          </div>
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-light-secondary-container text-light-on-secondary-container">
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">groups</span>
          </span>
        </div>
      </section>

      {/* Responsive 2-Column Operations Workspace */}
      <section className="grid grid-cols-1 items-start gap-gutter-md lg:grid-cols-12">
        {/* Left: Priority Queue, Damage & SLA Analytics, Pipeline (7 cols) */}
        <div className="flex flex-col gap-gutter-md lg:col-span-7">
          {/* Top Priority Tickets (Top 3) */}
          <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <h2 className="font-headline text-title-md text-light-on-surface">Priority queue snapshot</h2>
                {criticalCount > 0 && (
                  <span className="rounded-full bg-light-error-container px-2 py-0.5 font-mono text-mono-sm text-light-on-error-container">
                    {criticalCount} Urgent
                  </span>
                )}
              </div>
              <Link to="/authority/tickets" className="font-label text-label-sm text-light-primary hover:underline">
                View all {totalTickets || activeCount} →
              </Link>
            </div>

            {loading ? (
              <InlineLoader />
            ) : priorityTickets.length === 0 ? (
              <div className="rounded-md border border-dashed border-light-outline-variant bg-light-surface-container-low px-4 py-6 text-center">
                <p className="font-body text-body-md text-light-on-surface-variant">No open tickets in your priority queue yet.</p>
                <Link
                  to="/authority/reports"
                  className="mt-2 inline-flex items-center rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3.5 py-1.5 font-label text-label-sm text-light-on-surface hover:bg-light-surface-container"
                >
                  Review citizen reports
                </Link>
              </div>
            ) : (
              priorityTickets.map((ticket, index) => {
                const isFirstUrgent = index === 0 && ticket.priority === "critical";
                const damageLabel = DAMAGE_TYPE_LABELS[ticket.damage_type] ?? ticket.damage_type;
                const locationLabel = ticket.road_segment?.name ?? ticket.jurisdiction?.name ?? damageLabel;
                const assigneeLabel = ticket.team?.name ?? ticket.assignee?.full_name ?? "Unassigned";
                const reportLabel = `${ticket.report_count} report${ticket.report_count === 1 ? "" : "s"}`;

                return (
                  <div
                    key={ticket.id}
                    className="flex flex-col gap-2.5 rounded-md border border-light-outline-variant bg-light-surface-container-low p-2.5 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="flex min-w-0 flex-col gap-0.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-mono text-mono-sm text-light-on-surface">{ticket.ticket_number}</span>
                        <span className={`rounded-full px-2 py-0.5 font-label text-label-sm ${priorityBadgeClasses(ticket.priority)}`}>
                          {priorityLabel(ticket.priority)}
                        </span>
                        {ticket.priority_score != null && (
                          <span className="font-mono text-mono-sm tabular-nums text-light-tertiary-container">
                            Score {ticket.priority_score.toFixed(1)}
                          </span>
                        )}
                      </div>
                      <span className="truncate font-title text-label-lg text-light-on-surface">
                        {locationLabel} · {ticket.title}
                      </span>
                      <span className={`font-label text-label-sm ${ticket.is_overdue || ticket.priority === "critical" ? "text-light-error" : "text-light-on-surface-variant"}`}>
                        {formatSlaHint(ticket)} · {assigneeLabel} · {reportLabel}
                      </span>
                    </div>

                    <Link
                      to={`/authority/tickets/${ticket.id}`}
                      className={
                        isFirstUrgent
                          ? "shrink-0 self-start rounded-full bg-light-primary px-3.5 py-1.5 font-label text-label-sm text-light-on-primary transition-opacity hover:opacity-90 sm:self-center"
                          : "shrink-0 self-start rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3.5 py-1.5 font-label text-label-sm text-light-on-surface hover:bg-light-surface-container sm:self-center"
                      }
                    >
                      {isFirstUrgent ? "Investigate" : ticket.status === "in_progress" ? "Track" : "View"}
                    </Link>
                  </div>
                );
              })
            )}
          </div>

          {/* Damage Breakdown & SLA Exposure (2-Up Analytical Grid) */}
          <div className="grid grid-cols-1 gap-gutter-md md:grid-cols-2">
            {/* Damage Type Distribution */}
            <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-headline text-title-md text-light-on-surface">Damage breakdown</h2>
                <span className="font-mono text-mono-sm text-light-on-surface-variant">{damageBreakdown.total} tickets</span>
              </div>

              {loading ? (
                <InlineLoader />
              ) : damageBreakdown.items.length === 0 ? (
                <p className="py-4 text-center font-body text-body-md text-light-on-surface-variant">No damage category data yet.</p>
              ) : (
                <div className="flex flex-col gap-2">
                  {damageBreakdown.items.map((item) => (
                    <div key={item.key} className="flex flex-col gap-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-label text-label-sm text-light-on-surface">{item.label}</span>
                        <span className="shrink-0 font-mono text-mono-sm tabular-nums text-light-on-surface">
                          {item.count} ({item.pct}%)
                        </span>
                      </div>
                      <div className="h-2 overflow-hidden rounded-full bg-light-surface-container">
                        <div className={`h-full rounded-full ${item.barClass}`} style={{ width: `${Math.max(item.pct, 4)}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* SLA & Priority Exposure */}
            <div className="flex flex-col justify-between gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="font-headline text-title-md text-light-on-surface">SLA &amp; repair exposure</h2>
                  <span className="font-mono text-mono-sm text-light-tertiary-container">{severityBreakdown.sum} total</span>
                </div>

                {/* Stacked Severity Bar */}
                <div className="flex h-3 gap-0.5 overflow-hidden rounded-full bg-light-surface-container">
                  {severityBreakdown.p1Pct > 0 && (
                    <div className="h-full bg-light-error" style={{ width: `${severityBreakdown.p1Pct}%` }} title="P1 Critical" />
                  )}
                  {severityBreakdown.p2Pct > 0 && (
                    <div className="h-full bg-warning" style={{ width: `${severityBreakdown.p2Pct}%` }} title="P2 High" />
                  )}
                  {severityBreakdown.p3Pct > 0 && (
                    <div className="h-full bg-light-primary" style={{ width: `${severityBreakdown.p3Pct}%` }} title="P3 Routine" />
                  )}
                </div>

                <div className="flex flex-col gap-1.5 pt-1">
                  <div className="flex items-center justify-between">
                    <span className="font-label text-label-sm text-light-error">P1 Critical (&lt;4h SLA)</span>
                    <span className="font-mono text-mono-sm tabular-nums text-light-on-surface">{severityBreakdown.p1} tickets</span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="font-label text-label-sm text-warning">P2 High (&lt;24h SLA)</span>
                    <span className="font-mono text-mono-sm tabular-nums text-light-on-surface">{severityBreakdown.p2} tickets</span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="font-label text-label-sm text-light-primary">P3 Routine (&lt;72h SLA)</span>
                    <span className="font-mono text-mono-sm tabular-nums text-light-on-surface">{severityBreakdown.p3} tickets</span>
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between rounded-md border border-light-outline-variant bg-light-surface-container-low px-2.5 py-2">
                <span className="font-label text-label-sm text-light-on-surface-variant">Avg resolution time</span>
                <span className="font-headline text-title-md tabular-nums text-light-primary">
                  {avgResolutionDays != null ? `${avgResolutionDays} d` : "—"}
                </span>
              </div>
            </div>
          </div>

          {/* Ward Pipeline Throughput */}
          <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-headline text-title-md text-light-on-surface">Ward pipeline throughput</h2>
              <span className="font-mono text-mono-sm text-light-on-surface-variant">
                Live · {totalTickets} total ticket{totalTickets === 1 ? "" : "s"}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <div className="flex flex-col rounded-md bg-light-surface-container-low p-2.5">
                <span className="font-label text-label-sm text-light-on-surface-variant">1. Pending</span>
                <span className="font-headline text-headline-md tabular-nums text-light-on-surface">{loading ? "—" : pendingReports}</span>
              </div>
              <div className="flex flex-col rounded-md bg-light-surface-container-low p-2.5">
                <span className="font-label text-label-sm text-light-on-surface-variant">2. To Triage</span>
                <span className="font-headline text-headline-md tabular-nums text-light-primary">{loading ? "—" : pendingVerification}</span>
              </div>
              <div className="flex flex-col rounded-md bg-light-surface-container-low p-2.5">
                <span className="font-label text-label-sm text-light-on-surface-variant">3. Active</span>
                <span className="font-headline text-headline-md tabular-nums text-light-tertiary-container">{loading ? "—" : activeCount}</span>
              </div>
              <div className="flex flex-col rounded-md bg-light-surface-container-low p-2.5">
                <span className="font-label text-label-sm text-light-on-surface-variant">4. Repaired</span>
                <span className="font-headline text-headline-md tabular-nums text-success">{loading ? "—" : completedCount}</span>
              </div>
            </div>
          </div>
        </div>

        {/* Right: Ward Map Snapshot, Crew Status & Actionable Alerts (5 cols) */}
        <div className="flex flex-col gap-gutter-md lg:col-span-5">
          {/* Ward Hotspots GIS Snapshot */}
          <div className="flex flex-col gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-headline text-title-md text-light-on-surface">
                {user?.jurisdiction ? `${user.jurisdiction.name} hotspots` : "Ward hotspots"}
              </h2>
              <Link to="/authority/map" className="font-label text-label-sm text-light-primary hover:underline">
                Full GIS map →
              </Link>
            </div>
            <div className="relative overflow-hidden rounded-md border border-light-outline-variant bg-light-surface-container-low">
              {mapMarkers.length > 0 ? (
                <MapPanel
                  markers={mapMarkers}
                  height="168px"
                  scrollWheelZoom={false}
                  className="rounded-none border-0"
                />
              ) : (
                <div className="flex h-[168px] items-center justify-center bg-light-surface-container-low text-center font-body text-body-md text-light-on-surface-variant">
                  No geocoded tickets to display yet.
                </div>
              )}
              <span className="pointer-events-none absolute bottom-2 left-2 z-[400] rounded border border-light-outline-variant bg-light-surface-container-lowest px-2 py-0.5 font-mono text-mono-sm tabular-nums text-light-on-surface">
                {activeCount} open · {activeHotspots} hotspot{activeHotspots === 1 ? "" : "s"} · {teams.length} team{teams.length === 1 ? "" : "s"}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-3 pt-0.5">
              <span className="inline-flex items-center gap-1.5 font-label text-label-sm text-light-on-surface-variant">
                <span className="h-2 w-2 rounded-full bg-light-error" />
                P1 Critical ({criticalCount})
              </span>
              <span className="inline-flex items-center gap-1.5 font-label text-label-sm text-light-on-surface-variant">
                <span className="h-2 w-2 rounded-full bg-warning" />
                Needs verify ({pendingVerification})
              </span>
              <span className="inline-flex items-center gap-1.5 font-label text-label-sm text-light-on-surface-variant">
                <span className="h-2 w-2 rounded-full bg-success" />
                In progress ({inProgressCount})
              </span>
            </div>
          </div>

          {/* Crew Dispatch Status */}
          <div className="flex flex-col gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-headline text-title-md text-light-on-surface">Crew dispatch status</h2>
              <Link to="/authority/teams" className="font-label text-label-sm text-light-primary hover:underline">
                Manage teams →
              </Link>
            </div>
            {teams.length === 0 ? (
              <div className="rounded-md border border-dashed border-light-outline-variant bg-light-surface-container-low px-3 py-4 text-center font-body text-body-md text-light-on-surface-variant">
                No repair teams configured yet.
              </div>
            ) : (
              teams.slice(0, 3).map((team) => {
                const assignedTicket = teamAssignments.get(team.id);
                const statusBadge = !team.is_active
                  ? { label: "Offline", classes: "bg-light-surface-container text-light-on-surface-variant" }
                  : assignedTicket?.status === "in_progress"
                    ? { label: "On site", classes: "bg-success-container text-on-success-container" }
                    : assignedTicket
                      ? { label: "Assigned", classes: "bg-warning-container text-on-warning-container" }
                      : { label: "Standby", classes: "bg-light-secondary-container text-light-on-secondary-container" };

                const subline = assignedTicket
                  ? `${assignedTicket.road_segment?.name ?? assignedTicket.title} · ${assignedTicket.ticket_number}`
                  : team.specializations && team.specializations.length > 0
                    ? `${team.specializations.slice(0, 2).join(", ")} · Ready to assign`
                    : `${team.lead_user?.full_name ?? "No lead assigned"} · Ready to assign`;

                return (
                  <div
                    key={team.id}
                    className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low px-2.5 py-2"
                  >
                    <div className="flex min-w-0 flex-col">
                      <span className="truncate font-title text-label-lg text-light-on-surface">{team.name}</span>
                      <span className="truncate font-label text-label-sm text-light-on-surface-variant">{subline}</span>
                    </div>
                    <span className={`shrink-0 rounded-full px-2 py-0.5 font-label text-label-sm ${statusBadge.classes}`}>
                      {statusBadge.label}
                    </span>
                  </div>
                );
              })
            )}
          </div>

          {/* Actionable Alerts */}
          <div className="flex flex-col gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
            <h2 className="font-headline text-title-md text-light-on-surface">Actionable alerts</h2>
            {topUnassignedCritical && (
              <Link
                to={`/authority/tickets/${topUnassignedCritical.id}`}
                className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2 transition-colors hover:bg-light-surface-container"
              >
                <div className="flex min-w-0 items-center gap-2">
                  <span className="material-symbols-outlined shrink-0 text-title-md text-light-error" aria-hidden="true">
                    assignment_late
                  </span>
                  <span className="truncate font-title text-label-lg text-light-on-surface">
                    Assign crew to {topUnassignedCritical.ticket_number}
                  </span>
                </div>
                <span className="material-symbols-outlined shrink-0 text-title-md text-light-on-surface-variant" aria-hidden="true">
                  chevron_right
                </span>
              </Link>
            )}

            <Link
              to="/authority/reports"
              className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2 transition-colors hover:bg-light-surface-container"
            >
              <div className="flex min-w-0 items-center gap-2">
                <span className="material-symbols-outlined shrink-0 text-title-md text-light-tertiary-container" aria-hidden="true">
                  fact_check
                </span>
                <span className="truncate font-title text-label-lg text-light-on-surface">
                  {pendingReports > 0
                    ? `Verify ${pendingReports} pending citizen report${pendingReports === 1 ? "" : "s"}`
                    : "Review citizen report inbox"}
                </span>
              </div>
              <span className="material-symbols-outlined shrink-0 text-title-md text-light-on-surface-variant" aria-hidden="true">
                chevron_right
              </span>
            </Link>

            {overdueCount > 0 && (
              <Link
                to="/authority/tickets"
                className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2 transition-colors hover:bg-light-surface-container"
              >
                <div className="flex min-w-0 items-center gap-2">
                  <span className="material-symbols-outlined shrink-0 text-title-md text-light-error" aria-hidden="true">
                    schedule
                  </span>
                  <span className="truncate font-title text-label-lg text-light-on-surface">
                    Resolve {overdueCount} overdue SLA ticket{overdueCount === 1 ? "" : "s"}
                  </span>
                </div>
                <span className="material-symbols-outlined shrink-0 text-title-md text-light-on-surface-variant" aria-hidden="true">
                  chevron_right
                </span>
              </Link>
            )}

            {unreadAlerts > 0 && (
              <Link
                to="/authority/notifications"
                className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2 transition-colors hover:bg-light-surface-container"
              >
                <div className="flex min-w-0 items-center gap-2">
                  <span className="material-symbols-outlined shrink-0 text-title-md text-light-primary" aria-hidden="true">
                    notifications_active
                  </span>
                  <span className="truncate font-title text-label-lg text-light-on-surface">
                    {unreadAlerts} unread notification{unreadAlerts === 1 ? "" : "s"}
                  </span>
                </div>
                <span className="material-symbols-outlined shrink-0 text-title-md text-light-on-surface-variant" aria-hidden="true">
                  chevron_right
                </span>
              </Link>
            )}

            {liveEvents.length > 0 && (
              <div className="mt-1 border-t border-light-outline-variant/60 pt-2">
                <p className="mb-1.5 font-label text-label-sm uppercase text-light-on-surface-variant">Latest live update</p>
                <div className="flex items-start justify-between gap-2 rounded-md bg-light-surface-container-low px-2.5 py-2">
                  <div className="min-w-0">
                    <p className="font-mono text-mono-sm text-light-primary">{realtimeEventLabel(liveEvents[0].type)}</p>
                    <p className="truncate font-title text-label-lg text-light-on-surface">{liveEvents[0].title}</p>
                    <p className="font-label text-label-sm text-light-on-surface-variant">
                      {formatDateTime(liveEvents[0].created_at)}
                    </p>
                  </div>
                  {liveEvents[0].ticket_id && (
                    <Link
                      to={`/authority/tickets/${liveEvents[0].ticket_id}`}
                      className="shrink-0 font-label text-label-sm text-light-primary hover:underline"
                    >
                      Open
                    </Link>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
