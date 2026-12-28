import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { MapIcon } from "../../components/Icons";
import { AuthorityGisMap } from "../../components/authority/AuthorityGisMap";
import { Alert } from "../../components/ui/Alert";
import { EmptyState } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { hotspotsService } from "../../services/admin.service";
import { dashboardService, type AuthorityMapParams } from "../../services/dashboard.service";
import { DAMAGE_TYPE_LABELS, PRIORITY_LABELS, TICKET_STATUS_LABELS } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";
import type { AuthorityMapTicket, Hotspot, TicketPriority, TicketStatus } from "../../types";

function hotspotBadge(hotspot: Hotspot): { label: string; classes: string } {
  if (hotspot.severity === "high" || hotspot.status === "active") {
    return { label: "P1", classes: "bg-light-error-container text-light-on-error-container" };
  }
  if (hotspot.status === "monitoring") {
    return { label: "P2", classes: "bg-warning-container text-on-warning-container" };
  }
  return { label: "OK", classes: "bg-success-container text-on-success-container" };
}

function ticketPriorityPill(priority: TicketPriority): { label: string; classes: string } {
  if (priority === "critical") return { label: "P1 Critical", classes: "bg-light-error-container text-light-on-error-container" };
  if (priority === "high") return { label: "P2 High", classes: "bg-warning-container text-on-warning-container" };
  if (priority === "medium") return { label: "P3 Medium", classes: "bg-light-secondary-container text-light-on-secondary-container" };
  return { label: "P4 Low", classes: "bg-light-surface-container text-light-on-surface-variant" };
}

export function AuthorityMapPage() {
  const { user } = useAuth();
  const { success, error: toastError } = useToast();
  const [priority, setPriority] = useState("");
  const [damageType, setDamageType] = useState("");
  const [status, setStatus] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [ward, setWard] = useState("");
  const [hotspotStatus, setHotspotStatus] = useState("");
  const [selectedHotspotId, setSelectedHotspotId] = useState<string | null>(null);
  const [selectedTicket, setSelectedTicket] = useState<AuthorityMapTicket | null>(null);
  const [detecting, setDetecting] = useState(false);
  const [layers, setLayers] = useState({ tickets: true, hotspots: true, roads: true, boundaries: true });
  const [refreshTick, setRefreshTick] = useState(0);

  const params: AuthorityMapParams = {
    priority: priority || undefined,
    damage_type: damageType || undefined,
    status: status || undefined,
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
    ward: ward || undefined,
    hotspot_status: hotspotStatus || undefined,
  };

  const { data, loading, error, reload } = useApi(
    () => dashboardService.authorityMap(params),
    [priority, damageType, status, dateFrom, dateTo, ward, hotspotStatus, refreshTick],
  );

  const hotspotTickets = useApi(
    () => (selectedHotspotId ? hotspotsService.tickets(selectedHotspotId) : Promise.resolve([])),
    [selectedHotspotId, refreshTick],
  );

  useEffect(() => {
    const onRealtime = () => setRefreshTick((value) => value + 1);
    window.addEventListener("authority:realtime", onRealtime);
    return () => window.removeEventListener("authority:realtime", onRealtime);
  }, []);

  const selectedHotspot: Hotspot | null = useMemo(
    () => (data?.hotspots ?? []).find((hotspot) => hotspot.id === selectedHotspotId) ?? null,
    [data, selectedHotspotId],
  );

  const wardOptions = useMemo(() => {
    const map = new Map<string, string>();
    if (user?.jurisdiction) map.set(user.jurisdiction.id, `${user.jurisdiction.name} (${user.jurisdiction.code})`);
    (data?.jurisdictions ?? []).forEach((jurisdiction) => {
      map.set(jurisdiction.id, `${jurisdiction.name} (${jurisdiction.code})`);
    });
    return Array.from(map.entries()).map(([id, label]) => ({ id, label }));
  }, [data, user]);

  const mapData = useMemo(() => {
    if (!data) return { tickets: [], hotspots: [], road_segments: [], jurisdictions: [] };
    return {
      tickets: layers.tickets ? data.tickets : [],
      hotspots: layers.hotspots ? data.hotspots : [],
      road_segments: layers.roads ? data.road_segments : [],
      jurisdictions: layers.boundaries ? data.jurisdictions : [],
    };
  }, [data, layers]);

  const hasFilters = Boolean(priority || damageType || status || dateFrom || dateTo || ward || hotspotStatus);

  const resetFilters = () => {
    setPriority("");
    setDamageType("");
    setStatus("");
    setDateFrom("");
    setDateTo("");
    setWard("");
    setHotspotStatus("");
  };

  const selectHotspot = (hotspot: Hotspot) => {
    setSelectedTicket(null);
    setSelectedHotspotId((current) => (current === hotspot.id ? null : hotspot.id));
  };

  const selectTicket = (ticket: AuthorityMapTicket) => {
    setSelectedHotspotId(null);
    setSelectedTicket(ticket);
  };

  const runDetection = async () => {
    setDetecting(true);
    try {
      const result = await hotspotsService.detect();
      success(`Hotspot check done: ${result.detected} hotspot(s), ${result.high_severity} high severity.`);
      setRefreshTick((value) => value + 1);
    } catch (err) {
      toastError(getApiErrorMessage(err, "Could not run hotspot detection."));
    } finally {
      setDetecting(false);
    }
  };

  const hotspots = data?.hotspots ?? [];
  const tickets = data?.tickets ?? [];
  const roadSegments = data?.road_segments ?? [];
  const wardLabel = user?.jurisdiction ? user.jurisdiction.name.toUpperCase() : "ALL WARDS";

  const topRoad = useMemo(() => {
    const counts = new Map<string, number>();
    tickets.forEach((t) => {
      const name = t.road_segment?.name;
      if (name) counts.set(name, (counts.get(name) ?? 0) + 1);
    });
    let best: { name: string; count: number } | null = null;
    counts.forEach((count, name) => {
      if (!best || count > best.count) best = { name, count };
    });
    return best as { name: string; count: number } | null;
  }, [tickets]);

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Dark-Teal Header Strip */}
      <section className="flex flex-col gap-gutter-sm rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-0.5">
          <span className="font-mono text-mono-sm uppercase text-light-on-primary-container">
            GEOGRAPHY · {wardLabel}
          </span>
          <h1 className="font-headline text-headline-lg text-light-on-primary">GIS map and hotspots</h1>
          <p className="font-body text-body-md text-light-on-primary-container">
            Damage tickets, hotspot zones, road segments, and ward boundaries in one spatial view.
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={detecting}
            onClick={runDetection}
            className="inline-flex items-center gap-1.5 rounded-full bg-warning-container px-3.5 py-2 font-label text-label-sm text-on-warning-container transition-opacity hover:opacity-90 disabled:opacity-60"
          >
            <span className="material-symbols-outlined text-body-md" aria-hidden="true">radar</span>
            <span>{detecting ? "Checking…" : "Run hotspot check"}</span>
          </button>
          <Link
            to="/authority/tickets"
            className="inline-flex items-center gap-1.5 rounded-full bg-light-primary-container px-3.5 py-2 font-label text-label-sm text-light-on-primary transition-opacity hover:opacity-90"
          >
            <span>Priority queue</span>
          </Link>
        </div>
      </section>

      {/* Compact Spatial Filters + Layer Toggles */}
      <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
        <div className="grid grid-cols-2 gap-2 md:grid-cols-3 lg:grid-cols-6">
          <select
            aria-label="Priority"
            value={priority}
            onChange={(event) => setPriority(event.target.value)}
            className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md text-light-on-surface"
          >
            <option value="">All priorities</option>
            {(Object.keys(PRIORITY_LABELS) as TicketPriority[]).map((value) => (
              <option key={value} value={value}>{PRIORITY_LABELS[value]}</option>
            ))}
          </select>

          <select
            aria-label="Damage category"
            value={damageType}
            onChange={(event) => setDamageType(event.target.value)}
            className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md text-light-on-surface"
          >
            <option value="">All categories</option>
            {(Object.keys(DAMAGE_TYPE_LABELS) as (keyof typeof DAMAGE_TYPE_LABELS)[]).map((value) => (
              <option key={value} value={value}>{DAMAGE_TYPE_LABELS[value]}</option>
            ))}
          </select>

          <select
            aria-label="Ticket status"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
            className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md text-light-on-surface"
          >
            <option value="">All statuses</option>
            {(Object.keys(TICKET_STATUS_LABELS) as TicketStatus[]).map((value) => (
              <option key={value} value={value}>{TICKET_STATUS_LABELS[value]}</option>
            ))}
          </select>

          <select
            aria-label="Ward"
            value={ward}
            onChange={(event) => setWard(event.target.value)}
            className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md text-light-on-surface"
          >
            <option value="">All wards</option>
            {wardOptions.map((option) => (
              <option key={option.id} value={option.id}>{option.label}</option>
            ))}
          </select>

          <select
            aria-label="Hotspot status"
            value={hotspotStatus}
            onChange={(event) => setHotspotStatus(event.target.value)}
            className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md text-light-on-surface"
          >
            <option value="">All hotspot states</option>
            <option value="active">Active</option>
            <option value="monitoring">Monitoring</option>
            <option value="resolved">Resolved</option>
          </select>

          <input
            type="date"
            aria-label="From date"
            value={dateFrom}
            onChange={(event) => setDateFrom(event.target.value)}
            className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-low px-3 py-1.5 font-mono text-mono-sm text-light-on-surface"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-light-outline-variant pt-1.5">
          <div className="flex flex-wrap items-center gap-3">
            {(
              [
                ["tickets", `Damage tickets (${tickets.length})`],
                ["hotspots", `Hotspot zones (${hotspots.length})`],
                ["roads", `Road segments (${roadSegments.length})`],
                ["boundaries", "Ward boundary"],
              ] as const
            ).map(([key, label]) => (
              <label key={key} className="inline-flex cursor-pointer items-center gap-1.5 font-label text-label-sm text-light-on-surface">
                <input
                  type="checkbox"
                  checked={layers[key]}
                  onChange={(event) => setLayers((current) => ({ ...current, [key]: event.target.checked }))}
                  className="rounded border-light-outline text-light-primary focus:ring-light-primary"
                />
                <span>{label}</span>
              </label>
            ))}
            <input
              type="date"
              aria-label="To date"
              value={dateTo}
              onChange={(event) => setDateTo(event.target.value)}
              className="rounded-full border border-light-outline-variant bg-light-surface-container-low px-2.5 py-0.5 font-mono text-mono-sm text-light-on-surface"
            />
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
          <span className="font-mono text-mono-sm tabular-nums text-light-on-surface-variant">
            {tickets.length} tickets · {hotspots.length} hotspots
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

      {/* Responsive Split: Interactive Map Canvas + Hotspots & Legend Rail */}
      <section className="grid grid-cols-1 items-start gap-gutter-md lg:grid-cols-12">
        {/* Map Canvas (8 cols) */}
        <div className="flex flex-col gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm lg:col-span-8">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-headline text-title-md text-light-on-surface">Ticket &amp; hotspot map</span>
            <span className="font-mono text-mono-sm tabular-nums text-light-on-surface-variant">
              {selectedTicket
                ? `${selectedTicket.location.latitude.toFixed(5)}, ${selectedTicket.location.longitude.toFixed(5)} · ${selectedTicket.road_segment?.name ?? selectedTicket.ticket_number}`
                : `${tickets.length} markers · ${roadSegments.length} segments`}
            </span>
          </div>

          {loading && !data ? (
            <div className="py-12">
              <InlineLoader label="Loading map data…" />
            </div>
          ) : !data ? (
            <EmptyState icon={<MapIcon className="h-5 w-5" />} title="Map data is not available" />
          ) : (
            <div className="relative overflow-hidden rounded-md border border-light-outline-variant bg-light-surface-container-low">
              <AuthorityGisMap
                data={mapData}
                selectedHotspotId={selectedHotspotId}
                selectedTicketId={selectedTicket?.id ?? null}
                onSelectTicket={selectTicket}
                onSelectHotspot={selectHotspot}
                height="500px"
              />

              {selectedTicket && (
                <div className="absolute bottom-3 left-3 right-3 z-[400] flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest p-2.5 shadow-md sm:right-auto sm:w-80">
                  <div className="flex min-w-0 flex-col">
                    <div className="flex items-center gap-1.5">
                      <span className="font-mono text-mono-sm text-light-primary">{selectedTicket.ticket_number}</span>
                      <span className={`rounded-full px-1.5 py-0.5 font-label text-label-sm ${ticketPriorityPill(selectedTicket.priority).classes}`}>
                        {ticketPriorityPill(selectedTicket.priority).label}
                      </span>
                    </div>
                    <span className="truncate font-label text-label-sm text-light-on-surface-variant">
                      {selectedTicket.road_segment?.name ?? selectedTicket.title}
                      {selectedTicket.priority_score != null ? ` · Score ${selectedTicket.priority_score}` : ""}
                    </span>
                  </div>
                  <Link
                    to={`/authority/tickets/${selectedTicket.id}`}
                    className="shrink-0 rounded-full bg-light-primary px-3 py-1 font-label text-label-sm text-light-on-primary transition-opacity hover:opacity-90"
                  >
                    Inspect
                  </Link>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Hotspots & Compact Map Key (4 cols) */}
        <div className="flex flex-col gap-gutter-md lg:col-span-4">
          {selectedTicket ? (
            <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
              <div className="flex items-start justify-between gap-2 border-b border-light-outline-variant pb-2">
                <div className="min-w-0">
                  <h2 className="font-headline text-title-md text-light-on-surface">{selectedTicket.ticket_number}</h2>
                  <p className="truncate font-label text-label-sm text-light-on-surface-variant">{selectedTicket.title}</p>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedTicket(null)}
                  className="shrink-0 font-label text-label-sm text-light-primary hover:underline"
                >
                  Close
                </button>
              </div>
              <dl className="divide-y divide-light-outline-variant/60 text-sm">
                <div className="flex justify-between gap-2 py-1.5">
                  <dt className="font-label text-label-sm text-light-on-surface-variant">Damage</dt>
                  <dd className="font-label text-label-sm text-light-on-surface">{DAMAGE_TYPE_LABELS[selectedTicket.damage_type]}</dd>
                </div>
                <div className="flex justify-between gap-2 py-1.5">
                  <dt className="font-label text-label-sm text-light-on-surface-variant">Status</dt>
                  <dd className="font-label text-label-sm text-light-on-surface">{TICKET_STATUS_LABELS[selectedTicket.status]}</dd>
                </div>
                <div className="flex justify-between gap-2 py-1.5">
                  <dt className="font-label text-label-sm text-light-on-surface-variant">Reports</dt>
                  <dd className="font-mono text-mono-sm text-light-on-surface">
                    {selectedTicket.unique_reporter_count} ({selectedTicket.report_count} total)
                  </dd>
                </div>
                <div className="flex justify-between gap-2 py-1.5">
                  <dt className="font-label text-label-sm text-light-on-surface-variant">Team</dt>
                  <dd className="font-label text-label-sm text-light-on-surface">
                    {selectedTicket.team?.name ?? selectedTicket.assignee?.full_name ?? "Unassigned"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2 py-1.5">
                  <dt className="font-label text-label-sm text-light-on-surface-variant">Created</dt>
                  <dd className="font-mono text-mono-sm text-light-on-surface">{formatDateTime(selectedTicket.created_at)}</dd>
                </div>
              </dl>
              <Link
                to={`/authority/tickets/${selectedTicket.id}`}
                className="inline-flex w-full items-center justify-center rounded-full bg-light-primary px-4 py-2 font-label text-label-sm text-light-on-primary transition-opacity hover:opacity-90"
              >
                Open ticket details →
              </Link>
            </div>
          ) : selectedHotspot ? (
            <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
              <div className="flex items-start justify-between gap-2 border-b border-light-outline-variant pb-2">
                <div className="min-w-0">
                  <h2 className="truncate font-headline text-title-md text-light-on-surface">{selectedHotspot.name}</h2>
                  <p className="font-label text-label-sm text-light-on-surface-variant">
                    {selectedHotspot.distinct_ticket_count ?? selectedHotspot.ticket_count} tickets · radius {selectedHotspot.radius_m ?? "—"} m
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedHotspotId(null)}
                  className="shrink-0 font-label text-label-sm text-light-primary hover:underline"
                >
                  Close
                </button>
              </div>
              {hotspotTickets.loading ? (
                <InlineLoader label="Loading tickets…" />
              ) : hotspotTickets.error ? (
                <p className="font-body text-body-md text-light-error">{hotspotTickets.error}</p>
              ) : (hotspotTickets.data ?? []).length === 0 ? (
                <p className="py-2 font-body text-body-md text-light-on-surface-variant">No tickets found inside this hotspot.</p>
              ) : (
                <div className="flex flex-col gap-1.5">
                  {(hotspotTickets.data ?? []).map((ticket) => (
                    <Link
                      key={ticket.id}
                      to={`/authority/tickets/${ticket.id}`}
                      className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low p-2 hover:bg-light-surface-container"
                    >
                      <div className="min-w-0">
                        <p className="font-mono text-mono-sm text-light-primary">{ticket.ticket_number}</p>
                        <p className="truncate font-label text-label-sm text-light-on-surface">{ticket.title}</p>
                      </div>
                      <span className={`shrink-0 rounded-full px-2 py-0.5 font-label text-label-sm ${ticketPriorityPill(ticket.priority).classes}`}>
                        {ticket.priority.toUpperCase()}
                      </span>
                    </Link>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="flex flex-col gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-headline text-title-md text-light-on-surface">Active hotspots</h2>
                <span className="rounded-full bg-light-error-container px-2 py-0.5 font-mono text-mono-sm text-light-on-error-container">
                  {hotspots.length} zone{hotspots.length === 1 ? "" : "s"}
                </span>
              </div>

              {hotspots.length === 0 ? (
                <p className="py-4 text-center font-body text-body-md text-light-on-surface-variant">
                  No hotspots match the current filters.
                </p>
              ) : (
                hotspots.map((hotspot) => {
                  const badge = hotspotBadge(hotspot);
                  return (
                    <button
                      key={hotspot.id}
                      type="button"
                      onClick={() => selectHotspot(hotspot)}
                      className="flex w-full items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low p-2.5 text-left transition-colors hover:bg-light-surface-container"
                    >
                      <div className="flex min-w-0 flex-col">
                        <span className="truncate font-title text-label-lg text-light-on-surface">{hotspot.name}</span>
                        <span className="font-label text-label-sm text-light-on-surface-variant">
                          {hotspot.distinct_ticket_count ?? hotspot.ticket_count} tickets · {hotspot.unique_reporter_count ?? 0} reporters
                          {hotspot.risk_score != null ? ` · Risk ${hotspot.risk_score}` : ""}
                        </span>
                      </div>
                      <span className={`shrink-0 rounded-full px-2 py-0.5 font-label text-label-sm ${badge.classes}`}>
                        {badge.label}
                      </span>
                    </button>
                  );
                })
              )}
            </div>
          )}

          {/* Corridor Risk & Map Key */}
          <div className="flex flex-col gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
            <h2 className="font-headline text-title-md text-light-on-surface">Corridor risk &amp; key</h2>
            <div className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low px-2.5 py-2">
              <span className="font-label text-label-sm text-light-on-surface-variant">Top risk corridor</span>
              <span className="truncate font-title text-label-sm text-light-primary">
                {topRoad ? `${topRoad.name} (${topRoad.count})` : "No road data"}
              </span>
            </div>
            <ul className="flex flex-col gap-1.5 pt-1">
              <li className="flex items-center gap-2">
                <span className="h-3 w-3 shrink-0 rounded-full bg-light-error" />
                <span className="font-label text-label-sm text-light-on-surface-variant">P1 Critical ticket (&lt;4h SLA)</span>
              </li>
              <li className="flex items-center gap-2">
                <span className="h-3 w-3 shrink-0 rounded-full bg-warning" />
                <span className="font-label text-label-sm text-light-on-surface-variant">P2 High priority ticket</span>
              </li>
              <li className="flex items-center gap-2">
                <span className="h-3 w-3 shrink-0 rounded-full bg-light-primary" />
                <span className="font-label text-label-sm text-light-on-surface-variant">P3 Medium priority / cluster</span>
              </li>
              <li className="flex items-center gap-2">
                <span className="h-3 w-3 shrink-0 rounded-full bg-success" />
                <span className="font-label text-label-sm text-light-on-surface-variant">Resolved / closed repair</span>
              </li>
            </ul>
          </div>
        </div>
      </section>
    </div>
  );
}
