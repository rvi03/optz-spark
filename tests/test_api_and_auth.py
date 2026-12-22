"""Unit tests for FastAPI routers, auth/JTI, SSE tickets, tenancy & cache."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from optz_spark.api import create_app
from optz_spark.api.routers.system import build_static_spa_router
from optz_spark.api.state import BoundedLRUCache
from optz_spark.config import Settings
from optz_spark.contracts import (
    ApplicationSummary,
    BottleneckFamily,
    DetectionFinding,
    EfficiencyMetrics,
    SeverityLevel,
    StageSummary,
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
        top_stages=[
            StageSummary(
                stage_id=0,
                stage_name="scan parquet orders",
                status="COMPLETED",
                num_tasks=16,
                duration_ms=2000.0,
                duration_skew_ratio=1.2,
                disk_bytes_spilled=0,
            ),
            StageSummary(
                stage_id=1,
                stage_name="hash aggregate spill",
                status="COMPLETED",
                num_tasks=16,
                duration_ms=8000.0,
                duration_skew_ratio=1.5,
                disk_bytes_spilled=0 if is_patched else 67108864,
            ),
            StageSummary(
                stage_id=2,
                stage_name="sort merge join skewed",
                status="COMPLETED",
                num_tasks=32,
                duration_ms=15000.0,
                duration_skew_ratio=1.1 if is_patched else 11.2,
                disk_bytes_spilled=0,
            ),
            StageSummary(
                stage_id=3,
                stage_name="failed shuffle retry",
                status="FAILED" if not is_patched else "COMPLETED",
                num_tasks=8,
                duration_ms=1200.0,
                duration_skew_ratio=1.0,
                disk_bytes_spilled=0,
            ),
        ],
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


def _make_client(
    tmp_path: Path,
    *,
    settings_override: Settings | None = None,
) -> tuple[TestClient, Settings]:
    cfg = settings_override or Settings(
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
    return TestClient(app, raise_server_exceptions=False), cfg


def _mint_tenant_token(
    cfg: Settings, *, sub: str, username: str, tenant_id: str, jti: str
) -> str:
    now = datetime.now(tz=UTC)
    payload = {
        "sub": sub,
        "username": username,
        "tenant_id": tenant_id,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }
    return str(
        jwt.encode(
            payload,
            cfg.jwt_local_secret,
            algorithm="HS256",
        )
    )


def _login_headers(client: TestClient) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "demo", "password": "optz-demo-pass"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_api_auth_run_diagnose_sse_apply_patch_and_ask_ai(
    tmp_path: Path,
) -> None:
    client, _ = _make_client(tmp_path)

    assert client.get("/api/v1/jobs").status_code == 401

    bad_login = client.post(
        "/api/v1/auth/login",
        json={"username": "demo", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401

    headers = _login_headers(client)

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == "demo"

    jobs = client.get("/api/v1/jobs", headers=headers)
    assert jobs.status_code == 200
    assert len(jobs.json()) == 6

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

    # Single-use SSE ticket replay MUST be rejected.
    replay = client.get(f"/api/v1/runs/{base_run_id}/events?ticket={ticket}")
    assert replay.status_code == 401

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
    client, _ = _make_client(tmp_path)
    headers = _login_headers(client)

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


def test_jti_revocation_on_logout_rejects_subsequent_requests(
    tmp_path: Path,
) -> None:
    client, _ = _make_client(tmp_path)
    headers = _login_headers(client)

    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    logout = client.post("/api/v1/auth/logout", headers=headers)
    assert logout.status_code == 200
    assert logout.json()["revoked"] is True

    # Reusing the exact same revoked JWT must now fail with 401.
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.get("/api/v1/jobs", headers=headers).status_code == 401


def test_cross_tenant_isolation_blocks_all_run_and_history_routes(
    tmp_path: Path,
) -> None:
    client, cfg = _make_client(tmp_path)
    tenant_a_headers = _login_headers(client)
    run_id = client.post(
        "/api/v1/runs",
        json={"job_id": "job-skew-issue", "variant": "baseline"},
        headers=tenant_a_headers,
    ).json()["run_id"]

    # Record Ask AI history under Tenant A
    client.post(
        "/api/v1/ask-ai",
        json={
            "question": "Why did skew happen?",
            "scope": "current_run",
            "run_id": run_id,
        },
        headers=tenant_a_headers,
    )

    token_b = _mint_tenant_token(
        cfg,
        sub="user-b",
        username="bob",
        tenant_id="tenant-other-isolated",
        jti="jti-tenant-b-01",
    )
    tenant_b_headers = {"Authorization": f"Bearer {token_b}"}

    assert (
        client.get(
            f"/api/v1/runs/{run_id}", headers=tenant_b_headers
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/runs/{run_id}/stages", headers=tenant_b_headers
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/runs/{run_id}/comparison", headers=tenant_b_headers
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/architecture/duckdb/{run_id}", headers=tenant_b_headers
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/runs/{run_id}/stream-ticket", headers=tenant_b_headers
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/runs/{run_id}/apply-patch", headers=tenant_b_headers
        ).status_code
        == 404
    )

    # Tenant B dashboard and Ask AI history must NOT leak Tenant A records.
    dash_b = client.get("/api/v1/runs", headers=tenant_b_headers).json()
    assert dash_b["runs"] == []
    hist_b = client.get(
        f"/api/v1/ask-ai/history?scope=current_run&run_id={run_id}",
        headers=tenant_b_headers,
    ).json()
    assert hist_b["items"] == []


def test_sse_ticket_rejects_wrong_run_id_and_invalid_token(
    tmp_path: Path,
) -> None:
    client, _ = _make_client(tmp_path)
    headers = _login_headers(client)
    run_id = client.post(
        "/api/v1/runs",
        json={"job_id": "job-skew-issue", "variant": "baseline"},
        headers=headers,
    ).json()["run_id"]
    ticket = client.post(
        f"/api/v1/runs/{run_id}/stream-ticket", headers=headers
    ).json()["ticket"]

    wrong_run = client.get(f"/api/v1/runs/other-run-id/events?ticket={ticket}")
    assert wrong_run.status_code == 401
    bad_ticket = client.get(f"/api/v1/runs/{run_id}/events?ticket=forged.tok")
    assert bad_ticket.status_code == 401


@pytest.mark.parametrize(
    ("status_filter", "expected_ids"),
    [
        ("all", [2, 1, 0, 3]),
        ("bottlenecks", [2, 1, 3]),
        ("spill", [1]),
        ("skew", [2]),
        ("failed", [3]),
    ],
)
def test_telemetry_stages_endpoint_filters_correctly(
    tmp_path: Path, status_filter: str, expected_ids: list[int]
) -> None:
    client, _ = _make_client(tmp_path)
    headers = _login_headers(client)
    run_id = client.post(
        "/api/v1/runs",
        json={"job_id": "job-skew-issue", "variant": "baseline"},
        headers=headers,
    ).json()["run_id"]

    resp = client.get(
        f"/api/v1/runs/{run_id}/stages?filter={status_filter}",
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert [s["stage_id"] for s in body["stages"]] == expected_ids
    assert body["counts"]["all"] == 4
    assert body["counts"]["bottlenecks"] == 3


@pytest.mark.parametrize(
    ("sort_key", "expected_first_id"),
    [
        ("duration_desc", 2),
        ("skew_desc", 2),
        ("spill_desc", 1),
        ("stage_id_asc", 0),
        ("stage_id_desc", 3),
    ],
)
def test_telemetry_stages_endpoint_sorts_and_searches(
    tmp_path: Path, sort_key: str, expected_first_id: int
) -> None:
    client, _ = _make_client(tmp_path)
    headers = _login_headers(client)
    run_id = client.post(
        "/api/v1/runs",
        json={"job_id": "job-skew-issue", "variant": "baseline"},
        headers=headers,
    ).json()["run_id"]

    resp = client.get(
        f"/api/v1/runs/{run_id}/stages?sort={sort_key}",
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["stages"][0]["stage_id"] == expected_first_id

    search = client.get(
        f"/api/v1/runs/{run_id}/stages?q=parquet",
        headers=headers,
    )
    assert search.status_code == 200
    assert [s["stage_id"] for s in search.json()["stages"]] == [0]


def test_system_health_ready_metrics_cluster_and_404_routes(
    tmp_path: Path,
) -> None:
    client, _ = _make_client(tmp_path)
    headers = _login_headers(client)

    assert client.get("/health/live").json() == {"status": "live"}
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "text/plain" in metrics.headers["content-type"]

    cluster = client.get("/api/v1/cluster", headers=headers)
    assert cluster.status_code == 200
    assert cluster.json()["spark_version"] == "3.5"

    # Invalid job_id and unknown run_id return clean 404s.
    assert (
        client.post(
            "/api/v1/runs",
            json={"job_id": "nonexistent-job", "variant": "baseline"},
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        client.get(
            "/api/v1/runs/missing-run/stages", headers=headers
        ).status_code
        == 404
    )
    assert (
        client.get(
            "/api/v1/architecture/duckdb/missing-run", headers=headers
        ).status_code
        == 404
    )


def test_static_spa_router_serves_files_headers_and_blocks_traversal(
    tmp_path: Path,
) -> None:
    empty_dir = tmp_path / "empty_out"
    empty_dir.mkdir()
    assert build_static_spa_router(empty_dir) is None

    out_dir = tmp_path / "out"
    (out_dir / "_next" / "static").mkdir(parents=True)
    (out_dir / "jobs").mkdir(parents=True)
    (out_dir / "index.html").write_text("<html>home</html>", encoding="utf-8")
    (out_dir / "jobs" / "index.html").write_text(
        "<html>jobs</html>", encoding="utf-8"
    )
    (out_dir / "404.html").write_text("<html>404</html>", encoding="utf-8")
    (out_dir / "_next" / "static" / "chunk.js").write_text(
        "console.log(1);", encoding="utf-8"
    )
    (tmp_path / "secret.txt").write_text("TOP_SECRET", encoding="utf-8")

    spa = FastAPI()
    router = build_static_spa_router(out_dir)
    assert router is not None
    spa.include_router(router)
    client = TestClient(spa)

    home = client.get("/")
    assert home.status_code == 200
    assert "home" in home.text
    assert "no-store" in home.headers["cache-control"]

    jobs = client.get("/jobs")
    assert jobs.status_code == 200
    assert "jobs" in jobs.text

    chunk = client.get("/_next/static/chunk.js")
    assert chunk.status_code == 200
    assert "immutable" in chunk.headers["cache-control"]

    assert client.get("/_next/static/missing.js").status_code == 404
    assert client.get("/api/v1/nonexistent").status_code == 404
    assert client.get("/../secret.txt").status_code == 404
    missing = client.get("/does-not-exist")
    assert missing.status_code == 404
    assert "404" in missing.text


def test_bounded_lru_cache_eviction_lru_order_and_thread_safety() -> None:
    with pytest.raises(ValueError, match="maxsize"):
        BoundedLRUCache(maxsize=0)

    cache: BoundedLRUCache[str, int] = BoundedLRUCache(maxsize=3)
    assert cache.maxsize == 3
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("c", 3)
    # Touch 'a' so 'b' becomes least-recently-used.
    assert cache.get("a") == 1
    cache.put("d", 4)
    assert "b" not in cache
    assert "a" in cache and "c" in cache and "d" in cache
    assert len(cache) == 3

    # Updating existing key moves it to MRU and does not grow size.
    cache.put("c", 30)
    assert cache.get("c") == 30
    assert len(cache) == 3

    # Verify 512-entry cap under concurrent writes.
    big_cache: BoundedLRUCache[int, int] = BoundedLRUCache(maxsize=512)

    def _worker(offset: int) -> None:
        for i in range(200):
            big_cache.put(offset + i, i)
            big_cache.get(offset + i)

    threads = [
        threading.Thread(target=_worker, args=(t * 200,)) for t in range(4)
    ]
    for th in threads:
        th.start()
    for th in threads:
        th.join()

    assert len(big_cache) == 512
    big_cache.clear()
    assert len(big_cache) == 0


def test_unhandled_exception_returns_sanitized_500_without_leaking_trace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from optz_spark.api.routers import runs as runs_router

    client, _ = _make_client(tmp_path)
    headers = _login_headers(client)

    def _boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError(
            "Internal DB password super_secret_pw_99 at /etc/shadow"
        )

    monkeypatch.setattr(runs_router, "get_run_record", _boom)

    resp = client.get("/api/v1/runs/trigger-500", headers=headers)
    assert resp.status_code == 500
    assert "super_secret_pw_99" not in resp.text
    assert "/etc/shadow" not in resp.text
    assert resp.json()["detail"] == "Internal server error."
