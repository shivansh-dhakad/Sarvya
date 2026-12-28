import { useMemo, useState } from "react";
import { MapIcon, MapPinIcon } from "../../components/Icons";
import { MapPanel, type MapMarker } from "../../components/MapPanel";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { EmptyState, PageHeader } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { dashboardService } from "../../services/dashboard.service";
import { hotspotsService } from "../../services/admin.service";
import { PRIORITY_LABELS, TICKET_STATUS_LABELS } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";
import type { Hotspot } from "../../types";

const hotspotTone = { active: "danger", monitoring: "warning", resolved: "success" } as const;

function HotspotFact({ label, value }: { label: string; value: string | number | null | undefined }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
      <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-0.5 text-sm font-medium text-slate-900">{value === null || value === undefined || value === "" ? "—" : value}</p>
    </div>
  );
}

function HotspotDetails({ hotspot }: { hotspot: Hotspot }) {
  const boundary = hotspot.boundary;
  const ringCount = boundary && Array.isArray(boundary.coordinates) && Array.isArray(boundary.coordinates[0])
    ? (boundary.coordinates[0] as unknown[]).length
    : 0;

  return (
    <div className="mt-3 space-y-3 rounded-xl border border-slate-200 bg-white p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[11px] text-slate-500">Zone {hotspot.id}</span>
        <Badge tone={hotspotTone[hotspot.status]}>{hotspot.status}</Badge>
        {hotspot.severity === "high" ? <Badge tone="danger">High severity</Badge> : <Badge tone="neutral">Normal severity</Badge>}
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <HotspotFact label="Risk score" value={hotspot.risk_score != null ? `${hotspot.risk_score} / 100` : null} />
        <HotspotFact label="Unique reporters" value={hotspot.unique_reporter_count ?? 0} />
        <HotspotFact label="Distinct tickets" value={hotspot.distinct_ticket_count ?? hotspot.ticket_count} />
        <HotspotFact label="Critical tickets" value={hotspot.critical_ticket_count ?? 0} />
        <HotspotFact label="Active reports" value={hotspot.active_report_count ?? hotspot.report_count} />
        <HotspotFact label="Total reports" value={hotspot.report_count} />
        <HotspotFact
          label="Average priority"
          value={hotspot.avg_priority_score != null ? `${hotspot.avg_priority_score} / 100` : null}
        />
        <HotspotFact
          label="Maximum priority"
          value={hotspot.max_priority_score != null ? `${hotspot.max_priority_score} / 100` : null}
        />
        <HotspotFact
          label="Center"
          value={hotspot.center ? `${hotspot.center.latitude.toFixed(5)}, ${hotspot.center.longitude.toFixed(5)}` : null}
        />
        <HotspotFact label="Radius" value={hotspot.radius_m != null ? `${hotspot.radius_m} m` : null} />
        <HotspotFact label="Window" value={hotspot.window_days != null ? `${hotspot.window_days} days` : null} />
        <HotspotFact label="Config version" value={hotspot.config_version != null ? `v${hotspot.config_version}` : null} />
      </div>

      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-500">
        <span>Boundary: {boundary ? `${boundary.type} (${ringCount} points)` : "Not recorded"}</span>
        <span>First detected: {formatDateTime(hotspot.first_detected_at ?? hotspot.created_date ?? hotspot.created_at)}</span>
        <span>Last detected: {formatDateTime(hotspot.last_detected_at)}</span>
        <span>Jurisdiction: {hotspot.jurisdiction?.name ?? "—"}</span>
      </div>
    </div>
  );
}

export function AuthorityMapPage() {
  const { success, error: toastError } = useToast();
  const dashboard = useApi(() => dashboardService.authority(), []);
  const hotspots = useApi(() => hotspotsService.list({ per_page: 50 }), []);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detecting, setDetecting] = useState(false);

  const ticketMarkers: MapMarker[] = useMemo(
    () =>
      (dashboard.data?.map_points ?? []).map((point) => ({
        id: `ticket-${point.id}`,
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
              : point.status === "resolved"
                ? "success"
                : "brand",
        href: `/authority/tickets/${point.id}`,
      })),
    [dashboard.data],
  );

  const hotspotMarkers: MapMarker[] = useMemo(
    () =>
      (hotspots.data?.items ?? [])
        .filter((hotspot) => hotspot.center !== null)
        .map((hotspot) => ({
          id: `hotspot-${hotspot.id}`,
          latitude: hotspot.center!.latitude,
          longitude: hotspot.center!.longitude,
          label: `Hotspot: ${hotspot.name}`,
          description: `${hotspot.status}${hotspot.severity === "high" ? " · HIGH severity" : ""} · risk ${
            hotspot.risk_score ?? "—"
          } · ${hotspot.unique_reporter_count ?? 0} reporters · ${hotspot.distinct_ticket_count ?? hotspot.ticket_count} tickets`,
          tone: hotspot.severity === "high" ? "danger" : "neutral",
        })),
    [hotspots.data],
  );

  const markers = useMemo(() => [...ticketMarkers, ...hotspotMarkers], [ticketMarkers, hotspotMarkers]);
  const loading = dashboard.loading || hotspots.loading;
  const error = dashboard.error || hotspots.error;
  const items = hotspots.data?.items ?? [];
  const selected = items.find((item) => item.id === selectedId) ?? items[0] ?? null;

  const runDetection = async () => {
    setDetecting(true);
    try {
      const result = await hotspotsService.detect();
      success(
        `Detection complete: ${result.detected} hotspot(s), ${result.high_severity} high severity ` +
          `(threshold ${result.escalation_threshold_reporters} reporters within ${result.hotspot_radius_m} m).`,
      );
      hotspots.reload();
      dashboard.reload();
    } catch (err) {
      toastError(getApiErrorMessage(err, "Could not run hotspot detection."));
    } finally {
      setDetecting(false);
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Geography"
        title="Map and hotspots"
        description="Ticket locations in your jurisdiction, ranked by priority score, plus detected hotspots with area details."
        actions={
          <Button variant="secondary" loading={detecting} onClick={runDetection}>
            <MapPinIcon className="h-4 w-4" />
            Run detection
          </Button>
        }
      />

      {error && <Alert tone="error">{error}</Alert>}

      <div className="grid gap-5 xl:grid-cols-[1.6fr_1fr]">
        <Card>
          <CardHeader
            title="Ticket map"
            description={`${ticketMarkers.length} tickets · ${hotspotMarkers.length} hotspots with coordinates`}
          />
          <CardBody>
            {loading ? (
              <InlineLoader />
            ) : markers.length === 0 ? (
              <EmptyState
                icon={<MapIcon className="h-5 w-5" />}
                title="Nothing to show on the map"
                description="Create tickets with a location or add hotspots to see them here."
              />
            ) : (
              <MapPanel markers={markers} height="560px" />
            )}
            <div className="mt-3 flex flex-wrap gap-4 text-xs text-slate-500">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-[#dc2626]" /> Critical ticket / high-severity hotspot
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-[#d97706]" /> High priority
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-[#2a4f85]" /> Other ticket
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-[#64748b]" /> Hotspot
              </span>
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title="Hotspots"
            description="Clusters are ranked by risk score with stable tie-breakers. Select a hotspot to see details."
          />
          <CardBody>
            {hotspots.loading ? (
              <InlineLoader />
            ) : !hotspots.data || items.length === 0 ? (
              <EmptyState
                icon={<MapPinIcon className="h-5 w-5" />}
                title="No hotspots yet"
                description="Hotspots group repeated damage in a small area. Use Run detection to refresh clusters."
              />
            ) : (
              <>
                <ul className="divide-y divide-slate-100">
                  {items.map((hotspot) => {
                    const isSelected = selected?.id === hotspot.id;
                    return (
                      <li key={hotspot.id} className="py-3 first:pt-0 last:pb-0">
                        <button
                          type="button"
                          onClick={() => setSelectedId(hotspot.id)}
                          className={`w-full text-left ${isSelected ? "" : "opacity-90 hover:opacity-100"}`}
                        >
                          <div className="flex items-start justify-between gap-3">
                            <div className="min-w-0">
                              <p className="text-sm font-semibold text-slate-900">{hotspot.name}</p>
                              <p className="mt-0.5 text-xs text-slate-500">
                                {hotspot.unique_reporter_count ?? 0} reporters ·{" "}
                                {hotspot.distinct_ticket_count ?? hotspot.ticket_count} tickets ·{" "}
                                {hotspot.critical_ticket_count ?? 0} critical
                                {hotspot.risk_score != null ? ` · risk ${hotspot.risk_score}` : ""}
                              </p>
                            </div>
                            <div className="flex shrink-0 flex-wrap justify-end gap-1">
                              {hotspot.severity === "high" && <Badge tone="danger">High</Badge>}
                              <Badge tone={hotspotTone[hotspot.status]}>{hotspot.status}</Badge>
                            </div>
                          </div>
                        </button>
                        {isSelected && <HotspotDetails hotspot={hotspot} />}
                      </li>
                    );
                  })}
                </ul>
                <p className="mt-3 text-[11px] text-slate-500">
                  Showing {items.length} hotspot{items.length === 1 ? "" : "s"}. Details show counts, priority, boundary and
                  detection settings saved for each zone.
                </p>
              </>
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
