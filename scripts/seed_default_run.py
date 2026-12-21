"""Ensure all curated Spark 3.5 jobs have a READY baseline run on startup."""

from __future__ import annotations

import os
import sys
import time
from typing import Any

import httpx

_IN_FLIGHT = {"QUEUED", "SPARK_RUNNING", "LOGS_PARSED", "AGENTS_DIAGNOSING"}


def main() -> int:
    """Seed a READY baseline run for every job so all are ready to Optimize."""
    api_port = os.environ.get("API_PORT", "8000").strip() or "8000"
    base_url = os.environ.get("OPTZ_API_URL", f"http://127.0.0.1:{api_port}")
    username = os.environ.get("DEMO_USERNAME", "demo")
    password = os.environ.get("DEMO_PASSWORD", "optz-demo-pass")

    client = httpx.Client(base_url=base_url, timeout=30.0)
    try:
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": password},
        )
        login_resp.raise_for_status()
        token = str(login_resp.json()["access_token"])
        headers = {"Authorization": f"Bearer {token}"}

        def wait_run(run_id: str, timeout_s: int = 300) -> dict[str, Any]:
            deadline = time.time() + timeout_s
            while time.time() < deadline:
                detail = client.get(
                    f"/api/v1/runs/{run_id}", headers=headers
                ).json()
                status = str(detail["run"]["status"])
                if status in ("READY", "FAILED"):
                    return detail
                time.sleep(2.5)
            raise TimeoutError(f"Baseline seed run {run_id} timed out.")

        jobs = [
            str(j["job_id"])
            for j in client.get("/api/v1/jobs", headers=headers).json()
        ]
        dashboard = client.get("/api/v1/runs?limit=200", headers=headers).json()
        runs: list[dict[str, Any]] = list(dashboard.get("runs") or [])

        ready_baseline_jobs = {
            str(r["job_id"])
            for r in runs
            if r.get("variant") == "baseline" and r.get("status") == "READY"
        }
        in_flight_by_job = {
            str(r["job_id"]): str(r["run_id"])
            for r in runs
            if r.get("variant") == "baseline"
            and str(r.get("status")) in _IN_FLIGHT
        }

        missing_jobs = [j for j in jobs if j not in ready_baseline_jobs]
        if not missing_jobs:
            print(
                f"All {len(jobs)} baseline jobs already READY for optimization."
            )
            return 0

        print(
            f"Seeding baseline runs for {len(missing_jobs)}/{len(jobs)} "
            f"jobs: {', '.join(missing_jobs)}",
            flush=True,
        )

        failures = 0
        for job_id in missing_jobs:
            latest = client.get(
                f"/api/v1/runs?job_id={job_id}&limit=10", headers=headers
            ).json()
            job_runs: list[dict[str, Any]] = list(latest.get("runs") or [])
            already_ready = next(
                (
                    r
                    for r in job_runs
                    if r.get("variant") == "baseline"
                    and r.get("status") == "READY"
                ),
                None,
            )
            if already_ready is not None:
                continue
            active_run = next(
                (
                    r
                    for r in job_runs
                    if r.get("variant") == "baseline"
                    and str(r.get("status")) in _IN_FLIGHT
                ),
                None,
            )
            if active_run is not None:
                run_id = str(active_run["run_id"])
                print(
                    f"Waiting for in-flight baseline {job_id} ({run_id})...",
                    flush=True,
                )
            elif job_id in in_flight_by_job:
                run_id = in_flight_by_job[job_id]
                print(
                    f"Waiting for in-flight baseline {job_id} ({run_id})...",
                    flush=True,
                )
            else:
                run_id = str(
                    client.post(
                        "/api/v1/runs",
                        json={"job_id": job_id, "variant": "baseline"},
                        headers=headers,
                    ).json()["run_id"]
                )
            detail = wait_run(run_id)
            run_info = detail["run"]
            if run_info.get("status") != "READY":
                failures += 1
                print(
                    f"Warning: baseline {job_id} ({run_id}) finished with "
                    f"{run_info.get('status')}: {detail.get('error_message')}",
                    file=sys.stderr,
                    flush=True,
                )
                continue
            print(
                f"Baseline ready: {job_id} ({run_id}) "
                f"{float(run_info['duration_ms']):.0f}ms · "
                f"{run_info.get('finding_count', 0)} findings",
                flush=True,
            )

        return 0 if failures == 0 else 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
