"""Authority dashboard: repair teams, assignment details and investigation notes.

Revision ID: c9e1f4a2b6d8
Revises: b7c3d9e2f1a0
Create Date: 2026-12-28
"""
from alembic import op
import sqlalchemy as sa

revision = "c9e1f4a2b6d8"
down_revision = "b7c3d9e2f1a0"
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def _has_column(table: str, column: str) -> bool:
    return column in {c["name"] for c in _inspector().get_columns(table)}


def _has_table(table: str) -> bool:
    return table in _inspector().get_table_names()


def _has_index(table: str, index: str) -> bool:
    return index in {i["name"] for i in _inspector().get_indexes(table)}


def upgrade():
    if not _has_table("repair_teams"):
        op.create_table(
            "repair_teams",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("jurisdiction_id", sa.Uuid(), nullable=False),
            sa.Column("name", sa.String(length=150), nullable=False),
            sa.Column("contact_name", sa.String(length=120), nullable=True),
            sa.Column("contact_phone", sa.String(length=30), nullable=True),
            sa.Column("contact_email", sa.String(length=255), nullable=True),
            sa.Column("specializations", sa.JSON(), nullable=True),
            sa.Column("lead_user_id", sa.Uuid(), nullable=True),
            sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
            sa.Column("created_by", sa.Uuid(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["jurisdiction_id"], ["jurisdictions.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["lead_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
    if not _has_index("repair_teams", "ix_repair_teams_jurisdiction_id"):
        op.create_index("ix_repair_teams_jurisdiction_id", "repair_teams", ["jurisdiction_id"])
    if not _has_index("repair_teams", "ix_repair_teams_lead_user_id"):
        op.create_index("ix_repair_teams_lead_user_id", "repair_teams", ["lead_user_id"])
    if not _has_index("repair_teams", "ix_repair_teams_jurisdiction_active"):
        op.create_index("ix_repair_teams_jurisdiction_active", "repair_teams", ["jurisdiction_id", "is_active"])

    with op.batch_alter_table("ticket_assignments") as batch:
        if not _has_column("ticket_assignments", "team_id"):
            batch.add_column(sa.Column("team_id", sa.Uuid(), nullable=True))
            batch.create_foreign_key(
                "fk_ticket_assignments_team", "repair_teams", ["team_id"], ["id"], ondelete="SET NULL"
            )
        if not _has_column("ticket_assignments", "expected_completion_at"):
            batch.add_column(sa.Column("expected_completion_at", sa.DateTime(timezone=True), nullable=True))
        if not _has_column("ticket_assignments", "reason"):
            batch.add_column(sa.Column("reason", sa.String(length=255), nullable=True))
    if not _has_index("ticket_assignments", "ix_ticket_assignments_team_id"):
        op.create_index("ix_ticket_assignments_team_id", "ticket_assignments", ["team_id"])

    if not _has_table("ticket_investigation_notes"):
        op.create_table(
            "ticket_investigation_notes",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("ticket_id", sa.Uuid(), nullable=False),
            sa.Column("report_id", sa.Uuid(), nullable=True),
            sa.Column("author_id", sa.Uuid(), nullable=True),
            sa.Column("note_type", sa.String(length=24), server_default="finding", nullable=False),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["ticket_id"], ["damage_tickets.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["report_id"], ["reports.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
    for index_name, columns in (
        ("ix_ticket_investigation_notes_ticket_id", ["ticket_id"]),
        ("ix_ticket_investigation_notes_report_id", ["report_id"]),
        ("ix_ticket_investigation_ticket_created", ["ticket_id", "created_at"]),
    ):
        if not _has_index("ticket_investigation_notes", index_name):
            op.create_index(index_name, "ticket_investigation_notes", columns)


def downgrade():
    op.drop_table("ticket_investigation_notes")
    op.drop_index("ix_ticket_assignments_team_id", table_name="ticket_assignments")
    with op.batch_alter_table("ticket_assignments") as batch:
        batch.drop_constraint("fk_ticket_assignments_team", type_="foreignkey")
        batch.drop_column("reason")
        batch.drop_column("expected_completion_at")
        batch.drop_column("team_id")
    op.drop_table("repair_teams")
