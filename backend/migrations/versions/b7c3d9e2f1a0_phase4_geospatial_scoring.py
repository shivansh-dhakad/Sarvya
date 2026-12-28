"""Phase 4: geospatial intelligence, duplicate matching, hotspots and explainable scoring.

Revision ID: b7c3d9e2f1a0
Revises: a4d8e2c1b703
Create Date: 2026-12-28
"""
from alembic import op
import sqlalchemy as sa

revision = "b7c3d9e2f1a0"
down_revision = "a4d8e2c1b703"
branch_labels = None
depends_on = None

FK_NAME = "fk_damage_tickets_scoring_configuration"


def _inspector():
    return sa.inspect(op.get_bind())


def _has_column(table: str, column: str) -> bool:
    return column in {c["name"] for c in _inspector().get_columns(table)}


def _add_column_if_missing(table: str, column: sa.Column) -> None:
    """Skip the column when an earlier partial run already added it."""
    if not _has_column(table, column.name):
        op.add_column(table, column)


def _has_table(table: str) -> bool:
    return table in _inspector().get_table_names()


def _has_index(table: str, index: str) -> bool:
    return index in {i["name"] for i in _inspector().get_indexes(table)}


def _has_foreign_key(table: str, name: str) -> bool:
    return name in {fk["name"] for fk in _inspector().get_foreign_keys(table)}


def upgrade():
    # Reports: road segment association state and matching audit trail.
    _add_column_if_missing("reports", sa.Column("road_assignment_status", sa.String(16), nullable=False, server_default="unassigned"))
    _add_column_if_missing("reports", sa.Column("match_metadata", sa.JSON(), nullable=True))

    # Tickets: explainable scoring record and unique reporter count.
    _add_column_if_missing("damage_tickets", sa.Column("priority_factors", sa.JSON(), nullable=True))
    _add_column_if_missing("damage_tickets", sa.Column("scoring_configuration_id", sa.Uuid(), nullable=True))
    _add_column_if_missing("damage_tickets", sa.Column("scoring_config_version", sa.Integer(), nullable=True))
    _add_column_if_missing("damage_tickets", sa.Column("scored_at", sa.DateTime(timezone=True), nullable=True))
    _add_column_if_missing("damage_tickets", sa.Column("unique_reporter_count", sa.Integer(), nullable=False, server_default="0"))
    if not _has_foreign_key("damage_tickets", FK_NAME):
        if op.get_bind().dialect.name == "sqlite":
            # SQLite cannot add a foreign key in place; rebuild the table safely.
            with op.batch_alter_table("damage_tickets") as batch:
                batch.create_foreign_key(
                    FK_NAME,
                    "scoring_configurations",
                    ["scoring_configuration_id"],
                    ["id"],
                    ondelete="SET NULL",
                )
        else:
            op.create_foreign_key(
                FK_NAME,
                "damage_tickets",
                "scoring_configurations",
                ["scoring_configuration_id"],
                ["id"],
                ondelete="SET NULL",
            )

    # Scoring configuration settings (matching radius, hotspot thresholds, windows).
    _add_column_if_missing("scoring_configurations", sa.Column("settings", sa.JSON(), nullable=True))

    # Hotspot intelligence fields.
    _add_column_if_missing("hotspots", sa.Column("unique_reporter_count", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("hotspots", sa.Column("distinct_ticket_count", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("hotspots", sa.Column("critical_ticket_count", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("hotspots", sa.Column("active_report_count", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("hotspots", sa.Column("avg_priority_score", sa.Numeric(6, 2), nullable=True))
    _add_column_if_missing("hotspots", sa.Column("max_priority_score", sa.Numeric(6, 2), nullable=True))
    _add_column_if_missing("hotspots", sa.Column("severity", sa.String(16), nullable=False, server_default="normal"))
    _add_column_if_missing("hotspots", sa.Column("window_days", sa.Integer(), nullable=True))
    _add_column_if_missing("hotspots", sa.Column("config_version", sa.Integer(), nullable=True))

    # Road segment health and factor inputs.
    _add_column_if_missing("road_segments", sa.Column("condition_score", sa.Numeric(6, 2), nullable=True))
    _add_column_if_missing("road_segments", sa.Column("active_ticket_count", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("road_segments", sa.Column("last_inspection_at", sa.DateTime(timezone=True), nullable=True))
    _add_column_if_missing("road_segments", sa.Column("last_condition_calculated_at", sa.DateTime(timezone=True), nullable=True))
    _add_column_if_missing("road_segments", sa.Column("traffic_exposure", sa.Numeric(6, 2), nullable=True))
    _add_column_if_missing("road_segments", sa.Column("near_school_hospital", sa.Boolean(), nullable=True))

    # Immutable scoring snapshots per ticket calculation.
    if not _has_table("ticket_score_snapshots"):
        op.create_table(
            "ticket_score_snapshots",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("ticket_id", sa.Uuid(), sa.ForeignKey("damage_tickets.id", ondelete="CASCADE"), nullable=False),
            sa.Column("configuration_id", sa.Uuid(), sa.ForeignKey("scoring_configurations.id", ondelete="SET NULL"), nullable=True),
            sa.Column("configuration_version", sa.Integer(), nullable=True),
            sa.Column("score", sa.Numeric(6, 2), nullable=True),
            sa.Column("priority", sa.String(16), nullable=True),
            sa.Column("damage_severity_score", sa.Numeric(6, 2), nullable=True),
            sa.Column("factors", sa.JSON(), nullable=True),
            sa.Column("explanation", sa.JSON(), nullable=True),
            sa.Column("trigger", sa.String(32), nullable=False, server_default="calculation"),
            sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
        )
    if not _has_index("ticket_score_snapshots", "ix_ticket_score_snapshots_ticket_id"):
        op.create_index("ix_ticket_score_snapshots_ticket_id", "ticket_score_snapshots", ["ticket_id"])
    if not _has_index("ticket_score_snapshots", "ix_ticket_score_snapshots_ticket_time"):
        op.create_index("ix_ticket_score_snapshots_ticket_time", "ticket_score_snapshots", ["ticket_id", "calculated_at"])

    # PostGIS spatial indexes on PostgreSQL.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE INDEX IF NOT EXISTS ix_reports_location_gist ON reports USING GIST (location)")
        op.execute("CREATE INDEX IF NOT EXISTS ix_tickets_location_gist ON damage_tickets USING GIST (location)")
        op.execute("CREATE INDEX IF NOT EXISTS ix_hotspots_center_gist ON hotspots USING GIST (center)")
        op.execute("CREATE INDEX IF NOT EXISTS ix_hotspots_boundary_gist ON hotspots USING GIST (boundary)")
        op.execute("CREATE INDEX IF NOT EXISTS ix_road_segments_geometry_gist ON road_segments USING GIST (geometry)")


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for name in (
            "ix_reports_location_gist",
            "ix_tickets_location_gist",
            "ix_hotspots_center_gist",
            "ix_hotspots_boundary_gist",
            "ix_road_segments_geometry_gist",
        ):
            op.execute(f"DROP INDEX IF EXISTS {name}")
    op.drop_index("ix_ticket_score_snapshots_ticket_time", table_name="ticket_score_snapshots")
    op.drop_index("ix_ticket_score_snapshots_ticket_id", table_name="ticket_score_snapshots")
    op.drop_table("ticket_score_snapshots")
    for column in (
        "near_school_hospital", "traffic_exposure", "last_condition_calculated_at",
        "last_inspection_at", "active_ticket_count", "condition_score",
    ):
        op.drop_column("road_segments", column)
    for column in (
        "config_version", "window_days", "severity", "max_priority_score", "avg_priority_score",
        "active_report_count", "critical_ticket_count", "distinct_ticket_count", "unique_reporter_count",
    ):
        op.drop_column("hotspots", column)
    op.drop_column("scoring_configurations", "settings")
    op.drop_constraint("fk_damage_tickets_scoring_configuration", "damage_tickets", type_="foreignkey")
    for column in ("unique_reporter_count", "scored_at", "scoring_config_version", "scoring_configuration_id", "priority_factors"):
        op.drop_column("damage_tickets", column)
    op.drop_column("reports", "match_metadata")
    op.drop_column("reports", "road_assignment_status")
