"""phase 3 citizen portal columns, privacy redaction and ticket feedback

Revision ID: a4d8e2c1b703
Revises: 9c1f2b7d4e60
Create Date: 2026-12-27 22:40:00.000000

Adds:
  * reports.gps_accuracy_m / captured_at / location_source / location_verified
  * report_images.image_role / captured_at / redacted_storage_* / redaction_*
  * notifications.event_type / channels / metadata_json
  * citizen_ticket_feedback table for repair confirmations and disputes
"""
from alembic import op
import sqlalchemy as sa

revision = "a4d8e2c1b703"
down_revision = "9c1f2b7d4e60"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("reports") as batch:
        batch.add_column(sa.Column("gps_accuracy_m", sa.Float(), nullable=True))
        batch.add_column(sa.Column("captured_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(
            sa.Column("location_source", sa.String(length=16), server_default="manual", nullable=False)
        )
        batch.add_column(
            sa.Column("location_verified", sa.Boolean(), server_default=sa.false(), nullable=False)
        )

    with op.batch_alter_table("report_images") as batch:
        batch.add_column(
            sa.Column("image_role", sa.String(length=16), server_default="context", nullable=False)
        )
        batch.add_column(sa.Column("captured_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("redacted_storage_provider", sa.String(length=20), nullable=True))
        batch.add_column(sa.Column("redacted_storage_path", sa.String(length=500), nullable=True))
        batch.add_column(
            sa.Column("redaction_status", sa.String(length=20), server_default="pending", nullable=False)
        )
        batch.add_column(sa.Column("redaction_summary", sa.JSON(), nullable=True))

    with op.batch_alter_table("notifications") as batch:
        batch.add_column(sa.Column("event_type", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("channels", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("metadata_json", sa.JSON(), nullable=True))
        batch.create_index("ix_notifications_event_type", ["event_type"], unique=False)

    op.create_table(
        "citizen_ticket_feedback",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("ticket_id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("feedback_type", sa.String(length=24), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "feedback_type IN ('confirm_repair', 'dispute_repair')",
            name="ck_citizen_ticket_feedback_type",
        ),
        sa.ForeignKeyConstraint(["ticket_id"], ["damage_tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_citizen_ticket_feedback_ticket_id", "citizen_ticket_feedback", ["ticket_id"], unique=False)
    op.create_index("ix_citizen_ticket_feedback_report_id", "citizen_ticket_feedback", ["report_id"], unique=False)
    op.create_index("ix_citizen_ticket_feedback_user_id", "citizen_ticket_feedback", ["user_id"], unique=False)
    op.create_index(
        "ix_citizen_ticket_feedback_ticket_created",
        "citizen_ticket_feedback",
        ["ticket_id", "created_at"],
        unique=False,
    )


def downgrade():
    op.drop_index("ix_citizen_ticket_feedback_ticket_created", table_name="citizen_ticket_feedback")
    op.drop_index("ix_citizen_ticket_feedback_user_id", table_name="citizen_ticket_feedback")
    op.drop_index("ix_citizen_ticket_feedback_report_id", table_name="citizen_ticket_feedback")
    op.drop_index("ix_citizen_ticket_feedback_ticket_id", table_name="citizen_ticket_feedback")
    op.drop_table("citizen_ticket_feedback")

    with op.batch_alter_table("notifications") as batch:
        batch.drop_index("ix_notifications_event_type")
        batch.drop_column("metadata_json")
        batch.drop_column("channels")
        batch.drop_column("event_type")

    with op.batch_alter_table("report_images") as batch:
        batch.drop_column("redaction_summary")
        batch.drop_column("redaction_status")
        batch.drop_column("redacted_storage_path")
        batch.drop_column("redacted_storage_provider")
        batch.drop_column("captured_at")
        batch.drop_column("image_role")

    with op.batch_alter_table("reports") as batch:
        batch.drop_column("location_verified")
        batch.drop_column("location_source")
        batch.drop_column("captured_at")
        batch.drop_column("gps_accuracy_m")
