"""Embedded DuckDB analytical engine for deterministic Spark 3.5 diagnostics."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from optz_spark.config import Settings, get_settings
from optz_spark.contracts import (
    ApplicationSummary,
    EfficiencyMetrics,
    ScrubAudit,
    StageSummary,
    TelemetryReport,
)
from optz_spark.logging_utils import get_logger
from optz_spark.telemetry.duckdb_utils import (
    configure_httpfs as _configure_httpfs,
)
from optz_spark.telemetry.duckdb_utils import (
    fetch_dicts as _fetch_dicts,
)
from optz_spark.telemetry.duckdb_utils import (
    open_parquet_connection,
)
from optz_spark.telemetry.duckdb_utils import (
    register_parquet_views as _register_parquet_views,
)
from optz_spark.telemetry.rules import (
    run_all_detection_rules,
    run_plan_heuristics,
)

logger = get_logger(__name__)

__all__ = [
    "DuckDBTelemetryEngine",
    "_configure_httpfs",
    "_fetch_dicts",
    "_register_parquet_views",
]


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
        with open_parquet_connection(prefix_str, self._settings) as conn:
            params = {"app_id": app_id}

            app_summary = self._load_application(conn, params)
            efficiency = self._compute_efficiency(conn, params, app_summary)
            top_stages = self._load_top_stages(conn, params)
            spark_configs = self._load_spark_configs(conn, params)
            failure_count = self._load_failure_count(conn, params)
            findings = run_all_detection_rules(conn, params)
            plan_heuristics = run_plan_heuristics(conn, params)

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
