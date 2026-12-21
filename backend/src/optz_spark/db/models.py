"""SQLAlchemy 2.0 ORM models for Spark runs, playbooks, and eval scorecards."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for Optz-Spark relational models."""


class SparkRunRecord(Base):
    """Persisted Spark 3.5 run lifecycle, telemetry, diagnosis, and traces."""

    __tablename__ = "spark_runs"

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(128), index=True, nullable=False
    )
    job_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    variant: Mapped[str] = mapped_column(
        String(32), default="baseline", nullable=False
    )
    parent_run_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("spark_runs.run_id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(32), default="QUEUED", index=True, nullable=False
    )
    stage_message: Mapped[str] = mapped_column(
        String(255), default="Queued for execution", nullable=False
    )
    app_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    duration_ms: Mapped[float] = mapped_column(
        Float, default=0.0, nullable=False
    )
    disk_spill_bytes: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    verified: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_tokens: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    critic_retries: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    telemetry_report_json: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )
    diagnosis_report_json: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )
    trace_events_json: Mapped[str] = mapped_column(
        Text, default="[]", nullable=False
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ProceduralPlaybookRecord(Base):
    """Verified diagnostic playbooks persisted for tenant procedural memory."""

    __tablename__ = "procedural_playbooks"

    playbook_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(128), index=True, nullable=False
    )
    job_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    bottleneck_id: Mapped[str] = mapped_column(
        String(32), index=True, nullable=False
    )
    rule_ids_json: Mapped[str] = mapped_column(
        Text, default="[]", nullable=False
    )
    patch_diff_json: Mapped[str] = mapped_column(Text, nullable=False)
    verified_speedup_ratio: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class EvalRunRecord(Base):
    """Persisted 8-layer evaluation scorecard snapshots."""

    __tablename__ = "eval_runs"

    eval_run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    overall_passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    total_cost_usd: Mapped[float] = mapped_column(
        Float, default=0.0, nullable=False
    )
    scorecard_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class AskAIMessageRecord(Base):
    """Persisted Ask AI turn scoped by tenant, user, and context."""

    __tablename__ = "ask_ai_messages"

    message_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(128), index=True, nullable=False
    )
    username: Mapped[str] = mapped_column(
        String(128), index=True, nullable=False
    )
    scope: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    run_id: Mapped[str | None] = mapped_column(
        String(64), index=True, nullable=True
    )
    job_id: Mapped[str | None] = mapped_column(
        String(128), index=True, nullable=True
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    response_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
