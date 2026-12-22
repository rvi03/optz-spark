"""DuckDB SQL detection rules for memory, spill, GC, and cache (DR-02,08,13)."""

from __future__ import annotations

from typing import Any

import duckdb

from optz_spark.contracts import BottleneckFamily, DetectionFinding
from optz_spark.telemetry.duckdb_utils import fetch_dicts, parse_severity


def rule_dr02_spill(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect execution memory and disk spill pressure per stage (DR-02)."""
    rows = fetch_dicts(
        conn,
        """
        WITH spill_stats AS (
            SELECT
                t.stage_id,
                t.stage_attempt_id,
                COUNT(*) AS total_tasks,
                COUNT(*) FILTER (WHERE t.disk_bytes_spilled > 0)
                    AS tasks_with_disk_spill,
                SUM(t.memory_bytes_spilled) AS total_mem_spill_bytes,
                SUM(t.disk_bytes_spilled) AS total_disk_spill_bytes,
                SUM(t.input_bytes + t.total_shuffle_read_bytes)
                    AS total_processed_bytes,
                MAX(t.peak_execution_memory_bytes)
                    AS max_peak_exec_mem_bytes
            FROM tasks AS t
            WHERE t.app_id = $app_id
            GROUP BY t.stage_id, t.stage_attempt_id
        )
        SELECT
            stage_id,
            total_tasks,
            tasks_with_disk_spill,
            total_mem_spill_bytes,
            total_disk_spill_bytes,
            max_peak_exec_mem_bytes,
            ROUND(total_disk_spill_bytes * 1.0
                / NULLIF(total_processed_bytes, 0), 3) AS disk_spill_ratio,
            ROUND(total_mem_spill_bytes * 1.0
                / NULLIF(total_processed_bytes, 0), 3) AS mem_spill_ratio,
            CASE
                WHEN total_disk_spill_bytes >= 1073741824
                  OR total_disk_spill_bytes * 1.0
                     / NULLIF(total_processed_bytes, 0) >= 0.50
                    THEN 'CRITICAL'
                WHEN total_disk_spill_bytes >= 67108864
                  OR total_disk_spill_bytes * 1.0
                     / NULLIF(total_processed_bytes, 0) >= 0.15
                    THEN 'HIGH'
                ELSE 'MEDIUM'
            END AS severity
        FROM spill_stats
        WHERE total_disk_spill_bytes >= 1048576
           OR total_mem_spill_bytes * 1.0
              / NULLIF(total_processed_bytes, 0) >= 0.25
        ORDER BY total_disk_spill_bytes DESC
        LIMIT 3
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-02",
            bottleneck_id=BottleneckFamily.BN_02,
            severity=parse_severity(r["severity"]),
            title="Execution Memory and Disk Spill",
            summary=(
                f"Stage {r['stage_id']} spilled "
                f"{int(r['total_disk_spill_bytes']) // 1048576} MiB to "
                f"disk and {int(r['total_mem_spill_bytes']) // 1048576} "
                "MiB from execution memory."
            ),
            stage_id=int(r["stage_id"]),
            metrics={
                "total_tasks": int(r["total_tasks"]),
                "tasks_with_disk_spill": int(r["tasks_with_disk_spill"]),
                "total_mem_spill_bytes": int(r["total_mem_spill_bytes"]),
                "total_disk_spill_bytes": int(r["total_disk_spill_bytes"]),
                "disk_spill_ratio": float(r["disk_spill_ratio"] or 0.0),
                "mem_spill_ratio": float(r["mem_spill_ratio"] or 0.0),
            },
        )
        for r in rows
    ]


def rule_dr08_gc_pressure(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect JVM garbage collection overhead across stages (DR-08)."""
    rows = fetch_dicts(
        conn,
        """
        WITH gc_stats AS (
            SELECT
                t.stage_id,
                t.stage_attempt_id,
                SUM(t.jvm_gc_time_ms) AS sum_gc_ms,
                SUM(t.executor_run_time_ms) AS sum_exec_run_ms,
                MAX(t.jvm_gc_time_ms) AS max_task_gc_ms,
                MAX(t.jvm_gc_time_ms * 100.0
                    / NULLIF(t.executor_run_time_ms, 0))
                    AS max_task_gc_pct
            FROM tasks AS t
            WHERE t.app_id = $app_id
            GROUP BY t.stage_id, t.stage_attempt_id
        )
        SELECT
            stage_id,
            ROUND(sum_gc_ms * 100.0 / NULLIF(sum_exec_run_ms, 0), 2)
                AS gc_time_pct,
            ROUND(max_task_gc_pct, 2) AS max_task_gc_pct,
            sum_gc_ms,
            max_task_gc_ms,
            CASE
                WHEN sum_gc_ms * 100.0 / NULLIF(sum_exec_run_ms, 0) >= 20.0
                  AND sum_gc_ms >= 2000 THEN 'CRITICAL'
                WHEN sum_gc_ms * 100.0 / NULLIF(sum_exec_run_ms, 0) >= 10.0
                  AND sum_gc_ms >= 1000 THEN 'HIGH'
                ELSE 'MEDIUM'
            END AS severity
        FROM gc_stats
        WHERE sum_exec_run_ms >= 5000
          AND sum_gc_ms >= 500
          AND sum_gc_ms * 100.0 / NULLIF(sum_exec_run_ms, 0) >= 6.0
        ORDER BY gc_time_pct DESC
        LIMIT 3
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-08",
            bottleneck_id=BottleneckFamily.BN_05,
            severity=parse_severity(r["severity"]),
            title="JVM Garbage Collection Pressure",
            summary=(
                f"Stage {r['stage_id']} spent {r['gc_time_pct']}% of "
                f"executor run time in JVM GC ({r['sum_gc_ms']} ms total)."
            ),
            stage_id=int(r["stage_id"]),
            metrics={
                "gc_time_pct": float(r["gc_time_pct"] or 0.0),
                "max_task_gc_pct": float(r["max_task_gc_pct"] or 0.0),
                "sum_gc_ms": float(r["sum_gc_ms"] or 0.0),
                "max_task_gc_ms": float(r["max_task_gc_ms"] or 0.0),
            },
        )
        for r in rows
    ]


def rule_dr13_cache_misuse(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect un-freed or deserialized RDD caches starving execution RAM."""
    rows = fetch_dicts(
        conn,
        """
        WITH cache_usage AS (
            SELECT
                sb.rdd_id,
                SUM(sb.peak_memory_bytes) AS peak_mem_bytes,
                SUM(sb.peak_disk_bytes) AS peak_disk_bytes,
                BOOL_OR(
                    sb.use_memory AND NOT sb.use_disk AND sb.deserialized
                ) AS is_memory_only_deser,
                BOOL_OR(sb.was_unpersisted) AS was_unpersisted
            FROM storage_blocks AS sb
            WHERE sb.app_id = $app_id
            GROUP BY sb.rdd_id
        ),
        spill_total AS (
            SELECT COALESCE(SUM(disk_bytes_spilled), 0)
                AS app_disk_spill_bytes
            FROM tasks
            WHERE app_id = $app_id
        ),
        inmem_scans AS (
            SELECT COUNT(*) AS inmemory_scan_nodes
            FROM sql_plans
            WHERE app_id = $app_id
              AND plan_phase = 'final'
              AND node_name = 'InMemoryTableScan'
        )
        SELECT
            cu.rdd_id,
            cu.peak_mem_bytes,
            cu.peak_disk_bytes,
            cu.is_memory_only_deser,
            cu.was_unpersisted,
            st.app_disk_spill_bytes,
            ims.inmemory_scan_nodes,
            CASE
                WHEN cu.was_unpersisted = FALSE
                  AND st.app_disk_spill_bytes > 1048576 THEN 'CRITICAL'
                WHEN cu.is_memory_only_deser = TRUE
                  OR ims.inmemory_scan_nodes <= 1 THEN 'HIGH'
                ELSE 'MEDIUM'
            END AS severity
        FROM cache_usage AS cu
        CROSS JOIN spill_total AS st
        CROSS JOIN inmem_scans AS ims
        WHERE cu.peak_mem_bytes >= 1048576
          AND (
              cu.was_unpersisted = FALSE
              OR cu.is_memory_only_deser = TRUE
              OR ims.inmemory_scan_nodes <= 1
          )
        ORDER BY cu.peak_mem_bytes DESC
        LIMIT 3
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-13",
            bottleneck_id=BottleneckFamily.BN_10,
            severity=parse_severity(r["severity"]),
            title="Cache Misuse and Storage Memory Starvation",
            summary=(
                f"Cached RDD {r['rdd_id']} retained "
                f"{round(int(r['peak_mem_bytes']) / 1048576, 1)} MiB "
                f"(unpersisted={r['was_unpersisted']}, "
                f"memory_only_deser={r['is_memory_only_deser']})."
            ),
            metrics={
                "rdd_id": int(r["rdd_id"]),
                "peak_mem_bytes": int(r["peak_mem_bytes"]),
                "is_memory_only_deser": bool(r["is_memory_only_deser"]),
                "was_unpersisted": bool(r["was_unpersisted"]),
                "app_disk_spill_bytes": int(r["app_disk_spill_bytes"]),
                "inmemory_scan_nodes": int(r["inmemory_scan_nodes"]),
            },
        )
        for r in rows
    ]
