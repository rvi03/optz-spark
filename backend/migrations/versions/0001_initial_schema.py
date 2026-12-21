"""Initial Optz-Spark metadata schema for runs, playbooks, and evals."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create spark_runs, procedural_playbooks, and eval_runs tables."""
    op.create_table(
        "spark_runs",
        sa.Column("run_id", sa.String(length=64), primary_key=True),
        sa.Column("tenant_id", sa.String(length=128), nullable=False),
        sa.Column("job_id", sa.String(length=128), nullable=False),
        sa.Column(
            "variant", sa.String(length=32), nullable=False, server_default="baseline"
        ),
        sa.Column(
            "parent_run_id",
            sa.String(length=64),
            sa.ForeignKey("spark_runs.run_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "status", sa.String(length=32), nullable=False, server_default="QUEUED"
        ),
        sa.Column(
            "stage_message",
            sa.String(length=255),
            nullable=False,
            server_default="Queued",
        ),
        sa.Column("app_id", sa.String(length=128), nullable=True),
        sa.Column(
            "duration_ms", sa.Float(), nullable=False, server_default="0"
        ),
        sa.Column(
            "disk_spill_bytes", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "verified", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("cost_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column(
            "total_tokens", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "critic_retries", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("telemetry_report_json", sa.Text(), nullable=True),
        sa.Column("diagnosis_report_json", sa.Text(), nullable=True),
        sa.Column(
            "trace_events_json", sa.Text(), nullable=False, server_default="[]"
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_spark_runs_tenant_id", "spark_runs", ["tenant_id"])
    op.create_index("ix_spark_runs_job_id", "spark_runs", ["job_id"])
    op.create_index("ix_spark_runs_status", "spark_runs", ["status"])

    op.create_table(
        "procedural_playbooks",
        sa.Column("playbook_id", sa.String(length=64), primary_key=True),
        sa.Column("tenant_id", sa.String(length=128), nullable=False),
        sa.Column("job_id", sa.String(length=128), nullable=False),
        sa.Column("bottleneck_id", sa.String(length=32), nullable=False),
        sa.Column(
            "rule_ids_json", sa.Text(), nullable=False, server_default="[]"
        ),
        sa.Column("patch_diff_json", sa.Text(), nullable=False),
        sa.Column("verified_speedup_ratio", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_procedural_playbooks_tenant_id",
        "procedural_playbooks",
        ["tenant_id"],
    )
    op.create_index(
        "ix_procedural_playbooks_bottleneck_id",
        "procedural_playbooks",
        ["bottleneck_id"],
    )

    op.create_table(
        "eval_runs",
        sa.Column("eval_run_id", sa.String(length=64), primary_key=True),
        sa.Column("overall_passed", sa.Boolean(), nullable=False),
        sa.Column(
            "total_cost_usd", sa.Float(), nullable=False, server_default="0"
        ),
        sa.Column("scorecard_json", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade() -> None:
    """Drop initial Optz-Spark tables."""
    op.drop_table("eval_runs")
    op.drop_table("procedural_playbooks")
    op.drop_table("spark_runs")
