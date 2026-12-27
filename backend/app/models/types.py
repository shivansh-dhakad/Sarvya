"""Portable PostGIS geography column type.

On PostgreSQL the column is a real PostGIS `geography` (SRID 4326). On SQLite
(development / tests) the same attribute is stored as WKT text. Spatial
indexes are created in the Alembic migration for PostgreSQL.
"""
from __future__ import annotations

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.utils.geo import GeoPoint, geojson_to_wkt, parse_point_wkt


class Geography(TypeDecorator):
    impl = Text
    cache_ok = True

    def __init__(self, geometry_type: str = "POINT", srid: int = 4326):
        super().__init__()
        self.geometry_type = geometry_type.upper()
        self.srid = srid

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            from geoalchemy2 import Geography as PostGISGeography

            return dialect.type_descriptor(
                PostGISGeography(geometry_type=self.geometry_type, srid=self.srid, spatial_index=False)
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
        if value is None:
            return None
        if dialect.name == "postgresql":
            try:
                from geoalchemy2.shape import to_shape
            except Exception:  # pragma: no cover - geoalchemy2 missing
                return value
            shape = to_shape(value)
            if self.geometry_type == "POINT":
                return GeoPoint(lat=float(shape.y), lng=float(shape.x))
            return shape
        if self.geometry_type == "POINT":
            return parse_point_wkt(str(value))
        return str(value)
