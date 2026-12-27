"""Geospatial helpers.

Points are stored as PostGIS `geography` columns on PostgreSQL. On SQLite
(development / tests) they are stored as WKT text. Application code works
with the small `GeoPoint` value object in both cases.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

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
