import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  CameraIcon,
  CheckCircleIcon,
  ChevronRightIcon,
  ClipboardIcon,
  HistoryIcon,
  MapPinIcon,
  ShieldIcon,
  TicketIcon,
} from "../../components/Icons";
import { MapPanel, type MapMarker } from "../../components/MapPanel";
import { ReportStatusBadge } from "../../components/DomainBadges";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { EmptyState, StatCard } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { useTranslation } from "../../i18n/I18nContext";
import { resolveMediaUrl } from "../../services/api";
import { dashboardService } from "../../services/dashboard.service";
import { clearPendingDraft, loadPendingDraft, type PendingReportDraft } from "../../utils/draftStore";
import { formatDateTime } from "../../utils/format";

export function CitizenDashboard() {
  const { user } = useAuth();
  const { dict, format } = useTranslation();
  const { data, loading, error, reload } = useApi(() => dashboardService.citizen(), []);
  const [draft, setDraft] = useState<PendingReportDraft | null>(null);

  useEffect(() => {
    void loadPendingDraft().then(setDraft);
  }, []);

  const summary = data?.summary;
  const firstName = user?.full_name.split(" ")[0] ?? "there";

  const mapMarkers: MapMarker[] = (data?.map_reports ?? []).map((item) => ({
    id: item.id,
    latitude: item.location.latitude,
    longitude: item.location.longitude,
    label: item.reference_code,
    description: `${dict.status.damage[item.damage_type] ?? item.damage_type} · ${dict.status.report[item.status] ?? item.status}`,
    tone:
      item.status === "resolved"
        ? "success"
        : item.status === "linked_to_ticket"
          ? "brand"
          : item.status === "under_review"
            ? "warning"
            : "neutral",
    href: item.ticket_id ? `/citizen/tickets/${item.ticket_id}` : `/citizen/reports/${item.id}`,
  }));

  const handleDiscardDraft = async () => {
    await clearPendingDraft();
    setDraft(null);
  };

  return (
    <div className="space-y-6">
      {/* Welcome & primary action */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-card sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.12em] text-brand-700">
              {dict.dashboard.eyebrow}
            </p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">
              {format(dict.dashboard.greeting, { name: firstName })}
            </h1>
            <p className="mt-1 max-w-xl text-sm text-slate-600">{dict.dashboard.subtitle}</p>
          </div>
          <Link to="/citizen/report" className="shrink-0">
            <Button size="lg" fullWidth className="min-h-[48px] px-6 sm:w-auto">
              <CameraIcon className="h-5 w-5" />
              {dict.dashboard.reportCta}
            </Button>
          </Link>
        </div>
      </section>

      {/* Pending interrupted submission banner */}
      {draft && (
        <Alert tone="warning">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="font-semibold text-slate-900">{dict.dashboard.pendingDraftTitle}</p>
              <p className="mt-0.5 text-sm text-slate-700">{dict.dashboard.pendingDraftBody}</p>
            </div>
            <div className="flex shrink-0 gap-2">
              <Link to="/citizen/report">
                <Button size="sm">{dict.dashboard.pendingDraftRetry}</Button>
              </Link>
              <Button size="sm" variant="secondary" onClick={handleDiscardDraft}>
                {dict.dashboard.pendingDraftDiscard}
              </Button>
            </div>
          </div>
        </Alert>
      )}

      {error && (
        <Alert tone="error">
          {error}{" "}
          <button type="button" onClick={reload} className="font-semibold underline">
            {dict.common.tryAgain}
          </button>
        </Alert>
      )}

      {/* 4 required KPI cards */}
      <section className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4" aria-label="Report summary">
        <StatCard
          label={dict.dashboard.statTotal}
          value={summary?.total_reports ?? 0}
          loading={loading}
          icon={<ClipboardIcon className="h-5 w-5" />}
        />
        <StatCard
          label={dict.dashboard.statReview}
          value={summary?.under_review_reports ?? 0}
          loading={loading}
          icon={<HistoryIcon className="h-5 w-5" />}
        />
        <StatCard
          label={dict.dashboard.statActive}
          value={summary?.active_tickets ?? 0}
          loading={loading}
          icon={<TicketIcon className="h-5 w-5" />}
        />
        <StatCard
          label={dict.dashboard.statResolved}
          value={summary?.resolved_reports ?? 0}
          loading={loading}
          icon={<CheckCircleIcon className="h-5 w-5" />}
        />
      </section>

      <div className="grid gap-6 lg:grid-cols-5">
        {/* Recent activity */}
        <Card className="lg:col-span-3">
          <CardHeader
            title={dict.dashboard.recentTitle}
            description={dict.dashboard.recentDescription}
            action={
              <Link to="/citizen/reports" className="text-sm font-medium text-brand-700 hover:text-brand-800">
                {dict.common.viewAll}
              </Link>
            }
          />
          <CardBody>
            {loading ? (
              <InlineLoader label={dict.common.loading} />
            ) : !data || data.recent_reports.length === 0 ? (
              <EmptyState
                icon={<ClipboardIcon className="h-5 w-5" />}
                title={dict.dashboard.noReportsTitle}
                description={dict.dashboard.noReportsBody}
                action={
                  <Link to="/citizen/report">
                    <Button size="md">
                      <CameraIcon className="h-4 w-4" />
                      {dict.dashboard.reportCta}
                    </Button>
                  </Link>
                }
              />
            ) : (
              <ul className="divide-y divide-slate-100">
                {data.recent_reports.map((report) => {
                  const thumb = report.thumbnail_url ?? report.images[0]?.redacted_url ?? report.images[0]?.url;
                  return (
                    <li key={report.id} className="py-3 first:pt-0 last:pb-0">
                      <div className="flex items-start gap-3">
                        {thumb ? (
                          <div className="relative h-14 w-14 shrink-0 overflow-hidden rounded-lg border border-slate-200 bg-slate-100">
                            <img
                              src={resolveMediaUrl(thumb)}
                              alt={report.reference_code}
                              className="h-full w-full object-cover"
                              loading="lazy"
                            />
                            <span
                              className="sr-only"
                            >
                              {dict.common.privacyProtected}
                            </span>
                          </div>
                        ) : (
                          <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 text-slate-400">
                            <MapPinIcon className="h-5 w-5" />
                          </div>
                        )}
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <Link
                              to={`/citizen/reports/${report.id}`}
                              className="text-sm font-semibold text-slate-900 hover:text-brand-700"
                            >
                              {report.reference_code}
                            </Link>
                            <ReportStatusBadge status={report.status} />
                            {report.ticket?.is_merged && (
                              <Badge tone="brand">{dict.dashboard.mergedBadge}</Badge>
                            )}
                          </div>
                          <p className="mt-1 line-clamp-1 text-sm text-slate-600">
                            {report.description || dict.reportDetail.noDescription}
                          </p>
                          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
                            <span>{dict.status.damage[report.damage_type] ?? report.damage_type}</span>
                            <span>{formatDateTime(report.submitted_at)}</span>
                            {report.location_verified === false && (
                              <span className="font-medium text-amber-700">{dict.common.unverifiedLocation}</span>
                            )}
                          </div>
                          <div className="mt-2 flex flex-wrap items-center gap-3">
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
                                {dict.dashboard.trackTicket}: {report.ticket.ticket_number}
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
            )}
          </CardBody>
        </Card>

        {/* Small map preview of citizen's own reports */}
        <Card className="lg:col-span-2">
          <CardHeader
            title={dict.dashboard.mapTitle}
            description={dict.dashboard.mapDescription}
          />
          <CardBody className="space-y-3">
            {mapMarkers.length > 0 ? (
              <MapPanel markers={mapMarkers} height="260px" />
            ) : (
              <div className="flex h-[220px] flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 text-center">
                <MapPinIcon className="mb-2 h-6 w-6 text-slate-400" />
                <p className="text-sm text-slate-600">{dict.dashboard.mapEmpty}</p>
              </div>
            )}
            <div className="flex items-start gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
              <ShieldIcon className="mt-0.5 h-4 w-4 shrink-0 text-brand-700" />
              <span>{dict.reportDetail.evidenceNote}</span>
            </div>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
