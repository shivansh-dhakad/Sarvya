import { Link } from "react-router-dom";
import { ClipboardIcon, PlusIcon, TicketIcon, WarningIcon, BellIcon } from "../../components/Icons";
import { ReportStatusBadge } from "../../components/DomainBadges";
import { Alert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { EmptyState, StatCard } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { dashboardService } from "../../services/dashboard.service";
import { DAMAGE_TYPE_LABELS } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";

export function CitizenDashboard() {
  const { user } = useAuth();
  const { data, loading, error, reload } = useApi(() => dashboardService.citizen(), []);

  const summary = data?.summary;
  const resolvedCount = summary?.by_status?.resolved ?? 0;
  const firstName = user?.full_name.split(" ")[0] ?? "there";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.12em] text-brand-700">Citizen portal</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">Hello, {firstName}</h1>
          <p className="mt-1 text-sm text-slate-500">See what you reported and how it is being handled.</p>
        </div>
        <Link to="/citizen/report" className="inline-flex">
          <Button size="md" className="shadow-panel">
            <PlusIcon className="h-4 w-4" />
            Report damage
          </Button>
        </Link>
      </div>

      {error && (
        <Alert tone="error">
          {error}{" "}
          <button type="button" onClick={reload} className="font-semibold underline">
            Try again
          </button>
        </Alert>
      )}

      <div className="grid grid-cols-2 gap-3 sm:gap-4">
        <StatCard label="My reports" value={summary?.total_reports ?? 0} loading={loading} icon={<ClipboardIcon className="h-5 w-5" />} />
        <StatCard label="Linked to a ticket" value={summary?.linked_tickets ?? 0} loading={loading} icon={<TicketIcon className="h-5 w-5" />} />
        <StatCard label="Resolved" value={resolvedCount} loading={loading} icon={<WarningIcon className="h-5 w-5" />} />
        <StatCard label="Unread alerts" value={summary?.unread_notifications ?? 0} loading={loading} icon={<BellIcon className="h-5 w-5" />} />
      </div>

      <Card>
        <CardHeader
          title="Recent reports"
          description="Your latest submissions and their current status."
          action={
            <Link to="/citizen/reports" className="text-sm font-medium text-brand-700 hover:text-brand-800">
              View all
            </Link>
          }
        />
        <CardBody>
          {loading ? (
            <InlineLoader label="Loading your reports…" />
          ) : !data || data.recent_reports.length === 0 ? (
            <EmptyState
              icon={<ClipboardIcon className="h-5 w-5" />}
              title="No reports yet"
              description="Spot a pothole or a crack? Report it with a photo and a location."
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
            <ul className="divide-y divide-slate-100">
              {data.recent_reports.map((report) => (
                <li key={report.id}>
                  <Link to={`/citizen/reports/${report.id}`} className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold text-slate-900">{report.reference_code}</span>
                        <ReportStatusBadge status={report.status} />
                      </div>
                      <p className="mt-1 line-clamp-2 text-sm text-slate-600">{report.description}</p>
                      <p className="mt-1 text-xs text-slate-500">
                        {DAMAGE_TYPE_LABELS[report.damage_type]} · {formatDateTime(report.submitted_at)}
                        {report.ticket ? ` · Ticket ${report.ticket.ticket_number}` : ""}
                      </p>
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
