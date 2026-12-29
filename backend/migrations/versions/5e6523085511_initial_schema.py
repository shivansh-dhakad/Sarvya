"""initial schema

Revision ID: 5e6523085511
Revises:
Create Date: 2026-12-27 17:03:26.080115

PostGIS notes (PostgreSQL / Supabase):
  * `CREATE EXTENSION IF NOT EXISTS postgis` runs first.
  * Geometry columns use PostGIS `geography` with SRID 4326 (spatial_index=False)
    and a SQLite `TEXT` variant so the same migration upgrades a local SQLite DB.
  * GIST spatial indexes are created explicitly at the end of `upgrade()`.
"""
from alembic import op
import sqlalchemy as sa
from geoalchemy2 import Geography
from sqlalchemy import Text

# revision identifiers, used by Alembic.
revision = "5e6523085511"
down_revision = None
branch_labels = None
depends_on = None


def geo(geometry_type: str):
    """PostGIS geography on PostgreSQL, WKT text on SQLite."""
    return Geography(geometry_type=geometry_type, srid=4326, spatial_index=False).with_variant(Text(), "sqlite")


SPATIAL_INDEXES = [
    ("ix_jurisdictions_boundary_gist", "jurisdictions", "boundary"),
    ("ix_jurisdictions_center_gist", "jurisdictions", "center"),
    ("ix_road_segments_geometry_gist", "road_segments", "geometry"),
    ("ix_reports_location_gist", "reports", "location"),
    ("ix_damage_tickets_location_gist", "damage_tickets", "location"),
    ("ix_hotspots_center_gist", "hotspots", "center"),
    ("ix_hotspots_boundary_gist", "hotspots", "boundary"),
    ("ix_repair_evidence_location_gist", "repair_evidence", "location"),
]

TABLES_IN_DROP_ORDER = [
    "repair_evidence",
    "ticket_status_history",
    "ticket_reports",
    "ticket_assignments",
    "scoring_factors",
    "report_images",
    "user_profiles",
    "scoring_configurations",
    "reports",
    "notifications",
    "hotspots",
    "damage_tickets",
    "audit_logs",
    "users",
    "road_segments",
    "jurisdictions",
]


def upgrade():
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"
    if is_postgres:
        # Supabase already provisions PostGIS. Re-running CREATE EXTENSION on
        # an existing Supabase extension can fire its managed RLS event trigger
        # against spatial_ref_sys, which the application role does not own.
        # Only attempt creation when the extension is genuinely absent.
        # Supabase pre-provisions PostGIS and owns its system tables. In some
        # projects the extension catalog entry is not visible to the connected
        # role even though ``spatial_ref_sys`` already exists. Calling CREATE
        # EXTENSION in that state fires Supabase's RLS event trigger and fails
        # with ``must be owner of table spatial_ref_sys``. Treat the managed
        # system table as proof that PostGIS is available and never recreate it.
        postgis_available = bool(
            bind.execute(
                sa.text(
                    "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'postgis') "
                    "OR to_regclass('public.spatial_ref_sys') IS NOT NULL"
                )
            ).scalar()
        )
        if not postgis_available:
            op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    # ------------------------------------------------------------------ jurisdictions
    op.create_table(
        "jurisdictions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("code", sa.String(length=30), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("boundary", geo("POLYGON"), nullable=True),
        sa.Column("center", geo("POINT"), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_jurisdictions_deleted_at", "jurisdictions", ["deleted_at"], unique=False)

    # ------------------------------------------------------------------ road_segments
    op.create_table(
        "road_segments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("jurisdiction_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("road_code", sa.String(length=60), nullable=True),
        sa.Column("road_class", sa.String(length=30), nullable=True),
        sa.Column("geometry", geo("LINESTRING"), nullable=True),
        sa.Column("length_m", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["jurisdiction_id"], ["jurisdictions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("jurisdiction_id", "road_code", name="uq_road_segments_jurisdiction_code"),
    )
    op.create_index("ix_road_segments_jurisdiction_id", "road_segments", ["jurisdiction_id"], unique=False)
    op.create_index("ix_road_segments_deleted_at", "road_segments", ["deleted_at"], unique=False)
    op.create_index("ix_road_segments_jurisdiction_active", "road_segments", ["jurisdiction_id", "is_active"], unique=False)

    # ------------------------------------------------------------------ users
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column(
            "role",
            sa.Enum("citizen", "authority", "admin", name="userrole", native_enum=False, length=32),
            server_default="citizen",
            nullable=False,
        ),
        sa.Column("jurisdiction_id", sa.Uuid(), nullable=True),
        sa.Column("permissions", sa.JSON(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["jurisdiction_id"], ["jurisdictions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_role", "users", ["role"], unique=False)
    op.create_index("ix_users_jurisdiction_id", "users", ["jurisdiction_id"], unique=False)
    op.create_index("ix_users_deleted_at", "users", ["deleted_at"], unique=False)
    op.create_index("ix_users_role_active", "users", ["role", "is_active"], unique=False)
    op.create_index("ix_users_jurisdiction_role", "users", ["jurisdiction_id", "role"], unique=False)

    # ------------------------------------------------------------------ user_profiles
    op.create_table(
        "user_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("avatar_url", sa.String(length=500), nullable=True),
        sa.Column("preferred_language", sa.String(length=10), server_default="en", nullable=False),
        sa.Column("notification_preferences", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_user_profiles_user_id", "user_profiles", ["user_id"], unique=True)

    # ------------------------------------------------------------------ reports
    op.create_table(
        "reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("reference_code", sa.String(length=24), nullable=False),
        sa.Column("reporter_id", sa.Uuid(), nullable=False),
        sa.Column("jurisdiction_id", sa.Uuid(), nullable=True),
        sa.Column("road_segment_id", sa.Uuid(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "damage_type",
            sa.Enum("D00", "D10", "D20", "D40", "unknown", name="damagetype", native_enum=False, length=32),
            server_default="unknown",
            nullable=False,
        ),
        sa.Column(
            "severity_claim",
            sa.Enum("low", "medium", "high", "critical", name="severitylevel", native_enum=False, length=32),
            nullable=True,
        ),
        sa.Column("location", geo("POINT"), nullable=False),
        sa.Column("address_text", sa.String(length=255), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "submitted", "under_review", "linked_to_ticket", "resolved", "rejected", "withdrawn",
                name="reportstatus", native_enum=False, length=32,
            ),
            server_default="submitted",
            nullable=False,
        ),
        sa.Column("client_uuid", sa.String(length=64), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["jurisdiction_id"], ["jurisdictions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reporter_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["road_segment_id"], ["road_segments.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("client_uuid"),
    )
    op.create_index("ix_reports_reference_code", "reports", ["reference_code"], unique=True)
    op.create_index("ix_reports_reporter_id", "reports", ["reporter_id"], unique=False)
    op.create_index("ix_reports_jurisdiction_id", "reports", ["jurisdiction_id"], unique=False)
    op.create_index("ix_reports_road_segment_id", "reports", ["road_segment_id"], unique=False)
    op.create_index("ix_reports_deleted_at", "reports", ["deleted_at"], unique=False)
    op.create_index("ix_reports_jurisdiction_status", "reports", ["jurisdiction_id", "status"], unique=False)
    op.create_index("ix_reports_reporter_created", "reports", ["reporter_id", "created_at"], unique=False)

    # ------------------------------------------------------------------ report_images
    op.create_table(
        "report_images",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("storage_provider", sa.String(length=20), server_default="supabase", nullable=False),
        sa.Column("storage_path", sa.String(length=500), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("mime_type", sa.String(length=100), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=True),
        sa.Column("is_primary", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_report_images_report_id", "report_images", ["report_id"], unique=False)

    # ------------------------------------------------------------------ damage_tickets
    op.create_table(
        "damage_tickets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("ticket_number", sa.String(length=24), nullable=False),
        sa.Column("jurisdiction_id", sa.Uuid(), nullable=False),
        sa.Column("road_segment_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("location", geo("POINT"), nullable=True),
        sa.Column(
            "damage_type",
            sa.Enum("D00", "D10", "D20", "D40", "unknown", name="damagetype", native_enum=False, length=32),
            server_default="unknown",
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "open", "triaged", "assigned", "in_progress", "resolved", "closed", "rejected",
                name="ticketstatus", native_enum=False, length=32,
            ),
            server_default="open",
            nullable=False,
        ),
        sa.Column(
            "priority",
            sa.Enum("low", "medium", "high", "critical", name="ticketpriority", native_enum=False, length=32),
            server_default="medium",
            nullable=False,
        ),
        sa.Column("priority_score", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("severity_score", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column(
            "verified_severity",
            sa.Enum("low", "medium", "high", "critical", name="severitylevel", native_enum=False, length=32),
            nullable=True,
        ),
        sa.Column("report_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("first_reported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_reported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sla_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["jurisdiction_id"], ["jurisdictions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["road_segment_id"], ["road_segments.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_damage_tickets_ticket_number", "damage_tickets", ["ticket_number"], unique=True)
    op.create_index("ix_damage_tickets_jurisdiction_id", "damage_tickets", ["jurisdiction_id"], unique=False)
    op.create_index("ix_damage_tickets_road_segment_id", "damage_tickets", ["road_segment_id"], unique=False)
    op.create_index("ix_damage_tickets_deleted_at", "damage_tickets", ["deleted_at"], unique=False)
    op.create_index("ix_tickets_jurisdiction_status", "damage_tickets", ["jurisdiction_id", "status"], unique=False)
    op.create_index("ix_tickets_jurisdiction_priority", "damage_tickets", ["jurisdiction_id", "priority"], unique=False)
    op.create_index("ix_tickets_status_created", "damage_tickets", ["status", "created_at"], unique=False)

    # ------------------------------------------------------------------ ticket_reports
    op.create_table(
        "ticket_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("ticket_id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("linked_by", sa.Uuid(), nullable=True),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_primary", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(["linked_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["ticket_id"], ["damage_tickets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ticket_id", "report_id", name="uq_ticket_reports_ticket_report"),
    )
    op.create_index("ix_ticket_reports_ticket_id", "ticket_reports", ["ticket_id"], unique=False)
    op.create_index("ix_ticket_reports_report_id", "ticket_reports", ["report_id"], unique=True)

    # ------------------------------------------------------------------ ticket_assignments
    op.create_table(
        "ticket_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("ticket_id", sa.Uuid(), nullable=False),
        sa.Column("assignee_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_by", sa.Uuid(), nullable=True),
        sa.Column(
            "status",
            sa.Enum("assigned", "accepted", "completed", "cancelled", name="assignmentstatus", native_enum=False, length=32),
            server_default="assigned",
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["assigned_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["assignee_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["ticket_id"], ["damage_tickets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ticket_assignments_ticket_id", "ticket_assignments", ["ticket_id"], unique=False)
    op.create_index("ix_ticket_assignments_assignee_id", "ticket_assignments", ["assignee_id"], unique=False)
    op.create_index("ix_ticket_assignments_assignee_status", "ticket_assignments", ["assignee_id", "status"], unique=False)
    op.create_index(
        "uq_active_assignment_per_ticket",
        "ticket_assignments",
        ["ticket_id"],
        unique=True,
        sqlite_where=sa.text("status IN ('assigned', 'accepted')"),
        postgresql_where=sa.text("status IN ('assigned', 'accepted')"),
    )

    # ------------------------------------------------------------------ ticket_status_history
    op.create_table(
        "ticket_status_history",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("ticket_id", sa.Uuid(), nullable=False),
        sa.Column(
            "from_status",
            sa.Enum(
                "open", "triaged", "assigned", "in_progress", "resolved", "closed", "rejected",
                name="ticketstatus", native_enum=False, length=32,
            ),
            nullable=True,
        ),
        sa.Column(
            "to_status",
            sa.Enum(
                "open", "triaged", "assigned", "in_progress", "resolved", "closed", "rejected",
                name="ticketstatus", native_enum=False, length=32,
            ),
            nullable=False,
        ),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.String(length=255), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["changed_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["ticket_id"], ["damage_tickets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ticket_status_history_ticket_id", "ticket_status_history", ["ticket_id"], unique=False)
    op.create_index(
        "ix_ticket_status_history_ticket_changed", "ticket_status_history", ["ticket_id", "changed_at"], unique=False
    )

    # ------------------------------------------------------------------ hotspots
    op.create_table(
        "hotspots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("jurisdiction_id", sa.Uuid(), nullable=False),
        sa.Column("road_segment_id", sa.Uuid(), nullable=True),
        sa.Column("center", geo("POINT"), nullable=True),
        sa.Column("boundary", geo("POLYGON"), nullable=True),
        sa.Column("radius_m", sa.Integer(), nullable=True),
        sa.Column("risk_score", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("report_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("ticket_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "status",
            sa.Enum("active", "monitoring", "resolved", name="hotspotstatus", native_enum=False, length=32),
            server_default="active",
            nullable=False,
        ),
        sa.Column("first_detected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_detected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["jurisdiction_id"], ["jurisdictions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["road_segment_id"], ["road_segments.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_hotspots_jurisdiction_id", "hotspots", ["jurisdiction_id"], unique=False)
    op.create_index("ix_hotspots_road_segment_id", "hotspots", ["road_segment_id"], unique=False)
    op.create_index("ix_hotspots_deleted_at", "hotspots", ["deleted_at"], unique=False)

    # ------------------------------------------------------------------ scoring_configurations
    op.create_table(
        "scoring_configurations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", "version", name="uq_scoring_configurations_name_version"),
    )
    op.create_index(
        "uq_scoring_single_active",
        "scoring_configurations",
        ["is_active"],
        unique=True,
        sqlite_where=sa.text("is_active = 1"),
        postgresql_where=sa.text("is_active = true"),
    )

    # ------------------------------------------------------------------ scoring_factors
    op.create_table(
        "scoring_factors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("configuration_id", sa.Uuid(), nullable=False),
        sa.Column("factor_key", sa.String(length=64), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=True),
        sa.Column("weight", sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column("parameters", sa.JSON(), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["configuration_id"], ["scoring_configurations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("configuration_id", "factor_key", name="uq_scoring_factors_config_key"),
    )
    op.create_index("ix_scoring_factors_configuration_id", "scoring_factors", ["configuration_id"], unique=False)

    # ------------------------------------------------------------------ repair_evidence
    op.create_table(
        "repair_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("ticket_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=True),
        sa.Column("uploaded_by", sa.Uuid(), nullable=True),
        sa.Column(
            "evidence_type",
            sa.Enum("completion", "verification", "inspection", name="evidencetype", native_enum=False, length=32),
            server_default="completion",
            nullable=False,
        ),
        sa.Column("storage_provider", sa.String(length=20), server_default="supabase", nullable=False),
        sa.Column("storage_path", sa.String(length=500), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("mime_type", sa.String(length=100), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("location", geo("POINT"), nullable=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["assignment_id"], ["ticket_assignments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["ticket_id"], ["damage_tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_repair_evidence_ticket_id", "repair_evidence", ["ticket_id"], unique=False)
    op.create_index("ix_repair_evidence_assignment_id", "repair_evidence", ["assignment_id"], unique=False)
    op.create_index("ix_repair_evidence_deleted_at", "repair_evidence", ["deleted_at"], unique=False)

    # ------------------------------------------------------------------ notifications
    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "type",
            sa.Enum(
                "report_update", "ticket_update", "assignment", "system",
                name="notificationtype", native_enum=False, length=32,
            ),
            server_default="system",
            nullable=False,
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("entity_type", sa.String(length=50), nullable=True),
        sa.Column("entity_id", sa.String(length=64), nullable=True),
        sa.Column("is_read", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"], unique=False)
    op.create_index("ix_notifications_user_read_created", "notifications", ["user_id", "is_read", "created_at"], unique=False)

    # ------------------------------------------------------------------ audit_logs
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), autoincrement=True, nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("entity_type", sa.String(length=60), nullable=True),
        sa.Column("entity_id", sa.String(length=64), nullable=True),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"], unique=False)
    op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"], unique=False)
    op.create_index("ix_audit_logs_entity", "audit_logs", ["entity_type", "entity_id"], unique=False)
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"], unique=False)

    # ------------------------------------------------------------------ PostGIS spatial indexes
    if is_postgres:
        for index_name, table, column in SPATIAL_INDEXES:
            op.execute(f"CREATE INDEX IF NOT EXISTS {index_name} ON {table} USING GIST ({column})")


def downgrade():
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"
    if is_postgres:
        for index_name, _table, _column in SPATIAL_INDEXES:
            op.execute(f"DROP INDEX IF EXISTS {index_name}")
    for table in TABLES_IN_DROP_ORDER:
        op.drop_table(table)
