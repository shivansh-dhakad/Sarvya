import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { AuthorityMapData, AuthorityMapTicket, Hotspot, RoadSegment } from "../../types";
import { DAMAGE_TYPE_LABELS, PRIORITY_LABELS, TICKET_STATUS_LABELS } from "../../utils/constants";

const PRIORITY_COLORS: Record<string, string> = {
  critical: "#BA1A1A",
  high: "#d97706",
  medium: "#1b6578",
  low: "#64748b",
};

function markerColor(ticket: AuthorityMapTicket): string {
  if (ticket.status === "resolved" || ticket.status === "closed") return "#166534";
  if (ticket.status === "rejected") return "#94a3b8";
  return PRIORITY_COLORS[ticket.priority] ?? "#1b6578";
}

function isGeoGeometry(value: unknown): boolean {
  if (!value || typeof value !== "object") return false;
  const candidate = value as { type?: unknown; coordinates?: unknown };
  return typeof candidate.type === "string" && candidate.coordinates !== undefined;
}

function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className = "",
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function ticketPopup(ticket: AuthorityMapTicket): HTMLElement {
  const root = element("div", "min-w-[220px] space-y-1 text-sm");
  root.appendChild(element("div", "font-mono text-[11px] font-semibold text-[#0F4C5C]", ticket.ticket_number));
  root.appendChild(element("div", "text-sm font-semibold text-[#191C1D]", ticket.title));
  root.appendChild(
    element(
      "div",
      "text-xs text-[#40484B]",
      `${DAMAGE_TYPE_LABELS[ticket.damage_type] ?? ticket.damage_type} · ${PRIORITY_LABELS[ticket.priority]} priority`,
    ),
  );
  root.appendChild(
    element(
      "div",
      "text-xs text-[#40484B]",
      `${TICKET_STATUS_LABELS[ticket.status]} · ${ticket.report_count} report${ticket.report_count === 1 ? "" : "s"}${
        ticket.priority_score != null ? ` · score ${ticket.priority_score}` : ""
      }`,
    ),
  );
  if (ticket.road_segment?.name) {
    root.appendChild(element("div", "text-xs text-[#40484B]", ticket.road_segment.name));
  }
  if (ticket.team?.name || ticket.assignee?.full_name) {
    root.appendChild(element("div", "text-xs text-[#40484B]", `Team: ${ticket.team?.name ?? ticket.assignee?.full_name}`));
  }
  const link = element("a", "mt-1 inline-block text-xs font-semibold text-[#003441] underline", "Open ticket details");
  link.href = `/authority/tickets/${ticket.id}`;
  root.appendChild(link);
  return root;
}

export interface AuthorityGisMapProps {
  data: AuthorityMapData;
  selectedHotspotId?: string | null;
  selectedTicketId?: string | null;
  onSelectTicket?: (ticket: AuthorityMapTicket) => void;
  onSelectHotspot?: (hotspot: Hotspot) => void;
  height?: string;
}

export function AuthorityGisMap({
  data,
  selectedHotspotId = null,
  selectedTicketId = null,
  onSelectTicket,
  onSelectHotspot,
  height = "620px",
}: AuthorityGisMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const baseLayersRef = useRef<Record<string, L.LayerGroup> | null>(null);
  const dataRef = useRef(data);
  const selectedHotspotRef = useRef(selectedHotspotId);
  const selectedTicketRef = useRef(selectedTicketId);
  const lightMarkersRef = useRef(false);
  const callbacksRef = useRef({ onSelectTicket, onSelectHotspot });

  dataRef.current = data;
  selectedHotspotRef.current = selectedHotspotId;
  selectedTicketRef.current = selectedTicketId;
  callbacksRef.current = { onSelectTicket, onSelectHotspot };

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: [20.5937, 78.9629],
      zoom: 5,
      zoomControl: true,
      preferCanvas: false,
    });
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19,
      attribution:
        'Sources: <a href="https://www.esri.com" target="_blank" rel="noopener noreferrer">Esri</a>, HERE, Garmin, USGS, Intermap, NRCan, Esri Japan, METI, Esri China, Esri Korea, Esri (Thailand), NGCC, &copy; OpenStreetMap contributors, and the GIS User Community',
    }).addTo(map);
    const baseLayers: Record<string, L.LayerGroup> = {
      jurisdictions: L.layerGroup().addTo(map),
      roads: L.layerGroup().addTo(map),
      hotspots: L.layerGroup().addTo(map),
      tickets: L.layerGroup().addTo(map),
    };
    baseLayersRef.current = baseLayers;
    mapRef.current = map;

    const redrawTickets = () => {
      const activeMap = mapRef.current;
      const layer = baseLayersRef.current?.tickets;
      if (!activeMap || !layer) return;
      layer.clearLayers();
      const tickets = dataRef.current.tickets;
      if (tickets.length === 0) return;
      const cellSize = activeMap.getZoom() < 12 ? 62 : activeMap.getZoom() < 14 ? 48 : 36;
      const buckets = new Map<string, AuthorityMapTicket[]>();
      tickets.forEach((ticket) => {
        const point = activeMap.latLngToContainerPoint([ticket.location.latitude, ticket.location.longitude]);
        const key = `${Math.floor(point.x / cellSize)}:${Math.floor(point.y / cellSize)}`;
        const bucket = buckets.get(key);
        if (bucket) bucket.push(ticket);
        else buckets.set(key, [ticket]);
      });

      buckets.forEach((group) => {
        if (group.length === 1) {
          const ticket = group[0];
          const isSelected = selectedTicketRef.current === ticket.id;
          const marker = L.circleMarker([ticket.location.latitude, ticket.location.longitude], {
            radius: isSelected ? 11 : 8,
            color: isSelected ? "#003441" : "#ffffff",
            weight: isSelected ? 3 : 2,
            fillColor: markerColor(ticket),
            fillOpacity: 0.95,
          });
          marker.bindPopup(ticketPopup(ticket), { maxWidth: 280 });
          marker.on("click", () => {
            callbacksRef.current.onSelectTicket?.(ticket);
          });
          marker.addTo(layer);
        } else {
          const lat = group.reduce((sum, item) => sum + item.location.latitude, 0) / group.length;
          const lng = group.reduce((sum, item) => sum + item.location.longitude, 0) / group.length;
          const count = group.length;
          const size = count > 25 ? 44 : count > 10 ? 38 : 34;
          const icon = L.divIcon({
            className: "",
            html: `<div style="width:${size}px;height:${size}px;border-radius:9999px;background:#003441;color:#ffffff;border:2px solid #ffffff;display:flex;align-items:center;justify-content:center;font:600 12px 'Instrument Sans',sans-serif;box-shadow:0 2px 8px rgba(0,52,65,0.35);">${count}</div>`,
            iconSize: [size, size],
            iconAnchor: [size / 2, size / 2],
          });
          const cluster = L.marker([lat, lng], { icon });
          cluster.bindTooltip(`${count} tickets in this area. Click to zoom in.`, { direction: "top", offset: [0, -10] });
          cluster.on("click", () => {
            const bounds = L.latLngBounds(group.map((item) => [item.location.latitude, item.location.longitude] as [number, number]));
            if (bounds.getNorthEast().equals(bounds.getSouthWest())) {
              activeMap.setView(bounds.getCenter(), Math.min(activeMap.getZoom() + 2, 18));
            } else {
              activeMap.fitBounds(bounds.pad(0.35), { maxZoom: 16 });
            }
          });
          cluster.addTo(layer);
        }
      });
    };

    (map as L.Map & { __redrawTickets?: () => void }).__redrawTickets = redrawTickets;
    map.on("zoomend", redrawTickets);
    map.on("moveend", redrawTickets);

    return () => {
      map.off("zoomend", redrawTickets);
      map.off("moveend", redrawTickets);
      map.remove();
      mapRef.current = null;
      baseLayersRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const baseLayers = baseLayersRef.current;
    if (!map || !baseLayers) return;

    baseLayers.jurisdictions.clearLayers();
    baseLayers.roads.clearLayers();
    baseLayers.hotspots.clearLayers();

    // Jurisdiction boundaries where available.
    data.jurisdictions.forEach((jurisdiction) => {
      if (isGeoGeometry(jurisdiction.boundary)) {
        L.geoJSON(jurisdiction.boundary as Parameters<typeof L.geoJSON>[0], {
          style: () => ({
            color: "#003441",
            weight: 1.5,
            opacity: 0.75,
            dashArray: "6 4",
            fillColor: "#003441",
            fillOpacity: 0.03,
            interactive: false,
          }),
        }).addTo(baseLayers.jurisdictions);
      }
    });

    // Road segments.
    data.road_segments.forEach((segment: RoadSegment) => {
      if (!isGeoGeometry(segment.geometry)) return;
      const geoLayer = L.geoJSON(segment.geometry as Parameters<typeof L.geoJSON>[0], {
        style: () => ({ color: "#70787C", weight: 3, opacity: 0.65, dashArray: "5 5" }),
      });
      geoLayer.bindTooltip(element("span", "text-xs", segment.name), { sticky: true });
      geoLayer.addTo(baseLayers.roads);
    });

    // Hotspots: boundary polygon when present, else center circle, plus a clickable center dot.
    data.hotspots.forEach((hotspot) => {
      const isSelected = selectedHotspotRef.current === hotspot.id;
      const high = hotspot.severity === "high";
      const stroke = high ? "#BA1A1A" : "#0F4C5C";
      const selectHotspot = () => callbacksRef.current.onSelectHotspot?.(hotspot);
      if (isGeoGeometry(hotspot.boundary)) {
        const zone = L.geoJSON(hotspot.boundary as Parameters<typeof L.geoJSON>[0], {
          style: () => ({
            color: stroke,
            weight: isSelected ? 3 : 1.5,
            fillColor: stroke,
            fillOpacity: isSelected ? 0.22 : 0.1,
          }),
        });
        zone.bindTooltip(element("span", "text-xs font-semibold", `Hotspot: ${hotspot.name}`), { sticky: true });
        zone.on("click", selectHotspot);
        zone.addTo(baseLayers.hotspots);
      } else if (hotspot.center) {
        const zone = L.circle([hotspot.center.latitude, hotspot.center.longitude], {
          radius: hotspot.radius_m ?? 100,
          color: stroke,
          weight: isSelected ? 3 : 1.5,
          fillColor: stroke,
          fillOpacity: isSelected ? 0.22 : 0.1,
        });
        zone.bindTooltip(element("span", "text-xs font-semibold", `Hotspot: ${hotspot.name}`), { sticky: true });
        zone.on("click", selectHotspot);
        zone.addTo(baseLayers.hotspots);
      }
      if (hotspot.center) {
        const dot = L.circleMarker([hotspot.center.latitude, hotspot.center.longitude], {
          radius: isSelected ? 7 : 5,
          color: "#ffffff",
          weight: 2,
          fillColor: stroke,
          fillOpacity: 0.95,
        });
        dot.bindTooltip(element("span", "text-xs font-semibold", `Hotspot: ${hotspot.name}`), { direction: "top" });
        dot.on("click", selectHotspot);
        dot.addTo(baseLayers.hotspots);
      }
    });

    // Fit to the visible data on each filter change.
    const points: [number, number][] = [
      ...data.tickets.map((ticket) => [ticket.location.latitude, ticket.location.longitude] as [number, number]),
      ...data.hotspots
        .filter((hotspot) => hotspot.center)
        .map((hotspot) => [hotspot.center!.latitude, hotspot.center!.longitude] as [number, number]),
    ];
    if (points.length > 0) {
      const bounds = L.latLngBounds(points);
      map.fitBounds(bounds.pad(0.25), { maxZoom: 14, animate: false });
    } else if (data.jurisdictions.length > 0) {
      const centers = data.jurisdictions
        .filter((jurisdiction) => jurisdiction.center)
        .map((jurisdiction) => [jurisdiction.center!.latitude, jurisdiction.center!.longitude] as [number, number]);
      if (centers.length > 0) map.setView(centers[0], 12, { animate: false });
    }

    // Redraw ticket markers for the new data at the current zoom.
    const redraw = (map as L.Map & { __redrawTickets?: () => void }).__redrawTickets;
    redraw?.();
  }, [data, selectedHotspotId, selectedTicketId]);

  return (
    <div
      ref={containerRef}
      style={{ height }}
      className="w-full overflow-hidden rounded-xl border border-light-outline-variant bg-light-surface-container-low"
      aria-label="Interactive GIS map of road damage tickets and hotspots"
    />
  );
}
