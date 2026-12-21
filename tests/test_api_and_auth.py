"""Unit tests for FastAPI backend, JWT auth, SSE, and read-only guardrails."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from optz_spark.api import create_app
from optz_spark.config import Settings
from optz_spark.contracts import (
    ApplicationSummary,
    BottleneckFamily,
    DetectionFinding,
    EfficiencyMetrics,
    SeverityLevel,
    TelemetryReport,
)


def _fake_report_provider(job_id: str, variant: str) -> TelemetryReport:
    is_patched = variant == "patched"
    return TelemetryReport(
        job_id=job_id,
        run_variant=variant,
        parquet_prefix="",
        application=ApplicationSummary(
            app_id=f"app-api-{job_id}-{variant}",
            app_name=job_id,
            spark_version="3.5.5",
            start_time_ms=1000,
            end_time_ms=8000 if is_patched else 26000,
            duration_ms=7000.0 if is_patched else 25000.0,
            total_executor_cores=2,
            peak_executors=2,
            log_complete=True,
        ),
        efficiency=EfficiencyMetrics(
            total_disk_spill_bytes=0 if is_patched else 67108864,
            cluster_utilization_pct=78.0 if is_patched else 38.0,
        ),
        findings=(
            []
            if is_patched
            else [
                DetectionFinding(
                    rule_id="DR-01",
                    bottleneck_id=BottleneckFamily.BN_01,
                    severity=SeverityLevel.CRITICAL,
                    title="Data Skew and Straggler Tasks",
                    summary="Stage 2 shows 11.2x task duration skew.",
                    stage_id=2,
                    metrics={"duration_skew_ratio": 11.2},
                )
            ]
        ),
        spark_configs={"spark.sql.adaptive.enabled": "true"},
    )


def _make_client(tmp_path: Path) -> TestClient:
    cfg = Settings(
        llm_mode="mock",
        tracing_enabled=False,
        celery_task_always_eager=True,
    )
    app = create_app(
        settings=cfg,
        database_url=f"sqlite:///{tmp_path / 'optz_test.db'}",
        use_live_stores=False,
        use_celery_dispatch=False,
        report_provider=_fake_report_provider,
    )
    return TestClient(app)


def test_api_auth_run_diagnose_sse_apply_patch_and_ask_ai(
    tmp_path: Path,
) -> None:
    client = _make_client(tmp_path)

    # Unauthenticated access must return 401
    assert client.get("/api/v1/jobs").status_code == 401

    # Invalid password returns 401
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"username": "demo", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401

    # Valid login returns Bearer JWT
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "demo", "password": "optz-demo-pass"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == "demo"

    # Curated 6 Spark 3.5 jobs catalog
    jobs = client.get("/api/v1/jobs", headers=headers)
    assert jobs.status_code == 200
    assert len(jobs.json()) == 6

    # Run & Diagnose (baseline)
    trigger = client.post(
        "/api/v1/runs",
        json={"job_id": "job-skew-issue", "variant": "baseline"},
        headers=headers,
    )
    assert trigger.status_code == 202
    base_run_id = trigger.json()["run_id"]
    assert trigger.json()["status"] == "READY"

    detail = client.get(f"/api/v1/runs/{base_run_id}", headers=headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["run"]["verified"] is True
    assert body["diagnosis_report"]["verified"] is True
    assert len(body["trace_events"]) >= 5

    # SSE event stream uses single-use stream ticket (no JWT in query string)
    ticket_resp = client.post(
        f"/api/v1/runs/{base_run_id}/stream-ticket", headers=headers
    )
    assert ticket_resp.status_code == 200
    ticket = ticket_resp.json()["ticket"]
    sse = client.get(f"/api/v1/runs/{base_run_id}/events?ticket={ticket}")
    assert sse.status_code == 200
    assert "SPARK_RUNNING" in sse.text
    assert "LOGS_PARSED" in sse.text
    assert "AGENTS_DIAGNOSING" in sse.text
    assert "READY" in sse.text

    # Apply Patch & Re-Run -> verified speedup proof
    patched = client.post(
        f"/api/v1/runs/{base_run_id}/apply-patch", headers=headers
    )
    assert patched.status_code == 202
    patched_id = patched.json()["run_id"]
    patched_detail = client.get(
        f"/api/v1/runs/{patched_id}", headers=headers
    ).json()
    comp = patched_detail["comparison"]
    assert comp is not None
    assert comp["speedup_ratio"] > 3.0
    assert comp["spill_reduction_pct"] == 100.0

    # Dashboard aggregates expose measured time, spill, and per-run metrics
    dashboard = client.get("/api/v1/runs", headers=headers)
    assert dashboard.status_code == 200
    dash_body = dashboard.json()
    assert dash_body["total_time_saved_ms"] == 18000.0
    assert dash_body["total_core_hours_saved"] > 0.0
    assert dash_body["estimated_compute_cost_saved_usd"] > 0.0
    assert dash_body["total_spill_saved_bytes"] == 67108864
    assert dash_body["optimized_jobs_count"] == 1
    patched_row = next(
        row for row in dash_body["runs"] if row["run_id"] == patched_id
    )
    assert patched_row["speedup_ratio"] > 3.0
    assert patched_row["time_saved_ms"] == 18000.0

    # Global Ask AI + persistent conversation history
    ask = client.post(
        "/api/v1/ask-ai",
        json={
            "question": "Why did stage 2 skew happen?",
            "scope": "current_run",
            "run_id": base_run_id,
        },
        headers=headers,
    )
    assert ask.status_code == 200
    assert ask.json()["citations"]
    assert ask.json()["suggested_configs"]

    ask_follow = client.post(
        "/api/v1/ask-ai",
        json={
            "question": "Which Spark config fixed that skew?",
            "scope": "current_run",
            "run_id": base_run_id,
        },
        headers=headers,
    )
    assert ask_follow.status_code == 200

    hist = client.get(
        f"/api/v1/ask-ai/history?scope=current_run&run_id={base_run_id}",
        headers=headers,
    )
    assert hist.status_code == 200
    hist_items = hist.json()["items"]
    assert len(hist_items) == 2
    assert hist_items[0]["question"] == "Why did stage 2 skew happen?"
    assert hist_items[1]["question"] == "Which Spark config fixed that skew?"

    # Clear history via POST (no DELETE route)
    cleared = client.post(
        "/api/v1/ask-ai/history/clear",
        json={"scope": "current_run", "run_id": base_run_id},
        headers=headers,
    )
    assert cleared.status_code == 200
    assert cleared.json()["cleared"] == 2
    hist_after = client.get(
        f"/api/v1/ask-ai/history?scope=current_run&run_id={base_run_id}",
        headers=headers,
    )
    assert hist_after.json()["items"] == []

    # Run Comparison endpoint returns metrics, root causes, config & code diffs
    comp_resp = client.get(
        f"/api/v1/runs/{patched_id}/comparison", headers=headers
    )
    assert comp_resp.status_code == 200
    comp_body = comp_resp.json()
    assert comp_body["pair_status"] == "direct_pair"
    assert comp_body["fix_scope"] == "config_and_code"
    assert comp_body["baseline_run"]["run_id"] == base_run_id
    assert comp_body["patched_run"]["run_id"] == patched_id
    assert comp_body["metrics"]["speedup_ratio"] > 3.0
    assert "BN-01" in comp_body["what_happened"]["resolved_bottlenecks"]
    assert len(comp_body["config_fix"]["changes"]) >= 1
    assert comp_body["code_fix"]["has_code_changes"] is True
    assert "pre_agg" in comp_body["code_fix"]["patched_code"]
    assert (
        comp_body["code_fix"]["script_path"] == "spark-jobs/job_skew_issue.py"
    )
    assert len(comp_body["code_fix"]["code_rewrites"]) >= 1

    # Explicit compare_with query compares two selected runs of the same job
    comp_explicit = client.get(
        f"/api/v1/runs/{base_run_id}/comparison?compare_with={patched_id}",
        headers=headers,
    )
    assert comp_explicit.status_code == 200
    assert comp_explicit.json()["baseline_run"]["run_id"] == base_run_id
    assert comp_explicit.json()["patched_run"]["run_id"] == patched_id


def test_architecture_and_eval_endpoints_are_strictly_read_only(
    tmp_path: Path,
) -> None:
    client = _make_client(tmp_path)
    token = client.post(
        "/api/v1/auth/login",
        json={"username": "demo", "password": "optz-demo-pass"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Verify zero DELETE/PUT/PATCH routes exist anywhere on the API.
    for route in client.app.routes:  # type: ignore[union-attr]
        methods = getattr(route, "methods", set()) or set()
        assert not (methods & {"DELETE", "PUT", "PATCH"})
        path = getattr(route, "path", "")
        if path.startswith("/api/v1/architecture") or path.startswith(
            "/api/v1/evals"
        ):
            assert methods <= {"GET", "HEAD", "OPTIONS"}

    run_id = client.post(
        "/api/v1/runs",
        json={"job_id": "job-python-udf", "variant": "baseline"},
        headers=headers,
    ).json()["run_id"]

    for endpoint in (
        "/api/v1/architecture/overview",
        "/api/v1/architecture/telemetry-schema",
        f"/api/v1/architecture/duckdb/{run_id}",
        "/api/v1/architecture/ontology",
        "/api/v1/architecture/memory",
        "/api/v1/architecture/rag?q=skewJoin",
        f"/api/v1/architecture/swarm/{run_id}",
        "/api/v1/evals/latest",
        "/api/v1/evals/golden",
    ):
        resp = client.get(endpoint, headers=headers)
        assert resp.status_code == 200, f"{endpoint} failed: {resp.text}"
        assert resp.json()["read_only"] is True
