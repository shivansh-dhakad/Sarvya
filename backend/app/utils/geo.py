"""Geospatial helpers.

Points are stored as PostGIS `geography` columns on PostgreSQL. On SQLite
(development / tests) they are stored as WKT text. Application code works
with the small `GeoPoint` value object in both cases.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

EARTH_RADIUS_M = 6371008.8

_POINT_RE = re.compile(r"POINT\s*\(\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s*\)", re.IGNORECASE)


@dataclass(frozen=True)
class GeoPoint:
    """A WGS84 point. Latitude first, longitude second."""

    lat: float
    lng: float

    def to_wkt(self) -> str:
        return f"POINT({self.lng} {self.lat})"

    def to_dict(self) -> dict[str, float]:
        return {"latitude": self.lat, "longitude": self.lng}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "GeoPoint | None":
        if not data:
            return None
        return make_point(float(data["latitude"]), float(data["longitude"]))


def make_point(lat: float, lng: float) -> GeoPoint:
    """Validate coordinates and return a GeoPoint."""
    if lat is None or lng is None:
        raise ValueError("Latitude and longitude are required")
    lat = float(lat)
    lng = float(lng)
    if not -90.0 <= lat <= 90.0:
        raise ValueError("Latitude must be between -90 and 90")
    if not -180.0 <= lng <= 180.0:
        raise ValueError("Longitude must be between -180 and 180")
    return GeoPoint(lat=round(lat, 7), lng=round(lng, 7))


def parse_point_wkt(value: str | None) -> GeoPoint | None:
    """Parse 'POINT(lng lat)' or EWKT 'SRID=4326;POINT(lng lat)'."""
    if not value:
        return None
    match = _POINT_RE.search(str(value))
    if not match:
        return None
    lng, lat = float(match.group(1)), float(match.group(2))
    return GeoPoint(lat=lat, lng=lng)


def haversine_m(a: "GeoPoint", b: "GeoPoint") -> float:
    """Great-circle distance in metres between two points."""
    lat1, lng1, lat2, lng2 = map(math.radians, (a.lat, a.lng, b.lat, b.lng))
    dlat, dlng = lat2 - lat1, lng2 - lng1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def point_to_segment_m(point: "GeoPoint", start: "GeoPoint", end: "GeoPoint") -> float:
    """Approximate distance from a point to a line segment in metres (local projection)."""
    lat0 = math.radians((start.lat + end.lat) / 2.0)
    kx = math.cos(lat0) * EARTH_RADIUS_M * math.pi / 180.0
    ky = EARTH_RADIUS_M * math.pi / 180.0
    ax, ay = start.lng * kx, start.lat * ky
    bx, by = end.lng * kx, end.lat * ky
    px, py = point.lng * kx, point.lat * ky
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def distance_to_geometry_m(point: "GeoPoint", geometry: Any) -> float | None:
    """Distance in metres from a point to a stored LINESTRING (WKT text, GeoPoint or shapely shape)."""
    if geometry is None:
        return None
    coords: list[tuple[float, float]] = []
    if hasattr(geometry, "coords"):  # shapely LineString returned by PostGIS
        try:
            coords = [(float(x), float(y)) for x, y in geometry.coords]
        except Exception:  # noqa: BLE001
            coords = []
    else:
        text = str(geometry)
        match = re.search(r"LINESTRING\s*\((.*?)\)", text, re.IGNORECASE | re.DOTALL)
        if match:
            for part in match.group(1).split(","):
                bits = part.strip().split()
                if len(bits) >= 2:
                    try:
                        coords.append((float(bits[0]), float(bits[1])))
                    except ValueError:
                        continue
    if not coords:
        return None
    if len(coords) == 1:
        return haversine_m(point, GeoPoint(lat=coords[0][1], lng=coords[0][0]))
    best = float("inf")
    for (x1, y1), (x2, y2) in zip(coords, coords[1:]):
        best = min(best, point_to_segment_m(point, GeoPoint(lat=y1, lng=x1), GeoPoint(lat=y2, lng=x2)))
    return best


def convex_hull_wkt(points: list["GeoPoint"]) -> str | None:
    """Compute a closed convex hull polygon WKT for a small set of points."""
    unique = sorted({(p.lng, p.lat) for p in points})
    if len(unique) < 3:
        return None

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in unique:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(unique):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    if len(hull) < 3:
        return None
    ring = hull + [hull[0]]
    return "POLYGON((" + ", ".join(f"{x} {y}" for x, y in ring) + "))"


def geojson_to_wkt(value: Any) -> str:
    """Convert a GeoJSON geometry dict to WKT. Plain WKT strings pass through."""
    if isinstance(value, str):
        return value
    if not isinstance(value, dict):
        raise ValueError("Geometry must be a GeoJSON object or WKT string")
    geom_type = value.get("type")
    coords = value.get("coordinates")
    if geom_type == "Point":
        return f"POINT({coords[0]} {coords[1]})"
    if geom_type == "LineString":
        return "LINESTRING(" + ", ".join(f"{x} {y}" for x, y in coords) + ")"
    if geom_type == "Polygon":
        rings = []
        for ring in coords:
            for x, y in ring:
                pass
            rings.append("(" + ", ".join(f"{x} {y}" for x, y in ring) + ")")
        return "POLYGON(" + ", ".join(rings) + ")"
    raise ValueError(f"Unsupported geometry type: {geom_type!r}")


def wkt_to_geojson(value: Any) -> dict[str, Any] | None:
    """Best-effort conversion of a stored geometry value to GeoJSON for the API."""
    if value is None:
        return None
    if isinstance(value, GeoPoint):
        return {"type": "Point", "coordinates": [value.lng, value.lat]}
    text = str(value)
    point = parse_point_wkt(text)
    if point is not None:
        return {"type": "Point", "coordinates": [point.lng, point.lat]}
    match = re.search(r"(LINESTRING|POLYGON)\s*\((.*)\)", text, re.IGNORECASE | re.DOTALL)
    if not match:
        return None
    geom_type = match.group(1).upper()
    body = match.group(2).strip()
    if geom_type == "LINESTRING":
        coords = [[float(p.split()[0]), float(p.split()[1])] for p in body.split(",")]
        return {"type": "LineString", "coordinates": coords}
    rings = []
    for ring_match in re.finditer(r"\(([^()]+)\)", body):
        ring = [
            [float(p.split()[0]), float(p.split()[1])]
            for p in ring_match.group(1).split(",")
        ]
        rings.append(ring)
    return {"type": "Polygon", "coordinates": rings} if rings else None
