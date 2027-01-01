"""Portable PostGIS geography column type.

On PostgreSQL the column is a real PostGIS `geography` (SRID 4326). On SQLite
(development / tests) the same attribute is stored as WKT text. Spatial
indexes are created in the Alembic migration for PostgreSQL.
"""
from __future__ import annotations

import struct

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.utils.geo import GeoPoint, geojson_to_wkt, parse_point_wkt


def _wkb_point_to_geopoint(value) -> GeoPoint | None:
    """Parse a WKB/EWKB POINT value (bytes, memoryview, hex string or WKBElement) without shapely."""
    data = getattr(value, "data", value)
    if isinstance(data, memoryview):
        data = data.tobytes()
    elif isinstance(data, str):
        try:
            data = bytes.fromhex(data.strip())
        except ValueError:
            return None
    data = bytes(data)
    if len(data) < 21 or data[0] not in (0, 1):
        return None
    endian = "<" if data[0] == 1 else ">"
    geom_type = struct.unpack(endian + "I", data[1:5])[0]
    # EWKB flags: 0x20000000 = SRID present, 0x80000000 = Z, 0x40000000 = M.
    offset = 9 if geom_type & 0x20000000 else 5
    if (geom_type & 0x0FFFFFFF) != 1 or len(data) < offset + 16:
        return None
    x, y = struct.unpack(endian + "dd", data[offset:offset + 16])
    return GeoPoint(lat=float(y), lng=float(x))


_pg_geography_class = None


def _get_pg_geography_class():
    """Build a PostGIS Geography subclass that decodes POINT results to GeoPoint."""
    global _pg_geography_class
    if _pg_geography_class is None:
        from geoalchemy2 import Geography as PostGISGeography

        class _PgGeography(PostGISGeography):
            def result_processor(self, dialect, coltype):
                base = super().result_processor(dialect, coltype)
                if self.geometry_type.upper() != "POINT":
                    return base

                def process(value):
                    element = base(value) if base is not None else value
                    if element is None:
                        return None
                    try:
                        point = _wkb_point_to_geopoint(element)
                    except Exception:  # noqa: BLE001 - never fail a read on geometry decoding
                        point = None
                    if point is not None:
                        return point
                    return parse_point_wkt(str(getattr(element, "data", element)))

                return process

        _pg_geography_class = _PgGeography
    return _pg_geography_class


class Geography(TypeDecorator):
    impl = Text
    cache_ok = True

    def __init__(self, geometry_type: str = "POINT", srid: int = 4326):
        super().__init__()
        self.geometry_type = geometry_type.upper()
        self.srid = srid

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            pg_class = _get_pg_geography_class()
            return dialect.type_descriptor(
                pg_class(geometry_type=self.geometry_type, srid=self.srid, spatial_index=False)
            )
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, GeoPoint):
            wkt = value.to_wkt()
        elif isinstance(value, dict):
            wkt = geojson_to_wkt(value)
        else:
            wkt = str(value)
        if dialect.name == "postgresql" and not wkt.upper().startswith("SRID="):
            return f"SRID={self.srid};{wkt}"
        return wkt

    def process_result_value(self, value, dialect):
        if value is None or isinstance(value, GeoPoint):
            return value
        if dialect.name == "postgresql":
            if self.geometry_type == "POINT":
                try:
                    point = _wkb_point_to_geopoint(value)
                except Exception:  # noqa: BLE001 - never fail a read on geometry decoding
                    point = None
                if point is not None:
                    return point
                # Last resort: WKT text (e.g. EWKT returned by a proxy).
                return parse_point_wkt(str(getattr(value, "data", value)))
            return value
        if self.geometry_type == "POINT":
            return parse_point_wkt(str(value))
        return str(value)
