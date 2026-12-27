import { useMemo } from "react";
import { Link } from "react-router-dom";
import { HistoryIcon, InboxIcon, MapPinIcon, TicketIcon, UsersIcon } from "../../components/Icons";
import { RoleBadge } from "../../components/DomainBadges";
import { StatusBarChart, type ChartDatum } from "../../components/StatusBarChart";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { PageHeader, StatCard } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { TBody, TD, TH, THead, TR, Table } from "../../components/ui/Table";
import { useApi } from "../../hooks/useApi";
import { dashboardService } from "../../services/dashboard.service";
import { REPORT_STATUS_LABELS, ROLE_LABELS, TICKET_STATUS_LABELS } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";
import type { ReportStatus, TicketStatus, UserRole, UserSummary } from "../../types";

const STATUS_COLORS: Record<TicketStatus, string> = {
  open: "#0284c7",
  triaged: "#d97706",
  assigned: "#2a4f85",
  in_progress: "#b45309",
  resolved: "#059669",
  closed: "#64748b",
  rejected: "#dc2626",
};

const ROLE_COLORS: Record<UserRole, string> = {
  citizen: "#64748b",
  authority: "#0284c7",
  admin: "#2a4f85",
};

export function AdminDashboard() {
  const { data, loading, error, reload } = useApi(() => dashboardService.admin(), []);
  const summary = data?.summary;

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

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Administration"
        title="Platform overview"
        description="Users, reporting activity, ticket pipeline and recent administrative actions."
        actions={
          <Link to="/admin/users" className="text-sm font-medium text-brand-700 hover:text-brand-800">
            Manage users
          </Link>
        }
      />

      {error && (
        <Alert tone="error">
          {error}{" "}
          <button type="button" onClick={reload} className="font-semibold underline">
            Try again
          </button>
        </Alert>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <StatCard label="Users" value={summary?.total_users ?? 0} loading={loading} icon={<UsersIcon className="h-5 w-5" />} />
        <StatCard label="Citizen reports" value={summary?.total_reports ?? 0} loading={loading} icon={<InboxIcon className="h-5 w-5" />} />
        <StatCard label="Maintenance tickets" value={summary?.total_tickets ?? 0} loading={loading} icon={<TicketIcon className="h-5 w-5" />} />
        <StatCard label="Jurisdictions" value={summary?.total_jurisdictions ?? 0} loading={loading} icon={<MapPinIcon className="h-5 w-5" />} />
        <StatCard label="Road segments" value={summary?.total_road_segments ?? 0} loading={loading} icon={<MapPinIcon className="h-5 w-5" />} />
        <StatCard label="Active hotspots" value={summary?.active_hotspots ?? 0} loading={loading} icon={<MapPinIcon className="h-5 w-5" />} />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Tickets by status" description="Across all jurisdictions." />
          <CardBody>{loading ? <InlineLoader /> : <StatusBarChart data={ticketChart} />}</CardBody>
        </Card>
        <Card>
          <CardHeader title="Users by role" description="Active and inactive accounts that are not deleted." />
          <CardBody>{loading ? <InlineLoader /> : <StatusBarChart data={roleChart} />}</CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="Reports by status" description="Citizen intake across the platform." />
        <CardBody>
          {loading ? (
            <InlineLoader />
          ) : (
            <div className="flex flex-wrap gap-2">
              {(Object.keys(REPORT_STATUS_LABELS) as ReportStatus[]).map((status) => (
                <Badge key={status} tone="neutral">
                  {REPORT_STATUS_LABELS[status]}: {data?.reports_by_status?.[status] ?? 0}
                </Badge>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Recent administrative activity"
          description="The latest entries from the audit log."
          action={
            <Link to="/admin/audit-logs" className="text-sm font-medium text-brand-700 hover:text-brand-800">
              Full audit log
            </Link>
          }
        />
        <CardBody>
          {loading ? (
            <InlineLoader />
          ) : !data || data.recent_audit.length === 0 ? (
            <p className="text-sm text-slate-500">No audit entries yet.</p>
          ) : (
            <Table className="shadow-none">
              <THead>
                <TR>
                  <TH>Time</TH>
                  <TH>Actor</TH>
                  <TH>Action</TH>
                  <TH>Entity</TH>
                </TR>
              </THead>
              <TBody>
                {data.recent_audit.map((entry) => (
                  <TR key={entry.id}>
                    <TD className="whitespace-nowrap text-xs text-slate-500">{formatDateTime(entry.created_at)}</TD>
                    <TD className="whitespace-nowrap">
                      {entry.actor ? (
                        <span className="inline-flex items-center gap-2">
                          <span className="text-sm">{entry.actor.full_name}</span>
                          <RoleBadge role={entry.actor.role as UserRole} />
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 text-sm text-slate-500">
                          <HistoryIcon className="h-4 w-4" /> System
                        </span>
                      )}
                    </TD>
                    <TD className="whitespace-nowrap font-mono text-xs">{entry.action}</TD>
                    <TD className="whitespace-nowrap text-xs text-slate-500">
                      {entry.entity_type ?? "—"}
                      {entry.entity_id ? ` · ${entry.entity_id.slice(0, 8)}…` : ""}
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

export type { UserSummary };
