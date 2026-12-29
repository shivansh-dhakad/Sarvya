import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

interface CitizenMapPickerProps {
  latitude: number | null;
  longitude: number | null;
  accuracyM?: number | null;
  verified?: boolean;
  height?: string;
  onSelect: (lat: number, lng: number) => void;
}

export function CitizenMapPicker({
  latitude,
  longitude,
  accuracyM = null,
  verified = false,
  height = "260px",
  onSelect,
}: CitizenMapPickerProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markerRef = useRef<L.CircleMarker | null>(null);
  const accuracyCircleRef = useRef<L.Circle | null>(null);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const initialCenter: [number, number] =
      latitude !== null && longitude !== null ? [latitude, longitude] : [20.5937, 78.9629];
    const map = L.map(containerRef.current, {
      center: initialCenter,
      zoom: latitude !== null && longitude !== null ? 16 : 5,
      scrollWheelZoom: false,
    });
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19,
      attribution:
        'Sources: <a href="https://www.esri.com" target="_blank" rel="noopener noreferrer">Esri</a>, HERE, Garmin, USGS, Intermap, NRCan, Esri Japan, METI, Esri China, Esri Korea, Esri (Thailand), NGCC, &copy; OpenStreetMap contributors, and the GIS User Community',
    }).addTo(map);
    map.on("click", (event: L.LeafletMouseEvent) => {
      onSelectRef.current(
        Number(event.latlng.lat.toFixed(6)),
        Number(event.latlng.lng.toFixed(6)),
      );
    });
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      markerRef.current = null;
      accuracyCircleRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    if (markerRef.current) {
      map.removeLayer(markerRef.current);
      markerRef.current = null;
    }
    if (accuracyCircleRef.current) {
      map.removeLayer(accuracyCircleRef.current);
      accuracyCircleRef.current = null;
    }

    if (latitude !== null && longitude !== null) {
      const color = verified ? "#2a4f85" : "#d97706";
      if (verified && accuracyM && accuracyM > 0) {
        accuracyCircleRef.current = L.circle([latitude, longitude], {
          radius: Math.min(accuracyM, 500),
          color: "#2a4f85",
          weight: 1,
          fillColor: "#2a4f85",
          fillOpacity: 0.1,
        }).addTo(map);
      }
      markerRef.current = L.circleMarker([latitude, longitude], {
        radius: 9,
        color: "#ffffff",
        weight: 2.5,
        fillColor: color,
        fillOpacity: 1,
      }).addTo(map);
      map.setView([latitude, longitude], Math.max(map.getZoom(), 15), { animate: false });
    }
  }, [latitude, longitude, accuracyM, verified]);

  return (
    <div
      ref={containerRef}
      style={{ height }}
      className="w-full cursor-crosshair overflow-hidden rounded-xl border border-slate-200 bg-slate-100"
      aria-label="Interactive map to pick road damage location"
    />
  );
}
