"""Async Spark 3.5 execution, telemetry, Graphiti, and LangGraph swarm tasks."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable
from typing import Any

from celery.exceptions import SoftTimeLimitExceeded

from optz_spark.agents.swarm import SparkOptimizationSwarm
from optz_spark.config import Settings, get_settings
from optz_spark.contracts import (
    AgentTraceEvent,
    DiagnosisReport,
    TelemetryReport,
)
from optz_spark.db.repository import (
    get_run_record,
    save_verified_playbook,
    update_run_stage,
)
from optz_spark.logging_utils import get_logger
from optz_spark.mcp import ontology_validate_configs
from optz_spark.memory.graphiti_memory import BiTemporalMemoryStore
from optz_spark.observability.metrics import METRICS
from optz_spark.observability.tracing import (
    flush_tracing,
    traced_span,
    use_extracted_trace_context,
)
from optz_spark.spark_runner import SparkJobRunner
from optz_spark.worker.celery_app import celery_app
from optz_spark.worker.events import publish_run_event

logger = get_logger(__name__)

ReportProvider = Callable[[str, str], TelemetryReport]


def _record_graphiti_best_effort(
    settings: Settings,
    tenant_id: str,
    report: TelemetryReport,
) -> None:
    """Persist bi-temporal Spark run episode into Graphiti without blocking."""

    async def _write() -> None:
        store = BiTemporalMemoryStore(settings)
        try:
            await store.record_telemetry_run(
                group_id=tenant_id,
                report=report,
            )
        finally:
            await store.close()

    try:
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(_write())
        finally:
            loop.close()
    except Exception as exc:
        logger.warning(
            "graphiti_record_skipped",
            tenant_id=tenant_id,
            app_id=report.application.app_id,
            error=str(exc),
        )


def _mark_run_failed_idempotent(
    *,
    run_id: str,
    error_message: str,
    cfg: Settings,
) -> None:
    """Transition a non-terminal run to FAILED idempotently and notify SSE."""
    existing = get_run_record(run_id)
    if existing is not None and existing.status == "READY":
        return
    update_run_stage(
        run_id,
        status="FAILED",
        stage_message=f"Execution failed: {error_message[:200]}",
        error_message=error_message[:1000],
        completed=True,
    )
    publish_run_event(
        run_id,
        "error",
        {"status": "FAILED", "error": error_message[:500]},
        cfg,
    )


def is_run_healthy_without_swarm(report: TelemetryReport) -> bool:
    """Return True when DuckDB telemetry and PySHACL find zero issues.

    Healthy runs (such as clean patched re-runs) skip LangGraph completely:
    zero agent instantiation, zero checkpointer writes, and $0.00 LLM spend.
    """
    if (
        len(report.findings) > 0
        or report.failure_count > 0
        or report.efficiency.total_disk_spill_bytes > 0
    ):
        return False
    shacl_res = ontology_validate_configs(report.spark_configs)
    return bool(shacl_res.get("valid", False))


def _build_clean_run_diagnosis(
    report: TelemetryReport,
) -> DiagnosisReport:
    """Build a deterministic verified DiagnosisReport for a clean Spark run."""
    return DiagnosisReport(
        diagnosis_id=f"diag-{uuid.uuid4().hex[:10]}",
        app_id=report.application.app_id,
        spark_version="3.5",
        verified=True,
        summary=(
            f"Run {report.application.app_id} completed cleanly in "
            f"{report.application.duration_ms / 1000.0:.1f}s with "
            f"zero critical Spark bottlenecks, zero disk spill, and "
            f"zero SHACL config violations. Agent swarm skipped."
        ),
        root_causes=[],
        patch=None,
        config_violations=[],
        citations=[],
    )


def execute_spark_run_pipeline(
    *,
    run_id: str,
    tenant_id: str,
    job_id: str,
    variant: str = "baseline",
    parent_run_id: str | None = None,
    use_live_stores: bool = True,
    settings: Settings | None = None,
    report_provider: ReportProvider | None = None,
    trace_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run Spark 3.5 job, scrub logs, update Graphiti, and run LangGraph swarm.

    Args:
        run_id: Persistent SparkRunRecord identifier.
        tenant_id: Tenant isolation identifier.
        job_id: Curated Spark 3.5 workload identifier.
        variant: ``baseline`` or ``patched``.
        parent_run_id: Optional baseline run_id for speedup calculation.
        use_live_stores: Connect to live Neo4j/Qdrant/Graphiti/Postgres when
            True.
        settings: Optional Settings override.
        report_provider: Optional callable ``(job_id, variant) -> Report`` for
            deterministic unit tests without Docker Spark.
        trace_headers: Optional W3C ``traceparent`` headers from FastAPI.

    Returns:
        Summary dictionary of completed run outcome.
    """
    cfg = settings or get_settings()
    t_start = time.perf_counter()

    with (
        use_extracted_trace_context(trace_headers),
        traced_span(
            "pipeline.run_and_diagnose",
            span_kind="CHAIN",
            attributes={
                "run.id": run_id,
                "tenant.id": tenant_id,
                "spark.job_id": job_id,
                "spark.variant": variant,
            },
        ),
    ):
        swarm: SparkOptimizationSwarm | None = None
        try:
            # Stage 1: Spark Running
            update_run_stage(
                run_id,
                status="SPARK_RUNNING",
                stage_message=(
                    f"Executing Apache Spark 3.5 workload '{job_id}' "
                    f"({variant})"
                ),
            )
            publish_run_event(
                run_id,
                "stage",
                {
                    "status": "SPARK_RUNNING",
                    "label": "Spark Running",
                    "job_id": job_id,
                    "variant": variant,
                },
                cfg,
            )

            if report_provider is not None:
                report = report_provider(job_id, variant)
            else:
                runner = SparkJobRunner(cfg)
                report = runner.run_and_analyze(job_id=job_id, variant=variant)

            # Stage 2: Logs Parsed
            update_run_stage(
                run_id,
                status="LOGS_PARSED",
                stage_message=(
                    f"Parsed & scrubbed {report.application.app_id} "
                    f"({len(report.findings)} findings)"
                ),
                telemetry_report=report,
            )
            publish_run_event(
                run_id,
                "stage",
                {
                    "status": "LOGS_PARSED",
                    "label": "Logs Parsed",
                    "app_id": report.application.app_id,
                    "duration_ms": report.application.duration_ms,
                    "findings_count": len(report.findings),
                    "redactions": report.scrub_audit.total_redactions,
                },
                cfg,
            )

            if use_live_stores:
                _record_graphiti_best_effort(cfg, tenant_id, report)

            # Compute verified before/after speedup if this is a patched re-run
            speedup_ratio: float | None = None
            if parent_run_id:
                parent = get_run_record(parent_run_id, tenant_id=tenant_id)
                if (
                    parent is not None
                    and parent.duration_ms > 0.0
                    and report.application.duration_ms > 0.0
                ):
                    speedup_ratio = round(
                        parent.duration_ms / report.application.duration_ms, 2
                    )

            # Skip LangGraph swarm when DuckDB + PySHACL find zero issues
            if is_run_healthy_without_swarm(report):
                clean_diag = _build_clean_run_diagnosis(report)
                skip_trace = [
                    AgentTraceEvent(
                        run_id=run_id,
                        step_index=1,
                        agent_name="diagnostics_gate",
                        event_type="swarm_skipped",
                        tool_name="ontology_validate_configs",
                        summary=(
                            "Skipped Agent Swarm: 0 DuckDB findings, 0 disk "
                            "spill, 0 failures, and 0 SHACL config violations."
                        ),
                        latency_ms=0.0,
                        token_count=0,
                        cost_usd=0.0,
                    )
                ]
                update_run_stage(
                    run_id,
                    status="READY",
                    stage_message="Clean run verified (swarm skipped)",
                    telemetry_report=report,
                    diagnosis_report=clean_diag,
                    trace_events=skip_trace,
                    cost_usd=0.0,
                    total_tokens=0,
                    critic_retries=0,
                    completed=True,
                )
                publish_run_event(
                    run_id,
                    "complete",
                    {
                        "status": "READY",
                        "label": "Ready",
                        "app_id": report.application.app_id,
                        "verified": True,
                        "duration_ms": report.application.duration_ms,
                        "speedup_ratio": speedup_ratio,
                        "cost_usd": 0.0,
                        "total_tokens": 0,
                        "llm_modes": [],
                    },
                    cfg,
                )
                METRICS.observe_spark_run(
                    job_id=job_id,
                    variant=variant,
                    duration_seconds=time.perf_counter() - t_start,
                )
                flush_tracing()
                return {
                    "run_id": run_id,
                    "status": "READY",
                    "app_id": report.application.app_id,
                    "verified": True,
                    "speedup_ratio": speedup_ratio,
                    "cost_usd": 0.0,
                    "llm_modes": [],
                }

            # Stage 3: Agents Diagnosing (only when issues/violations exist)
            update_run_stage(
                run_id,
                status="AGENTS_DIAGNOSING",
                stage_message="Multi-agent swarm investigating & verifying",
            )
            publish_run_event(
                run_id,
                "stage",
                {
                    "status": "AGENTS_DIAGNOSING",
                    "label": "Agents Diagnosing",
                    "app_id": report.application.app_id,
                },
                cfg,
            )

            def _on_trace(ev: AgentTraceEvent) -> None:
                publish_run_event(
                    run_id,
                    "agent_step",
                    ev.model_dump(mode="json"),
                    cfg,
                )

            swarm = SparkOptimizationSwarm(
                settings=cfg,
                use_postgres_checkpointer=use_live_stores,
            )
            swarm_res = swarm.diagnose(
                report=report,
                tenant_id=tenant_id,
                run_id=run_id,
                use_live_stores=use_live_stores,
                trace_callback=_on_trace,
            )

            # Persist verified procedural playbook
            if (
                swarm_res.diagnosis.verified
                and swarm_res.diagnosis.patch is not None
                and swarm_res.diagnosis.root_causes
            ):
                primary = swarm_res.diagnosis.root_causes[0]
                save_verified_playbook(
                    tenant_id=tenant_id,
                    job_id=job_id,
                    bottleneck_id=primary.bottleneck_id.value,
                    rule_ids=primary.rule_ids,
                    patch=swarm_res.diagnosis.patch,
                    verified_speedup_ratio=speedup_ratio,
                )

            # Stage 4: Ready
            update_run_stage(
                run_id,
                status="READY",
                stage_message="Critic-verified diagnosis ready",
                telemetry_report=report,
                diagnosis_report=swarm_res.diagnosis,
                trace_events=swarm_res.trace_events,
                cost_usd=swarm_res.spent_usd,
                total_tokens=swarm_res.total_tokens,
                critic_retries=swarm_res.critic_retries,
                completed=True,
            )
            publish_run_event(
                run_id,
                "complete",
                {
                    "status": "READY",
                    "label": "Ready",
                    "app_id": report.application.app_id,
                    "verified": swarm_res.diagnosis.verified,
                    "duration_ms": report.application.duration_ms,
                    "speedup_ratio": speedup_ratio,
                    "cost_usd": swarm_res.spent_usd,
                    "total_tokens": swarm_res.total_tokens,
                    "llm_modes": list(swarm_res.llm_modes),
                },
                cfg,
            )
            METRICS.observe_spark_run(
                job_id=job_id,
                variant=variant,
                duration_seconds=time.perf_counter() - t_start,
            )
            flush_tracing()
            return {
                "run_id": run_id,
                "status": "READY",
                "app_id": report.application.app_id,
                "verified": swarm_res.diagnosis.verified,
                "speedup_ratio": speedup_ratio,
                "cost_usd": swarm_res.spent_usd,
                "llm_modes": list(swarm_res.llm_modes),
            }
        except SoftTimeLimitExceeded as exc:
            logger.error("spark_run_pipeline_timeout", run_id=run_id)
            _mark_run_failed_idempotent(
                run_id=run_id,
                error_message="Spark run exceeded soft time limit.",
                cfg=cfg,
            )
            flush_tracing()
            raise RuntimeError("Spark run timed out.") from exc
        except Exception as exc:
            logger.exception("spark_run_pipeline_failed", run_id=run_id)
            _mark_run_failed_idempotent(
                run_id=run_id,
                error_message=str(exc),
                cfg=cfg,
            )
            flush_tracing()
            raise
        finally:
            if swarm is not None:
                swarm.close()


@celery_app.task(  # type: ignore[untyped-decorator]
    name="optz_spark.run_and_diagnose",
    acks_late=True,
    reject_on_worker_lost=True,
    soft_time_limit=300,
    time_limit=360,
)
def run_and_diagnose_task(
    run_id: str,
    tenant_id: str,
    job_id: str,
    variant: str = "baseline",
    parent_run_id: str | None = None,
    trace_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Celery task entry point for Spark 3.5 execution + multi-agent diagnosis.

    Args:
        run_id: Persistent SparkRunRecord ID.
        tenant_id: Authenticated tenant identifier.
        job_id: Curated Spark 3.5 workload identifier.
        variant: ``baseline`` or ``patched``.
        parent_run_id: Optional baseline run_id when re-running patched.
        trace_headers: Optional W3C traceparent propagation headers.

    Returns:
        Completed pipeline summary dict.
    """
    return execute_spark_run_pipeline(
        run_id=run_id,
        tenant_id=tenant_id,
        job_id=job_id,
        variant=variant,
        parent_run_id=parent_run_id,
        use_live_stores=True,
        trace_headers=trace_headers,
    )
