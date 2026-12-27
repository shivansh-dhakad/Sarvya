import { useMemo } from "react";
import { MapIcon, MapPinIcon } from "../../components/Icons";
import { MapPanel, type MapMarker } from "../../components/MapPanel";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { EmptyState, PageHeader } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { dashboardService } from "../../services/dashboard.service";
import { hotspotsService } from "../../services/admin.service";
import { PRIORITY_LABELS, TICKET_STATUS_LABELS } from "../../utils/constants";

const hotspotTone = { active: "danger", monitoring: "warning", resolved: "success" } as const;

export function AuthorityMapPage() {
  const dashboard = useApi(() => dashboardService.authority(), []);
  const hotspots = useApi(() => hotspotsService.list({ per_page: 50 }), []);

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
          description: `${hotspot.status} · risk ${hotspot.risk_score ?? "—"} · ${hotspot.report_count} reports`,
          tone: "neutral",
        })),
    [hotspots.data],
  );

  const markers = useMemo(() => [...ticketMarkers, ...hotspotMarkers], [ticketMarkers, hotspotMarkers]);
  const loading = dashboard.loading || hotspots.loading;
  const error = dashboard.error || hotspots.error;

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Geography"
        title="Map and hotspots"
        description="Ticket locations in your jurisdiction, ranked by priority score, plus stored hotspots."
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
                <span className="h-2.5 w-2.5 rounded-full bg-[#dc2626]" /> Critical ticket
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
          <CardHeader title="Hotspots" description="Hotspot clustering is planned for Phase 2. Existing hotspots are listed here." />
          <CardBody>
            {hotspots.loading ? (
              <InlineLoader />
            ) : !hotspots.data || hotspots.data.items.length === 0 ? (
              <EmptyState
                icon={<MapPinIcon className="h-5 w-5" />}
                title="No hotspots yet"
                description="Hotspots group repeated damage in a small area."
              />
            ) : (
              <ul className="divide-y divide-slate-100">
                {hotspots.data.items.map((hotspot) => (
                  <li key={hotspot.id} className="py-3 first:pt-0 last:pb-0">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="text-sm font-semibold text-slate-900">{hotspot.name}</p>
                        <p className="mt-0.5 text-xs text-slate-500">
                          {hotspot.report_count} reports · {hotspot.ticket_count} tickets
                          {hotspot.risk_score != null ? ` · risk ${hotspot.risk_score}` : ""}
                        </p>
                      </div>
                      <Badge tone={hotspotTone[hotspot.status]}>{hotspot.status}</Badge>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
