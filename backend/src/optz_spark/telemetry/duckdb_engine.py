"""Embedded DuckDB analytical engine for deterministic Spark 3.5 diagnostics."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import duckdb

from optz_spark.config import Settings, get_settings
from optz_spark.contracts import (
    ApplicationSummary,
    BottleneckFamily,
    DetectionFinding,
    EfficiencyMetrics,
    PlanHeuristicFinding,
    ScrubAudit,
    SeverityLevel,
    StageSummary,
    TelemetryReport,
)
from optz_spark.logging_utils import get_logger
from optz_spark.telemetry.schemas import TABLE_SCHEMAS

logger = get_logger(__name__)

_SEVERITY_RANK: dict[SeverityLevel, int] = {
    SeverityLevel.CRITICAL: 0,
    SeverityLevel.HIGH: 1,
    SeverityLevel.MEDIUM: 2,
    SeverityLevel.LOW: 3,
    SeverityLevel.INFO: 4,
}


def _configure_httpfs(
    conn: duckdb.DuckDBPyConnection, settings: Settings
) -> None:
    """Configure DuckDB httpfs extension for SeaweedFS or Amazon S3 reads."""
    conn.execute("INSTALL httpfs; LOAD httpfs;")
    parsed = urlparse(settings.s3_endpoint_url)
    endpoint = parsed.netloc or settings.s3_endpoint_url
    use_ssl = "true" if parsed.scheme == "https" else "false"
    conn.execute("SET s3_region = ?", [settings.s3_region])
    conn.execute("SET s3_endpoint = ?", [endpoint])
    conn.execute("SET s3_access_key_id = ?", [settings.s3_access_key_id])
    conn.execute(
        "SET s3_secret_access_key = ?", [settings.s3_secret_access_key]
    )
    conn.execute(f"SET s3_use_ssl = {use_ssl}")
    conn.execute("SET s3_url_style = 'path'")


def _register_parquet_views(
    conn: duckdb.DuckDBPyConnection,
    parquet_prefix: str,
    settings: Settings,
) -> None:
    """Register DuckDB views over all 10 normalized Spark Parquet tables."""
    clean_prefix = parquet_prefix.rstrip("/")
    if clean_prefix.startswith("s3://"):
        _configure_httpfs(conn, settings)

    for table_name, schema in TABLE_SCHEMAS.items():
        uri = f"{clean_prefix}/{table_name}.parquet"
        cols = ", ".join(field.name for field in schema)
        conn.read_parquet(uri).project(cols).create_view(
            table_name, replace=True
        )


def _fetch_dicts(
    conn: duckdb.DuckDBPyConnection,
    sql: str,
    params: dict[str, Any] | Sequence[Any],
) -> list[dict[str, Any]]:
    """Execute a parameterized DuckDB query and return rows as dictionaries."""
    cursor = conn.execute(sql, params)
    columns = [desc[0] for desc in cursor.description]
    rows = cursor.fetchall()
    return [dict(zip(columns, row, strict=True)) for row in rows]


def _severity(val: Any) -> SeverityLevel:
    """Parse a SQL severity string into SeverityLevel."""
    try:
        return SeverityLevel(str(val).upper())
    except ValueError:
        return SeverityLevel.MEDIUM


class DuckDBTelemetryEngine:
    """Runs deterministic Spark 3.5 SQL detection rules over Parquet tables."""

    def __init__(self, settings: Settings | None = None) -> None:
        """Initialize the analytical engine.

        Args:
            settings: Optional Settings override for S3/SeaweedFS credentials.
        """
        self._settings = settings or get_settings()

    def analyze(
        self,
        parquet_prefix: str | Path,
        app_id: str,
        job_id: str | None = None,
        run_variant: str = "baseline",
        scrub_audit: ScrubAudit | None = None,
    ) -> TelemetryReport:
        """Analyze normalized Parquet tables and emit a TelemetryReport.

        Args:
            parquet_prefix: Local directory path or ``s3://bucket/prefix`` URI.
            app_id: Spark application ID to evaluate.
            job_id: Optional catalog job identifier.
            run_variant: Run label such as ``baseline`` or ``patched``.
            scrub_audit: Optional scrubber audit from the parser stage.

        Returns:
            Populated and validated Pydantic v2 TelemetryReport.
        """
        prefix_str = str(parquet_prefix)
        conn = duckdb.connect(database=":memory:")
        try:
            _register_parquet_views(conn, prefix_str, self._settings)
            params = {"app_id": app_id}

            app_summary = self._load_application(conn, params)
            efficiency = self._compute_efficiency(conn, params, app_summary)
            top_stages = self._load_top_stages(conn, params)
            spark_configs = self._load_spark_configs(conn, params)
            failure_count = self._load_failure_count(conn, params)

            findings: list[DetectionFinding] = []
            findings.extend(self._rule_dr01_skew(conn, params))
            findings.extend(self._rule_dr02_spill(conn, params))
            findings.extend(self._rule_dr03_shuffle_amp(conn, params))
            findings.extend(self._rule_dr04_tiny_shuffle(conn, params))
            findings.extend(self._rule_dr05_fetch_wait(conn, params))
            findings.extend(self._rule_dr06_missed_broadcast(conn, params))
            findings.extend(self._rule_dr07_broadcast_failures(conn, params))
            findings.extend(self._rule_dr08_gc_pressure(conn, params))
            findings.extend(self._rule_dr09_executor_loss(conn, params))
            findings.extend(self._rule_dr10_small_files(conn, params))
            findings.extend(self._rule_dr11_fetch_failed(conn, params))
            findings.extend(self._rule_dr12_python_udf(conn, params))
            findings.extend(self._rule_dr13_cache_misuse(conn, params))
            findings.extend(self._rule_dr14_driver_bottleneck(conn, params))

            findings.sort(
                key=lambda item: (_SEVERITY_RANK[item.severity], item.rule_id)
            )
            plan_heuristics = self._run_plan_heuristics(conn, params)

            report = TelemetryReport(
                job_id=job_id,
                run_variant=run_variant,
                parquet_prefix=prefix_str,
                application=app_summary,
                efficiency=efficiency,
                findings=findings,
                plan_heuristics=plan_heuristics,
                top_stages=top_stages,
                spark_configs=spark_configs,
                failure_count=failure_count,
                scrub_audit=scrub_audit or ScrubAudit(),
            )
            logger.info(
                "telemetry_report_generated",
                app_id=app_id,
                job_id=job_id,
                variant=run_variant,
                findings=[f.rule_id for f in findings],
                duration_ms=round(app_summary.duration_ms, 1),
            )
            return report
        finally:
            conn.close()

    def _load_application(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> ApplicationSummary:
        rows = _fetch_dicts(
            conn,
            """
            SELECT
                app_id,
                app_name,
                spark_version,
                java_version,
                master_url,
                start_time_ms,
                end_time_ms,
                duration_ms,
                total_executor_cores,
                peak_executors,
                log_complete
            FROM application
            WHERE app_id = $app_id
            LIMIT 1
            """,
            params,
        )
        if not rows:
            raise ValueError(
                f"Application '{params['app_id']}' not found in Parquet."
            )
        row = rows[0]
        return ApplicationSummary(
            app_id=str(row["app_id"]),
            app_name=str(row["app_name"] or ""),
            spark_version=str(row["spark_version"] or "3.5.5"),
            java_version=str(row["java_version"] or ""),
            master_url=str(row["master_url"] or ""),
            start_time_ms=int(row["start_time_ms"] or 0),
            end_time_ms=(
                int(row["end_time_ms"])
                if row["end_time_ms"] is not None
                else None
            ),
            duration_ms=float(row["duration_ms"] or 0.0),
            total_executor_cores=int(row["total_executor_cores"] or 0),
            peak_executors=int(row["peak_executors"] or 0),
            log_complete=bool(row["log_complete"]),
        )

    def _compute_efficiency(
        self,
        conn: duckdb.DuckDBPyConnection,
        params: dict[str, Any],
        app: ApplicationSummary,
    ) -> EfficiencyMetrics:
        exec_rows = _fetch_dicts(
            conn,
            """
            SELECT
                COALESCE(SUM(active_duration_ms * total_cores), 0.0)
                    AS total_core_ms
            FROM executors
            WHERE app_id = $app_id
              AND executor_id <> 'driver'
            """,
            params,
        )
        task_rows = _fetch_dicts(
            conn,
            """
            SELECT
                COALESCE(SUM(executor_run_time_ms), 0.0) AS busy_core_ms,
                COALESCE(SUM(duration_ms), 0.0) AS one_core_estimate_ms,
                COALESCE(SUM(executor_cpu_time_ms), 0.0) AS sum_cpu_ms,
                COALESCE(SUM(jvm_gc_time_ms), 0.0) AS sum_gc_ms,
                COALESCE(SUM(input_bytes), 0) AS total_input_bytes,
                COALESCE(SUM(output_bytes), 0) AS total_output_bytes,
                COALESCE(SUM(total_shuffle_read_bytes), 0)
                    AS total_shuffle_read_bytes,
                COALESCE(SUM(shuffle_bytes_written), 0)
                    AS total_shuffle_write_bytes,
                COALESCE(SUM(memory_bytes_spilled), 0)
                    AS total_memory_spill_bytes,
                COALESCE(SUM(disk_bytes_spilled), 0)
                    AS total_disk_spill_bytes
            FROM tasks
            WHERE app_id = $app_id
              AND failed = FALSE
            """,
            params,
        )
        straggler_rows = _fetch_dicts(
            conn,
            """
            WITH per_stage AS (
                SELECT
                    stage_id,
                    stage_attempt_id,
                    MAX(duration_ms) AS max_dur,
                    QUANTILE_CONT(duration_ms, 0.50) AS p50_dur
                FROM tasks
                WHERE app_id = $app_id
                  AND failed = FALSE
                GROUP BY stage_id, stage_attempt_id
            )
            SELECT
                COALESCE(SUM(GREATEST(max_dur - p50_dur, 0.0)), 0.0)
                    AS tail_delta_ms
            FROM per_stage
            """,
            params,
        )
        cores = max(app.total_executor_cores, 1)
        total_core_ms = (
            float(exec_rows[0]["total_core_ms"]) if exec_rows else 0.0
        )
        if total_core_ms <= 0.0 and app.duration_ms > 0.0:
            total_core_ms = app.duration_ms * cores

        t = task_rows[0] if task_rows else {}
        busy_core_ms = float(t.get("busy_core_ms", 0.0))
        one_core_ms = float(t.get("one_core_estimate_ms", 0.0))
        sum_cpu_ms = float(t.get("sum_cpu_ms", 0.0))
        sum_gc_ms = float(t.get("sum_gc_ms", 0.0))
        in_bytes = int(t.get("total_input_bytes", 0))
        out_bytes = int(t.get("total_output_bytes", 0))
        sr_bytes = int(t.get("total_shuffle_read_bytes", 0))
        sw_bytes = int(t.get("total_shuffle_write_bytes", 0))
        mem_spill = int(t.get("total_memory_spill_bytes", 0))
        disk_spill = int(t.get("total_disk_spill_bytes", 0))

        cluster_util = (
            min((busy_core_ms * 100.0) / total_core_ms, 100.0)
            if total_core_ms > 0.0
            else 0.0
        )
        cpu_eff = (
            (sum_cpu_ms * 100.0) / busy_core_ms if busy_core_ms > 0.0 else 0.0
        )
        gc_pct = (
            (sum_gc_ms * 100.0) / busy_core_ms if busy_core_ms > 0.0 else 0.0
        )
        processed = in_bytes + sr_bytes
        spill_ratio = (disk_spill / processed) if processed > 0 else 0.0
        ideal_min_ms = (one_core_ms / cores) if one_core_ms > 0.0 else 0.0
        tail_delta = (
            float(straggler_rows[0]["tail_delta_ms"]) if straggler_rows else 0.0
        )
        straggler_waste_ms = tail_delta * max(cores - 1, 1)
        speedup_cap = (
            max(app.duration_ms / ideal_min_ms, 1.0)
            if ideal_min_ms > 0.0 and app.duration_ms > 0.0
            else 1.0
        )

        return EfficiencyMetrics(
            total_core_ms=round(total_core_ms, 2),
            busy_core_ms=round(busy_core_ms, 2),
            one_core_estimate_ms=round(one_core_ms, 2),
            cluster_utilization_pct=round(cluster_util, 2),
            cpu_efficiency_pct=round(cpu_eff, 2),
            gc_overhead_pct=round(gc_pct, 2),
            spill_waste_ratio=round(spill_ratio, 4),
            ideal_min_duration_ms=round(ideal_min_ms, 2),
            straggler_waste_ms=round(straggler_waste_ms, 2),
            estimated_speedup_upper_bound=round(speedup_cap, 2),
            total_input_bytes=in_bytes,
            total_output_bytes=out_bytes,
            total_shuffle_read_bytes=sr_bytes,
            total_shuffle_write_bytes=sw_bytes,
            total_memory_spill_bytes=mem_spill,
            total_disk_spill_bytes=disk_spill,
        )

    def _load_top_stages(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[StageSummary]:
        rows = _fetch_dicts(
            conn,
            """
            WITH agg AS (
                SELECT
                    stage_id,
                    stage_attempt_id,
                    COUNT(*) AS task_cnt,
                    QUANTILE_CONT(duration_ms, 0.50) AS p50_dur,
                    QUANTILE_CONT(duration_ms, 0.95) AS p95_dur,
                    MAX(duration_ms) AS max_dur,
                    SUM(input_bytes) AS in_b,
                    SUM(total_shuffle_read_bytes) AS sr_b,
                    SUM(shuffle_bytes_written) AS sw_b,
                    SUM(disk_bytes_spilled) AS disk_sp,
                    SUM(memory_bytes_spilled) AS mem_sp,
                    SUM(jvm_gc_time_ms) AS gc_ms
                FROM tasks
                WHERE app_id = $app_id
                GROUP BY stage_id, stage_attempt_id
            )
            SELECT
                s.stage_id,
                s.stage_attempt_id,
                s.stage_name,
                COALESCE(a.task_cnt, s.num_tasks) AS num_tasks,
                s.duration_ms,
                s.status,
                COALESCE(a.p50_dur, 0.0) AS p50_dur,
                COALESCE(a.p95_dur, 0.0) AS p95_dur,
                COALESCE(a.max_dur, 0.0) AS max_dur,
                ROUND(COALESCE(a.max_dur / NULLIF(a.p50_dur, 0), 1.0), 2)
                    AS skew_ratio,
                COALESCE(a.in_b, 0) AS in_b,
                COALESCE(a.sr_b, 0) AS sr_b,
                COALESCE(a.sw_b, 0) AS sw_b,
                COALESCE(a.disk_sp, 0) AS disk_sp,
                COALESCE(a.mem_sp, 0) AS mem_sp,
                COALESCE(a.gc_ms, 0.0) AS gc_ms
            FROM stages AS s
            LEFT JOIN agg AS a
                ON a.stage_id = s.stage_id
               AND a.stage_attempt_id = s.stage_attempt_id
            WHERE s.app_id = $app_id
            ORDER BY s.duration_ms DESC
            LIMIT 10
            """,
            params,
        )
        return [
            StageSummary(
                stage_id=int(r["stage_id"]),
                stage_attempt_id=int(r["stage_attempt_id"]),
                stage_name=str(r["stage_name"] or ""),
                num_tasks=int(r["num_tasks"] or 0),
                duration_ms=float(r["duration_ms"] or 0.0),
                status=str(r["status"] or "COMPLETED"),
                p50_task_duration_ms=round(float(r["p50_dur"] or 0.0), 2),
                p95_task_duration_ms=round(float(r["p95_dur"] or 0.0), 2),
                max_task_duration_ms=round(float(r["max_dur"] or 0.0), 2),
                duration_skew_ratio=float(r["skew_ratio"] or 1.0),
                input_bytes=int(r["in_b"] or 0),
                shuffle_read_bytes=int(r["sr_b"] or 0),
                shuffle_write_bytes=int(r["sw_b"] or 0),
                disk_bytes_spilled=int(r["disk_sp"] or 0),
                memory_bytes_spilled=int(r["mem_sp"] or 0),
                jvm_gc_time_ms=round(float(r["gc_ms"] or 0.0), 2),
            )
            for r in rows
        ]

    def _load_spark_configs(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> dict[str, str]:
        rows = _fetch_dicts(
            conn,
            """
            SELECT config_key, config_value
            FROM configs
            WHERE app_id = $app_id
              AND source_section IN ('spark_properties', 'sql_modified')
            ORDER BY config_key
            """,
            params,
        )
        return {str(r["config_key"]): str(r["config_value"]) for r in rows}

    def _load_failure_count(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> int:
        rows = _fetch_dicts(
            conn,
            "SELECT COUNT(*) AS cnt FROM failures WHERE app_id = $app_id",
            params,
        )
        return int(rows[0]["cnt"]) if rows else 0

    def _rule_dr01_skew(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
                title="Data Skew and Straggler Tasks",
                summary=(
                    f"Stage {r['stage_id']} exhibits "
                    f"{r['duration_skew_ratio']}x task duration skew and "
                    f"{r['shuffle_read_skew_ratio']}x shuffle-read skew."
                ),
                stage_id=int(r["stage_id"]),
                metrics={
                    "completed_tasks": int(r["completed_tasks"]),
                    "duration_skew_ratio": float(
                        r["duration_skew_ratio"] or 0.0
                    ),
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

    def _rule_dr02_spill(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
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

    def _rule_dr03_shuffle_amp(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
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

    def _rule_dr04_tiny_shuffle(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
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

    def _rule_dr05_fetch_wait(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
                title="Shuffle Fetch Wait and Network Saturation",
                summary=(
                    f"Stage {r['stage_id']} spent {r['fetch_wait_pct']}% of "
                    "executor run time waiting on shuffle fetches."
                ),
                stage_id=int(r["stage_id"]),
                metrics={
                    "fetch_wait_pct": float(r["fetch_wait_pct"] or 0.0),
                    "remote_read_ratio": float(r["remote_read_ratio"] or 0.0),
                    "remote_to_disk_ratio": float(
                        r["remote_to_disk_ratio"] or 0.0
                    ),
                    "sum_fetch_wait_ms": float(r["sum_fetch_wait_ms"] or 0.0),
                },
            )
            for r in rows
        ]

    def _rule_dr06_missed_broadcast(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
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

    def _rule_dr07_broadcast_failures(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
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

    def _rule_dr08_gc_pressure(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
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

    def _rule_dr09_executor_loss(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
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

    def _rule_dr10_small_files(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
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

    def _rule_dr11_fetch_failed(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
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

    def _rule_dr12_python_udf(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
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

    def _rule_dr13_cache_misuse(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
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

    def _rule_dr14_driver_bottleneck(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[DetectionFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
                title="Driver Bottleneck or High Result Serialization",
                summary=(
                    f"Driver idle gap was {r['driver_idle_gap_pct']}% of "
                    f"{round(float(r['app_duration_ms']) / 1000, 1)} s wall "
                    "time."
                ),
                metrics={
                    "driver_idle_gap_pct": float(
                        r["driver_idle_gap_pct"] or 0.0
                    ),
                    "total_result_bytes": int(r["total_result_bytes"] or 0),
                    "result_ser_pct": float(r["result_ser_pct"] or 0.0),
                },
            )
            for r in rows
        ]

    def _run_plan_heuristics(
        self, conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
    ) -> list[PlanHeuristicFinding]:
        rows = _fetch_dicts(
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
                severity=_severity(r["severity"]),
                execution_id=int(r["execution_id"]),
                node_id=int(r["node_id"]),
                node_name=str(r["node_name"]),
                node_summary=str(r["node_summary"] or ""),
            )
            for r in rows
        ]
