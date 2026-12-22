"""Run orchestration, dashboard, detail, comparison, and SSE stream routes."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials
from sse_starlette.sse import EventSourceResponse

from optz_spark.api.comparison import build_run_comparison
from optz_spark.api.schemas import (
    BeforeAfterComparison,
    JobCatalogItem,
    RunComparisonResponse,
    RunDetailResponse,
    RunsDashboardResponse,
    TriggerRunRequest,
    TriggerRunResponse,
)
from optz_spark.api.state import (
    CLOUD_VCPU_HOUR_USD,
    AuthDep,
    CurrentUser,
    RuntimeDep,
    compute_comparison,
    extract_run_telemetry_fields,
    optional_bearer,
    to_run_summary,
)
from optz_spark.auth.jwt_auth import UserPrincipal
from optz_spark.db.models import SparkRunRecord
from optz_spark.db.repository import (
    create_run_record,
    get_run_record,
    list_run_records,
)
from optz_spark.worker.events import stream_run_events

router = APIRouter(tags=["runs"])


@router.get("/api/v1/jobs", response_model=list[JobCatalogItem])
def list_jobs(
    user: CurrentUser,
    runtime: RuntimeDep,
) -> list[JobCatalogItem]:
    """List the curated runnable Apache Spark 3.5 demo job catalog."""
    _ = user
    return [
        JobCatalogItem(
            job_id=spec.job_id,
            title=spec.title,
            domain=spec.domain,
            expected_rules=list(spec.expected_rules),
            expected_bottlenecks=list(spec.expected_bottlenecks),
            doc_anchors=list(spec.doc_anchors),
            baseline_configs=dict(spec.baseline_configs),
            patched_configs=dict(spec.patched_configs),
            resource_configs=dict(runtime.public_resource_configs),
        )
        for spec in runtime.job_catalog.values()
    ]


@router.get("/api/v1/runs", response_model=RunsDashboardResponse)
def list_runs(
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=500)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    job_id: Annotated[str | None, Query()] = None,
) -> RunsDashboardResponse:
    """Return KPI aggregates and tenant-scoped recent Spark 3.5 runs."""
    records = list_run_records(
        tenant_id=user.tenant_id,
        limit=limit,
        job_id=job_id,
        offset=offset,
    )
    by_id = {r.run_id: r for r in records}
    latest_baseline_by_job: dict[str, SparkRunRecord] = {}
    for rec in records:
        if (
            rec.variant == "baseline"
            and rec.status == "READY"
            and rec.job_id not in latest_baseline_by_job
        ):
            latest_baseline_by_job[rec.job_id] = rec

    ready = [r for r in records if r.status == "READY"]
    verified_cnt = sum(1 for r in ready if r.verified)
    verified_rate = (
        round((verified_cnt / len(ready)) * 100.0, 1) if ready else 100.0
    )

    speedups: list[float] = []
    total_time_saved_ms = 0.0
    total_core_hours_saved = 0.0
    total_spill_saved_bytes = 0
    optimized_jobs: set[str] = set()
    comparisons_by_run: dict[str, BeforeAfterComparison] = {}

    for rec in records:
        if rec.variant != "patched" or rec.status != "READY":
            continue
        optimized_jobs.add(rec.job_id)
        parent = (
            by_id.get(rec.parent_run_id)
            if rec.parent_run_id
            else latest_baseline_by_job.get(rec.job_id)
        )
        if parent is None:
            continue
        comp = compute_comparison(parent, rec)
        if comp is None:
            continue
        comparisons_by_run[rec.run_id] = comp
        speedups.append(comp.speedup_ratio)
        if comp.time_saved_ms > 0:
            total_time_saved_ms += comp.time_saved_ms
            _, _, _, cores, _, _, _ = extract_run_telemetry_fields(parent)
            effective_cores = max(cores, 2)
            total_core_hours_saved += (
                comp.time_saved_ms / 3_600_000.0
            ) * effective_cores
        spill_delta = (
            comp.baseline_disk_spill_bytes - comp.patched_disk_spill_bytes
        )
        if spill_delta > 0:
            total_spill_saved_bytes += spill_delta

    latest_by_job: dict[str, SparkRunRecord] = {}
    for rec in records:
        if rec.job_id not in latest_by_job and rec.status == "READY":
            latest_by_job[rec.job_id] = rec

    active_bottlenecks: dict[str, int] = {}
    for rec in latest_by_job.values():
        _, _, _, _, _, _, bn_ids = extract_run_telemetry_fields(rec)
        for bn_id in set(bn_ids):
            active_bottlenecks[bn_id] = active_bottlenecks.get(bn_id, 0) + 1

    avg_speedup = round(sum(speedups) / len(speedups), 2) if speedups else 1.0
    total_cost = round(sum(r.cost_usd for r in records), 6)
    compute_cost_saved = round(total_core_hours_saved * CLOUD_VCPU_HOUR_USD, 4)
    return RunsDashboardResponse(
        total_runs=len(records),
        ready_runs=len(ready),
        verified_rate_pct=verified_rate,
        avg_speedup_ratio=avg_speedup,
        total_cost_usd=total_cost,
        total_time_saved_ms=round(total_time_saved_ms, 2),
        total_core_hours_saved=round(total_core_hours_saved, 6),
        estimated_compute_cost_saved_usd=compute_cost_saved,
        total_spill_saved_bytes=total_spill_saved_bytes,
        optimized_jobs_count=len(optimized_jobs),
        active_bottleneck_counts=active_bottlenecks,
        runs=[
            to_run_summary(r, comparisons_by_run.get(r.run_id)) for r in records
        ],
    )


@router.post(
    "/api/v1/runs",
    response_model=TriggerRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def trigger_run(
    payload: TriggerRunRequest,
    user: CurrentUser,
    runtime: RuntimeDep,
) -> TriggerRunResponse:
    """Trigger Run & Diagnose on a curated Spark 3.5 workload."""
    runtime.rate_limiter.enforce(
        scope="runs",
        identifier=user.tenant_id,
        limit=runtime.settings.rate_limit_runs_per_min,
        window_seconds=60,
    )
    if payload.job_id not in runtime.job_catalog:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown Spark 3.5 job_id '{payload.job_id}'.",
        )
    run_id = f"run-{uuid.uuid4().hex[:10]}"
    create_run_record(
        run_id=run_id,
        tenant_id=user.tenant_id,
        job_id=payload.job_id,
        variant=payload.variant,
    )
    runtime.dispatch_run(
        run_id, user.tenant_id, payload.job_id, payload.variant, None
    )
    updated = get_run_record(run_id, tenant_id=user.tenant_id)
    return TriggerRunResponse(
        run_id=run_id,
        job_id=payload.job_id,
        variant=payload.variant,
        status=updated.status if updated else "QUEUED",
        events_url=f"/api/v1/runs/{run_id}/events",
    )


@router.get("/api/v1/runs/{run_id}", response_model=RunDetailResponse)
def get_run_detail(
    run_id: str,
    user: CurrentUser,
) -> RunDetailResponse:
    """Return full Run Diagnosis workspace payload for a tenant run."""
    rec = get_run_record(run_id, tenant_id=user.tenant_id)
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run '{run_id}' not found.",
        )
    telemetry = (
        json.loads(rec.telemetry_report_json)
        if rec.telemetry_report_json
        else None
    )
    diagnosis = (
        json.loads(rec.diagnosis_report_json)
        if rec.diagnosis_report_json
        else None
    )
    traces = json.loads(rec.trace_events_json or "[]")

    comparison: BeforeAfterComparison | None = None
    if rec.parent_run_id:
        parent = get_run_record(rec.parent_run_id, tenant_id=user.tenant_id)
        if parent is not None:
            comparison = compute_comparison(parent, rec)
    else:
        recent = list_run_records(tenant_id=user.tenant_id, limit=50)
        for child in recent:
            if child.parent_run_id == rec.run_id and child.status == "READY":
                comparison = compute_comparison(rec, child)
                break

    return RunDetailResponse(
        run=to_run_summary(rec),
        telemetry_report=telemetry,
        diagnosis_report=diagnosis,
        trace_events=traces,
        comparison=comparison,
        error_message=rec.error_message,
    )


@router.get(
    "/api/v1/runs/{run_id}/comparison",
    response_model=RunComparisonResponse,
)
def get_run_comparison(
    run_id: str,
    user: CurrentUser,
    runtime: RuntimeDep,
    compare_with: Annotated[str | None, Query()] = None,
) -> RunComparisonResponse:
    """Return before-vs-after telemetry, config, and code comparison."""
    rec = get_run_record(run_id, tenant_id=user.tenant_id)
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run '{run_id}' not found.",
        )

    baseline_rec: SparkRunRecord | None = None
    patched_rec: SparkRunRecord | None = None
    pair_status: Any = "baseline_only"

    if compare_with and compare_with != run_id:
        other = get_run_record(compare_with, tenant_id=user.tenant_id)
        if other is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Comparison run '{compare_with}' not found.",
            )
        if other.job_id != rec.job_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Selected runs must belong to the same Spark job "
                    "to compare."
                ),
            )
        if rec.variant == "baseline" and other.variant == "patched":
            baseline_rec, patched_rec = rec, other
        elif rec.variant == "patched" and other.variant == "baseline":
            baseline_rec, patched_rec = other, rec
        elif rec.created_at <= other.created_at:
            baseline_rec, patched_rec = rec, other
        else:
            baseline_rec, patched_rec = other, rec

        is_direct = (
            patched_rec.parent_run_id == baseline_rec.run_id
            or baseline_rec.parent_run_id == patched_rec.run_id
        )
        pair_status = "direct_pair" if is_direct else "custom_pair"
    else:
        same_job_runs = list_run_records(
            tenant_id=user.tenant_id,
            limit=50,
            job_id=rec.job_id,
        )
        _, _, _, rec_cores, _, _, _ = extract_run_telemetry_fields(rec)

        def _same_cores(candidate: SparkRunRecord) -> bool:
            if rec_cores <= 0:
                return True
            _, _, _, cand_cores, _, _, _ = extract_run_telemetry_fields(
                candidate
            )
            return cand_cores == rec_cores

        if rec.variant == "patched":
            patched_rec = rec
            if rec.parent_run_id:
                parent = get_run_record(
                    rec.parent_run_id, tenant_id=user.tenant_id
                )
                if parent is not None and _same_cores(parent):
                    baseline_rec = parent
                    pair_status = "direct_pair"
            if baseline_rec is None:
                fallback_base = next(
                    (
                        r
                        for r in same_job_runs
                        if r.variant == "baseline"
                        and r.status == "READY"
                        and _same_cores(r)
                    ),
                    None,
                ) or next(
                    (
                        r
                        for r in same_job_runs
                        if r.variant == "baseline" and r.status == "READY"
                    ),
                    None,
                )
                if fallback_base is not None:
                    baseline_rec = fallback_base
                    pair_status = (
                        "direct_pair"
                        if rec.parent_run_id == fallback_base.run_id
                        else "latest_job_pair"
                    )
                else:
                    pair_status = "patched_only"
        else:
            baseline_rec = rec
            direct_child = next(
                (
                    r
                    for r in same_job_runs
                    if r.parent_run_id == rec.run_id
                    and r.status == "READY"
                    and _same_cores(r)
                ),
                None,
            ) or next(
                (
                    r
                    for r in same_job_runs
                    if r.parent_run_id == rec.run_id and r.status == "READY"
                ),
                None,
            )
            if direct_child is not None:
                patched_rec = direct_child
                pair_status = "direct_pair"
            else:
                latest_patched = next(
                    (
                        r
                        for r in same_job_runs
                        if r.variant == "patched"
                        and r.status == "READY"
                        and _same_cores(r)
                    ),
                    None,
                ) or next(
                    (
                        r
                        for r in same_job_runs
                        if r.variant == "patched" and r.status == "READY"
                    ),
                    None,
                )
                if latest_patched is not None:
                    patched_rec = latest_patched
                    pair_status = "latest_job_pair"
                else:
                    pair_status = "baseline_only"

    comparison: BeforeAfterComparison | None = None
    if baseline_rec is not None and patched_rec is not None:
        comparison = compute_comparison(baseline_rec, patched_rec)

    return build_run_comparison(
        target_run=rec,
        baseline_rec=baseline_rec,
        patched_rec=patched_rec,
        pair_status=pair_status,
        comparison=comparison,
        baseline_summary_item=(
            to_run_summary(baseline_rec) if baseline_rec is not None else None
        ),
        patched_summary_item=(
            to_run_summary(patched_rec, comparison)
            if patched_rec is not None
            else None
        ),
        job_spec=runtime.job_catalog.get(rec.job_id),
        repo_root=runtime.settings.repo_root,
    )


@router.get("/api/v1/runs/{run_id}/events")
async def run_events_sse(
    run_id: str,
    runtime: RuntimeDep,
    ticket: Annotated[str | None, Query()] = None,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(optional_bearer)
    ] = None,
    authenticator: AuthDep = None,  # type: ignore[assignment]
) -> EventSourceResponse:
    """Stream live SSE progress using a single-use ticket or Bearer JWT."""
    principal: UserPrincipal
    if ticket:
        principal = runtime.ticket_store.consume_ticket(
            ticket=ticket, expected_run_id=run_id
        )
    elif credentials is not None and credentials.credentials:
        principal = authenticator.verify_token(credentials.credentials)
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing SSE stream ticket or Bearer token.",
        )

    rec = get_run_record(run_id, tenant_id=principal.tenant_id)
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run '{run_id}' not found.",
        )

    runtime.sse_limiter.acquire(principal.sub)

    async def _guarded_stream() -> AsyncIterator[dict[str, str]]:
        try:
            async for item in stream_run_events(run_id, runtime.settings):
                yield item
        finally:
            runtime.sse_limiter.release(principal.sub)

    return EventSourceResponse(_guarded_stream())


@router.post(
    "/api/v1/runs/{run_id}/apply-patch",
    response_model=TriggerRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def apply_patch_and_rerun(
    run_id: str,
    user: CurrentUser,
    runtime: RuntimeDep,
) -> TriggerRunResponse:
    """Execute Apply Patch & Re-Run linked to the baseline run."""
    runtime.rate_limiter.enforce(
        scope="runs",
        identifier=user.tenant_id,
        limit=runtime.settings.rate_limit_runs_per_min,
        window_seconds=60,
    )
    baseline = get_run_record(run_id, tenant_id=user.tenant_id)
    if baseline is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Baseline run '{run_id}' not found.",
        )
    patched_run_id = f"run-{uuid.uuid4().hex[:10]}"
    create_run_record(
        run_id=patched_run_id,
        tenant_id=user.tenant_id,
        job_id=baseline.job_id,
        variant="patched",
        parent_run_id=baseline.run_id,
    )
    runtime.dispatch_run(
        patched_run_id,
        user.tenant_id,
        baseline.job_id,
        "patched",
        baseline.run_id,
    )
    updated = get_run_record(patched_run_id, tenant_id=user.tenant_id)
    return TriggerRunResponse(
        run_id=patched_run_id,
        job_id=baseline.job_id,
        variant="patched",
        parent_run_id=baseline.run_id,
        status=updated.status if updated else "QUEUED",
        events_url=f"/api/v1/runs/{patched_run_id}/events",
    )
