"""Typed repository helpers for Spark runs, procedural playbooks, and evals."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, desc, select
from sqlalchemy.orm import defer

from optz_spark.contracts import (
    AgentTraceEvent,
    DiagnosisReport,
    EvalScorecard,
    PatchDiff,
    TelemetryReport,
)
from optz_spark.db.models import (
    AskAIMessageRecord,
    EvalRunRecord,
    ProceduralPlaybookRecord,
    SparkRunRecord,
)
from optz_spark.db.session import session_scope


def create_run_record(
    *,
    run_id: str,
    tenant_id: str,
    job_id: str,
    variant: str = "baseline",
    parent_run_id: str | None = None,
) -> SparkRunRecord:
    """Insert a new queued Spark run record.

    Args:
        run_id: Unique run identifier.
        tenant_id: Authenticated tenant identifier.
        job_id: Curated Spark 3.5 job identifier.
        variant: ``baseline`` or ``patched``.
        parent_run_id: Optional baseline run_id when re-running patched.

    Returns:
        Created SparkRunRecord.
    """
    record = SparkRunRecord(
        run_id=run_id,
        tenant_id=tenant_id,
        job_id=job_id,
        variant=variant,
        parent_run_id=parent_run_id,
        status="QUEUED",
        stage_message="Queued for Spark 3.5 execution",
    )
    with session_scope() as session:
        session.add(record)
    return record


def update_run_stage(
    run_id: str,
    *,
    status: str,
    stage_message: str,
    app_id: str | None = None,
    telemetry_report: TelemetryReport | None = None,
    diagnosis_report: DiagnosisReport | None = None,
    trace_events: list[AgentTraceEvent] | None = None,
    cost_usd: float | None = None,
    total_tokens: int | None = None,
    critic_retries: int | None = None,
    error_message: str | None = None,
    completed: bool = False,
) -> SparkRunRecord | None:
    """Update run status, telemetry, diagnosis, and trace payloads.

    Args:
        run_id: Target run identifier.
        status: Lifecycle status (``SPARK_RUNNING``, ``LOGS_PARSED``,
            ``AGENTS_DIAGNOSING``, ``READY``, ``FAILED``).
        stage_message: Human-readable progress description.
        app_id: Optional Spark application ID.
        telemetry_report: Optional scrubbed TelemetryReport.
        diagnosis_report: Optional verified DiagnosisReport.
        trace_events: Optional list of AgentTraceEvent objects.
        cost_usd: Optional cumulative LLM cost in USD.
        total_tokens: Optional cumulative token usage.
        critic_retries: Optional Critic retry count.
        error_message: Optional error string on failure.
        completed: Set ``completed_at`` to UTC now when True.

    Returns:
        Updated SparkRunRecord or None if missing.
    """
    with session_scope() as session:
        record = session.get(SparkRunRecord, run_id)
        if record is None:
            return None
        record.status = status
        record.stage_message = stage_message
        if app_id is not None:
            record.app_id = app_id
        if telemetry_report is not None:
            record.telemetry_report_json = telemetry_report.model_dump_json()
            record.duration_ms = float(telemetry_report.application.duration_ms)
            record.disk_spill_bytes = int(
                telemetry_report.efficiency.total_disk_spill_bytes
            )
            record.app_id = telemetry_report.application.app_id
        if diagnosis_report is not None:
            record.diagnosis_report_json = diagnosis_report.model_dump_json()
            record.verified = bool(diagnosis_report.verified)
        if trace_events is not None:
            record.trace_events_json = json.dumps(
                [e.model_dump(mode="json") for e in trace_events]
            )
        if cost_usd is not None:
            record.cost_usd = round(float(cost_usd), 6)
        if total_tokens is not None:
            record.total_tokens = int(total_tokens)
        if critic_retries is not None:
            record.critic_retries = int(critic_retries)
        if error_message is not None:
            record.error_message = error_message
        if completed:
            record.completed_at = datetime.now(UTC)
        return record


_IN_FLIGHT_STATUSES: tuple[str, ...] = (
    "QUEUED",
    "SPARK_RUNNING",
    "LOGS_PARSED",
    "AGENTS_DIAGNOSING",
)


def reconcile_stale_runs(max_age_minutes: int = 15) -> int:
    """Mark orphaned in-flight runs older than ``max_age_minutes`` as FAILED.

    Prevents runs interrupted by worker restarts or timeouts from remaining
    permanently stuck in active status in the Jobs and Runs views.

    Args:
        max_age_minutes: Age threshold in minutes before marking stale.

    Returns:
        Number of stale run records reconciled.
    """
    cutoff = datetime.now(UTC) - timedelta(minutes=max_age_minutes)
    updated = 0
    with session_scope() as session:
        stmt = select(SparkRunRecord).where(
            SparkRunRecord.status.in_(_IN_FLIGHT_STATUSES)
        )
        for rec in session.scalars(stmt).all():
            created = (
                rec.created_at.replace(tzinfo=UTC)
                if rec.created_at.tzinfo is None
                else rec.created_at
            )
            if created < cutoff:
                rec.status = "FAILED"
                rec.stage_message = "Run interrupted before completion"
                if not rec.error_message:
                    rec.error_message = (
                        "Run timed out or worker restarted before completion."
                    )
                rec.completed_at = datetime.now(UTC)
                updated += 1
    return updated


def get_run_record(
    run_id: str, tenant_id: str | None = None
) -> SparkRunRecord | None:
    """Fetch a run record, enforcing tenant ownership when provided.

    Args:
        run_id: Run identifier.
        tenant_id: Optional tenant isolation guard.

    Returns:
        Matching SparkRunRecord or None.
    """
    reconcile_stale_runs()
    with session_scope() as session:
        record = session.get(SparkRunRecord, run_id)
        if record is None:
            return None
        if tenant_id is not None and record.tenant_id != tenant_id:
            return None
        return record


def list_run_records(
    tenant_id: str,
    limit: int = 25,
    *,
    job_id: str | None = None,
    offset: int = 0,
) -> list[SparkRunRecord]:
    """List recent Spark runs owned by ``tenant_id`` newest first.

    Defers ``trace_events_json`` because summary list responses do not need
    per-step agent trace payloads.

    Args:
        tenant_id: Authenticated tenant identifier.
        limit: Maximum number of records.
        job_id: Optional Spark job ID filter.
        offset: Number of newest rows to skip for pagination.

    Returns:
        List of SparkRunRecord objects.
    """
    reconcile_stale_runs()
    with session_scope() as session:
        stmt = (
            select(SparkRunRecord)
            .options(defer(SparkRunRecord.trace_events_json))
            .where(SparkRunRecord.tenant_id == tenant_id)
        )
        if job_id:
            stmt = stmt.where(SparkRunRecord.job_id == job_id)
        stmt = (
            stmt.order_by(desc(SparkRunRecord.created_at))
            .offset(max(0, offset))
            .limit(max(1, min(limit, 500)))
        )
        return list(session.scalars(stmt).all())


def save_verified_playbook(
    *,
    tenant_id: str,
    job_id: str,
    bottleneck_id: str,
    rule_ids: list[str],
    patch: PatchDiff,
    verified_speedup_ratio: float | None = None,
) -> ProceduralPlaybookRecord:
    """Persist a verified procedural optimization playbook in PostgreSQL.

    Args:
        tenant_id: Tenant isolation identifier.
        job_id: Spark job identifier.
        bottleneck_id: Primary bottleneck family (e.g. ``BN-01``).
        rule_ids: Detection rule identifiers mitigated.
        patch: SHACL-validated PatchDiff.
        verified_speedup_ratio: Optional measured before/after speedup ratio.

    Returns:
        Created ProceduralPlaybookRecord.
    """
    record = ProceduralPlaybookRecord(
        playbook_id=f"pb-{uuid.uuid4().hex[:10]}",
        tenant_id=tenant_id,
        job_id=job_id,
        bottleneck_id=bottleneck_id,
        rule_ids_json=json.dumps(rule_ids),
        patch_diff_json=patch.model_dump_json(),
        verified_speedup_ratio=verified_speedup_ratio,
    )
    with session_scope() as session:
        session.add(record)
    return record


def list_verified_playbooks(
    *,
    tenant_id: str,
    bottleneck_id: str | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Query verified procedural playbooks scoped to ``tenant_id``.

    Args:
        tenant_id: Tenant isolation identifier.
        bottleneck_id: Optional bottleneck family filter.
        limit: Maximum number of playbooks.

    Returns:
        Serialized playbook summaries.
    """
    with session_scope() as session:
        stmt = select(ProceduralPlaybookRecord).where(
            ProceduralPlaybookRecord.tenant_id == tenant_id
        )
        if bottleneck_id:
            stmt = stmt.where(
                ProceduralPlaybookRecord.bottleneck_id == bottleneck_id
            )
        stmt = stmt.order_by(desc(ProceduralPlaybookRecord.created_at)).limit(
            max(1, min(limit, 20))
        )
        rows = list(session.scalars(stmt).all())
        return [
            {
                "playbook_id": r.playbook_id,
                "job_id": r.job_id,
                "bottleneck_id": r.bottleneck_id,
                "rule_ids": json.loads(r.rule_ids_json),
                "patch": json.loads(r.patch_diff_json),
                "verified_speedup_ratio": r.verified_speedup_ratio,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]


def save_eval_scorecard(scorecard: EvalScorecard) -> EvalRunRecord:
    """Persist an 8-layer EvalScorecard snapshot in PostgreSQL.

    Args:
        scorecard: Validated EvalScorecard contract.

    Returns:
        Persisted EvalRunRecord.
    """
    record = EvalRunRecord(
        eval_run_id=scorecard.run_id,
        overall_passed=scorecard.overall_passed,
        total_cost_usd=scorecard.total_cost_usd,
        scorecard_json=scorecard.model_dump_json(),
    )
    with session_scope() as session:
        session.merge(record)
    return record


def get_latest_eval_scorecard() -> EvalScorecard | None:
    """Load the most recent persisted EvalScorecard from PostgreSQL.

    Returns:
        Latest EvalScorecard or None if no evaluation has been persisted.
    """
    with session_scope() as session:
        stmt = (
            select(EvalRunRecord)
            .order_by(desc(EvalRunRecord.created_at))
            .limit(1)
        )
        row = session.scalars(stmt).first()
        if row is None:
            return None
        return EvalScorecard.model_validate_json(row.scorecard_json)


def save_ask_ai_message(
    *,
    tenant_id: str,
    username: str,
    scope: str,
    question: str,
    response_json: str,
    run_id: str | None = None,
    job_id: str | None = None,
) -> AskAIMessageRecord:
    """Persist a single Ask AI Q&A turn scoped to tenant, user, and context."""
    record = AskAIMessageRecord(
        message_id=f"msg-{uuid.uuid4().hex[:12]}",
        tenant_id=tenant_id,
        username=username,
        scope=scope,
        run_id=run_id,
        job_id=job_id,
        question=question,
        response_json=response_json,
    )
    with session_scope() as session:
        session.add(record)
    return record


def list_ask_ai_messages(
    *,
    tenant_id: str,
    username: str,
    scope: str | None = None,
    run_id: str | None = None,
    job_id: str | None = None,
    limit: int = 50,
) -> list[AskAIMessageRecord]:
    """Return persisted Ask AI turns ordered oldest-first for a chat thread."""
    with session_scope() as session:
        stmt = select(AskAIMessageRecord).where(
            AskAIMessageRecord.tenant_id == tenant_id,
            AskAIMessageRecord.username == username,
        )
        if scope:
            stmt = stmt.where(AskAIMessageRecord.scope == scope)
            if scope == "current_run" and run_id:
                stmt = stmt.where(AskAIMessageRecord.run_id == run_id)
            elif scope == "current_job" and job_id:
                stmt = stmt.where(AskAIMessageRecord.job_id == job_id)
        else:
            if run_id:
                stmt = stmt.where(AskAIMessageRecord.run_id == run_id)
            if job_id:
                stmt = stmt.where(AskAIMessageRecord.job_id == job_id)

        stmt = stmt.order_by(desc(AskAIMessageRecord.created_at)).limit(
            max(1, min(limit, 200))
        )
        rows = list(session.scalars(stmt).all())
        rows.reverse()
        return rows


def clear_ask_ai_messages(
    *,
    tenant_id: str,
    username: str,
    scope: str | None = None,
    run_id: str | None = None,
    job_id: str | None = None,
) -> int:
    """Clear persisted Ask AI turns for the active scope/thread."""
    with session_scope() as session:
        stmt = delete(AskAIMessageRecord).where(
            AskAIMessageRecord.tenant_id == tenant_id,
            AskAIMessageRecord.username == username,
        )
        if scope:
            stmt = stmt.where(AskAIMessageRecord.scope == scope)
            if scope == "current_run" and run_id:
                stmt = stmt.where(AskAIMessageRecord.run_id == run_id)
            elif scope == "current_job" and job_id:
                stmt = stmt.where(AskAIMessageRecord.job_id == job_id)
        elif run_id:
            stmt = stmt.where(AskAIMessageRecord.run_id == run_id)
        elif job_id:
            stmt = stmt.where(AskAIMessageRecord.job_id == job_id)
        result = session.execute(stmt)
        return int(getattr(result, "rowcount", 0) or 0)
