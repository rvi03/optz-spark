"""Telemetry, DuckDB table catalog, stages, skew, plans, and executor routes."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, status

from optz_spark.api.state import CurrentUser, RuntimeDep
from optz_spark.contracts import TelemetryReport
from optz_spark.db.repository import get_run_record
from optz_spark.logging_utils import get_logger
from optz_spark.mcp import (
    RULE_SOURCE_TABLES,
    build_duckdb_table_catalog_fallback,
    get_telemetry_component_blueprint,
    telemetry_get_executor_metrics,
    telemetry_get_sql_plans,
    telemetry_get_stage_skew,
    telemetry_get_stage_timeline,
    telemetry_get_stages_page,
    telemetry_get_table_catalog,
)

logger = get_logger(__name__)
router = APIRouter(tags=["telemetry"])


@router.get("/api/v1/runs/{run_id}/stages")
def get_run_stages(
    run_id: str,
    user: CurrentUser,
    runtime: RuntimeDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    status_filter: Annotated[str, Query(alias="filter")] = "all",
    q: Annotated[str, Query()] = "",
    sort: Annotated[str, Query()] = "duration_desc",
) -> dict[str, Any]:
    """Return paginated, filtered, sorted Spark stages for a run."""
    rec = get_run_record(run_id, tenant_id=user.tenant_id)
    if rec is None or not rec.telemetry_report_json:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Telemetry for run '{run_id}' not found.",
        )
    report = TelemetryReport.model_validate_json(rec.telemetry_report_json)
    if runtime.use_live_stores and report.parquet_prefix:
        try:
            return telemetry_get_stages_page(
                report.application.app_id,
                report.parquet_prefix,
                page=page,
                page_size=page_size,
                status_filter=status_filter,
                search=q,
                sort_by=sort,
            )
        except Exception as exc:
            logger.warning("stages_page_fallback", error=str(exc))

    all_rows = [s.model_dump(mode="json") for s in report.top_stages]
    q_low = q.strip().lower()

    def is_bn(row: dict[str, Any]) -> bool:
        return (
            float(row.get("duration_skew_ratio") or 0) >= 3.0
            or int(row.get("disk_bytes_spilled") or 0) > 0
            or str(row.get("status") or "").upper() == "FAILED"
        )

    counts = {
        "all": len(all_rows),
        "bottlenecks": sum(1 for r in all_rows if is_bn(r)),
        "spill": sum(
            1 for r in all_rows if int(r.get("disk_bytes_spilled") or 0) > 0
        ),
        "skew": sum(
            1
            for r in all_rows
            if float(r.get("duration_skew_ratio") or 0) >= 3.0
        ),
        "failed": sum(
            1
            for r in all_rows
            if str(r.get("status") or "").upper() == "FAILED"
        ),
    }

    filtered = []
    for row in all_rows:
        if status_filter == "bottlenecks" and not is_bn(row):
            continue
        if (
            status_filter == "spill"
            and int(row.get("disk_bytes_spilled") or 0) <= 0
        ):
            continue
        if (
            status_filter == "skew"
            and float(row.get("duration_skew_ratio") or 0) < 3.0
        ):
            continue
        if (
            status_filter == "failed"
            and str(row.get("status") or "").upper() != "FAILED"
        ):
            continue
        if q_low:
            hay = f"s{row.get('stage_id')} {row.get('stage_name', '')}".lower()
            if q_low not in hay:
                continue
        filtered.append(row)

    if sort == "skew_desc":
        filtered.sort(
            key=lambda r: float(r.get("duration_skew_ratio") or 0),
            reverse=True,
        )
    elif sort == "spill_desc":
        filtered.sort(
            key=lambda r: int(r.get("disk_bytes_spilled") or 0),
            reverse=True,
        )
    elif sort == "stage_id_asc":
        filtered.sort(key=lambda r: int(r.get("stage_id") or 0))
    elif sort == "stage_id_desc":
        filtered.sort(key=lambda r: int(r.get("stage_id") or 0), reverse=True)
    else:
        filtered.sort(
            key=lambda r: float(r.get("duration_ms") or 0), reverse=True
        )

    start = (page - 1) * page_size
    return {
        "app_id": report.application.app_id,
        "page": page,
        "page_size": page_size,
        "total": len(filtered),
        "counts": counts,
        "stages": filtered[start : start + page_size],
    }


@router.get("/api/v1/architecture/telemetry-schema")
def architecture_telemetry_schema(user: CurrentUser) -> dict[str, Any]:
    """Read-only Event Telemetry blueprint (tables and SQL rules)."""
    _ = user
    return get_telemetry_component_blueprint()


@router.get("/api/v1/architecture/duckdb/{run_id}")
def architecture_duckdb_inspector(
    run_id: str,
    user: CurrentUser,
    runtime: RuntimeDep,
) -> dict[str, Any]:
    """Read-only DuckDB telemetry, SQL DAG, and stage quantile inspector."""
    rec = get_run_record(run_id, tenant_id=user.tenant_id)
    if rec is None or not rec.telemetry_report_json:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Telemetry for run '{run_id}' not found.",
        )
    report = TelemetryReport.model_validate_json(rec.telemetry_report_json)
    sql_plans: dict[str, Any] = {"executions": [], "plan_nodes": []}
    timeline: dict[str, Any] = {
        "stages": [],
        "task_duration_quantiles": [],
    }
    skew: dict[str, Any] = {"stages": []}
    executors: dict[str, Any] = {"workers": []}
    catalog_tables: list[dict[str, Any]] | None = None
    if runtime.use_live_stores and report.parquet_prefix:
        try:
            sql_plans = telemetry_get_sql_plans(
                report.application.app_id, report.parquet_prefix
            )
            timeline = telemetry_get_stage_timeline(
                report.application.app_id, report.parquet_prefix
            )
            skew = telemetry_get_stage_skew(
                report.application.app_id, report.parquet_prefix
            )
            executors = telemetry_get_executor_metrics(
                report.application.app_id, report.parquet_prefix
            )
            catalog_tables = telemetry_get_table_catalog(
                report.application.app_id,
                report.parquet_prefix,
                sample_limit=5,
                settings=runtime.settings,
            )
        except Exception as exc:
            logger.warning("duckdb_inspector_fallback", error=str(exc))

    if catalog_tables is None:
        catalog_tables = build_duckdb_table_catalog_fallback(report)

    enriched_findings = [
        {
            **f.model_dump(mode="json"),
            "source_tables": RULE_SOURCE_TABLES.get(
                f.rule_id, ["tasks", "stages"]
            ),
        }
        for f in report.findings
    ]

    return {
        "read_only": True,
        "run_id": run_id,
        "app_id": report.application.app_id,
        "job_id": rec.job_id,
        "variant": rec.variant,
        "parquet_prefix": report.parquet_prefix,
        "application": report.application.model_dump(mode="json"),
        "efficiency": report.efficiency.model_dump(mode="json"),
        "scrub_audit": report.scrub_audit.model_dump(mode="json"),
        "failure_count": report.failure_count,
        "findings": enriched_findings,
        "catalog_tables": catalog_tables,
        "top_stages": [s.model_dump(mode="json") for s in report.top_stages],
        "sql_plans": sql_plans,
        "timeline": timeline,
        "skew": skew,
        "executors": executors,
    }
