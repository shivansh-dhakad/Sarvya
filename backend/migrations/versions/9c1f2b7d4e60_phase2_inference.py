"""phase 2 inference tables and report processing columns

Revision ID: 9c1f2b7d4e60
Revises: 5e6523085511
Create Date: 2026-12-27 20:15:00.000000

Adds:
  * inference_jobs        - durable job tracker + transactional outbox record
  * inference_predictions - one stored prediction per report image
  * inference_workers     - worker heartbeat for health monitoring
  * reports.processing_status / requires_manual_review / manual_review_*
"""
from alembic import op
import sqlalchemy as sa

revision = "9c1f2b7d4e60"
down_revision = "5e6523085511"
branch_labels = None
depends_on = None


def _enum(values: list[str], name: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, length=32)


JOB_STATUS = _enum(["pending", "queued", "running", "succeeded", "failed"], "inferencejobstatus")
PREDICTION_STATUS = _enum(["completed", "failed"], "predictionstatus")
PREDICTION_DECISION = _enum(
    ["damage_detected", "no_damage_detected", "manual_review", "failed"], "predictiondecision"
)
WORKER_STATUS = _enum(["starting", "idle", "busy", "stopped"], "workerstatus")
PROCESSING_STATUS = _enum(
    ["no_images", "queued", "processing", "completed", "failed"], "reportprocessingstatus"
)


def upgrade():
    # ------------------------------------------------------------------ inference_jobs
    op.create_table(
        "inference_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_key", sa.String(length=120), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("report_image_id", sa.Uuid(), nullable=False),
        sa.Column("status", JOB_STATUS, server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("worker_id", sa.String(length=120), nullable=True),
        sa.Column("rq_job_id", sa.String(length=120), nullable=True),
        sa.Column("enqueued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["report_image_id"], ["report_images.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_key"),
        sa.UniqueConstraint("report_image_id"),
    )
    op.create_index("ix_inference_jobs_job_key", "inference_jobs", ["job_key"], unique=True)
    op.create_index("ix_inference_jobs_report_id", "inference_jobs", ["report_id"], unique=False)
    op.create_index("ix_inference_jobs_status", "inference_jobs", ["status"], unique=False)
    op.create_index("ix_inference_jobs_status_created", "inference_jobs", ["status", "created_at"], unique=False)
    op.create_index("ix_inference_jobs_report_status", "inference_jobs", ["report_id", "status"], unique=False)

    # ------------------------------------------------------------------ inference_predictions
    op.create_table(
        "inference_predictions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("report_image_id", sa.Uuid(), nullable=False),
        sa.Column("status", PREDICTION_STATUS, server_default="completed", nullable=False),
        sa.Column("decision", PREDICTION_DECISION, server_default="no_damage_detected", nullable=False),
        sa.Column("detected_damage", sa.Boolean(), nullable=True),
        sa.Column("detected_damage_type", sa.String(length=16), nullable=True),
        sa.Column("damage_categories", sa.JSON(), nullable=False),
        sa.Column("class_labels", sa.JSON(), nullable=False),
        sa.Column("bounding_boxes", sa.JSON(), nullable=False),
        sa.Column("confidence_scores", sa.JSON(), nullable=False),
        sa.Column("ensemble_metadata", sa.JSON(), nullable=False),
        sa.Column("model_versions", sa.JSON(), nullable=False),
        sa.Column("inference_duration_ms", sa.Float(), nullable=True),
        sa.Column("image_quality_warnings", sa.JSON(), nullable=False),
        sa.Column("decision_reasons", sa.JSON(), nullable=False),
        sa.Column("requires_manual_review", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("decision_message", sa.String(length=500), nullable=True),
        sa.Column("image_width", sa.Integer(), nullable=True),
        sa.Column("image_height", sa.Integer(), nullable=True),
        sa.Column("annotated_preview_provider", sa.String(length=20), nullable=True),
        sa.Column("annotated_preview_path", sa.String(length=500), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("attempt", sa.Integer(), server_default="1", nullable=False),
        sa.Column("worker_id", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["inference_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["report_image_id"], ["report_images.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id"),
        sa.UniqueConstraint("report_image_id"),
        sa.UniqueConstraint("report_id", "report_image_id", name="uq_inference_predictions_report_image"),
    )
    op.create_index("ix_inference_predictions_job_id", "inference_predictions", ["job_id"], unique=True)
    op.create_index("ix_inference_predictions_report_id", "inference_predictions", ["report_id"], unique=False)
    op.create_index(
        "ix_inference_predictions_report_image_id", "inference_predictions", ["report_image_id"], unique=True
    )

    # ------------------------------------------------------------------ inference_workers
    op.create_table(
        "inference_workers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("worker_id", sa.String(length=120), nullable=False),
        sa.Column("hostname", sa.String(length=120), nullable=True),
        sa.Column("pid", sa.Integer(), nullable=True),
        sa.Column("device", sa.String(length=40), nullable=True),
        sa.Column("queue_backend", sa.String(length=20), nullable=True),
        sa.Column("status", WORKER_STATUS, server_default="starting", nullable=False),
        sa.Column("engine_loaded", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("model_versions", sa.JSON(), nullable=False),
        sa.Column("current_job_id", sa.String(length=80), nullable=True),
        sa.Column("processed_jobs", sa.Integer(), server_default="0", nullable=False),
        sa.Column("failed_jobs", sa.Integer(), server_default="0", nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("worker_id"),
    )
    op.create_index("ix_inference_workers_worker_id", "inference_workers", ["worker_id"], unique=True)

    # ------------------------------------------------------------------ reports (Phase 2 columns)
    with op.batch_alter_table("reports") as batch:
        batch.add_column(
            sa.Column("processing_status", PROCESSING_STATUS, server_default="no_images", nullable=False)
        )
        batch.add_column(
            sa.Column("requires_manual_review", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch.add_column(sa.Column("manual_review_requested_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("manual_review_reason", sa.String(length=500), nullable=True))
        batch.add_column(sa.Column("manual_review_requested_by", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_reports_manual_review_requested_by_users",
            "users",
            ["manual_review_requested_by"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index("ix_reports_processing_status", ["processing_status"], unique=False)


def downgrade():
    with op.batch_alter_table("reports") as batch:
        batch.drop_index("ix_reports_processing_status")
        batch.drop_constraint("fk_reports_manual_review_requested_by_users", type_="foreignkey")
        batch.drop_column("manual_review_requested_by")
        batch.drop_column("manual_review_reason")
        batch.drop_column("manual_review_requested_at")
        batch.drop_column("requires_manual_review")
        batch.drop_column("processing_status")

    op.drop_index("ix_inference_workers_worker_id", table_name="inference_workers")
    op.drop_table("inference_workers")

    op.drop_index("ix_inference_predictions_report_image_id", table_name="inference_predictions")
    op.drop_index("ix_inference_predictions_report_id", table_name="inference_predictions")
    op.drop_index("ix_inference_predictions_job_id", table_name="inference_predictions")
    op.drop_table("inference_predictions")

    op.drop_index("ix_inference_jobs_report_status", table_name="inference_jobs")
    op.drop_index("ix_inference_jobs_status_created", table_name="inference_jobs")
    op.drop_index("ix_inference_jobs_status", table_name="inference_jobs")
    op.drop_index("ix_inference_jobs_report_id", table_name="inference_jobs")
    op.drop_index("ix_inference_jobs_job_key", table_name="inference_jobs")
    op.drop_table("inference_jobs")
