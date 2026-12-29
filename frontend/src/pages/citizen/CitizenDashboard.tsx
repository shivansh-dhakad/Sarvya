import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  CheckCircleIcon,
  ClipboardIcon,
  HistoryIcon,
  InfoIcon,
  TicketIcon,
  WrenchIcon,
} from "../../components/Icons";
import { MapPanel, type MapMarker } from "../../components/MapPanel";
import { Alert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Spinner } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { useTranslation } from "../../i18n/I18nContext";
import { dashboardService } from "../../services/dashboard.service";
import type { Report, TicketRef, TicketStatus } from "../../types";
import { clearPendingDraft, loadPendingDraft, type PendingReportDraft } from "../../utils/draftStore";

const ACTIVE_TICKET_STATUSES: TicketStatus[] = ["open", "triaged", "assigned", "in_progress"];

/** Number of completed stages for the 4-stage pipeline: Captured, Verified, Assigned, Repaired. */
function completedStages(status: TicketStatus | undefined): number {
  switch (status) {
    case "open":
      return 1;
    case "triaged":
      return 2;
    case "assigned":
    case "in_progress":
      return 2;
    case "resolved":
    case "closed":
      return 4;
    default:
      return 0;
  }
}

type StageState = "done" | "current" | "pending";

function stageStates(status: TicketStatus | undefined): StageState[] {
  const count = completedStages(status);
  return [0, 1, 2, 3].map((index) => {
    if (count >= 4 || count > index) return "done";
    if (count === index) return "current";
    return "pending";
  });
}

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
  const wardName =
    user?.jurisdiction?.name ??
    data?.recent_reports.find((report) => report.jurisdiction)?.jurisdiction?.name ??
    dict.dashboard.defaultWard;

  // The dashboard endpoint returns a dedicated map list, but use the recent
  // report payload as a fallback. This keeps a saved location visible if a
  // deployment returns the report correctly but omits the map query result.
  const mapReports =
    data?.map_reports && data.map_reports.length > 0
      ? data.map_reports
      : (data?.recent_reports ?? [])
          .filter((report) => report.location !== null)
          .map((report) => ({
            id: report.id,
            reference_code: report.reference_code,
            status: report.status,
            damage_type: report.damage_type,
            location: report.location!,
            location_verified: Boolean(report.location_verified),
            ticket_id: report.ticket?.id ?? null,
            ticket_number: report.ticket?.ticket_number ?? null,
          }));

  const mapMarkers: MapMarker[] = mapReports.map((item) => ({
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

  // Prefer a report whose ticket is still active; otherwise show the latest linked ticket.
  const ticketReports = (data?.recent_reports ?? []).filter(
    (report): report is Report & { ticket: TicketRef } => report.ticket !== null,
  );
  const liveReport =
    ticketReports.find((report) => ACTIVE_TICKET_STATUSES.includes(report.ticket.status)) ?? ticketReports[0] ?? null;
  const liveTicket = liveReport?.ticket ?? null;
  const liveActive = liveTicket ? ACTIVE_TICKET_STATUSES.includes(liveTicket.status) : false;
  const livePlace = liveReport
    ? liveReport.road_segment?.name ||
      liveReport.address_text ||
      liveReport.jurisdiction?.name ||
      wardName
    : "";

  const metrics = [
    {
      key: "submitted",
      label: dict.dashboard.statTotal,
      value: summary?.total_reports ?? 0,
      hint: dict.dashboard.statTotalHint,
      icon: <ClipboardIcon className="h-4 w-4" />,
      iconClass: "bg-light-secondary-container text-light-on-secondary-container",
      valueClass: "text-light-primary",
    },
    {
      key: "review",
      label: dict.dashboard.statReview,
      value: summary?.under_review_reports ?? 0,
      hint: dict.dashboard.statReviewHint,
      icon: <HistoryIcon className="h-4 w-4" />,
      iconClass: "bg-light-surface-container text-light-on-surface-variant",
      valueClass: "text-light-on-surface",
    },
    {
      key: "active",
      label: dict.dashboard.statActive,
      value: summary?.active_tickets ?? 0,
      hint: dict.dashboard.statActiveHint,
      icon: <TicketIcon className="h-4 w-4" />,
      iconClass: "bg-warning-container text-on-warning-container",
      valueClass: "text-light-tertiary-container",
    },
    {
      key: "resolved",
      label: dict.dashboard.statResolved,
      value: summary?.resolved_reports ?? 0,
      hint: dict.dashboard.statResolvedHint,
      icon: <CheckCircleIcon className="h-4 w-4" />,
      iconClass: "bg-success-container text-on-success-container",
      valueClass: "text-success",
    },
  ];

  const stages = stageStates(liveTicket?.status);
  const stageLabels = [
    dict.dashboard.stageCaptured,
    dict.dashboard.stageVerified,
    dict.dashboard.stageAssigned,
    dict.dashboard.stageRepaired,
  ];

  const handleDiscardDraft = async () => {
    await clearPendingDraft();
    setDraft(null);
  };

  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-gutter-sm">
      {/* Pending interrupted submission banner */}
      {draft && (
        <Alert tone="warning">
          <div>
            <p className="font-semibold text-slate-900">{dict.dashboard.pendingDraftTitle}</p>
            <p className="mt-0.5 text-sm text-slate-700">{dict.dashboard.pendingDraftBody}</p>
            <div className="mt-2 flex flex-wrap gap-2">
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

      {/* Compact welcome & ward pulse banner */}
      <section className="flex items-center justify-between gap-gutter-sm rounded-lg bg-light-primary p-3.5 text-light-on-primary shadow-sm">
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="font-label text-label-sm text-light-on-primary-container">
            {format(dict.dashboard.contextCitizen, { ward: wardName })}
          </span>
          <h1 className="font-headline text-headline-md text-light-on-primary">
            {format(dict.dashboard.greeting, { name: firstName })}
          </h1>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-0.5">
          <span className="rounded-full bg-light-primary-container px-2 py-0.5 font-mono text-mono-sm text-light-on-primary">
            {format(dict.dashboard.bannerActive, { count: summary?.active_tickets ?? 0 })}
          </span>
          <span className="font-label text-label-sm text-light-on-primary-container">
            {format(dict.dashboard.bannerResolved, { count: summary?.resolved_reports ?? 0 })}
          </span>
        </div>
      </section>

      {/* 2x2 metrics grid */}
      <section aria-label="Report summary" className="grid grid-cols-2 gap-gutter-sm">
        {metrics.map((metric) => (
          <div
            key={metric.key}
            className="flex items-center justify-between gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm"
          >
            <div className="flex min-w-0 flex-col">
              <span className="font-label text-label-sm uppercase text-light-on-surface-variant">{metric.label}</span>
              <span className={`font-headline text-headline-lg tabular-nums ${metric.valueClass}`}>
                {loading ? <Spinner className="h-5 w-5 text-light-on-surface-variant" /> : metric.value}
              </span>
              <span className="font-label text-label-sm text-light-on-surface-variant">{metric.hint}</span>
            </div>
            <div className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${metric.iconClass}`}>
              {metric.icon}
            </div>
          </div>
        ))}
      </section>

      {/* Live pipeline tracker (active ticket progress) */}
      <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <h2 className="font-headline text-title-md text-light-on-surface">{dict.dashboard.liveTitle}</h2>
            {liveTicket && (
              <span
                className={`rounded-full px-2 py-0.5 font-mono text-mono-sm ${
                  liveActive
                    ? "bg-warning-container text-on-warning-container"
                    : "bg-success-container text-on-success-container"
                }`}
              >
                {liveTicket.ticket_number}
              </span>
            )}
          </div>
          {liveTicket && liveReport && (
            <Link
              to={`/citizen/tickets/${liveTicket.id}`}
              className="shrink-0 font-label text-label-sm text-light-primary hover:underline"
            >
              {dict.dashboard.details}
            </Link>
          )}
        </div>

        {!liveTicket || !liveReport ? (
          <div className="flex flex-col gap-1 rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2.5">
            <span className="font-title text-label-lg text-light-on-surface">
              {loading ? dict.common.loading : dict.dashboard.noActiveTicketTitle}
            </span>
            {!loading && (
              <span className="font-label text-label-sm text-light-on-surface-variant">
                {dict.dashboard.noActiveTicketBody}
              </span>
            )}
          </div>
        ) : (
          <>
            {/* 4-stage pipeline bar */}
            <div className="grid grid-cols-4 gap-1.5">
              {stages.map((state, index) => (
                <div key={stageLabels[index]} className="flex flex-col gap-1">
                  <div
                    className={`h-1.5 rounded-full ${
                      state === "done"
                        ? "bg-light-primary"
                        : state === "current"
                          ? "bg-light-tertiary-container"
                          : "bg-light-surface-container"
                    }`}
                  />
                  <span
                    className={`font-label text-label-sm ${
                      state === "done"
                        ? "text-light-primary"
                        : state === "current"
                          ? "text-light-tertiary-container"
                          : "text-light-on-surface-variant"
                    }`}
                  >
                    {stageLabels[index]}
                  </span>
                </div>
              ))}
            </div>

            <div className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2">
              <div className="flex min-w-0 flex-col">
                <span className="font-title text-label-lg text-light-on-surface">
                  {livePlace} ·{" "}
                  {format(dict.dashboard.priorityTag, {
                    level: dict.status.severity[liveTicket.priority] ?? liveTicket.priority,
                  })}
                </span>
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  {liveReport.ticket.report_count && liveReport.ticket.report_count > 1
                    ? format(dict.dashboard.ticketMerged, { count: liveReport.ticket.report_count })
                    : format(dict.dashboard.ticketSource, { ref: liveReport.reference_code })}
                </span>
              </div>
              <WrenchIcon className="h-4 w-4 shrink-0 text-light-tertiary-container" />
            </div>
          </>
        )}
      </section>

      {/* Ward road health & map */}
      <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
        <div className="flex items-center justify-between gap-2">
          <h2 className="font-headline text-title-md text-light-on-surface">
            {format(dict.dashboard.roadHealthTitle, { ward: wardName })}
          </h2>
          <span className="font-label text-label-sm text-light-on-surface-variant">{dict.dashboard.liveMap}</span>
        </div>

        <div className="relative overflow-hidden rounded-md border border-light-outline-variant bg-light-surface-container-low">
          {mapMarkers.length > 0 ? (
            <MapPanel
              markers={mapMarkers}
              height="144px"
              scrollWheelZoom={false}
              className="rounded-none border-0"
            />
          ) : (
            <div className="flex h-36 flex-col items-center justify-center px-4 text-center">
              <span className="font-label text-label-sm text-light-on-surface-variant">
                {dict.dashboard.mapEmpty}
              </span>
            </div>
          )}
          <span className="absolute bottom-2 left-2 rounded border border-light-outline-variant bg-light-surface-container-lowest px-2 py-0.5 font-mono text-mono-sm tabular-nums text-light-on-surface">
            {format(dict.dashboard.mapPins, { count: mapMarkers.length })}
          </span>
          <span className="absolute bottom-2 right-2 rounded bg-warning-container px-2 py-0.5 font-mono text-mono-sm tabular-nums text-on-warning-container">
            {format(dict.dashboard.mapActive, { count: summary?.active_tickets ?? 0 })}
          </span>
        </div>

        <div className="grid grid-cols-3 gap-2 pt-0.5">
          <div className="flex flex-col rounded-md bg-light-surface-container-low p-2">
            <span className="font-label text-label-sm text-light-on-surface-variant">
              {dict.dashboard.tilePins}
            </span>
            <span className="font-headline text-title-md tabular-nums text-light-on-surface">
              {loading ? "…" : mapMarkers.length}
            </span>
          </div>
          <div className="flex flex-col rounded-md bg-light-surface-container-low p-2">
            <span className="font-label text-label-sm text-light-on-surface-variant">
              {dict.dashboard.tileResolved}
            </span>
            <span className="font-headline text-title-md tabular-nums text-success">
              {loading ? "…" : (summary?.resolved_reports ?? 0)}
            </span>
          </div>
          <div className="flex flex-col rounded-md bg-light-surface-container-low p-2">
            <span className="font-label text-label-sm text-light-on-surface-variant">
              {dict.dashboard.tileAiModel}
            </span>
            <span className="font-headline text-title-md text-light-primary">{dict.dashboard.aiClasses}</span>
          </div>
        </div>
      </section>

      {/* How reports move (pipeline info strip) */}
      <section className="flex items-start gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-low p-3">
        <InfoIcon className="mt-0.5 h-4 w-4 shrink-0 text-light-primary" />
        <div className="flex flex-col gap-0.5">
          <span className="font-title text-label-lg text-light-on-surface">{dict.dashboard.howTitle}</span>
          <p className="text-pretty font-label text-label-sm text-light-on-surface-variant">
            {dict.dashboard.howBody}
          </p>
        </div>
      </section>
    </div>
  );
}
