"""Strictly read-only FastMCP server over Spark 3.5 DuckDB/Parquet tables."""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from optz_spark.config import Settings
from optz_spark.mcp.guardrails import (
    assert_read_only_sql,
    assert_safe_parquet_prefix,
    log_mcp_tool_call,
)
from optz_spark.mcp.telemetry_catalog import (
    RULE_SOURCE_TABLES,
    SERVER_NAME,
    build_duckdb_table_catalog_fallback,
    get_telemetry_component_blueprint,
    telemetry_get_table_catalog,
)
from optz_spark.telemetry.duckdb_engine import DuckDBTelemetryEngine
from optz_spark.telemetry.duckdb_utils import (
    fetch_dicts,
    open_parquet_connection,
)

__all__ = [
    "RULE_SOURCE_TABLES",
    "SERVER_NAME",
    "build_duckdb_table_catalog_fallback",
    "create_telemetry_mcp",
    "get_telemetry_component_blueprint",
    "telemetry_get_executor_metrics",
    "telemetry_get_failures",
    "telemetry_get_report_summary",
    "telemetry_get_scan_tasks",
    "telemetry_get_spill_stages",
    "telemetry_get_sql_plans",
    "telemetry_get_stage_skew",
    "telemetry_get_stage_timeline",
    "telemetry_get_stages_page",
    "telemetry_get_storage_blocks",
    "telemetry_get_table_catalog",
    "telemetry_mcp",
]


def _query_parquet(
    parquet_prefix: str,
    tables: tuple[str, ...],
    sql: str,
    params: dict[str, Any],
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """Execute a strictly read-only parameterized DuckDB query over Parquet."""
    assert_read_only_sql(sql)
    safe_prefix = assert_safe_parquet_prefix(parquet_prefix)
    with open_parquet_connection(
        safe_prefix, settings, tables=tables, hardened=True
    ) as conn:
        return fetch_dicts(conn, sql, params)


def telemetry_get_report_summary(
    app_id: str,
    parquet_prefix: str,
    job_id: str | None = None,
    run_variant: str = "baseline",
) -> dict[str, Any]:
    """Compute a compact scrubbed TelemetryReport summary for an application."""
    safe_prefix = assert_safe_parquet_prefix(parquet_prefix)
    log_mcp_tool_call(
        SERVER_NAME,
        "telemetry_get_report_summary",
        {"app_id": app_id, "job_id": job_id},
    )
    engine = DuckDBTelemetryEngine()
    report = engine.analyze(
        parquet_prefix=safe_prefix,
        app_id=app_id,
        job_id=job_id,
        run_variant=run_variant,
    )
    return report.model_dump(mode="json")


def telemetry_get_stage_skew(
    app_id: str,
    parquet_prefix: str,
    limit: int = 5,
) -> dict[str, Any]:
    """Return top skewed stages with p50/p95/max task duration and shuffle."""
    log_mcp_tool_call(
        SERVER_NAME,
        "telemetry_get_stage_skew",
        {"app_id": app_id, "limit": limit},
    )
    rows = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("tasks", "stages"),
        sql="""
        WITH stage_stats AS (
            SELECT
                stage_id,
                stage_attempt_id,
                COUNT(*) AS completed_tasks,
                ROUND(QUANTILE_CONT(duration_ms, 0.50), 2) AS p50_duration_ms,
                ROUND(QUANTILE_CONT(duration_ms, 0.95), 2) AS p95_duration_ms,
                ROUND(MAX(duration_ms), 2) AS max_duration_ms,
                QUANTILE_CONT(total_shuffle_read_bytes, 0.50)
                    AS p50_shuffle_read_bytes,
                MAX(total_shuffle_read_bytes) AS max_shuffle_read_bytes,
                SUM(disk_bytes_spilled) AS total_disk_spill_bytes
            FROM tasks
            WHERE app_id = $app_id
              AND failed = FALSE
              AND killed = FALSE
            GROUP BY stage_id, stage_attempt_id
        )
        SELECT
            st.stage_id,
            s.stage_name,
            st.completed_tasks,
            st.p50_duration_ms,
            st.p95_duration_ms,
            st.max_duration_ms,
            ROUND(
                st.max_duration_ms / NULLIF(st.p50_duration_ms, 0), 2
            ) AS duration_skew_ratio,
            ROUND(
                st.max_shuffle_read_bytes
                / NULLIF(st.p50_shuffle_read_bytes, 0),
                2
            ) AS shuffle_read_skew_ratio,
            st.max_shuffle_read_bytes,
            st.total_disk_spill_bytes
        FROM stage_stats AS st
        LEFT JOIN stages AS s
            ON s.app_id = $app_id
           AND s.stage_id = st.stage_id
           AND s.stage_attempt_id = st.stage_attempt_id
        ORDER BY duration_skew_ratio DESC NULLS LAST
        LIMIT $limit
        """,
        params={"app_id": app_id, "limit": max(1, min(limit, 20))},
    )
    return {"app_id": app_id, "stages": rows}


def telemetry_get_spill_stages(
    app_id: str,
    parquet_prefix: str,
    limit: int = 5,
) -> dict[str, Any]:
    """Return stages with execution memory/disk spill and JVM GC overhead."""
    log_mcp_tool_call(
        SERVER_NAME,
        "telemetry_get_spill_stages",
        {"app_id": app_id, "limit": limit},
    )
    rows = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("tasks", "stages"),
        sql="""
        SELECT
            t.stage_id,
            MAX(s.stage_name) AS stage_name,
            COUNT(*) AS total_tasks,
            COUNT(*) FILTER (WHERE t.disk_bytes_spilled > 0)
                AS tasks_with_disk_spill,
            SUM(t.memory_bytes_spilled) AS total_memory_spill_bytes,
            SUM(t.disk_bytes_spilled) AS total_disk_spill_bytes,
            MAX(t.peak_execution_memory_bytes) AS max_peak_exec_memory_bytes,
            ROUND(
                SUM(t.jvm_gc_time_ms) * 100.0
                / NULLIF(SUM(t.executor_run_time_ms), 0),
                2
            ) AS gc_overhead_pct
        FROM tasks AS t
        LEFT JOIN stages AS s
            ON s.app_id = t.app_id
           AND s.stage_id = t.stage_id
           AND s.stage_attempt_id = t.stage_attempt_id
        WHERE t.app_id = $app_id
        GROUP BY t.stage_id
        ORDER BY total_disk_spill_bytes DESC, gc_overhead_pct DESC NULLS LAST
        LIMIT $limit
        """,
        params={"app_id": app_id, "limit": max(1, min(limit, 20))},
    )
    return {"app_id": app_id, "spill_stages": rows}


def telemetry_get_executor_metrics(
    app_id: str,
    parquet_prefix: str,
    limit: int = 32,
) -> dict[str, Any]:
    """Return per-worker CPU, GC, memory, spill, and shuffle consumption."""
    log_mcp_tool_call(
        SERVER_NAME,
        "telemetry_get_executor_metrics",
        {"app_id": app_id, "limit": limit},
    )
    rows = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("executors", "tasks"),
        sql="""
        WITH task_agg AS (
            SELECT
                executor_id,
                COUNT(*) AS total_tasks,
                COALESCE(SUM(executor_run_time_ms), 0.0) AS run_time_ms,
                COALESCE(SUM(executor_cpu_time_ms), 0.0) AS cpu_time_ms,
                COALESCE(SUM(jvm_gc_time_ms), 0.0) AS gc_time_ms,
                COALESCE(MAX(peak_execution_memory_bytes), 0)
                    AS peak_execution_memory_bytes,
                COALESCE(SUM(memory_bytes_spilled), 0) AS memory_spilled_bytes,
                COALESCE(SUM(disk_bytes_spilled), 0) AS disk_spilled_bytes,
                COALESCE(SUM(total_shuffle_read_bytes), 0)
                    AS shuffle_read_bytes,
                COALESCE(SUM(shuffle_bytes_written), 0) AS shuffle_write_bytes
            FROM tasks
            WHERE app_id = $app_id
              AND executor_id IS NOT NULL
              AND executor_id <> 'driver'
            GROUP BY executor_id
        ),
        exec_base AS (
            SELECT
                e.executor_id,
                MAX(e.host) AS host,
                MAX(e.total_cores) AS total_cores,
                COALESCE(MAX(e.active_duration_ms), 0.0) AS active_duration_ms,
                BOOL_OR(e.is_oom_or_lost) AS is_oom_or_lost
            FROM executors AS e
            WHERE e.app_id = $app_id
              AND e.executor_id <> 'driver'
            GROUP BY e.executor_id
        )
        SELECT
            COALESCE(e.executor_id, t.executor_id) AS executor_id,
            COALESCE(e.host, 'worker') AS host,
            COALESCE(e.total_cores, 1) AS total_cores,
            ROUND(COALESCE(e.active_duration_ms, 0.0), 1)
                AS active_duration_ms,
            COALESCE(e.is_oom_or_lost, FALSE) AS is_oom_or_lost,
            COALESCE(t.total_tasks, 0) AS total_tasks,
            ROUND(COALESCE(t.run_time_ms, 0.0), 1) AS run_time_ms,
            ROUND(COALESCE(t.cpu_time_ms, 0.0), 1) AS cpu_time_ms,
            ROUND(COALESCE(t.gc_time_ms, 0.0), 1) AS gc_time_ms,
            ROUND(
                LEAST(
                    100.0,
                    COALESCE(t.cpu_time_ms, 0.0) * 100.0
                    / NULLIF(COALESCE(t.run_time_ms, 0.0), 0.0)
                ),
                1
            ) AS cpu_efficiency_pct,
            ROUND(
                LEAST(
                    100.0,
                    COALESCE(t.run_time_ms, 0.0) * 100.0
                    / NULLIF(
                        GREATEST(COALESCE(e.active_duration_ms, 0.0), 1.0)
                        * GREATEST(COALESCE(e.total_cores, 1), 1),
                        0.0
                    )
                ),
                1
            ) AS busy_utilization_pct,
            ROUND(
                LEAST(
                    CAST(GREATEST(COALESCE(e.total_cores, 1), 1) AS DOUBLE),
                    COALESCE(t.cpu_time_ms, 0.0)
                    / NULLIF(
                        GREATEST(COALESCE(e.active_duration_ms, 0.0), 1.0),
                        0.0,
                    )
                ),
                2
            ) AS consumed_cores,
            ROUND(
                COALESCE(t.gc_time_ms, 0.0) * 100.0
                / NULLIF(COALESCE(t.run_time_ms, 0.0), 0.0),
                1
            ) AS gc_overhead_pct,
            COALESCE(t.peak_execution_memory_bytes, 0)
                AS peak_execution_memory_bytes,
            COALESCE(t.memory_spilled_bytes, 0) AS memory_spilled_bytes,
            COALESCE(t.disk_spilled_bytes, 0) AS disk_spilled_bytes,
            COALESCE(t.shuffle_read_bytes, 0) AS shuffle_read_bytes,
            COALESCE(t.shuffle_write_bytes, 0) AS shuffle_write_bytes
        FROM exec_base AS e
        FULL OUTER JOIN task_agg AS t
            ON e.executor_id = t.executor_id
        ORDER BY TRY_CAST(COALESCE(e.executor_id, t.executor_id) AS INTEGER),
                 COALESCE(e.executor_id, t.executor_id)
        LIMIT $limit
        """,
        params={"app_id": app_id, "limit": max(1, min(limit, 64))},
    )
    return {"app_id": app_id, "workers": rows}


def telemetry_get_stages_page(
    app_id: str,
    parquet_prefix: str,
    *,
    page: int = 1,
    page_size: int = 25,
    status_filter: str = "all",
    search: str = "",
    sort_by: str = "duration_desc",
) -> dict[str, Any]:
    """Return a paginated, filtered, sorted page of Spark stages."""
    log_mcp_tool_call(
        SERVER_NAME,
        "telemetry_get_stages_page",
        {
            "app_id": app_id,
            "page": page,
            "page_size": page_size,
            "status_filter": status_filter,
        },
    )
    safe_size = max(1, min(page_size, 100))
    safe_page = max(1, page)
    safe_offset = (safe_page - 1) * safe_size

    sort_sql_map = {
        "duration_desc": "duration_ms DESC NULLS LAST, stage_id ASC",
        "skew_desc": "duration_skew_ratio DESC NULLS LAST, duration_ms DESC",
        "spill_desc": "disk_bytes_spilled DESC NULLS LAST, duration_ms DESC",
        "stage_id_asc": "stage_id ASC, stage_attempt_id ASC",
        "stage_id_desc": "stage_id DESC, stage_attempt_id DESC",
    }
    order_clause = sort_sql_map.get(
        sort_by, "duration_ms DESC NULLS LAST, stage_id ASC"
    )

    filter_clauses = {
        "all": "TRUE",
        "bottlenecks": (
            "(duration_skew_ratio >= 3.0 OR disk_bytes_spilled > 0 "
            "OR UPPER(COALESCE(status, '')) = 'FAILED')"
        ),
        "spill": "disk_bytes_spilled > 0",
        "skew": "duration_skew_ratio >= 3.0",
        "failed": "UPPER(COALESCE(status, '')) = 'FAILED'",
    }
    filter_clause = filter_clauses.get(status_filter, "TRUE")
    q_pattern = f"%{search.strip().lower()}%"

    base_cte = """
        WITH task_agg AS (
            SELECT
                stage_id,
                stage_attempt_id,
                COUNT(*) AS completed_tasks,
                ROUND(QUANTILE_CONT(duration_ms, 0.50), 2)
                    AS p50_task_duration_ms,
                ROUND(QUANTILE_CONT(duration_ms, 0.95), 2)
                    AS p95_task_duration_ms,
                ROUND(MAX(duration_ms), 2) AS max_task_duration_ms,
                COALESCE(SUM(input_bytes), 0) AS input_bytes,
                COALESCE(SUM(total_shuffle_read_bytes), 0)
                    AS shuffle_read_bytes,
                COALESCE(SUM(shuffle_bytes_written), 0) AS shuffle_write_bytes,
                COALESCE(SUM(disk_bytes_spilled), 0) AS disk_bytes_spilled,
                COALESCE(SUM(memory_bytes_spilled), 0) AS memory_bytes_spilled,
                ROUND(COALESCE(SUM(jvm_gc_time_ms), 0.0), 2) AS jvm_gc_time_ms
            FROM tasks
            WHERE app_id = $app_id
            GROUP BY stage_id, stage_attempt_id
        ),
        merged AS (
            SELECT
                s.stage_id,
                s.stage_attempt_id,
                COALESCE(s.stage_name, 'stage') AS stage_name,
                COALESCE(s.num_tasks, t.completed_tasks, 0) AS num_tasks,
                ROUND(COALESCE(s.duration_ms, 0.0), 2) AS duration_ms,
                COALESCE(s.status, 'COMPLETE') AS status,
                COALESCE(t.p50_task_duration_ms, 0.0) AS p50_task_duration_ms,
                COALESCE(t.p95_task_duration_ms, 0.0) AS p95_task_duration_ms,
                COALESCE(t.max_task_duration_ms, 0.0) AS max_task_duration_ms,
                ROUND(
                    COALESCE(
                        t.max_task_duration_ms
                        / NULLIF(t.p50_task_duration_ms, 0),
                        1.0
                    ),
                    2
                ) AS duration_skew_ratio,
                COALESCE(t.input_bytes, 0) AS input_bytes,
                COALESCE(t.shuffle_read_bytes, 0) AS shuffle_read_bytes,
                COALESCE(t.shuffle_write_bytes, 0) AS shuffle_write_bytes,
                COALESCE(t.disk_bytes_spilled, 0) AS disk_bytes_spilled,
                COALESCE(t.memory_bytes_spilled, 0) AS memory_bytes_spilled,
                COALESCE(t.jvm_gc_time_ms, 0.0) AS jvm_gc_time_ms
            FROM stages AS s
            LEFT JOIN task_agg AS t
                ON s.stage_id = t.stage_id
               AND s.stage_attempt_id = t.stage_attempt_id
            WHERE s.app_id = $app_id
        )
    """

    counts_rows = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("stages", "tasks"),
        sql=base_cte
        + """
        SELECT
            COUNT(*) AS all_count,
            COUNT(*) FILTER (
                WHERE duration_skew_ratio >= 3.0
                   OR disk_bytes_spilled > 0
                   OR UPPER(COALESCE(status, '')) = 'FAILED'
            ) AS bottlenecks_count,
            COUNT(*) FILTER (WHERE disk_bytes_spilled > 0) AS spill_count,
            COUNT(*) FILTER (WHERE duration_skew_ratio >= 3.0) AS skew_count,
            COUNT(*) FILTER (
                WHERE UPPER(COALESCE(status, '')) = 'FAILED'
            ) AS failed_count
        FROM merged
        """,
        params={"app_id": app_id},
    )
    c_row = counts_rows[0] if counts_rows else {}
    counts = {
        "all": int(c_row.get("all_count") or 0),
        "bottlenecks": int(c_row.get("bottlenecks_count") or 0),
        "spill": int(c_row.get("spill_count") or 0),
        "skew": int(c_row.get("skew_count") or 0),
        "failed": int(c_row.get("failed_count") or 0),
    }

    filtered_total_rows = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("stages", "tasks"),
        sql=base_cte
        + f"""
        SELECT COUNT(*) AS filtered_total
        FROM merged
        WHERE {filter_clause}
          AND (
              $q = '%%'
              OR LOWER(stage_name) LIKE $q
              OR LOWER('s' || CAST(stage_id AS VARCHAR)) LIKE $q
              OR CAST(stage_id AS VARCHAR) LIKE $q
          )
        """,
        params={"app_id": app_id, "q": q_pattern},
    )
    filtered_total = int(
        (filtered_total_rows[0] if filtered_total_rows else {}).get(
            "filtered_total"
        )
        or 0
    )

    stages = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("stages", "tasks"),
        sql=base_cte
        + f"""
        SELECT *
        FROM merged
        WHERE {filter_clause}
          AND (
              $q = '%%'
              OR LOWER(stage_name) LIKE $q
              OR LOWER('s' || CAST(stage_id AS VARCHAR)) LIKE $q
              OR CAST(stage_id AS VARCHAR) LIKE $q
          )
        ORDER BY {order_clause}
        LIMIT $limit OFFSET $offset
        """,
        params={
            "app_id": app_id,
            "q": q_pattern,
            "limit": safe_size,
            "offset": safe_offset,
        },
    )

    return {
        "app_id": app_id,
        "page": safe_page,
        "page_size": safe_size,
        "total": filtered_total,
        "counts": counts,
        "stages": stages,
    }


def telemetry_get_sql_plans(
    app_id: str,
    parquet_prefix: str,
    limit: int = 60,
) -> dict[str, Any]:
    """Return Catalyst SQL executions and final physical plan DAG nodes."""
    log_mcp_tool_call(
        SERVER_NAME,
        "telemetry_get_sql_plans",
        {"app_id": app_id, "limit": limit},
    )
    executions = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("sql_executions",),
        sql="""
        SELECT
            execution_id,
            description,
            duration_ms,
            aqe_update_count,
            error_message
        FROM sql_executions
        WHERE app_id = $app_id
        ORDER BY duration_ms DESC NULLS LAST
        LIMIT 10
        """,
        params={"app_id": app_id},
    )
    nodes = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("sql_plans",),
        sql="""
        SELECT
            execution_id,
            plan_phase,
            node_id,
            parent_node_id,
            depth,
            node_name,
            LEFT(simple_string, 240) AS simple_string
        FROM sql_plans
        WHERE app_id = $app_id
          AND plan_phase = 'final'
        ORDER BY execution_id ASC, node_id ASC
        LIMIT $limit
        """,
        params={"app_id": app_id, "limit": max(1, min(limit, 120))},
    )
    return {
        "app_id": app_id,
        "executions": executions,
        "plan_nodes": nodes,
    }


def telemetry_get_scan_tasks(
    app_id: str,
    parquet_prefix: str,
    limit: int = 5,
) -> dict[str, Any]:
    """Return input scan stages to diagnose small files and scheduler delay."""
    log_mcp_tool_call(
        SERVER_NAME,
        "telemetry_get_scan_tasks",
        {"app_id": app_id, "limit": limit},
    )
    rows = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("tasks", "stages"),
        sql="""
        SELECT
            t.stage_id,
            MAX(s.stage_name) AS stage_name,
            COUNT(*) AS num_tasks,
            SUM(t.input_bytes) AS total_input_bytes,
            QUANTILE_CONT(t.input_bytes, 0.50) AS p50_input_bytes,
            ROUND(QUANTILE_CONT(t.duration_ms, 0.50), 2) AS p50_duration_ms,
            ROUND(
                SUM(t.scheduler_delay_ms) * 100.0
                / NULLIF(SUM(t.duration_ms), 0),
                2
            ) AS scheduler_overhead_pct
        FROM tasks AS t
        LEFT JOIN stages AS s
            ON s.app_id = t.app_id
           AND s.stage_id = t.stage_id
           AND s.stage_attempt_id = t.stage_attempt_id
        WHERE t.app_id = $app_id
          AND t.failed = FALSE
        GROUP BY t.stage_id
        ORDER BY num_tasks DESC, total_input_bytes DESC
        LIMIT $limit
        """,
        params={"app_id": app_id, "limit": max(1, min(limit, 20))},
    )
    return {"app_id": app_id, "scan_stages": rows}


def telemetry_get_storage_blocks(
    app_id: str,
    parquet_prefix: str,
    limit: int = 20,
) -> dict[str, Any]:
    """Return persisted RDD/DataFrame storage blocks and unpersist status."""
    log_mcp_tool_call(
        SERVER_NAME,
        "telemetry_get_storage_blocks",
        {"app_id": app_id, "limit": limit},
    )
    rows = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("storage_blocks",),
        sql="""
        SELECT
            rdd_id,
            COUNT(DISTINCT executor_id) AS executor_count,
            BOOL_OR(deserialized) AS deserialized,
            BOOL_OR(use_memory) AS use_memory,
            BOOL_OR(use_disk) AS use_disk,
            BOOL_OR(was_unpersisted) AS was_unpersisted,
            SUM(peak_memory_bytes) AS total_peak_memory_bytes,
            SUM(peak_disk_bytes) AS total_peak_disk_bytes
        FROM storage_blocks
        WHERE app_id = $app_id
        GROUP BY rdd_id
        ORDER BY total_peak_memory_bytes DESC
        LIMIT $limit
        """,
        params={"app_id": app_id, "limit": max(1, min(limit, 50))},
    )
    return {"app_id": app_id, "storage_blocks": rows}


def telemetry_get_failures(
    app_id: str,
    parquet_prefix: str,
    limit: int = 20,
) -> dict[str, Any]:
    """Return scrubbed task, stage, job, and executor failure signatures."""
    log_mcp_tool_call(
        SERVER_NAME,
        "telemetry_get_failures",
        {"app_id": app_id, "limit": limit},
    )
    failures = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("failures",),
        sql="""
        SELECT
            source_event,
            stage_id,
            executor_id,
            reason_type,
            exception_class,
            error_signature,
            LEFT(message, 280) AS message
        FROM failures
        WHERE app_id = $app_id
        ORDER BY event_time_ms ASC
        LIMIT $limit
        """,
        params={"app_id": app_id, "limit": max(1, min(limit, 50))},
    )
    lost_executors = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("executors",),
        sql="""
        SELECT
            executor_id,
            host,
            total_cores,
            active_duration_ms,
            removed_reason,
            is_oom_or_lost
        FROM executors
        WHERE app_id = $app_id
          AND is_oom_or_lost = TRUE
        LIMIT 20
        """,
        params={"app_id": app_id},
    )
    return {
        "app_id": app_id,
        "failures": failures,
        "lost_executors": lost_executors,
    }


def telemetry_get_stage_timeline(
    app_id: str,
    parquet_prefix: str,
    limit: int = 20,
) -> dict[str, Any]:
    """Return stage timeline and task duration quantiles for visualization."""
    log_mcp_tool_call(
        SERVER_NAME,
        "telemetry_get_stage_timeline",
        {"app_id": app_id, "limit": limit},
    )
    stages = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("stages",),
        sql="""
        SELECT
            stage_id,
            stage_attempt_id,
            stage_name,
            num_tasks,
            submission_time_ms,
            completion_time_ms,
            duration_ms,
            status
        FROM stages
        WHERE app_id = $app_id
        ORDER BY submission_time_ms ASC, stage_id ASC
        LIMIT $limit
        """,
        params={"app_id": app_id, "limit": max(1, min(limit, 50))},
    )
    quantiles = _query_parquet(
        parquet_prefix=parquet_prefix,
        tables=("tasks",),
        sql="""
        SELECT
            stage_id,
            ROUND(MIN(duration_ms), 2) AS min_ms,
            ROUND(QUANTILE_CONT(duration_ms, 0.25), 2) AS p25_ms,
            ROUND(QUANTILE_CONT(duration_ms, 0.50), 2) AS p50_ms,
            ROUND(QUANTILE_CONT(duration_ms, 0.75), 2) AS p75_ms,
            ROUND(QUANTILE_CONT(duration_ms, 0.95), 2) AS p95_ms,
            ROUND(MAX(duration_ms), 2) AS max_ms
        FROM tasks
        WHERE app_id = $app_id
          AND failed = FALSE
        GROUP BY stage_id
        ORDER BY max_ms DESC
        LIMIT $limit
        """,
        params={"app_id": app_id, "limit": max(1, min(limit, 20))},
    )
    return {
        "app_id": app_id,
        "stages": stages,
        "task_duration_quantiles": quantiles,
    }


def create_telemetry_mcp() -> FastMCP:
    """Create and configure the read-only ``telemetry-mcp`` FastMCP server."""
    server = FastMCP(
        name=SERVER_NAME,
        instructions=(
            "Strictly read-only Apache Spark 3.5 DuckDB telemetry server. "
            "All queries are parameterized SELECT projections over scrubbed "
            "Parquet tables."
        ),
    )
    server.tool()(telemetry_get_report_summary)
    server.tool()(telemetry_get_stage_skew)
    server.tool()(telemetry_get_spill_stages)
    server.tool()(telemetry_get_sql_plans)
    server.tool()(telemetry_get_scan_tasks)
    server.tool()(telemetry_get_storage_blocks)
    server.tool()(telemetry_get_failures)
    server.tool()(telemetry_get_stage_timeline)
    return server


telemetry_mcp = create_telemetry_mcp()

if __name__ == "__main__":
    telemetry_mcp.run()
