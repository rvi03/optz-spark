"""DuckDB telemetry table catalog metadata, blueprint, and table inspector."""

from __future__ import annotations

from typing import Any

from optz_spark.config import Settings
from optz_spark.contracts import TelemetryReport
from optz_spark.mcp.guardrails import (
    assert_safe_parquet_prefix,
    log_mcp_tool_call,
)
from optz_spark.telemetry.duckdb_utils import (
    fetch_dicts,
    open_parquet_connection,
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
        "key_columns": ["shuffle_bytes_written", "input_bytes", "node_name"],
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
        "key_columns": ["input_bytes", "scheduler_delay_ms", "config_key"],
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
        "key_columns": ["node_name", "config_key", "executor_cpu_time_ms"],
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

    Opens a single hardened read-only DuckDB connection to count rows and return
    up to ``sample_limit`` scrubbed preview rows per table.
    """
    safe_prefix = assert_safe_parquet_prefix(parquet_prefix)
    limit = max(1, min(sample_limit, 10))
    log_mcp_tool_call(
        SERVER_NAME,
        "telemetry_get_table_catalog",
        {"app_id": app_id, "sample_limit": limit},
    )
    with open_parquet_connection(safe_prefix, settings, hardened=True) as conn:
        tables: list[dict[str, Any]] = []
        for meta in _TABLE_CATALOG_META:
            tname = str(meta["table_name"])
            schema = TABLE_SCHEMAS[tname]
            count_rows = fetch_dicts(
                conn,
                f"SELECT COUNT(*) AS cnt FROM {tname} WHERE app_id = $app_id",
                {"app_id": app_id},
            )
            row_count = int(count_rows[0]["cnt"]) if count_rows else 0

            preview_cols = ", ".join(meta["preview_columns"])
            order_by = str(meta["order_by"])
            raw_samples = (
                fetch_dicts(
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
