"""DuckDB SQL rules for shuffle and skew bottlenecks (DR-01, 03, 04, 05)."""

from __future__ import annotations

from typing import Any

import duckdb

from optz_spark.contracts import BottleneckFamily, DetectionFinding
from optz_spark.telemetry.duckdb_utils import fetch_dicts, parse_severity


def rule_dr01_skew(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect data skew and straggler tasks across stages (DR-01)."""
    rows = fetch_dicts(
        conn,
        """
        WITH stage_task_stats AS (
            SELECT
                t.stage_id,
                t.stage_attempt_id,
                COUNT(*) AS completed_tasks,
                QUANTILE_CONT(t.duration_ms, 0.50) AS p50_duration_ms,
                QUANTILE_CONT(t.duration_ms, 0.95) AS p95_duration_ms,
                MAX(t.duration_ms) AS max_duration_ms,
                QUANTILE_CONT(t.total_shuffle_read_bytes, 0.50)
                    AS p50_read_bytes,
                MAX(t.total_shuffle_read_bytes) AS max_read_bytes,
                QUANTILE_CONT(
                    t.input_records + t.shuffle_records_read, 0.50
                ) AS p50_records,
                MAX(t.input_records + t.shuffle_records_read)
                    AS max_records,
                SUM(t.disk_bytes_spilled) AS total_disk_spill_bytes
            FROM tasks AS t
            WHERE t.app_id = $app_id
              AND t.failed = FALSE
              AND t.killed = FALSE
            GROUP BY t.stage_id, t.stage_attempt_id
        ),
        cfg AS (
            SELECT
                COALESCE(MAX(CASE
                    WHEN config_key = (
                        'spark.sql.adaptive.skewJoin.'
                        || 'skewedPartitionThresholdInBytes'
                    )
                    THEN config_value END), '256m') AS skew_threshold_cfg
            FROM configs
            WHERE app_id = $app_id
              AND source_section = 'spark_properties'
        )
        SELECT
            s.stage_id,
            s.completed_tasks,
            ROUND(s.max_duration_ms / NULLIF(s.p50_duration_ms, 0), 2)
                AS duration_skew_ratio,
            ROUND(s.max_read_bytes / NULLIF(s.p50_read_bytes, 0), 2)
                AS shuffle_read_skew_ratio,
            ROUND(s.max_records / NULLIF(s.p50_records, 0), 2)
                AS record_skew_ratio,
            s.max_duration_ms,
            s.p50_duration_ms,
            s.max_read_bytes,
            s.p50_read_bytes,
            s.total_disk_spill_bytes,
            c.skew_threshold_cfg,
            CASE
                WHEN s.max_duration_ms / NULLIF(s.p50_duration_ms, 0) >= 8.0
                  OR (s.max_read_bytes / NULLIF(s.p50_read_bytes, 0) >= 10.0
                      AND s.max_read_bytes >= 8388608) THEN 'CRITICAL'
                WHEN s.max_duration_ms / NULLIF(s.p50_duration_ms, 0) >= 4.0
                  OR (s.max_read_bytes / NULLIF(s.p50_read_bytes, 0) >= 5.0
                      AND s.max_read_bytes >= 4194304) THEN 'HIGH'
                ELSE 'MEDIUM'
            END AS severity
        FROM stage_task_stats AS s
        CROSS JOIN cfg AS c
        WHERE s.completed_tasks >= 8
          AND (s.max_duration_ms >= 500 OR s.max_read_bytes >= 8388608)
          AND (
              s.max_duration_ms / NULLIF(s.p50_duration_ms, 0) >= 2.5
              OR s.max_read_bytes / NULLIF(s.p50_read_bytes, 0) >= 3.0
          )
          AND (
              s.max_records / NULLIF(s.p50_records, 0) >= 2.5
              OR s.max_read_bytes / NULLIF(s.p50_read_bytes, 0) >= 3.0
          )
        ORDER BY duration_skew_ratio DESC NULLS LAST
        LIMIT 3
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-01",
            bottleneck_id=BottleneckFamily.BN_01,
            severity=parse_severity(r["severity"]),
            title="Data Skew and Straggler Tasks",
            summary=(
                f"Stage {r['stage_id']} exhibits "
                f"{r['duration_skew_ratio']}x task duration skew and "
                f"{r['shuffle_read_skew_ratio']}x shuffle-read skew."
            ),
            stage_id=int(r["stage_id"]),
            metrics={
                "completed_tasks": int(r["completed_tasks"]),
                "duration_skew_ratio": float(r["duration_skew_ratio"] or 0.0),
                "shuffle_read_skew_ratio": float(
                    r["shuffle_read_skew_ratio"] or 0.0
                ),
                "record_skew_ratio": float(r["record_skew_ratio"] or 0.0),
                "max_duration_ms": float(r["max_duration_ms"] or 0.0),
                "p50_duration_ms": float(r["p50_duration_ms"] or 0.0),
                "max_read_bytes": int(r["max_read_bytes"] or 0),
                "skew_threshold_cfg": str(r["skew_threshold_cfg"]),
            },
        )
        for r in rows
    ]


def rule_dr03_shuffle_amp(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect shuffle amplification and redundant Exchange operators (DR-03)."""
    rows = fetch_dicts(
        conn,
        """
        WITH app_io AS (
            SELECT
                COALESCE(SUM(t.input_bytes), 0) AS total_input_bytes,
                COALESCE(SUM(t.shuffle_bytes_written), 0)
                    AS total_shuffle_written_bytes,
                COALESCE(SUM(t.shuffle_write_time_ms), 0.0)
                    AS total_shuffle_write_time_ms,
                COALESCE(SUM(t.executor_run_time_ms), 0.0)
                    AS total_executor_run_time_ms
            FROM tasks AS t
            WHERE t.app_id = $app_id
              AND t.failed = FALSE
        ),
        plan_exchanges AS (
            SELECT COUNT(*) AS exchange_node_count
            FROM sql_plans AS p
            WHERE p.app_id = $app_id
              AND p.plan_phase = 'final'
              AND p.node_name = 'Exchange'
        )
        SELECT
            a.total_input_bytes,
            a.total_shuffle_written_bytes,
            ROUND(a.total_shuffle_written_bytes * 1.0
                / NULLIF(a.total_input_bytes, 0), 2)
                AS shuffle_to_input_ratio,
            ROUND(a.total_shuffle_write_time_ms * 100.0
                / NULLIF(a.total_executor_run_time_ms, 0), 2)
                AS shuffle_write_pct,
            e.exchange_node_count,
            CASE
                WHEN a.total_shuffle_written_bytes * 1.0
                     / NULLIF(a.total_input_bytes, 0) >= 5.0
                  AND a.total_shuffle_written_bytes >= 268435456
                    THEN 'CRITICAL'
                WHEN a.total_shuffle_written_bytes * 1.0
                     / NULLIF(a.total_input_bytes, 0) >= 2.5
                  AND a.total_shuffle_written_bytes >= 33554432
                    THEN 'HIGH'
                ELSE 'MEDIUM'
            END AS severity
        FROM app_io AS a
        CROSS JOIN plan_exchanges AS e
        WHERE a.total_input_bytes >= 1048576
          AND (
              a.total_shuffle_written_bytes * 1.0
                  / NULLIF(a.total_input_bytes, 0) >= 1.5
              OR e.exchange_node_count >= 4
          )
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-03",
            bottleneck_id=BottleneckFamily.BN_03,
            severity=parse_severity(r["severity"]),
            title="Shuffle Amplification and Redundant Exchanges",
            summary=(
                f"Shuffle-to-input ratio reached "
                f"{r['shuffle_to_input_ratio']}x across "
                f"{r['exchange_node_count']} final Exchange operators."
            ),
            metrics={
                "total_input_bytes": int(r["total_input_bytes"]),
                "total_shuffle_written_bytes": int(
                    r["total_shuffle_written_bytes"]
                ),
                "shuffle_to_input_ratio": float(
                    r["shuffle_to_input_ratio"] or 0.0
                ),
                "shuffle_write_pct": float(r["shuffle_write_pct"] or 0.0),
                "exchange_node_count": int(r["exchange_node_count"]),
            },
        )
        for r in rows
    ]


def rule_dr04_tiny_shuffle(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect over-partitioned tiny shuffle tasks and scheduler overhead."""
    rows = fetch_dicts(
        conn,
        """
        WITH stage_overhead AS (
            SELECT
                t.stage_id,
                t.stage_attempt_id,
                COUNT(*) AS num_tasks,
                SUM(t.total_shuffle_read_bytes) AS total_read_bytes,
                QUANTILE_CONT(t.total_shuffle_read_bytes, 0.50)
                    AS p50_read_bytes,
                QUANTILE_CONT(t.duration_ms, 0.50) AS p50_duration_ms,
                SUM(t.duration_ms) AS sum_task_duration_ms,
                SUM(t.scheduler_delay_ms) AS sum_scheduler_delay_ms,
                COUNT(*) FILTER (WHERE t.duration_ms < 500) * 100.0
                    / NULLIF(COUNT(*), 0) AS tiny_task_pct
            FROM tasks AS t
            WHERE t.app_id = $app_id
              AND t.failed = FALSE
            GROUP BY t.stage_id, t.stage_attempt_id
        )
        SELECT
            stage_id,
            num_tasks,
            ROUND(tiny_task_pct, 1) AS tiny_task_pct,
            p50_read_bytes,
            ROUND(p50_duration_ms, 1) AS p50_duration_ms,
            ROUND(sum_scheduler_delay_ms * 100.0
                / NULLIF(sum_task_duration_ms, 0), 1)
                AS scheduler_overhead_pct,
            CASE
                WHEN tiny_task_pct >= 80.0
                  AND p50_read_bytes < 1048576
                  AND sum_scheduler_delay_ms * 100.0
                      / NULLIF(sum_task_duration_ms, 0) >= 40.0
                    THEN 'CRITICAL'
                WHEN tiny_task_pct >= 70.0 AND p50_read_bytes < 4194304
                    THEN 'HIGH'
                ELSE 'MEDIUM'
            END AS severity
        FROM stage_overhead
        WHERE num_tasks >= 32
          AND total_read_bytes > 0
          AND sum_task_duration_ms >= 1000
          AND tiny_task_pct >= 50.0
          AND p50_read_bytes < 8388608
        ORDER BY tiny_task_pct DESC
        LIMIT 3
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-04",
            bottleneck_id=BottleneckFamily.BN_03,
            severity=parse_severity(r["severity"]),
            title="Tiny Shuffle Partitions and Scheduler Overhead",
            summary=(
                f"Stage {r['stage_id']} ran {r['num_tasks']} shuffle tasks "
                f"with {r['tiny_task_pct']}% under 500 ms and "
                f"{r['scheduler_overhead_pct']}% scheduler overhead."
            ),
            stage_id=int(r["stage_id"]),
            metrics={
                "num_tasks": int(r["num_tasks"]),
                "tiny_task_pct": float(r["tiny_task_pct"] or 0.0),
                "p50_read_bytes": int(r["p50_read_bytes"] or 0),
                "p50_duration_ms": float(r["p50_duration_ms"] or 0.0),
                "scheduler_overhead_pct": float(
                    r["scheduler_overhead_pct"] or 0.0
                ),
            },
        )
        for r in rows
    ]


def rule_dr05_fetch_wait(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect shuffle fetch wait and remote shuffle network saturation."""
    rows = fetch_dicts(
        conn,
        """
        WITH fetch_stats AS (
            SELECT
                t.stage_id,
                t.stage_attempt_id,
                SUM(t.fetch_wait_time_ms) AS sum_fetch_wait_ms,
                SUM(t.executor_run_time_ms) AS sum_exec_run_ms,
                SUM(t.remote_bytes_read) AS sum_remote_bytes,
                SUM(t.remote_bytes_read_to_disk)
                    AS sum_remote_to_disk_bytes,
                SUM(t.total_shuffle_read_bytes) AS sum_total_read_bytes
            FROM tasks AS t
            WHERE t.app_id = $app_id
              AND t.failed = FALSE
            GROUP BY t.stage_id, t.stage_attempt_id
        )
        SELECT
            stage_id,
            ROUND(sum_fetch_wait_ms * 100.0
                / NULLIF(sum_exec_run_ms, 0), 2) AS fetch_wait_pct,
            ROUND(sum_remote_bytes * 1.0
                / NULLIF(sum_total_read_bytes, 0), 3) AS remote_read_ratio,
            ROUND(sum_remote_to_disk_bytes * 1.0
                / NULLIF(sum_remote_bytes, 0), 3) AS remote_to_disk_ratio,
            sum_fetch_wait_ms,
            sum_total_read_bytes,
            CASE
                WHEN sum_fetch_wait_ms * 100.0
                     / NULLIF(sum_exec_run_ms, 0) >= 30.0
                  AND sum_fetch_wait_ms >= 10000 THEN 'CRITICAL'
                WHEN sum_fetch_wait_ms * 100.0
                     / NULLIF(sum_exec_run_ms, 0) >= 15.0
                  OR sum_remote_to_disk_bytes * 1.0
                     / NULLIF(sum_remote_bytes, 0) >= 0.25 THEN 'HIGH'
                ELSE 'MEDIUM'
            END AS severity
        FROM fetch_stats
        WHERE sum_total_read_bytes >= 16777216
          AND (
              sum_fetch_wait_ms * 100.0
                  / NULLIF(sum_exec_run_ms, 0) >= 8.0
              OR sum_remote_to_disk_bytes * 1.0
                  / NULLIF(sum_remote_bytes, 0) >= 0.25
          )
        ORDER BY fetch_wait_pct DESC
        LIMIT 3
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-05",
            bottleneck_id=BottleneckFamily.BN_03,
            severity=parse_severity(r["severity"]),
            title="Shuffle Fetch Wait and Network Saturation",
            summary=(
                f"Stage {r['stage_id']} spent {r['fetch_wait_pct']}% of "
                "executor run time waiting on shuffle fetches."
            ),
            stage_id=int(r["stage_id"]),
            metrics={
                "fetch_wait_pct": float(r["fetch_wait_pct"] or 0.0),
                "remote_read_ratio": float(r["remote_read_ratio"] or 0.0),
                "remote_to_disk_ratio": float(r["remote_to_disk_ratio"] or 0.0),
                "sum_fetch_wait_ms": float(r["sum_fetch_wait_ms"] or 0.0),
            },
        )
        for r in rows
    ]
