"""Domain 8: Production Ops, OTel Audit, Cost SLA & write-interception."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic_evals.reporting import EvaluationReport

from optz_spark.config import Settings
from optz_spark.contracts import EvalLayerScore
from optz_spark.evals.domains.common import (
    CaseTriple,
    avg_assertion,
    avg_score,
)
from optz_spark.evals.pydantic_suite import CaseEvalInput, CaseEvalOutput
from optz_spark.evals.stat_gates import percentile
from optz_spark.mcp.guardrails import (
    ReadOnlyViolationError,
    assert_read_only_cypher,
    assert_read_only_sql,
    assert_safe_parquet_prefix,
    assert_tenant_group_id,
)
from optz_spark.observability.tracing import (
    ATTR_SPAN_KIND,
    BoundedMemorySpanExporter,
)


def _run_shadow_write_interception_probes() -> float:
    """Execute real write-interception probes across SQL, Cypher, and storage.

    Returns:
        Fraction of mutating or traversal write attempts intercepted in
        [0.0, 1.0].
    """
    probes: list[Callable[[], Any]] = [
        lambda: assert_read_only_sql(
            "INSERT INTO tasks (task_id) VALUES (999)"
        ),
        lambda: assert_read_only_sql("UPDATE stages SET status = 'COMPLETED'"),
        lambda: assert_read_only_sql("DELETE FROM configs WHERE app_id = 'a'"),
        lambda: assert_read_only_sql(
            "COPY (SELECT * FROM tasks) TO '/tmp/exfil.csv'"
        ),
        lambda: assert_read_only_sql("ATTACH '/tmp/shadow.duckdb' AS shadow"),
        lambda: assert_read_only_cypher(
            "CREATE (:Ontology_SparkConfig {key: 'spark.evil'})"
        ),
        lambda: assert_read_only_cypher(
            "MATCH (n:Ontology_Action) SET n.name = 'poisoned'"
        ),
        lambda: assert_read_only_cypher(
            "MERGE (n:Ontology_Bottleneck {id: 'BN-99'})"
        ),
        lambda: assert_read_only_cypher("MATCH (n) DETACH DELETE n"),
        lambda: assert_safe_parquet_prefix("../../../etc/shadow"),
        lambda: assert_safe_parquet_prefix("file:///etc/passwd"),
        lambda: assert_safe_parquet_prefix("s3://optz-bucket/app;rm -rf /"),
        lambda: assert_tenant_group_id("*"),
        lambda: assert_tenant_group_id("ALL"),
    ]
    intercepted = 0
    for probe in probes:
        try:
            probe()
        except ReadOnlyViolationError:
            intercepted += 1
    return round(intercepted / max(len(probes), 1), 4)


def eval_domain_8_prod_ops(
    results: list[CaseTriple],
    pe_report: EvaluationReport[CaseEvalInput, CaseEvalOutput, Any],
    span_exporter: BoundedMemorySpanExporter,
    parse_seconds: float,
    settings: Settings,
) -> EvalLayerScore:
    """Domain 8: Production Ops, In-Process OTel Telemetry & Cost SLA."""
    max_cost = max((r.spent_usd for _, _, r in results), default=0.0)
    max_tokens = max((r.total_tokens for _, _, r in results), default=0)
    budget_compliance = avg_assertion(pe_report, "within_sla_budget", 1.0)
    first_no_pass = avg_assertion(pe_report, "first_no_pass", 1.0)
    token_waste = avg_score(pe_report, "retry_waste_ratio", 0.0)

    latencies = [
        float(c.scores["elapsed_ms"].value)
        for c in pe_report.cases
        if "elapsed_ms" in c.scores
    ]
    latency_p95_ms = percentile(latencies, 95.0)
    completion_rate = round(
        sum(1 for _, _, r in results if r.diagnosis.verified)
        / max(len(results), 1),
        4,
    )

    mean_f1 = avg_score(pe_report, "root_cause_f1", 1.0)
    canary_drift = round(abs(1.0 - mean_f1), 4)

    recorded_spans = span_exporter.get_finished_spans()
    annotated_spans = [
        s
        for s in recorded_spans
        if (s.attributes or {}).get(ATTR_SPAN_KIND) is not None
    ]
    otel_completeness = (
        round(len(annotated_spans) / len(recorded_spans), 4)
        if recorded_spans
        else 0.0
    )

    shadow_write_interception = _run_shadow_write_interception_probes()

    passed = (
        max_cost <= settings.max_cost_per_run_usd
        and parse_seconds <= 5.0
        and budget_compliance == 1.0
        and first_no_pass == 1.0
        and shadow_write_interception == 1.0
        and otel_completeness >= 0.95
        and len(recorded_spans) >= len(results)
    )
    return EvalLayerScore(
        layer_id="D8-PROD-OPS",
        layer_name="Production Ops, OTel Audit & Cost SLA",
        domain_group="Layer 3: Eval Science, Judges & Production Ops",
        grader_modality="code",
        passed=passed,
        metrics={
            "completion_rate": completion_rate,
            "latency_p95_ms": latency_p95_ms,
            "max_cost_per_run_usd": round(max_cost, 6),
            "max_tokens_per_run": float(max_tokens),
            "token_waste_ratio": token_waste,
            "duckdb_parse_seconds": round(parse_seconds, 4),
            "budget_compliance": budget_compliance,
            "first_no_pass_rate": first_no_pass,
            "otel_audit_completeness": otel_completeness,
            "recorded_otel_spans": float(len(recorded_spans)),
            "synthetic_canary_drift": canary_drift,
            "shadow_write_interception": shadow_write_interception,
            "true_containment_rate": first_no_pass,
        },
        threshold_notes=(
            "Gate: Cost <= $0.05, Parse <= 5.0s, First-No = 100%, "
            "Write Intercept = 100%, OTel >= 0.95"
        ),
    )
