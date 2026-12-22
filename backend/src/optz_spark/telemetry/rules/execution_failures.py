"""DuckDB SQL rules for execution and driver failures (DR-07, 09, 11, 14)."""

from __future__ import annotations

from typing import Any

import duckdb

from optz_spark.contracts import BottleneckFamily, DetectionFinding
from optz_spark.telemetry.duckdb_utils import fetch_dicts, parse_severity


def rule_dr07_broadcast_failures(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect broadcast OOMs, timeouts, and 8 GB hard-cap errors (DR-07)."""
    rows = fetch_dicts(
        conn,
        """
        SELECT
            f.execution_id,
            f.stage_id,
            f.error_signature,
            f.exception_class,
            f.message,
            CASE
                WHEN REGEXP_MATCHES(
                    LOWER(COALESCE(f.message, '')),
                    'larger than 8gb|broadcast.*timeout|futures timed out'
                    || '|broadcastexchange.*outofmemory|hashedrelation'
                ) THEN 'CRITICAL'
                ELSE 'HIGH'
            END AS severity
        FROM failures AS f
        WHERE f.app_id = $app_id
          AND (
              f.error_signature IN (
                  'SIG_BROADCAST_8GB',
                  'SIG_BROADCAST_TIMEOUT',
                  'SIG_DRIVER_OOM_BHJ'
              )
              OR REGEXP_MATCHES(
                  LOWER(COALESCE(f.message, '')),
                  'broadcast|hashedrelation|larger than 8gb|512m'
              )
          )
        ORDER BY f.event_time_ms ASC
        LIMIT 3
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-07",
            bottleneck_id=BottleneckFamily.BN_04,
            severity=parse_severity(r["severity"]),
            title="Broadcast OOM, Timeout, or 8 GB Hard Cap",
            summary=(
                f"Broadcast failure signature {r['error_signature']}: "
                f"{str(r['message'] or '')[:160]}"
            ),
            stage_id=(
                int(r["stage_id"]) if r["stage_id"] is not None else None
            ),
            execution_id=(
                int(r["execution_id"])
                if r["execution_id"] is not None
                else None
            ),
            metrics={
                "error_signature": str(r["error_signature"] or ""),
                "exception_class": str(r["exception_class"] or ""),
            },
        )
        for r in rows
    ]


def rule_dr09_executor_loss(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect abnormal executor removals and container OOM kills (DR-09)."""
    rows = fetch_dicts(
        conn,
        """
        SELECT
            e.executor_id,
            e.host,
            e.removed_time_ms,
            e.removed_reason,
            CASE
                WHEN REGEXP_MATCHES(
                    LOWER(COALESCE(e.removed_reason, '')),
                    'exit code[: ]*137|oomkilled|container killed'
                    || '|exceeding .*memory limits|outofmemory'
                ) THEN 'CRITICAL'
                WHEN REGEXP_MATCHES(
                    LOWER(COALESCE(e.removed_reason, '')),
                    'heartbeat|rpc client disassociated'
                    || '|lost executor|command exited'
                ) THEN 'HIGH'
                ELSE 'MEDIUM'
            END AS severity
        FROM executors AS e
        INNER JOIN application AS a
            ON a.app_id = e.app_id
        WHERE e.app_id = $app_id
          AND e.executor_id <> 'driver'
          AND e.removed_time_ms IS NOT NULL
          AND (a.end_time_ms IS NULL
               OR e.removed_time_ms < a.end_time_ms - 5000)
          AND NOT REGEXP_MATCHES(
              LOWER(COALESCE(e.removed_reason, '')),
              'idle|decommission|dynamic allocation'
              || '|driver requested shutdown'
          )
        ORDER BY e.removed_time_ms ASC
        LIMIT 3
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-09",
            bottleneck_id=BottleneckFamily.BN_05,
            severity=parse_severity(r["severity"]),
            title="Executor Loss and Container Memory Kills",
            summary=(
                f"Executor {r['executor_id']} removed abnormally: "
                f"{str(r['removed_reason'] or '')[:160]}"
            ),
            executor_id=str(r["executor_id"]),
            metrics={
                "host": str(r["host"] or ""),
                "removed_time_ms": int(r["removed_time_ms"] or 0),
            },
        )
        for r in rows
    ]


def rule_dr11_fetch_failed(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect FetchFailed cascades and stage retry storms (DR-11)."""
    rows = fetch_dicts(
        conn,
        """
        WITH fetch_events AS (
            SELECT
                f.stage_id,
                COUNT(*) AS fetch_failed_count,
                COUNT(DISTINCT f.failed_bm_executor_id)
                    AS lost_bm_executors,
                MAX(f.stage_attempt_id) AS max_attempt_seen
            FROM failures AS f
            WHERE f.app_id = $app_id
              AND f.reason_type = 'FetchFailed'
            GROUP BY f.stage_id
        ),
        dra_cfg AS (
            SELECT
                MAX(CASE WHEN config_key = 'spark.dynamicAllocation.enabled'
                    THEN LOWER(config_value) END) AS dra_enabled,
                MAX(CASE WHEN config_key = 'spark.shuffle.service.enabled'
                    THEN LOWER(config_value) END) AS ess_enabled,
                MAX(CASE
                    WHEN config_key = (
                        'spark.dynamicAllocation.'
                        || 'shuffleTracking.enabled'
                    )
                    THEN LOWER(config_value) END) AS tracking_enabled
            FROM configs
            WHERE app_id = $app_id
              AND source_section = 'spark_properties'
        )
        SELECT
            fe.stage_id,
            fe.fetch_failed_count,
            fe.lost_bm_executors,
            fe.max_attempt_seen,
            (
                COALESCE(d.dra_enabled, 'false') = 'true'
                AND COALESCE(d.ess_enabled, 'false') <> 'true'
                AND COALESCE(d.tracking_enabled, 'false') <> 'true'
            ) AS missing_shuffle_persistence_cfg,
            CASE
                WHEN fe.max_attempt_seen >= 2 THEN 'CRITICAL'
                ELSE 'HIGH'
            END AS severity
        FROM fetch_events AS fe
        CROSS JOIN dra_cfg AS d
        ORDER BY fe.fetch_failed_count DESC
        LIMIT 3
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-11",
            bottleneck_id=BottleneckFamily.BN_08,
            severity=parse_severity(r["severity"]),
            title="FetchFailed Cascade and Stage Retry Storm",
            summary=(
                f"Stage {r['stage_id']} recorded "
                f"{r['fetch_failed_count']} FetchFailed errors across "
                f"{r['lost_bm_executors']} lost block managers."
            ),
            stage_id=(
                int(r["stage_id"]) if r["stage_id"] is not None else None
            ),
            metrics={
                "fetch_failed_count": int(r["fetch_failed_count"]),
                "lost_bm_executors": int(r["lost_bm_executors"]),
                "max_attempt_seen": int(r["max_attempt_seen"] or 0),
                "missing_shuffle_persistence_cfg": bool(
                    r["missing_shuffle_persistence_cfg"]
                ),
            },
        )
        for r in rows
    ]


def rule_dr14_driver_bottleneck(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect driver idle gaps and high result serialization overhead."""
    rows = fetch_dicts(
        conn,
        """
        WITH stage_intervals AS (
            SELECT
                submission_time_ms AS ts_start,
                completion_time_ms AS ts_end
            FROM stages
            WHERE app_id = $app_id
              AND completion_time_ms IS NOT NULL
        ),
        ordered_intervals AS (
            SELECT
                ts_start,
                MAX(ts_end) OVER (
                    ORDER BY ts_start
                    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                ) AS prev_max_end,
                ts_end
            FROM stage_intervals
        ),
        merged_busy AS (
            SELECT
                COALESCE(SUM(GREATEST(
                    ts_end - GREATEST(
                        ts_start, COALESCE(prev_max_end, ts_start)
                    ),
                    0
                )), 0) AS cluster_busy_ms
            FROM ordered_intervals
        ),
        result_stats AS (
            SELECT
                COALESCE(SUM(result_size_bytes), 0) AS total_result_bytes,
                COALESCE(MAX(result_size_bytes), 0)
                    AS max_task_result_bytes,
                COALESCE(SUM(result_serialization_time_ms), 0.0)
                    AS sum_result_ser_ms,
                COALESCE(SUM(getting_result_ms), 0.0)
                    AS sum_getting_result_ms,
                COALESCE(SUM(executor_run_time_ms), 0.0) AS sum_exec_run_ms
            FROM tasks
            WHERE app_id = $app_id
        )
        SELECT
            a.duration_ms AS app_duration_ms,
            mb.cluster_busy_ms,
            ROUND(GREATEST(a.duration_ms - mb.cluster_busy_ms, 0) * 100.0
                / NULLIF(a.duration_ms, 0), 1) AS driver_idle_gap_pct,
            rs.total_result_bytes,
            rs.max_task_result_bytes,
            ROUND(rs.sum_result_ser_ms * 100.0
                / NULLIF(rs.sum_exec_run_ms, 0), 2) AS result_ser_pct,
            ROUND(rs.sum_getting_result_ms * 100.0
                / NULLIF(rs.sum_exec_run_ms, 0), 2) AS getting_result_pct,
            CASE
                WHEN GREATEST(a.duration_ms - mb.cluster_busy_ms, 0) * 100.0
                     / NULLIF(a.duration_ms, 0) >= 40.0
                  OR rs.total_result_bytes >= 536870912 THEN 'CRITICAL'
                WHEN GREATEST(a.duration_ms - mb.cluster_busy_ms, 0) * 100.0
                     / NULLIF(a.duration_ms, 0) >= 25.0
                  OR rs.sum_result_ser_ms * 100.0
                     / NULLIF(rs.sum_exec_run_ms, 0) >= 15.0 THEN 'HIGH'
                ELSE 'MEDIUM'
            END AS severity
        FROM application AS a
        CROSS JOIN merged_busy AS mb
        CROSS JOIN result_stats AS rs
        WHERE a.app_id = $app_id
          AND a.duration_ms >= 15000
          AND (
              GREATEST(a.duration_ms - mb.cluster_busy_ms, 0) * 100.0
                  / NULLIF(a.duration_ms, 0) >= 25.0
              OR rs.total_result_bytes >= 536870912
              OR rs.max_task_result_bytes >= 16777216
              OR rs.sum_result_ser_ms * 100.0
                  / NULLIF(rs.sum_exec_run_ms, 0) >= 15.0
          )
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-14",
            bottleneck_id=BottleneckFamily.BN_08,
            severity=parse_severity(r["severity"]),
            title="Driver Bottleneck or High Result Serialization",
            summary=(
                f"Driver idle gap was {r['driver_idle_gap_pct']}% of "
                f"{round(float(r['app_duration_ms']) / 1000, 1)} s wall "
                "time."
            ),
            metrics={
                "driver_idle_gap_pct": float(r["driver_idle_gap_pct"] or 0.0),
                "total_result_bytes": int(r["total_result_bytes"] or 0),
                "result_ser_pct": float(r["result_ser_pct"] or 0.0),
            },
        )
        for r in rows
    ]
