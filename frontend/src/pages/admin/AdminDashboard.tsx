import { useMemo } from "react";
import { Link } from "react-router-dom";
import { RoleBadge } from "../../components/DomainBadges";
import { StatusBarChart, type ChartDatum } from "../../components/StatusBarChart";
import { Alert } from "../../components/ui/Alert";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { dashboardService } from "../../services/dashboard.service";
import { REPORT_STATUS_LABELS, ROLE_LABELS, TICKET_STATUS_LABELS } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";
import type { ReportStatus, TicketStatus, UserRole, UserSummary } from "../../types";

const STATUS_COLORS: Record<TicketStatus, string> = {
  open: "#1b6578",
  triaged: "#0F4C5C",
  assigned: "#4E6168",
  in_progress: "#d97706",
  repair_submitted: "#2563eb",
  under_verification: "#7c3aed",
  approved: "#15803d",
  reopened: "#b91c1c",
  resolved: "#166534",
  closed: "#64748b",
  rejected: "#BA1A1A",
};

const ROLE_COLORS: Record<UserRole, string> = {
  citizen: "#4E6168",
  authority: "#0F4C5C",
  admin: "#003441",
};

export function AdminDashboard() {
  const { data, loading, error, reload } = useApi(() => dashboardService.admin(), []);
  const summary = data?.summary;
  const health = data?.system_health;

  const ticketChart: ChartDatum[] = useMemo(
    () =>
      (Object.keys(TICKET_STATUS_LABELS) as TicketStatus[]).map((status) => ({
        name: TICKET_STATUS_LABELS[status],
        value: data?.tickets_by_status?.[status] ?? 0,
        color: STATUS_COLORS[status],
      })),
    [data],
  );

  const roleChart: ChartDatum[] = useMemo(
    () =>
      (Object.keys(ROLE_LABELS) as UserRole[]).map((role) => ({
        name: ROLE_LABELS[role],
        value: data?.users_by_role?.[role] ?? 0,
        color: ROLE_COLORS[role],
      })),
    [data],
  );

  const healthOk = (summary?.system_health_status ?? health?.status) !== "degraded";
  const failedJobs = summary?.failed_inference_jobs ?? health?.jobs_failed ?? 0;

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Dark-Teal Command Strip */}
      <section className="flex flex-col gap-gutter-md rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-light-primary-container px-2 py-0.5 font-mono text-mono-sm uppercase text-light-on-primary">
              ADMINISTRATION
            </span>
            <span className="font-label text-label-sm text-light-on-primary-container">
              Scoring v{summary?.current_scoring_version ?? "—"} ·{" "}
              {summary?.active_jurisdictions ?? summary?.total_jurisdictions ?? 0} active ward
              {(summary?.active_jurisdictions ?? summary?.total_jurisdictions ?? 0) === 1 ? "" : "s"} ·{" "}
              {healthOk ? "Pipeline healthy" : "Pipeline degraded"}
            </span>
          </div>
          <h1 className="font-headline text-headline-lg text-light-on-primary">Platform governance</h1>
          <p className="font-body text-body-md text-light-on-primary-container">
            Users, jurisdictions, scoring configuration, model health, and platform audit logs in one view.
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <Link
            to="/admin/monitoring"
            className="inline-flex items-center gap-1.5 rounded-full bg-light-primary-container px-3.5 py-2 font-label text-label-lg text-light-on-primary transition-opacity hover:opacity-90"
          >
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">monitoring</span>
            <span>Model health</span>
          </Link>
          <Link
            to="/admin/scoring"
            className="inline-flex items-center gap-1.5 rounded-full bg-warning-container px-4 py-2 font-label text-label-lg text-on-warning-container transition-opacity hover:opacity-90"
          >
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">tune</span>
            <span>Scoring model</span>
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

      {/* Primary KPI Grid (All 9 Required Metrics) */}
      <section aria-label="Platform metrics" className="grid grid-cols-2 gap-gutter-sm lg:grid-cols-3 xl:grid-cols-5">
        <div className="flex items-center justify-between gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
          <div className="flex min-w-0 flex-col">
            <span className="font-label text-label-sm uppercase text-light-on-surface-variant">CITIZENS</span>
            <span className="font-headline text-headline-lg tabular-nums text-light-primary">
              {loading ? "—" : summary?.total_citizens ?? data?.users_by_role?.citizen ?? 0}
            </span>
            <span className="font-label text-label-sm text-light-on-surface-variant">
              {summary?.total_users ?? 0} total users
            </span>
          </div>
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-light-secondary-container text-light-on-secondary-container">
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">person</span>
          </span>
        </div>

        <div className="flex items-center justify-between gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
          <div className="flex min-w-0 flex-col">
            <span className="font-label text-label-sm uppercase text-light-on-surface-variant">AUTHORITIES</span>
            <span className="font-headline text-headline-lg tabular-nums text-light-on-surface">
              {loading ? "—" : summary?.total_authority_users ?? data?.users_by_role?.authority ?? 0}
            </span>
            <span className="font-label text-label-sm text-light-primary">
              {summary?.total_admins ?? data?.users_by_role?.admin ?? 0} admin{(summary?.total_admins ?? 0) === 1 ? "" : "s"}
            </span>
          </div>
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-light-secondary-container text-light-on-secondary-container">
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">badge</span>
          </span>
        </div>

        <div className="flex items-center justify-between gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
          <div className="flex min-w-0 flex-col">
            <span className="font-label text-label-sm uppercase text-light-on-surface-variant">ACTIVE WARDS</span>
            <span className="font-headline text-headline-lg tabular-nums text-light-on-surface">
              {loading ? "—" : summary?.active_jurisdictions ?? summary?.total_jurisdictions ?? 0}
            </span>
            <span className="font-label text-label-sm text-light-on-surface-variant">
              {summary?.total_road_segments ?? 0} road segments
            </span>
          </div>
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-success-container text-on-success-container">
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">map</span>
          </span>
        </div>

        <div className="flex items-center justify-between gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
          <div className="flex min-w-0 flex-col">
            <span className="font-label text-label-sm uppercase text-light-on-surface-variant">REPORTS / TICKETS</span>
            <span className="font-headline text-headline-lg tabular-nums text-light-on-surface">
              {loading ? "—" : `${summary?.total_reports ?? 0} / ${summary?.total_tickets ?? 0}`}
            </span>
            <span className="font-label text-label-sm text-light-tertiary-container">
              {summary?.active_hotspots ?? 0} open hotspot{(summary?.active_hotspots ?? 0) === 1 ? "" : "s"}
            </span>
          </div>
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-warning-container text-on-warning-container">
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">confirmation_number</span>
          </span>
        </div>

        <div className="col-span-2 flex items-center justify-between gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm lg:col-span-1">
          <div className="flex min-w-0 flex-col">
            <span className="font-label text-label-sm uppercase text-light-on-surface-variant">SYSTEM HEALTH</span>
            <span className={`font-headline text-headline-lg tabular-nums ${healthOk ? "text-success" : "text-light-error"}`}>
              {loading ? "—" : healthOk ? "Healthy" : "Degraded"}
            </span>
            <span className={`font-label text-label-sm ${failedJobs > 0 ? "text-light-error" : "text-light-on-surface-variant"}`}>
              {failedJobs} failed job{failedJobs === 1 ? "" : "s"} · v{summary?.current_scoring_version ?? "—"}
            </span>
          </div>
          <span
            className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${
              healthOk ? "bg-success-container text-on-success-container" : "bg-light-error-container text-light-on-error-container"
            }`}
          >
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">
              {healthOk ? "verified" : "error"}
            </span>
          </span>
        </div>
      </section>

      {/* Secondary Status Strip */}
      <section className="grid grid-cols-1 gap-gutter-md lg:grid-cols-12">
        <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm lg:col-span-6">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-headline text-title-md text-light-on-surface">Tickets by status</h2>
            <span className="font-mono text-mono-sm text-light-on-surface-variant">All jurisdictions</span>
          </div>
          {loading ? <InlineLoader /> : <StatusBarChart data={ticketChart} />}
        </div>

        <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm lg:col-span-6">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-headline text-title-md text-light-on-surface">Users by role</h2>
            <Link to="/admin/users" className="font-label text-label-sm text-light-primary hover:underline">
              Manage accounts →
            </Link>
          </div>
          {loading ? <InlineLoader /> : <StatusBarChart data={roleChart} />}
        </div>
      </section>

      {/* Report Intake + Quick Governance Actions */}
      <section className="grid grid-cols-1 gap-gutter-md lg:grid-cols-12">
        <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm lg:col-span-7">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-headline text-title-md text-light-on-surface">Reports by status</h2>
            <span className="font-mono text-mono-sm text-light-on-surface-variant">
              {summary?.total_reports ?? 0} total
            </span>
          </div>
          {loading ? (
            <InlineLoader />
          ) : (
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {(Object.keys(REPORT_STATUS_LABELS) as ReportStatus[]).map((status) => (
                <div key={status} className="flex flex-col rounded-md bg-light-surface-container-low p-2.5">
                  <span className="font-label text-label-sm text-light-on-surface-variant">
                    {REPORT_STATUS_LABELS[status]}
                  </span>
                  <span className="font-headline text-headline-md tabular-nums text-light-on-surface">
                    {data?.reports_by_status?.[status] ?? 0}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="flex flex-col gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm lg:col-span-5">
          <h2 className="font-headline text-title-md text-light-on-surface">Quick governance actions</h2>
          <Link
            to="/admin/scoring"
            className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2 hover:bg-light-surface-container"
          >
            <div className="flex items-center gap-2">
              <span className="material-symbols-outlined text-title-md text-light-primary" aria-hidden="true">tune</span>
              <span className="font-title text-label-lg text-light-on-surface">
                Configure scoring (active: v{summary?.current_scoring_version ?? "—"})
              </span>
            </div>
            <span className="material-symbols-outlined text-title-md text-light-on-surface-variant" aria-hidden="true">
              chevron_right
            </span>
          </Link>
          <Link
            to="/admin/users"
            className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2 hover:bg-light-surface-container"
          >
            <div className="flex items-center gap-2">
              <span className="material-symbols-outlined text-title-md text-light-primary" aria-hidden="true">groups</span>
              <span className="font-title text-label-lg text-light-on-surface">
                Manage users, roles &amp; repair teams
              </span>
            </div>
            <span className="material-symbols-outlined text-title-md text-light-on-surface-variant" aria-hidden="true">
              chevron_right
            </span>
          </Link>
          <Link
            to="/admin/jurisdictions"
            className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2 hover:bg-light-surface-container"
          >
            <div className="flex items-center gap-2">
              <span className="material-symbols-outlined text-title-md text-light-primary" aria-hidden="true">location_city</span>
              <span className="font-title text-label-lg text-light-on-surface">
                Manage wards, boundaries &amp; roads
              </span>
            </div>
            <span className="material-symbols-outlined text-title-md text-light-on-surface-variant" aria-hidden="true">
              chevron_right
            </span>
          </Link>
          <Link
            to="/admin/monitoring"
            className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2 hover:bg-light-surface-container"
          >
            <div className="flex items-center gap-2">
              <span className="material-symbols-outlined text-title-md text-light-tertiary-container" aria-hidden="true">monitoring</span>
              <span className="font-title text-label-lg text-light-on-surface">
                Inspect model latency &amp; failed jobs
              </span>
            </div>
            <span className="material-symbols-outlined text-title-md text-light-on-surface-variant" aria-hidden="true">
              chevron_right
            </span>
          </Link>
        </div>
      </section>

      {/* Recent Administrative Activity */}
      <section className="flex flex-col overflow-hidden rounded-lg border border-light-outline-variant bg-light-surface-container-lowest shadow-sm">
        <div className="flex items-center justify-between gap-2 border-b border-light-outline-variant px-gutter-md py-3">
          <div>
            <h2 className="font-headline text-title-md text-light-on-surface">Recent administrative activity</h2>
            <p className="font-label text-label-sm text-light-on-surface-variant">Latest entries from the immutable audit log.</p>
          </div>
          <Link to="/admin/audit-logs" className="font-label text-label-sm text-light-primary hover:underline">
            Full audit log →
          </Link>
        </div>
        {loading ? (
          <div className="p-6">
            <InlineLoader />
          </div>
        ) : !data || data.recent_audit.length === 0 ? (
          <p className="p-6 text-center font-body text-body-md text-light-on-surface-variant">No audit entries yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-light-outline-variant bg-light-surface-container-low">
                  <th className="px-3 py-2 font-label text-label-sm uppercase text-light-on-surface-variant">Time</th>
                  <th className="px-3 py-2 font-label text-label-sm uppercase text-light-on-surface-variant">Actor</th>
                  <th className="px-3 py-2 font-label text-label-sm uppercase text-light-on-surface-variant">Action</th>
                  <th className="px-3 py-2 font-label text-label-sm uppercase text-light-on-surface-variant">Entity</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-light-outline-variant">
                {data.recent_audit.map((entry) => (
                  <tr key={entry.id} className="hover:bg-light-surface-container-low">
                    <td className="whitespace-nowrap px-3 py-2.5 font-mono text-mono-sm text-light-on-surface-variant">
                      {formatDateTime(entry.created_at)}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5">
                      {entry.actor ? (
                        <span className="inline-flex items-center gap-2">
                          <span className="font-title text-label-lg text-light-on-surface">{entry.actor.full_name}</span>
                          <RoleBadge role={entry.actor.role as UserRole} />
                        </span>
                      ) : (
                        <span className="font-body text-body-md text-light-on-surface-variant">System</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 font-mono text-mono-sm text-light-primary">
                      {entry.action}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 font-mono text-mono-sm text-light-on-surface-variant">
                      {entry.entity_type ?? "—"}
                      {entry.entity_id ? ` · ${entry.entity_id.slice(0, 8)}…` : ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

export type { UserSummary };
