"""Live integration tests against Docker Compose services ($0 OpenAI spend)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from optz_spark.config import get_settings
from optz_spark.contracts import TelemetryReport
from optz_spark.health import check_all_services
from optz_spark.memory import BiTemporalMemoryStore
from optz_spark.ontology import OntologyGraphStore
from optz_spark.rag import SparkDocsHybridRAG

CANARIES = (
    "AKIAIOSFODNN7EXAMPLE",
    "super_secret_pw_99",
    "canary.auditor@example.com",
)


@pytest.mark.integration
def test_all_docker_services_are_healthy_and_s3_parity_passes() -> None:
    statuses = check_all_services()
    unhealthy = [s for s in statuses if not s.healthy]
    assert unhealthy == [], f"Unhealthy services: {unhealthy}"


@pytest.mark.integration
def test_neo4j_ontology_causal_and_conflict_traversal() -> None:
    with OntologyGraphStore() as store:
        stats = store.get_ontology_stats()
        assert stats["Ontology_SparkConfig"] >= 60
        assert stats["Ontology_DocSection"] >= 26
        assert stats["Ontology_Symptom"] == 14
        assert stats["Ontology_RootCause"] == 10
        assert stats["Ontology_ConfigDependencyRule"] == 16
        assert stats["Ontology_ConfigConflictRule"] == 15

        paths = store.trace_rule_to_actions("DR-01")
        assert len(paths) >= 1
        top = paths[0]
        assert top["bottleneck_family"] == "BN-01"
        assert "spark.sql.adaptive.skewJoin.enabled" in top["config_keys"]
        assert (
            "docs/sql-performance-tuning.md#optimizing-skew-join"
            in top["doc_anchors"]
        )

        rels = store.get_config_relationships(
            [
                "spark.sql.adaptive.skewJoin.enabled",
                "spark.sql.adaptive.coalescePartitions.minPartitionNum",
            ]
        )
        assert any(
            d["depends_on_config"] == "spark.sql.adaptive.enabled"
            for d in rels["dependencies"]
        )
        assert any(
            r["replacement_key"]
            == "spark.sql.adaptive.coalescePartitions.minPartitionSize"
            for r in rels["replacements"]
        )


@pytest.mark.integration
def test_qdrant_hybrid_rag_returns_verified_branch_35_citations() -> None:
    rag = SparkDocsHybridRAG()
    assert rag.collection_point_count() > 500

    skew_hits = rag.hybrid_search(
        "spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes "
        "optimizing skew join",
        top_k=5,
    )
    assert len(skew_hits) >= 1
    assert all(c.spark_version == "3.5" for c in skew_hits)
    assert any(
        c.doc_file == "docs/sql-performance-tuning.md"
        and "skew" in c.section_anchor
        for c in skew_hits
    )

    arrow_hits = rag.hybrid_search(
        "spark.sql.execution.pythonUDF.arrow.enabled Arrow Python UDFs",
        top_k=5,
    )
    assert len(arrow_hits) >= 1
    assert all(c.spark_version == "3.5" for c in arrow_hits)
    assert any(
        "spark.sql.execution.pythonUDF.arrow.enabled" in c.snippet
        or "spark.sql.execution.pythonUDF.arrow.enabled" in c.config_keys
        for c in arrow_hits
    )

    mem_res = rag.retrieve_with_crag(
        "spark.memory.storageFraction unified memory management spill",
        top_k=5,
    )
    assert len(mem_res.citations) >= 1
    assert any(
        c.doc_file in ("docs/configuration.md", "docs/tuning.md")
        for c in mem_res.citations
    )


@pytest.mark.integration
@pytest.mark.asyncio
async def test_graphiti_memory_tracks_runs_with_tenant_isolation() -> None:
    settings = get_settings()
    reports_dir = settings.repo_root / "data" / "telemetry-reports"
    baseline_path = reports_dir / "job-skew-issue_baseline.json"
    assert baseline_path.exists(), "Run job-skew-issue baseline first."

    baseline_report = TelemetryReport.model_validate_json(
        baseline_path.read_text(encoding="utf-8")
    )
    patched_report = baseline_report.model_copy(
        update={
            "run_variant": "patched",
            "application": baseline_report.application.model_copy(
                update={
                    "app_id": f"{baseline_report.application.app_id}-patched",
                    "duration_ms": max(
                        baseline_report.application.duration_ms * 0.4, 1000.0
                    ),
                }
            ),
            "findings": [],
        }
    )

    tenant_a = f"tenant-alpha-{int(datetime.now(UTC).timestamp())}"
    tenant_b = f"tenant-beta-{int(datetime.now(UTC).timestamp())}"
    t0 = datetime.now(UTC) - timedelta(minutes=10)
    t1 = datetime.now(UTC)

    memory = BiTemporalMemoryStore(settings)
    try:
        ep1 = await memory.record_telemetry_run(
            group_id=tenant_a, report=baseline_report, reference_time=t0
        )
        ep2 = await memory.record_telemetry_run(
            group_id=tenant_a, report=patched_report, reference_time=t1
        )
        assert ep1["edge_count"] >= 1
        assert ep2["edge_count"] >= 1

        facts_a = await memory.search_history(
            group_id=tenant_a, query="job-skew-issue patched baseline"
        )
        facts_b = await memory.search_history(
            group_id=tenant_b, query="job-skew-issue patched baseline"
        )

        assert len(facts_a) >= 1
        assert all(f["group_id"] == tenant_a for f in facts_a)
        assert facts_b == []
    finally:
        await memory.close()


@pytest.mark.integration
def test_all_six_spark_jobs_produced_scrubbed_telemetry_reports() -> None:
    settings = get_settings()
    reports_dir: Path = settings.repo_root / "data" / "telemetry-reports"
    expected_jobs = {
        "job-skew-issue": {"DR-01"},
        "job-memory-spill": {"DR-02"},
        "job-missed-broadcast": {"DR-06", "DR-03"},
        "job-small-files": {"DR-10", "DR-04"},
        "job-python-udf": {"DR-12"},
        "job-cache-pressure": {"DR-13", "DR-03"},
    }

    for job_id, expected_any in expected_jobs.items():
        report_path = reports_dir / f"{job_id}_baseline.json"
        assert report_path.exists(), f"Missing TelemetryReport: {report_path}"
        raw_text = report_path.read_text(encoding="utf-8")
        for canary in CANARIES:
            assert canary not in raw_text, (
                f"PII/secret canary '{canary}' leaked in {report_path}"
            )
        report = TelemetryReport.model_validate_json(raw_text)
        assert report.application.spark_version.startswith("3.5")
        assert report.scrub_audit.total_redactions >= 1
        found_rules = {f.rule_id for f in report.findings}
        assert found_rules & expected_any, (
            f"{job_id} expected one of {expected_any}, got {found_rules}"
        )


@pytest.mark.integration
def test_live_swarm_postgres_checkpoint_and_otel_tracing() -> None:
    from optz_spark.agents import SparkOptimizationSwarm
    from optz_spark.observability import (
        configure_tracing,
        flush_tracing,
        get_recorded_spans,
    )

    settings = get_settings()
    configure_tracing(settings=settings, force=True)
    report_path = (
        settings.repo_root
        / "data"
        / "telemetry-reports"
        / "job-skew-issue_baseline.json"
    )
    report = TelemetryReport.model_validate_json(
        report_path.read_text(encoding="utf-8")
    )

    swarm = SparkOptimizationSwarm(
        settings=settings, use_postgres_checkpointer=True
    )
    res = swarm.diagnose(
        report=report,
        tenant_id=f"tenant-live-{int(datetime.now(UTC).timestamp())}",
        use_live_stores=True,
    )
    assert res.checkpointer_backend == "postgres"
    assert res.diagnosis.verified is True
    assert res.diagnosis.patch is not None
    assert res.diagnosis.patch.shacl_validated is True
    assert res.spent_usd <= settings.max_cost_per_run_usd
    assert flush_tracing() is True
    assert len(get_recorded_spans()) >= 1


@pytest.mark.integration
def test_live_api_run_diagnose_sse_apply_patch_and_readonly_inspectors() -> (
    None
):
    from fastapi.testclient import TestClient

    from optz_spark.api import create_app

    settings = get_settings().model_copy(
        update={"celery_task_always_eager": True}
    )
    app = create_app(
        settings=settings,
        use_live_stores=True,
        use_celery_dispatch=False,
    )
    client = TestClient(app)

    login = client.post(
        "/api/v1/auth/login",
        json={
            "username": settings.demo_username,
            "password": settings.demo_password,
        },
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Trigger a real live Spark 3.5 workload via FastAPI Run & Diagnose.
    base_resp = client.post(
        "/api/v1/runs",
        json={"job_id": "job-python-udf", "variant": "baseline"},
        headers=headers,
    )
    assert base_resp.status_code == 202
    base_id = base_resp.json()["run_id"]
    assert base_resp.json()["status"] == "READY"

    ticket = client.post(
        f"/api/v1/runs/{base_id}/stream-ticket", headers=headers
    ).json()["ticket"]
    sse = client.get(f"/api/v1/runs/{base_id}/events?ticket={ticket}")
    assert sse.status_code == 200
    assert "SPARK_RUNNING" in sse.text
    assert "LOGS_PARSED" in sse.text
    assert "AGENTS_DIAGNOSING" in sse.text
    assert "READY" in sse.text

    # Trigger live Apply Patch & Re-Run and verify measurable speedup proof.
    patch_resp = client.post(
        f"/api/v1/runs/{base_id}/apply-patch", headers=headers
    )
    assert patch_resp.status_code == 202
    patched_id = patch_resp.json()["run_id"]
    detail = client.get(f"/api/v1/runs/{patched_id}", headers=headers).json()
    assert detail["run"]["status"] == "READY"
    assert detail["comparison"] is not None
    assert detail["comparison"]["speedup_ratio"] > 1.0

    # Verify read-only Architecture Explorer & Ask AI against live stores.
    for ep in (
        f"/api/v1/architecture/duckdb/{base_id}",
        "/api/v1/architecture/ontology",
        "/api/v1/architecture/memory?q=job-python-udf",
        "/api/v1/architecture/rag?q=pythonUDF.arrow.enabled",
        f"/api/v1/architecture/swarm/{base_id}",
    ):
        r = client.get(ep, headers=headers)
        assert r.status_code == 200, f"{ep} failed: {r.text}"
        assert r.json()["read_only"] is True

    ask = client.post(
        "/api/v1/ask-ai",
        json={
            "question": "Why was job-python-udf slow on Spark 3.5?",
            "scope": "current_run",
            "run_id": base_id,
        },
        headers=headers,
    )
    assert ask.status_code == 200
    assert len(ask.json()["citations"]) >= 1


@pytest.mark.integration
def test_live_eight_layer_eval_gate_against_qdrant_and_neo4j() -> None:
    from optz_spark.db import save_eval_scorecard
    from optz_spark.evals import run_eight_layer_eval

    scorecard = run_eight_layer_eval(
        mode="ci",
        use_live_stores=True,
        save_output=True,
    )
    save_eval_scorecard(scorecard)
    assert scorecard.overall_passed is True, scorecard.model_dump_json(indent=2)
    assert scorecard.total_cost_usd == 0.0
    assert len(scorecard.layers) == 8
