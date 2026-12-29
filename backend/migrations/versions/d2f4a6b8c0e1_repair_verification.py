"""Repair verification workflow, after-repair evidence checks, road health snapshots and analytics.

Revision ID: d2f4a6b8c0e1
Revises: c9e1f4a2b6d8
Create Date: 2026-12-29
"""
from alembic import op
import sqlalchemy as sa

revision = "d2f4a6b8c0e1"
down_revision = "c9e1f4a2b6d8"
branch_labels = None
depends_on = None

NEW_STATUSES = (
    "open", "triaged", "assigned", "in_progress", "repair_submitted",
    "under_verification", "approved", "reopened", "resolved", "closed", "rejected",
)
OLD_STATUSES = ("open", "triaged", "assigned", "in_progress", "resolved", "closed", "rejected")


def _inspector():
    return sa.inspect(op.get_bind())


def _has_column(table: str, column: str) -> bool:
    return column in {c["name"] for c in _inspector().get_columns(table)}


def _has_table(table: str) -> bool:
    return table in _inspector().get_table_names()


def _has_index(table: str, index: str) -> bool:
    return index in {i["name"] for i in _inspector().get_indexes(table)}


def _add_column(table: str, column: sa.Column) -> None:
    if not _has_column(table, column.name):
        op.add_column(table, column)


def _replace_status_constraint(table: str, values: tuple[str, ...]) -> None:
    bind = op.get_bind()
    quoted = ", ".join(f"'{value}'" for value in values)
    if bind.dialect.name == "postgresql":
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS ticketstatus")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT ticketstatus CHECK ({'status' if table == 'damage_tickets' else 'to_status'} IN ({quoted}))")
        if table == "ticket_status_history":
            op.execute("ALTER TABLE ticket_status_history DROP CONSTRAINT IF EXISTS ticketstatus")
            op.execute(
                f"ALTER TABLE ticket_status_history ADD CONSTRAINT ticketstatus CHECK "
                f"((from_status IS NULL OR from_status IN ({quoted})) AND to_status IN ({quoted}))"
            )
        return
    # SQLite status columns were created without CHECK constraints by earlier migrations,
    # so there is nothing to replace there.
    return


def _sqlite_replace_check(table: str, old_fragment: str, new_fragment: str) -> None:
    """Rebuild a SQLite table to change an unnamed CHECK constraint."""
    conn = op.get_bind()
    row = conn.execute(
        sa.text("SELECT sql FROM sqlite_master WHERE type='table' AND name=:name"), {"name": table}
    ).first()
    if row is None or not row[0] or old_fragment not in row[0]:
        return
    new_sql = row[0].replace(old_fragment, new_fragment)
    index_rows = conn.execute(
        sa.text("SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name=:name AND sql IS NOT NULL"),
        {"name": table},
    ).fetchall()
    columns = [info[1] for info in conn.execute(sa.text(f"PRAGMA table_info({table})")).fetchall()]
    column_list = ", ".join(f'"{column}"' for column in columns)
    temp_table = f"{table}__new"
    if f'"{table}"' in new_sql:
        temp_sql = new_sql.replace(f'"{table}"', f'"{temp_table}"', 1)
    else:
        temp_sql = new_sql.replace(f"CREATE TABLE {table}", f"CREATE TABLE {temp_table}", 1)
    conn.execute(sa.text(temp_sql))
    conn.execute(sa.text(f"INSERT INTO {temp_table} ({column_list}) SELECT {column_list} FROM {table}"))
    conn.execute(sa.text(f"DROP TABLE {table}"))
    conn.execute(sa.text(f"ALTER TABLE {temp_table} RENAME TO {table}"))
    for (index_sql,) in index_rows:
        conn.execute(sa.text(index_sql))


def upgrade():
    # Ticket workflow fields.
    for column in (
        sa.Column("repair_submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reopened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reopen_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reporter_notified_at", sa.DateTime(timezone=True), nullable=True),
    ):
        _add_column("damage_tickets", column)

    # After-repair evidence verification fields.
    for column in (
        sa.Column("gps_accuracy_m", sa.Float(), nullable=True),
        sa.Column("perceptual_hash", sa.String(length=64), nullable=True),
        sa.Column("image_width", sa.Integer(), nullable=True),
        sa.Column("image_height", sa.Integer(), nullable=True),
        sa.Column("verification_status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("verification_checks", sa.JSON(), nullable=True),
        sa.Column("yolo_result", sa.JSON(), nullable=True),
        sa.Column("quality_result", sa.JSON(), nullable=True),
        sa.Column("location_distance_m", sa.Float(), nullable=True),
        sa.Column("location_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("similarity_score", sa.Float(), nullable=True),
        sa.Column("duplicate_detected", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    ):
        _add_column("repair_evidence", column)
    if "reviewed_by" not in {
        fk["constrained_columns"][0] for fk in _inspector().get_foreign_keys("repair_evidence") if fk.get("constrained_columns")
    }:
        try:
            op.create_foreign_key(
                "fk_repair_evidence_reviewer", "repair_evidence", "users", ["reviewed_by"], ["id"], ondelete="SET NULL"
            )
        except Exception:  # noqa: BLE001 - SQLite cannot add FK in place; batch rebuild is not required for function
            pass

    # Road health snapshots for trend history.
    if not _has_table("road_health_snapshots"):
        op.create_table(
            "road_health_snapshots",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("road_segment_id", sa.Uuid(), nullable=False),
            sa.Column("condition_score", sa.Numeric(6, 2), nullable=True),
            sa.Column("health_grade", sa.String(length=24), nullable=False, server_default="not_assessed"),
            sa.Column("active_ticket_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("factors", sa.JSON(), nullable=True),
            sa.Column("trigger", sa.String(length=48), nullable=False, server_default="calculation"),
            sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["road_segment_id"], ["road_segments.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
    if not _has_index("road_health_snapshots", "ix_road_health_snapshots_road_segment_id"):
        op.create_index("ix_road_health_snapshots_road_segment_id", "road_health_snapshots", ["road_segment_id"])
    if not _has_index("road_health_snapshots", "ix_road_health_snapshots_segment_time"):
        op.create_index("ix_road_health_snapshots_segment_time", "road_health_snapshots", ["road_segment_id", "calculated_at"])

    # Extend ticket status CHECK constraints for the verification states.
    _replace_status_constraint("damage_tickets", NEW_STATUSES)
    _replace_status_constraint("ticket_status_history", NEW_STATUSES)

    # Allow citizen comments in addition to confirm/dispute feedback.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_constraint("ck_citizen_ticket_feedback_type", "citizen_ticket_feedback", type_="check")
        op.create_check_constraint(
            "ck_citizen_ticket_feedback_type",
            "citizen_ticket_feedback",
            "feedback_type IN ('confirm_repair', 'dispute_repair', 'comment')",
        )
    else:
        _sqlite_replace_check(
            "citizen_ticket_feedback",
            "CHECK (feedback_type IN ('confirm_repair', 'dispute_repair'))",
            "CHECK (feedback_type IN ('confirm_repair', 'dispute_repair', 'comment'))",
        )


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_constraint("ck_citizen_ticket_feedback_type", "citizen_ticket_feedback", type_="check")
        op.create_check_constraint(
            "ck_citizen_ticket_feedback_type",
            "citizen_ticket_feedback",
            "feedback_type IN ('confirm_repair', 'dispute_repair')",
        )
    else:
        _sqlite_replace_check(
            "citizen_ticket_feedback",
            "CHECK (feedback_type IN ('confirm_repair', 'dispute_repair', 'comment'))",
            "CHECK (feedback_type IN ('confirm_repair', 'dispute_repair'))",
        )
    _replace_status_constraint("ticket_status_history", OLD_STATUSES)
    _replace_status_constraint("damage_tickets", OLD_STATUSES)
    op.drop_index("ix_road_health_snapshots_segment_time", table_name="road_health_snapshots")
    op.drop_index("ix_road_health_snapshots_road_segment_id", table_name="road_health_snapshots")
    op.drop_table("road_health_snapshots")
    for column in (
        "reviewed_at", "reviewed_by", "review_reason", "duplicate_detected", "similarity_score",
        "location_verified", "location_distance_m", "quality_result", "yolo_result",
        "verification_checks", "verification_status", "image_height", "image_width",
        "perceptual_hash", "gps_accuracy_m",
    ):
        op.drop_column("repair_evidence", column)
    for column in (
        "reporter_notified_at", "reopen_count", "reopened_at", "closed_at",
        "approved_at", "verification_started_at", "repair_submitted_at",
    ):
        op.drop_column("damage_tickets", column)
