import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

export interface MapMarker {
  id: string;
  latitude: number;
  longitude: number;
  label: string;
  description?: string;
  tone?: "brand" | "danger" | "warning" | "success" | "neutral";
  href?: string;
  linkLabel?: string;
}

interface MapPanelProps {
  markers: MapMarker[];
  height?: string;
  center?: [number, number];
  zoom?: number;
  className?: string;
  scrollWheelZoom?: boolean;
}

const MARKER_COLORS: Record<NonNullable<MapMarker["tone"]>, string> = {
  brand: "#2a4f85",
  danger: "#dc2626",
  warning: "#d97706",
  success: "#059669",
  neutral: "#64748b",
};

export function MapPanel({
  markers,
  height = "420px",
  center,
  zoom = 12,
  className = "",
  scrollWheelZoom = true,
}: MapPanelProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: center ?? [20.5937, 78.9629],
      zoom: center ? zoom : 5,
      scrollWheelZoom,
    });
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19,
      attribution:
        'Sources: <a href="https://www.esri.com" target="_blank" rel="noopener noreferrer">Esri</a>, HERE, Garmin, USGS, Intermap, NRCan, Esri Japan, METI, Esri China, Esri Korea, Esri (Thailand), NGCC, &copy; OpenStreetMap contributors, and the GIS User Community',
    }).addTo(map);
    layerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      layerRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const layer = layerRef.current;
    if (!map || !layer) return;
    layer.clearLayers();

    markers.forEach((marker) => {
      const circle = L.circleMarker([marker.latitude, marker.longitude], {
        radius: 8,
        color: "#ffffff",
        weight: 2,
        fillColor: MARKER_COLORS[marker.tone ?? "brand"],
        fillOpacity: 0.95,
      });
      const popup = document.createElement("div");
      popup.className = "text-sm";
      const title = document.createElement("div");
      title.className = "font-semibold text-slate-900";
      title.textContent = marker.label;
      popup.appendChild(title);
      if (marker.description) {
        const description = document.createElement("div");
        description.className = "mt-1 text-slate-600";
        description.textContent = marker.description;
        popup.appendChild(description);
      }
      if (marker.href) {
        const link = document.createElement("a");
        link.href = marker.href;
        link.textContent = marker.linkLabel ?? "View details";
        link.className = "mt-1 inline-block font-medium text-brand-700 underline";
        popup.appendChild(link);
      }
      circle.bindPopup(popup);
      circle.addTo(layer);
    });

    if (markers.length > 0) {
      const bounds = L.latLngBounds(markers.map((marker) => [marker.latitude, marker.longitude] as [number, number]));
      map.fitBounds(bounds.pad(0.2), { maxZoom: 14 });
    }
  }, [markers]);

  return (
    <div
      ref={containerRef}
      style={{ height }}
      className={`w-full overflow-hidden rounded-xl border border-slate-200 bg-slate-100 ${className}`}
      aria-label="Map of road damage locations"
    />
  );
}
