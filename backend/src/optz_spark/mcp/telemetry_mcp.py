"""Strictly read-only FastMCP server over Spark 3.5 DuckDB/Parquet tables."""

from __future__ import annotations

from typing import Any

import duckdb
from fastmcp import FastMCP

from optz_spark.config import Settings, get_settings
from optz_spark.contracts import TelemetryReport
from optz_spark.mcp.guardrails import (
    assert_read_only_sql,
    assert_safe_parquet_prefix,
    log_mcp_tool_call,
)
from optz_spark.telemetry.duckdb_engine import (
    DuckDBTelemetryEngine,
    _configure_httpfs,
    _fetch_dicts,
)
from optz_spark.telemetry.schemas import TABLE_SCHEMAS

SERVER_NAME = "telemetry-mcp"

RULE_SOURCE_TABLES: dict[str, list[str]] = {
    "DR-01": ["tasks", "configs"],
    "DR-02": ["tasks"],
    "DR-03": ["tasks", "sql_plans"],
    "DR-04": ["tasks"],
    "DR-05": ["tasks"],
    "DR-06": ["sql_plans", "tasks"],
    "DR-07": ["failures", "sql_plans"],
    "DR-08": ["tasks"],
    "DR-09": ["executors", "failures"],
    "DR-10": ["tasks", "configs"],
    "DR-11": ["failures", "stages"],
    "DR-12": ["sql_plans", "tasks", "configs"],
    "DR-13": ["storage_blocks", "stages", "tasks"],
    "DR-14": ["tasks", "stages", "application"],
}

_RULE_CATALOG: list[dict[str, Any]] = [
    {
        "rule_id": "DR-01",
        "group_id": "skew_stragglers",
        "group_label": "Skew & Stragglers",
        "bottleneck_id": "BN-01",
        "title": "Data Skew and Straggler Tasks",
        "signal": "max/p50 task duration >= 2.5x or shuffle-read skew >= 3x",
        "key_columns": [
            "duration_ms",
            "total_shuffle_read_bytes",
            "input_records",
            "shuffle_records_read",
        ],
    },
    {
        "rule_id": "DR-02",
        "group_id": "memory_gc",
        "group_label": "Memory, Spill & GC",
        "bottleneck_id": "BN-02",
        "title": "Execution Memory and Disk Spill",
        "signal": "disk_bytes_spilled >= 1 MiB or mem spill ratio >= 25%",
        "key_columns": [
            "disk_bytes_spilled",
            "memory_bytes_spilled",
            "peak_execution_memory_bytes",
        ],
    },
    {
        "rule_id": "DR-08",
        "group_id": "memory_gc",
        "group_label": "Memory, Spill & GC",
        "bottleneck_id": "BN-05",
        "title": "JVM Garbage Collection Pressure",
        "signal": "stage jvm_gc_time_ms / executor_run_time_ms >= 8%",
        "key_columns": ["jvm_gc_time_ms", "executor_run_time_ms"],
    },
    {
        "rule_id": "DR-03",
        "group_id": "shuffle_scan",
        "group_label": "Shuffle & Small Files",
        "bottleneck_id": "BN-03",
        "title": "Shuffle Amplification and Redundant Exchanges",
        "signal": "shuffle write / input >= 1.5x or >= 4 final Exchange nodes",
        "key_columns": [
            "shuffle_bytes_written",
            "input_bytes",
            "node_name",
        ],
    },
    {
        "rule_id": "DR-04",
        "group_id": "shuffle_scan",
        "group_label": "Shuffle & Small Files",
        "bottleneck_id": "BN-03",
        "title": "Tiny Shuffle Partitions and Scheduler Overhead",
        "signal": ">= 50% tasks under 500 ms with p50 shuffle read < 8 MiB",
        "key_columns": [
            "duration_ms",
            "scheduler_delay_ms",
            "total_shuffle_read_bytes",
        ],
    },
    {
        "rule_id": "DR-05",
        "group_id": "shuffle_scan",
        "group_label": "Shuffle & Small Files",
        "bottleneck_id": "BN-03",
        "title": "Shuffle Fetch Wait and Network Saturation",
        "signal": "fetch_wait_time_ms dominates remote shuffle read stages",
        "key_columns": [
            "fetch_wait_time_ms",
            "remote_bytes_read",
            "remote_reqs_duration_ms",
        ],
    },
    {
        "rule_id": "DR-10",
        "group_id": "shuffle_scan",
        "group_label": "Shuffle & Small Files",
        "bottleneck_id": "BN-06",
        "title": "Small Input Files and Excess Read Tasks",
        "signal": "High scan task count with tiny p50 input_bytes per task",
        "key_columns": [
            "input_bytes",
            "scheduler_delay_ms",
            "config_key",
        ],
    },
    {
        "rule_id": "DR-06",
        "group_id": "plans_udf",
        "group_label": "Joins & Python UDFs",
        "bottleneck_id": "BN-04",
        "title": "Missed Broadcast Join Opportunity",
        "signal": "SortMergeJoin with small build side under broadcast cap",
        "key_columns": ["node_name", "metrics_json", "plan_phase"],
    },
    {
        "rule_id": "DR-07",
        "group_id": "plans_udf",
        "group_label": "Joins & Python UDFs",
        "bottleneck_id": "BN-04",
        "title": "Broadcast OOM, Timeout, or 8 GB Hard Cap",
        "signal": "SIG_BROADCAST_8GB / SIG_BROADCAST_TIMEOUT / BHJ OOM",
        "key_columns": ["error_signature", "message", "node_name"],
    },
    {
        "rule_id": "DR-12",
        "group_id": "plans_udf",
        "group_label": "Joins & Python UDFs",
        "bottleneck_id": "BN-09",
        "title": "Row-by-Row Python UDF Serialization Bottleneck",
        "signal": "BatchEvalPython operator with Arrow UDF disabled",
        "key_columns": [
            "node_name",
            "config_key",
            "executor_cpu_time_ms",
        ],
    },
    {
        "rule_id": "DR-09",
        "group_id": "cache_failures",
        "group_label": "Cache, Failures & Driver",
        "bottleneck_id": "BN-05",
        "title": "Executor Loss and Container Memory Kills",
        "signal": "is_oom_or_lost = TRUE (exit 137 / heartbeat timeout)",
        "key_columns": [
            "is_oom_or_lost",
            "removed_reason",
            "error_signature",
        ],
    },
    {
        "rule_id": "DR-11",
        "group_id": "cache_failures",
        "group_label": "Cache, Failures & Driver",
        "bottleneck_id": "BN-03",
        "title": "FetchFailed Cascade and Stage Retry Storm",
        "signal": "SIG_FETCH_FAILED triggering repeated stage attempts",
        "key_columns": [
            "error_signature",
            "stage_attempt_id",
            "failed_bm_executor_id",
        ],
    },
    {
        "rule_id": "DR-13",
        "group_id": "cache_failures",
        "group_label": "Cache, Failures & Driver",
        "bottleneck_id": "BN-10",
        "title": "Cache Misuse and Storage Memory Starvation",
        "signal": "Deserialized un-freed RDD cache starving execution RAM",
        "key_columns": [
            "deserialized",
            "peak_memory_bytes",
            "was_unpersisted",
            "rdd_memory_bytes",
        ],
    },
    {
        "rule_id": "DR-14",
        "group_id": "cache_failures",
        "group_label": "Cache, Failures & Driver",
        "bottleneck_id": "BN-07",
        "title": "Driver Bottleneck or High Result Serialization",
        "signal": "Large result_size_bytes or driver wall-time gap",
        "key_columns": [
            "result_size_bytes",
            "result_serialization_time_ms",
            "duration_ms",
        ],
    },
]


def get_telemetry_component_blueprint() -> dict[str, Any]:
    """Return component-level DuckDB schema, columns, and 14 SQL rule specs.

    Strictly component anatomy with zero per-job or per-run execution data.
    """
    tables: list[dict[str, Any]] = []
    for meta in _TABLE_CATALOG_META:
        tname = str(meta["table_name"])
        schema = TABLE_SCHEMAS[tname]
        used_by_rules = [
            rule_id
            for rule_id, srcs in RULE_SOURCE_TABLES.items()
            if tname in srcs
        ]
        tables.append(
            {
                "table_name": tname,
                "label": meta["label"],
                "layer": meta["layer"],
                "description": meta["description"],
                "primary_key": meta["primary_key"],
                "foreign_keys": meta["foreign_keys"],
                "total_columns": len(schema),
                "major_columns": _build_column_specs(
                    tname, meta["major_columns"]
                ),
                "used_by_rules": used_by_rules,
            }
        )

    rules = [
        {
            **rule,
            "source_tables": RULE_SOURCE_TABLES.get(
                str(rule["rule_id"]), ["tasks"]
            ),
        }
        for rule in _RULE_CATALOG
    ]

    return {
        "read_only": True,
        "spark_version": "3.5",
        "table_count": len(tables),
        "total_columns": sum(int(t["total_columns"]) for t in tables),
        "rule_count": len(rules),
        "mcp_server": SERVER_NAME,
        "pipeline_steps": [
            {
                "step": "01",
                "name": "SeaweedFS S3",
                "detail": "Spark 3.5 JsonProtocol logs (zstd / gzip / lz4)",
            },
            {
                "step": "02",
                "name": "Presidio Scrubber",
                "detail": "Redacts secrets, keys, emails, and IPs in stream",
            },
            {
                "step": "03",
                "name": "PyArrow Parquet",
                "detail": (
                    f"{len(tables)} normalized tables · "
                    f"{sum(int(t['total_columns']) for t in tables)} typed cols"
                ),
            },
            {
                "step": "04",
                "name": "DuckDB Read-Only",
                "detail": (
                    f"{len(rules)} deterministic SQL rules via {SERVER_NAME}"
                ),
            },
        ],
        "tables": tables,
        "rules": rules,
    }


_TABLE_CATALOG_META: list[dict[str, Any]] = [
    {
        "table_name": "application",
        "label": "Application",
        "layer": "context",
        "description": (
            "Run-level Spark version, duration, cores, and log completeness."
        ),
        "primary_key": "app_id",
        "foreign_keys": [],
        "order_by": "start_time_ms DESC",
        "preview_columns": [
            "app_id",
            "spark_version",
            "duration_ms",
            "total_executor_cores",
            "peak_executors",
            "log_complete",
        ],
        "major_columns": [
            ("app_id", "Identity", "Unique Spark application identifier"),
            ("spark_version", "Identity", "Apache Spark runtime version"),
            ("duration_ms", "Timing", "End-to-end application wall time"),
            ("total_executor_cores", "Compute", "Peak executor CPU cores"),
            ("peak_executors", "Compute", "Max concurrent worker executors"),
            ("log_complete", "Status", "Whether ApplicationEnd event arrived"),
        ],
    },
    {
        "table_name": "executors",
        "label": "Executors",
        "layer": "context",
        "description": (
            "Worker lifecycle, core capacity, active time, and OOM removals."
        ),
        "primary_key": "executor_id",
        "foreign_keys": [{"column": "app_id", "target_table": "application"}],
        "order_by": "active_duration_ms DESC",
        "preview_columns": [
            "executor_id",
            "total_cores",
            "active_duration_ms",
            "is_oom_or_lost",
            "removed_reason",
        ],
        "major_columns": [
            ("executor_id", "Identity", "Driver or worker executor ID"),
            ("total_cores", "Compute", "CPU slots assigned to executor"),
            ("active_duration_ms", "Timing", "Time executor stayed active"),
            ("is_oom_or_lost", "Status", "Flags exit 137 / heartbeat kills"),
            ("removed_reason", "Status", "Scrubbed container removal cause"),
        ],
    },
    {
        "table_name": "configs",
        "label": "Configs",
        "layer": "context",
        "description": (
            "Spark properties, SQL overrides, and Presidio-redacted secrets."
        ),
        "primary_key": "config_key",
        "foreign_keys": [{"column": "app_id", "target_table": "application"}],
        "order_by": "config_key ASC",
        "preview_columns": [
            "source_section",
            "config_key",
            "config_value",
            "is_redacted",
        ],
        "major_columns": [
            ("source_section", "Identity", "Spark, Hadoop, JVM, or SQL scope"),
            ("config_key", "Config", "Spark tuning property key"),
            ("config_value", "Config", "Active scrubbed property value"),
            ("is_redacted", "Status", "True when Presidio masked a secret"),
        ],
    },
    {
        "table_name": "jobs",
        "label": "Jobs",
        "layer": "execution",
        "description": (
            "Spark action jobs linking SQL executions to stage DAGs."
        ),
        "primary_key": "job_id",
        "foreign_keys": [{"column": "app_id", "target_table": "application"}],
        "order_by": "duration_ms DESC",
        "preview_columns": [
            "job_id",
            "sql_execution_id",
            "num_stages",
            "duration_ms",
            "job_result",
        ],
        "major_columns": [
            ("job_id", "Identity", "Sequential Spark job identifier"),
            ("sql_execution_id", "Identity", "Parent Catalyst SQL query ID"),
            ("num_stages", "Compute", "Count of stages inside the job"),
            ("duration_ms", "Timing", "Total wall duration of the job"),
            ("job_result", "Status", "JobSucceeded or JobFailed"),
        ],
    },
    {
        "table_name": "stages",
        "label": "Stages",
        "layer": "execution",
        "description": (
            "Shuffle-bounded stages with task counts and cached RDD sizes."
        ),
        "primary_key": "stage_id",
        "foreign_keys": [{"column": "job_id", "target_table": "jobs"}],
        "order_by": "duration_ms DESC",
        "preview_columns": [
            "stage_id",
            "num_tasks",
            "duration_ms",
            "status",
            "rdd_cached_count",
            "rdd_memory_bytes",
        ],
        "major_columns": [
            ("stage_id", "Identity", "Stage identifier within the app"),
            ("num_tasks", "Compute", "Parallel partition tasks scheduled"),
            ("duration_ms", "Timing", "Stage completion wall time"),
            ("status", "Status", "COMPLETED, FAILED, or SKIPPED"),
            ("rdd_cached_count", "Memory & Spill", "Cached RDDs touched"),
            ("rdd_memory_bytes", "Memory & Spill", "Cached partition memory"),
            ("rdd_disk_bytes", "Memory & Spill", "Cached partition disk use"),
        ],
    },
    {
        "table_name": "tasks",
        "label": "Tasks",
        "layer": "execution",
        "description": (
            "Primary 46-column fact table powering skew, spill, GC, and I/O."
        ),
        "primary_key": "task_id",
        "foreign_keys": [
            {"column": "stage_id", "target_table": "stages"},
            {"column": "executor_id", "target_table": "executors"},
        ],
        "order_by": "duration_ms DESC",
        "preview_columns": [
            "stage_id",
            "task_id",
            "duration_ms",
            "executor_cpu_time_ms",
            "jvm_gc_time_ms",
            "disk_bytes_spilled",
            "total_shuffle_read_bytes",
        ],
        "major_columns": [
            ("duration_ms", "Timing", "Total task runtime (skew & tail)"),
            ("executor_cpu_time_ms", "Timing", "Real CPU work time on core"),
            ("jvm_gc_time_ms", "Timing", "Stop-the-world JVM GC pause"),
            ("scheduler_delay_ms", "Timing", "Driver scheduling wait time"),
            ("fetch_wait_time_ms", "Timing", "Shuffle network fetch wait"),
            ("disk_bytes_spilled", "Memory & Spill", "Bytes spilled to disk"),
            ("memory_bytes_spilled", "Memory & Spill", "RAM spill pressure"),
            (
                "peak_execution_memory_bytes",
                "Memory & Spill",
                "Peak hash/sort memory",
            ),
            ("input_bytes", "Shuffle & I/O", "Source scan bytes read"),
            ("input_records", "Shuffle & I/O", "Input rows processed"),
            ("shuffle_bytes_written", "Shuffle & I/O", "Shuffle output bytes"),
            (
                "total_shuffle_read_bytes",
                "Shuffle & I/O",
                "Local + remote shuffle read",
            ),
            ("failed", "Status", "Whether task attempt failed"),
        ],
    },
    {
        "table_name": "sql_executions",
        "label": "SQL Executions",
        "layer": "sql",
        "description": (
            "Catalyst SQL queries with AQE replan counts and wall duration."
        ),
        "primary_key": "execution_id",
        "foreign_keys": [{"column": "app_id", "target_table": "application"}],
        "order_by": "duration_ms DESC",
        "preview_columns": [
            "execution_id",
            "duration_ms",
            "aqe_update_count",
            "description",
        ],
        "major_columns": [
            ("execution_id", "Identity", "Catalyst SQL execution ID"),
            ("duration_ms", "Timing", "End-to-end SQL query latency"),
            ("aqe_update_count", "Config", "Adaptive Query Execution replans"),
            ("description", "Identity", "Scrubbed SQL action callsite"),
            ("error_message", "Status", "SQL failure detail if aborted"),
        ],
    },
    {
        "table_name": "sql_plans",
        "label": "SQL Plans",
        "layer": "sql",
        "description": (
            "Flattened physical operators (Exchange, SortMergeJoin, UDF)."
        ),
        "primary_key": "node_id",
        "foreign_keys": [
            {"column": "execution_id", "target_table": "sql_executions"}
        ],
        "order_by": "execution_id ASC, node_id ASC",
        "preview_columns": [
            "execution_id",
            "plan_phase",
            "node_id",
            "depth",
            "node_name",
        ],
        "major_columns": [
            ("execution_id", "Identity", "Owning SQL execution"),
            ("plan_phase", "Config", "initial vs final AQE physical plan"),
            ("node_name", "Compute", "Operator name (Exchange, Broadcast...)"),
            ("depth", "Identity", "Tree depth inside Catalyst plan"),
            ("metrics_json", "Shuffle & I/O", "Operator accumulator metrics"),
        ],
    },
    {
        "table_name": "storage_blocks",
        "label": "Storage Blocks",
        "layer": "health",
        "description": (
            "Persisted RDD/DataFrame cache footprints and unpersist hygiene."
        ),
        "primary_key": "rdd_id",
        "foreign_keys": [
            {"column": "executor_id", "target_table": "executors"}
        ],
        "order_by": "peak_memory_bytes DESC",
        "preview_columns": [
            "rdd_id",
            "executor_id",
            "use_memory",
            "deserialized",
            "peak_memory_bytes",
            "was_unpersisted",
        ],
        "major_columns": [
            ("rdd_id", "Identity", "Persisted RDD/DataFrame ID"),
            ("use_memory", "Memory & Spill", "Stored in executor storage RAM"),
            ("deserialized", "Memory & Spill", "Heavy JVM object format"),
            ("peak_memory_bytes", "Memory & Spill", "Peak cached RAM size"),
            ("peak_disk_bytes", "Memory & Spill", "Overflow cached disk size"),
            ("was_unpersisted", "Status", "Whether cache was freed"),
        ],
    },
    {
        "table_name": "failures",
        "label": "Failures",
        "layer": "health",
        "description": (
            "Normalized FetchFailed, OOM 137, broadcast, and retry signatures."
        ),
        "primary_key": "error_signature",
        "foreign_keys": [
            {"column": "stage_id", "target_table": "stages"},
            {"column": "executor_id", "target_table": "executors"},
        ],
        "order_by": "event_time_ms ASC",
        "preview_columns": [
            "source_event",
            "stage_id",
            "executor_id",
            "error_signature",
            "reason_type",
        ],
        "major_columns": [
            ("source_event", "Identity", "TaskEnd, StageCompleted, Executor"),
            ("error_signature", "Status", "Canonical SIG_* failure class"),
            ("reason_type", "Status", "FetchFailed, OOM, or Exception"),
            ("stage_id", "Identity", "Failing stage identifier"),
            ("message", "Status", "Scrubbed failure diagnostic text"),
        ],
    },
]


def _arrow_type_label(pa_type: Any) -> str:
    """Format a PyArrow column type into a compact DuckDB SQL type tag."""
    raw = str(pa_type).lower()
    if raw == "string":
        return "VARCHAR"
    if raw == "int64":
        return "BIGINT"
    if raw == "int32":
        return "INTEGER"
    if raw in ("double", "float64"):
        return "DOUBLE"
    if raw == "bool":
        return "BOOLEAN"
    return raw.upper()


def _sanitize_sample_value(val: Any) -> Any:
    """Ensure DuckDB preview cell values are compact and JSON-safe."""
    if val is None or isinstance(val, bool):
        return val
    if isinstance(val, float):
        return round(val, 2)
    if isinstance(val, int):
        return val
    text = str(val)
    return text if len(text) <= 96 else f"{text[:93]}..."


def _build_column_specs(
    table_name: str, major_defs: list[tuple[str, str, str]]
) -> list[dict[str, str]]:
    """Combine major column metadata with authoritative PyArrow schema types."""
    schema = TABLE_SCHEMAS[table_name]
    type_by_name = {
        field.name: _arrow_type_label(field.type) for field in schema
    }
    return [
        {
            "name": col_name,
            "data_type": type_by_name.get(col_name, "VARCHAR"),
            "category": category,
            "note": note,
        }
        for col_name, category, note in major_defs
    ]


def build_duckdb_table_catalog_fallback(
    report: TelemetryReport,
) -> list[dict[str, Any]]:
    """Build schema + report-derived preview catalog when Parquet is offline."""
    total_tasks = sum(s.num_tasks for s in report.top_stages)
    app = report.application
    fallback_counts: dict[str, int] = {
        "application": 1,
        "executors": max(app.peak_executors, 1),
        "configs": len(report.spark_configs),
        "jobs": max(1, len(report.top_stages) // 2),
        "stages": len(report.top_stages),
        "tasks": total_tasks,
        "sql_executions": len({h.execution_id for h in report.plan_heuristics}),
        "sql_plans": len(report.plan_heuristics),
        "storage_blocks": 0,
        "failures": report.failure_count,
    }
    fallback_samples: dict[str, list[dict[str, Any]]] = {
        "application": [
            {
                "app_id": app.app_id,
                "spark_version": app.spark_version,
                "duration_ms": round(app.duration_ms, 1),
                "total_executor_cores": app.total_executor_cores,
                "peak_executors": app.peak_executors,
                "log_complete": app.log_complete,
            }
        ],
        "configs": [
            {
                "source_section": "spark_properties",
                "config_key": k,
                "config_value": _sanitize_sample_value(v),
                "is_redacted": "REDACTED" in str(v),
            }
            for k, v in list(report.spark_configs.items())[:5]
        ],
        "stages": [
            {
                "stage_id": s.stage_id,
                "num_tasks": s.num_tasks,
                "duration_ms": round(s.duration_ms, 1),
                "status": s.status,
                "rdd_cached_count": 0,
                "rdd_memory_bytes": 0,
            }
            for s in report.top_stages[:5]
        ],
    }
    tables: list[dict[str, Any]] = []
    for meta in _TABLE_CATALOG_META:
        tname = str(meta["table_name"])
        schema = TABLE_SCHEMAS[tname]
        tables.append(
            {
                "table_name": tname,
                "label": meta["label"],
                "layer": meta["layer"],
                "description": meta["description"],
                "primary_key": meta["primary_key"],
                "foreign_keys": meta["foreign_keys"],
                "total_columns": len(schema),
                "row_count": fallback_counts.get(tname, 0),
                "major_columns": _build_column_specs(
                    tname, meta["major_columns"]
                ),
                "sample_rows": fallback_samples.get(tname, []),
                "sample_source": "report_fallback",
            }
        )
    return tables


def telemetry_get_table_catalog(
    app_id: str,
    parquet_prefix: str,
    sample_limit: int = 5,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """Inspect all 10 normalized DuckDB Parquet tables with counts and samples.

    Opens a single read-only DuckDB connection to count rows and return up to
    ``sample_limit`` scrubbed preview rows per table.
    """
    safe_prefix = assert_safe_parquet_prefix(parquet_prefix)
    limit = max(1, min(sample_limit, 10))
    log_mcp_tool_call(
        SERVER_NAME,
        "telemetry_get_table_catalog",
        {"app_id": app_id, "sample_limit": limit},
    )
    cfg = settings or get_settings()
    conn = duckdb.connect(
        database=":memory:",
        config={
            "allow_unsigned_extensions": "false",
            "allow_community_extensions": "false",
        },
    )
    try:
        if safe_prefix.startswith("s3://"):
            _configure_httpfs(conn, cfg)
        for tname, schema in TABLE_SCHEMAS.items():
            uri = f"{safe_prefix}/{tname}.parquet"
            cols = ", ".join(field.name for field in schema)
            conn.read_parquet(uri).project(cols).create_view(
                tname, replace=True
            )
        conn.execute("SET lock_configuration = true")

        tables: list[dict[str, Any]] = []
        for meta in _TABLE_CATALOG_META:
            tname = str(meta["table_name"])
            schema = TABLE_SCHEMAS[tname]
            count_rows = _fetch_dicts(
                conn,
                f"SELECT COUNT(*) AS cnt FROM {tname} WHERE app_id = $app_id",
                {"app_id": app_id},
            )
            row_count = int(count_rows[0]["cnt"]) if count_rows else 0

            preview_cols = ", ".join(meta["preview_columns"])
            order_by = str(meta["order_by"])
            raw_samples = (
                _fetch_dicts(
                    conn,
                    f"SELECT {preview_cols} FROM {tname} "
                    f"WHERE app_id = $app_id "
                    f"ORDER BY {order_by} LIMIT $limit",
                    {"app_id": app_id, "limit": limit},
                )
                if row_count > 0
                else []
            )
            samples = [
                {k: _sanitize_sample_value(v) for k, v in row.items()}
                for row in raw_samples
            ]
            tables.append(
                {
                    "table_name": tname,
                    "label": meta["label"],
                    "layer": meta["layer"],
                    "description": meta["description"],
                    "primary_key": meta["primary_key"],
                    "foreign_keys": meta["foreign_keys"],
                    "total_columns": len(schema),
                    "row_count": row_count,
                    "major_columns": _build_column_specs(
                        tname, meta["major_columns"]
                    ),
                    "sample_rows": samples,
                    "sample_source": "duckdb",
                }
            )
        return tables
    finally:
        conn.close()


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
    cfg = settings or get_settings()
    conn = duckdb.connect(
        database=":memory:",
        config={
            "allow_unsigned_extensions": "false",
            "allow_community_extensions": "false",
        },
    )
    try:
        if safe_prefix.startswith("s3://"):
            _configure_httpfs(conn, cfg)
        for table in tables:
            if table not in TABLE_SCHEMAS:
                raise ValueError(f"Unknown telemetry table: {table}")
            uri = f"{safe_prefix}/{table}.parquet"
            cols = ", ".join(field.name for field in TABLE_SCHEMAS[table])
            conn.read_parquet(uri).project(cols).create_view(
                table, replace=True
            )
        conn.execute("SET lock_configuration = true")
        return _fetch_dicts(conn, sql, params)
    finally:
        conn.close()


def telemetry_get_report_summary(
    app_id: str,
    parquet_prefix: str,
    job_id: str | None = None,
    run_variant: str = "baseline",
) -> dict[str, Any]:
    """Compute a compact scrubbed TelemetryReport summary for an application.

    Args:
        app_id: Spark application identifier.
        parquet_prefix: Local Parquet directory or ``s3://`` URI.
        job_id: Optional catalog job identifier.
        run_variant: Run label (``baseline`` or ``patched``).

    Returns:
        Compact TelemetryReport dictionary suitable for agent analysis.
    """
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
    """Return top skewed stages with p50/p95/max task duration and shuffle read.

    Args:
        app_id: Spark application identifier.
        parquet_prefix: Local Parquet directory or ``s3://`` URI.
        limit: Maximum number of stages to return.

    Returns:
        Dictionary containing ranked stage skew records.
    """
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
    """Return stages with execution memory/disk spill and JVM GC overhead.

    Args:
        app_id: Spark application identifier.
        parquet_prefix: Local Parquet directory or ``s3://`` URI.
        limit: Maximum number of stages to return.

    Returns:
        Dictionary containing memory/disk spill and GC metrics per stage.
    """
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
    """Return per-worker CPU, GC, memory, spill, and shuffle consumption.

    Args:
        app_id: Spark application identifier.
        parquet_prefix: Local Parquet directory or ``s3://`` URI.
        limit: Maximum number of worker executors to return.

    Returns:
        Dictionary containing per-executor worker resource metrics.
    """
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
    """Return a paginated, filtered, sorted page of Spark stages.

    Args:
        app_id: Spark application identifier.
        parquet_prefix: Local Parquet directory or ``s3://`` URI.
        page: 1-based page number.
        page_size: Rows per page (1..100).
        status_filter: Filter mode (all, bottlenecks, spill, skew, failed).
        search: Optional substring matching stage_id or stage_name.
        sort_by: Sort key (duration_desc, skew_desc, spill_desc,
            stage_id_asc, stage_id_desc).

    Returns:
        Paginated stage rows along with total counts per filter bucket.
    """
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
    """Return Catalyst SQL executions and final physical plan DAG nodes.

    Args:
        app_id: Spark application identifier.
        parquet_prefix: Local Parquet directory or ``s3://`` URI.
        limit: Maximum plan nodes to return.

    Returns:
        Dictionary with SQL executions and final physical plan operator nodes.
    """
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
    """Return input scan stages to diagnose small files and scheduler overhead.

    Args:
        app_id: Spark application identifier.
        parquet_prefix: Local Parquet directory or ``s3://`` URI.
        limit: Maximum stages to return.

    Returns:
        Dictionary of input scan task statistics per stage.
    """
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
    """Return persisted RDD/DataFrame storage blocks and unpersist status.

    Args:
        app_id: Spark application identifier.
        parquet_prefix: Local Parquet directory or ``s3://`` URI.
        limit: Maximum RDD block entries to return.

    Returns:
        Dictionary of cached storage blocks and memory/disk footprint.
    """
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
    """Return scrubbed task, stage, job, and executor failure signatures.

    Args:
        app_id: Spark application identifier.
        parquet_prefix: Local Parquet directory or ``s3://`` URI.
        limit: Maximum failure rows to return.

    Returns:
        Dictionary of scrubbed failure events and executor removals.
    """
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
    """Return stage timeline and task duration quantiles for visualization.

    Args:
        app_id: Spark application identifier.
        parquet_prefix: Local Parquet directory or ``s3://`` URI.
        limit: Maximum stages to return.

    Returns:
        Dictionary with stage timeline bars and task duration samples.
    """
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
    """Create and configure the read-only ``telemetry-mcp`` FastMCP server.

    Returns:
        Configured FastMCP instance exposing read-only DuckDB tools.
    """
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
