import { useMemo } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  BellIcon,
  InboxIcon,
  MapIcon,
  TicketIcon,
  UsersIcon,
  WarningIcon,
} from "../../components/Icons";
import { PriorityBadge, TicketStatusBadge } from "../../components/DomainBadges";
import { MapPanel, type MapMarker } from "../../components/MapPanel";
import { StatusBarChart, type ChartDatum } from "../../components/StatusBarChart";
import { Alert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { EmptyState, PageHeader, StatCard } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { TBody, TD, TH, THead, TR, Table } from "../../components/ui/Table";
import { useApi } from "../../hooks/useApi";
import { dashboardService } from "../../services/dashboard.service";
import { TICKET_STATUS_LABELS, PRIORITY_LABELS } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";
import type { TicketPriority, TicketStatus } from "../../types";

const STATUS_COLORS: Record<TicketStatus, string> = {
  open: "#0284c7",
  triaged: "#d97706",
  assigned: "#2a4f85",
  in_progress: "#b45309",
  resolved: "#059669",
  closed: "#64748b",
  rejected: "#dc2626",
};

const PRIORITY_COLORS: Record<TicketPriority, string> = {
  low: "#94a3b8",
  medium: "#0284c7",
  high: "#d97706",
  critical: "#dc2626",
};

export function AuthorityDashboard() {
  const navigate = useNavigate();
  const { data, loading, error, reload } = useApi(() => dashboardService.authority(), []);
  const summary = data?.summary;

  const statusChart: ChartDatum[] = useMemo(
    () =>
      (Object.keys(TICKET_STATUS_LABELS) as TicketStatus[])
        .filter((status) => (data?.tickets_by_status?.[status] ?? 0) > 0 || ["open", "triaged", "assigned", "in_progress", "resolved"].includes(status))
        .map((status) => ({
          name: TICKET_STATUS_LABELS[status],
          value: data?.tickets_by_status?.[status] ?? 0,
          color: STATUS_COLORS[status],
        })),
    [data],
  );

  const priorityChart: ChartDatum[] = useMemo(
    () =>
      (Object.keys(PRIORITY_LABELS) as TicketPriority[]).map((priority) => ({
        name: PRIORITY_LABELS[priority],
        value: data?.tickets_by_priority?.[priority] ?? 0,
        color: PRIORITY_COLORS[priority],
      })),
    [data],
  );

  const markers: MapMarker[] = useMemo(
    () =>
      (data?.map_points ?? []).map((point) => ({
        id: point.id,
        latitude: point.location.latitude,
        longitude: point.location.longitude,
        label: `${point.ticket_number} · ${point.title}`,
        description: `${TICKET_STATUS_LABELS[point.status]} · ${PRIORITY_LABELS[point.priority]} priority${
          point.priority_score != null ? ` · score ${point.priority_score}` : ""
        }`,
        tone:
          point.priority === "critical"
            ? "danger"
            : point.priority === "high"
              ? "warning"
              : point.status === "resolved" || point.status === "closed"
                ? "success"
                : "brand",
        href: `/authority/tickets/${point.id}`,
      })),
    [data],
  );

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Authority workspace"
        title="Jurisdiction overview"
        description="Tickets, reports and hotspots inside your jurisdiction."
        actions={
          <Link to="/authority/tickets">
            <Button>
              <TicketIcon className="h-4 w-4" />
              Open ticket queue
            </Button>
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

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Open tickets" value={summary?.open_tickets ?? 0} hint={`${summary?.total_tickets ?? 0} tickets in total`} loading={loading} icon={<TicketIcon className="h-5 w-5" />} />
        <StatCard label="Critical priority" value={summary?.critical_tickets ?? 0} hint="Needs attention first" loading={loading} icon={<WarningIcon className="h-5 w-5" />} />
        <StatCard label="Reports to review" value={summary?.pending_reports ?? 0} hint="Submitted or under review" loading={loading} icon={<InboxIcon className="h-5 w-5" />} />
        <StatCard label="Resolved" value={summary?.resolved_tickets ?? 0} hint={`${summary?.active_hotspots ?? 0} active hotspots`} loading={loading} icon={<MapIcon className="h-5 w-5" />} />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Tickets by status" description="Current workload in your jurisdiction." />
          <CardBody>
            {loading ? <InlineLoader /> : <StatusBarChart data={statusChart} />}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Tickets by priority" description="Derived from the active scoring model, or set manually." />
          <CardBody>
            {loading ? <InlineLoader /> : <StatusBarChart data={priorityChart} />}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Ticket map"
          description={`${markers.length} located ticket${markers.length === 1 ? "" : "s"}. Map points are ranked by priority score.`}
          action={
            <Link to="/authority/map" className="text-sm font-medium text-brand-700 hover:text-brand-800">
              Full map
            </Link>
          }
        />
        <CardBody>
          {loading ? (
            <InlineLoader />
          ) : markers.length === 0 ? (
            <EmptyState
              icon={<MapIcon className="h-5 w-5" />}
              title="No ticket locations yet"
              description="Tickets with a location appear on the map."
            />
          ) : (
            <MapPanel markers={markers} height="380px" />
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Recent tickets"
          description="Newest tickets in your jurisdiction."
          action={
            <Link to="/authority/tickets" className="text-sm font-medium text-brand-700 hover:text-brand-800">
              View all
            </Link>
          }
        />
        <CardBody>
          {loading ? (
            <InlineLoader />
          ) : !data || data.recent_tickets.length === 0 ? (
            <EmptyState
              icon={<TicketIcon className="h-5 w-5" />}
              title="No tickets yet"
              description="Create a ticket from a citizen report to start tracking repair work."
              action={
                <Link to="/authority/reports">
                  <Button size="sm" variant="secondary">
                    Review citizen reports
                  </Button>
                </Link>
              }
            />
          ) : (
            <Table className="shadow-none">
              <THead>
                <TR>
                  <TH>Ticket</TH>
                  <TH>Title</TH>
                  <TH>Priority</TH>
                  <TH>Status</TH>
                  <TH>Assignee</TH>
                  <TH>Created</TH>
                </TR>
              </THead>
              <TBody>
                {data.recent_tickets.map((ticket) => (
                  <TR key={ticket.id} onClick={() => navigate(`/authority/tickets/${ticket.id}`)}>
                    <TD className="whitespace-nowrap font-semibold text-slate-900">{ticket.ticket_number}</TD>
                    <TD className="max-w-[260px] truncate">{ticket.title}</TD>
                    <TD>
                      <PriorityBadge priority={ticket.priority} />
                    </TD>
                    <TD>
                      <TicketStatusBadge status={ticket.status} />
                    </TD>
                    <TD className="whitespace-nowrap">{ticket.assignee ? ticket.assignee.full_name : "Unassigned"}</TD>
                    <TD className="whitespace-nowrap text-xs text-slate-500">{formatDateTime(ticket.created_at)}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </CardBody>
      </Card>

      <div className="flex flex-wrap items-center gap-4 text-xs text-slate-500">
        <span className="inline-flex items-center gap-1.5">
          <UsersIcon className="h-4 w-4" /> {summary?.team_members ?? 0} team members in your jurisdiction
        </span>
        <span className="inline-flex items-center gap-1.5">
          <BellIcon className="h-4 w-4" /> {summary?.unread_notifications ?? 0} unread notifications
        </span>
      </div>
    </div>
  );
}
