"""DuckDB SQL rules for I/O scans, joins, Python UDFs, and plan heuristics."""

from __future__ import annotations

from typing import Any

import duckdb

from optz_spark.contracts import (
    BottleneckFamily,
    DetectionFinding,
    PlanHeuristicFinding,
)
from optz_spark.telemetry.duckdb_utils import fetch_dicts, parse_severity


def rule_dr06_missed_broadcast(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect SortMergeJoin/ShuffledHashJoin with a small build side (DR-06)."""
    rows = fetch_dicts(
        conn,
        """
        WITH RECURSIVE smj_nodes AS (
            SELECT
                p.execution_id,
                p.node_id AS join_node_id,
                p.node_name AS join_type,
                p.simple_string AS join_summary
            FROM sql_plans AS p
            WHERE p.app_id = $app_id
              AND p.plan_phase = 'final'
              AND p.node_name IN ('SortMergeJoin', 'ShuffledHashJoin')
              AND NOT REGEXP_MATCHES(p.simple_string, 'FullOuter')
        ),
        direct_branches AS (
            SELECT
                j.execution_id,
                j.join_node_id,
                j.join_type,
                j.join_summary,
                c.node_id AS branch_root_id,
                c.node_id AS curr_node_id,
                c.metrics_json,
                0 AS hop
            FROM smj_nodes AS j
            INNER JOIN sql_plans AS c
                ON c.app_id = $app_id
               AND c.plan_phase = 'final'
               AND c.execution_id = j.execution_id
               AND c.parent_node_id = j.join_node_id
            UNION ALL
            SELECT
                b.execution_id,
                b.join_node_id,
                b.join_type,
                b.join_summary,
                b.branch_root_id,
                n.node_id AS curr_node_id,
                n.metrics_json,
                b.hop + 1 AS hop
            FROM direct_branches AS b
            INNER JOIN sql_plans AS n
                ON n.app_id = $app_id
               AND n.plan_phase = 'final'
               AND n.execution_id = b.execution_id
               AND n.parent_node_id = b.curr_node_id
            WHERE b.hop < 6
        ),
        branch_sizes AS (
            SELECT
                execution_id,
                join_node_id,
                join_type,
                join_summary,
                branch_root_id,
                MAX(COALESCE(
                    TRY_CAST(REGEXP_EXTRACT(
                        metrics_json,
                        '"name"\\s*:\\s*"data size"[^}]*'
                        || '"value"\\s*:\\s*"?([0-9]+)"?',
                        1
                    ) AS BIGINT),
                    TRY_CAST(REGEXP_EXTRACT(
                        metrics_json,
                        '"name"\\s*:\\s*"dataSize"[^}]*'
                        || '"value"\\s*:\\s*"?([0-9]+)"?',
                        1
                    ) AS BIGINT),
                    TRY_CAST(REGEXP_EXTRACT(
                        metrics_json,
                        '"name"\\s*:\\s*"shuffle bytes written"[^}]*'
                        || '"value"\\s*:\\s*"?([0-9]+)"?',
                        1
                    ) AS BIGINT),
                    TRY_CAST(REGEXP_EXTRACT(
                        metrics_json,
                        '"dataSize"[^0-9]*([0-9]+)',
                        1
                    ) AS BIGINT)
                )) AS branch_bytes
            FROM direct_branches
            GROUP BY
                execution_id,
                join_node_id,
                join_type,
                join_summary,
                branch_root_id
        ),
        paired AS (
            SELECT
                execution_id,
                join_node_id,
                join_type,
                join_summary,
                MIN(branch_bytes) AS small_side_bytes,
                MAX(branch_bytes) AS large_side_bytes
            FROM branch_sizes
            WHERE branch_bytes IS NOT NULL
              AND branch_bytes > 0
            GROUP BY
                execution_id,
                join_node_id,
                join_type,
                join_summary
            HAVING COUNT(*) = 2
        )
        SELECT
            execution_id,
            join_node_id,
            join_type,
            small_side_bytes,
            large_side_bytes,
            ROUND(large_side_bytes * 1.0
                / NULLIF(small_side_bytes, 0), 2) AS size_ratio,
            CASE
                WHEN small_side_bytes <= 33554432
                  AND large_side_bytes * 1.0
                      / NULLIF(small_side_bytes, 0) >= 10.0
                    THEN 'CRITICAL'
                WHEN small_side_bytes <= 104857600
                  AND large_side_bytes * 1.0
                      / NULLIF(small_side_bytes, 0) >= 5.0 THEN 'HIGH'
                ELSE 'MEDIUM'
            END AS severity
        FROM paired
        WHERE small_side_bytes <= 104857600
          AND large_side_bytes >= 3 * small_side_bytes
        ORDER BY large_side_bytes DESC
        LIMIT 3
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-06",
            bottleneck_id=BottleneckFamily.BN_04,
            severity=parse_severity(r["severity"]),
            title="Missed Broadcast Join Opportunity",
            summary=(
                f"SQL execution {r['execution_id']} ran {r['join_type']} "
                f"with a {round(int(r['small_side_bytes']) / 1048576, 2)} "
                f"MiB build side ({r['size_ratio']}x smaller than probe)."
            ),
            execution_id=int(r["execution_id"]),
            metrics={
                "join_type": str(r["join_type"]),
                "small_side_bytes": int(r["small_side_bytes"]),
                "large_side_bytes": int(r["large_side_bytes"]),
                "size_ratio": float(r["size_ratio"] or 0.0),
            },
        )
        for r in rows
    ]


def rule_dr10_small_files(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect small input files and excess read tasks (DR-10)."""
    rows = fetch_dicts(
        conn,
        """
        WITH scan_stats AS (
            SELECT
                t.stage_id,
                t.stage_attempt_id,
                COUNT(*) AS input_tasks,
                SUM(t.input_bytes) AS total_input_bytes,
                QUANTILE_CONT(t.input_bytes, 0.50) AS p50_input_bytes,
                SUM(t.executor_deserialize_time_ms + t.scheduler_delay_ms)
                    AS overhead_ms,
                SUM(t.duration_ms) AS total_duration_ms
            FROM tasks AS t
            WHERE t.app_id = $app_id
              AND t.failed = FALSE
              AND t.input_bytes > 0
            GROUP BY t.stage_id, t.stage_attempt_id
        ),
        cluster_cores AS (
            SELECT GREATEST(COALESCE(total_executor_cores, 1), 1) AS cores
            FROM application
            WHERE app_id = $app_id
        )
        SELECT
            s.stage_id,
            s.input_tasks,
            s.p50_input_bytes,
            s.total_input_bytes,
            ROUND(s.overhead_ms * 100.0
                / NULLIF(s.total_duration_ms, 0), 1) AS overhead_pct,
            CASE
                WHEN s.p50_input_bytes < 1048576
                  AND s.input_tasks >= 100 THEN 'CRITICAL'
                WHEN s.p50_input_bytes < 5242880
                  AND s.input_tasks >= 50 THEN 'HIGH'
                ELSE 'MEDIUM'
            END AS severity
        FROM scan_stats AS s
        CROSS JOIN cluster_cores AS c
        WHERE s.input_tasks >= 24
          AND s.p50_input_bytes < 10485760
          AND (
              s.overhead_ms * 100.0
                  / NULLIF(s.total_duration_ms, 0) >= 20.0
              OR s.input_tasks >= 10 * c.cores
          )
        ORDER BY s.input_tasks DESC
        LIMIT 3
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-10",
            bottleneck_id=BottleneckFamily.BN_06,
            severity=parse_severity(r["severity"]),
            title="Small Input Files and Excess Read Tasks",
            summary=(
                f"Stage {r['stage_id']} spawned {r['input_tasks']} read "
                f"tasks with median input "
                f"{round(float(r['p50_input_bytes']) / 1024, 1)} KiB."
            ),
            stage_id=int(r["stage_id"]),
            metrics={
                "input_tasks": int(r["input_tasks"]),
                "p50_input_bytes": int(r["p50_input_bytes"]),
                "total_input_bytes": int(r["total_input_bytes"]),
                "overhead_pct": float(r["overhead_pct"] or 0.0),
            },
        )
        for r in rows
    ]


def rule_dr12_python_udf(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Detect row-by-row Python UDF serialization bottlenecks (DR-12)."""
    rows = fetch_dicts(
        conn,
        """
        WITH python_nodes AS (
            SELECT
                p.execution_id,
                COUNT(*) FILTER (WHERE p.node_name = 'BatchEvalPython')
                    AS batch_python_nodes,
                COUNT(*) FILTER (WHERE p.node_name = 'ArrowEvalPython')
                    AS arrow_python_nodes
            FROM sql_plans AS p
            WHERE p.app_id = $app_id
              AND p.plan_phase = 'final'
            GROUP BY p.execution_id
        ),
        exec_cpu AS (
            SELECT
                s.sql_execution_id AS execution_id,
                SUM(t.executor_cpu_time_ms) AS sum_jvm_cpu_ms,
                SUM(t.executor_run_time_ms) AS sum_exec_run_ms,
                SUM(t.fetch_wait_time_ms) AS sum_fetch_wait_ms
            FROM tasks AS t
            INNER JOIN stages AS s
                ON s.app_id = t.app_id
               AND s.stage_id = t.stage_id
               AND s.stage_attempt_id = t.stage_attempt_id
            WHERE t.app_id = $app_id
              AND t.failed = FALSE
              AND s.sql_execution_id IS NOT NULL
            GROUP BY s.sql_execution_id
        ),
        udf_cfg AS (
            SELECT COALESCE(MAX(CASE
                WHEN config_key = (
                    'spark.sql.execution.pythonUDF.arrow.enabled'
                )
                    THEN LOWER(config_value) END), 'false')
                AS arrow_udf_enabled
            FROM configs
            WHERE app_id = $app_id
              AND source_section = 'spark_properties'
        )
        SELECT
            pn.execution_id,
            pn.batch_python_nodes,
            pn.arrow_python_nodes,
            u.arrow_udf_enabled,
            ROUND(ec.sum_jvm_cpu_ms * 100.0
                / NULLIF(ec.sum_exec_run_ms, 0), 1) AS jvm_cpu_pct,
            ROUND(ec.sum_fetch_wait_ms * 100.0
                / NULLIF(ec.sum_exec_run_ms, 0), 1) AS fetch_wait_pct,
            CASE
                WHEN pn.batch_python_nodes >= 1
                  AND COALESCE(ec.sum_jvm_cpu_ms * 100.0
                      / NULLIF(ec.sum_exec_run_ms, 0), 0.0) < 35.0
                    THEN 'CRITICAL'
                WHEN pn.batch_python_nodes >= 1 THEN 'HIGH'
                ELSE 'MEDIUM'
            END AS severity
        FROM python_nodes AS pn
        LEFT JOIN exec_cpu AS ec
            ON ec.execution_id = pn.execution_id
        CROSS JOIN udf_cfg AS u
        WHERE pn.batch_python_nodes >= 1
           OR (
               ec.sum_exec_run_ms >= 5000
               AND ec.sum_jvm_cpu_ms * 100.0
                   / NULLIF(ec.sum_exec_run_ms, 0) < 35.0
               AND ec.sum_fetch_wait_ms * 100.0
                   / NULLIF(ec.sum_exec_run_ms, 0) < 10.0
               AND u.arrow_udf_enabled = 'false'
           )
        ORDER BY pn.batch_python_nodes DESC, jvm_cpu_pct ASC
        LIMIT 3
        """,
        params,
    )
    return [
        DetectionFinding(
            rule_id="DR-12",
            bottleneck_id=BottleneckFamily.BN_09,
            severity=parse_severity(r["severity"]),
            title="Row-by-Row Python UDF Serialization Bottleneck",
            summary=(
                f"SQL execution {r['execution_id']} invokes "
                f"{r['batch_python_nodes']} BatchEvalPython node(s) with "
                f"{r['jvm_cpu_pct']}% JVM CPU efficiency."
            ),
            execution_id=int(r["execution_id"]),
            metrics={
                "batch_python_nodes": int(r["batch_python_nodes"]),
                "arrow_python_nodes": int(r["arrow_python_nodes"]),
                "arrow_udf_enabled": str(r["arrow_udf_enabled"]),
                "jvm_cpu_pct": float(r["jvm_cpu_pct"] or 0.0),
            },
        )
        for r in rows
    ]


def run_plan_heuristics(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[PlanHeuristicFinding]:
    """Detect Catalyst physical plan anti-patterns (PH-01..PH-09)."""
    rows = fetch_dicts(
        conn,
        """
        SELECT
            p.execution_id,
            p.node_id,
            p.node_name,
            CASE
                WHEN p.node_name IN (
                    'CartesianProduct',
                    'BroadcastNestedLoopJoin'
                ) THEN 'PH-01'
                WHEN p.node_name LIKE 'FileScan parquet%'
                  AND COALESCE(
                      JSON_EXTRACT_STRING(p.metadata_json, '$.Batched'),
                      'true'
                  ) = 'false' THEN 'PH-03'
                WHEN p.node_name LIKE 'FileScan parquet%'
                  AND COALESCE(
                      JSON_EXTRACT_STRING(
                          p.metadata_json, '$.PushedFilters'
                      ),
                      '[]'
                  ) = '[]' THEN 'PH-04'
                WHEN p.node_name = 'BatchEvalPython' THEN 'PH-05'
                WHEN p.node_name = 'ArrowEvalPython' THEN 'PH-06'
                WHEN p.node_name = 'ObjectHashAggregate' THEN 'PH-09'
                ELSE 'INFO'
            END AS heuristic_id,
            CASE
                WHEN p.node_name IN (
                    'CartesianProduct',
                    'BroadcastNestedLoopJoin'
                ) THEN 'CRITICAL'
                WHEN p.node_name = 'BatchEvalPython' THEN 'HIGH'
                WHEN p.node_name = 'ArrowEvalPython' THEN 'INFO'
                ELSE 'MEDIUM'
            END AS severity,
            LEFT(p.simple_string, 240) AS node_summary
        FROM sql_plans AS p
        WHERE p.app_id = $app_id
          AND p.plan_phase = 'final'
          AND (
              p.node_name IN (
                  'CartesianProduct',
                  'BroadcastNestedLoopJoin',
                  'BatchEvalPython',
                  'ArrowEvalPython',
                  'ObjectHashAggregate'
              )
              OR (
                  p.node_name LIKE 'FileScan parquet%'
                  AND COALESCE(
                      JSON_EXTRACT_STRING(p.metadata_json, '$.Batched'),
                      'true'
                  ) = 'false'
              )
          )
        ORDER BY p.execution_id, p.node_id
        LIMIT 25
        """,
        params,
    )
    bn_map: dict[str, BottleneckFamily] = {
        "PH-01": BottleneckFamily.BN_07,
        "PH-03": BottleneckFamily.BN_07,
        "PH-04": BottleneckFamily.BN_07,
        "PH-05": BottleneckFamily.BN_09,
        "PH-06": BottleneckFamily.BN_09,
        "PH-09": BottleneckFamily.BN_02,
    }
    return [
        PlanHeuristicFinding(
            heuristic_id=str(r["heuristic_id"]),
            bottleneck_id=bn_map.get(
                str(r["heuristic_id"]), BottleneckFamily.BN_07
            ),
            severity=parse_severity(r["severity"]),
            execution_id=int(r["execution_id"]),
            node_id=int(r["node_id"]),
            node_name=str(r["node_name"]),
            node_summary=str(r["node_summary"] or ""),
        )
        for r in rows
    ]
