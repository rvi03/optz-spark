"""Explicit PyArrow schemas for normalized Apache Spark 3.5 Parquet tables."""

from __future__ import annotations

import pyarrow as pa

APPLICATION_SCHEMA = pa.schema(
    [
        ("app_id", pa.string()),
        ("app_name", pa.string()),
        ("app_attempt_id", pa.string()),
        ("spark_user", pa.string()),
        ("spark_version", pa.string()),
        ("java_version", pa.string()),
        ("start_time_ms", pa.int64()),
        ("end_time_ms", pa.int64()),
        ("duration_ms", pa.float64()),
        ("exit_code", pa.int32()),
        ("master_url", pa.string()),
        ("total_executor_cores", pa.int32()),
        ("peak_executors", pa.int32()),
        ("log_complete", pa.bool_()),
    ]
)

CONFIGS_SCHEMA = pa.schema(
    [
        ("app_id", pa.string()),
        ("source_section", pa.string()),
        ("execution_id", pa.int64()),
        ("config_key", pa.string()),
        ("config_value", pa.string()),
        ("is_redacted", pa.bool_()),
    ]
)

EXECUTORS_SCHEMA = pa.schema(
    [
        ("app_id", pa.string()),
        ("executor_id", pa.string()),
        ("host", pa.string()),
        ("total_cores", pa.int32()),
        ("added_time_ms", pa.int64()),
        ("removed_time_ms", pa.int64()),
        ("active_duration_ms", pa.float64()),
        ("removed_reason", pa.string()),
        ("is_oom_or_lost", pa.bool_()),
        ("resource_profile_id", pa.int32()),
    ]
)

JOBS_SCHEMA = pa.schema(
    [
        ("app_id", pa.string()),
        ("job_id", pa.int32()),
        ("sql_execution_id", pa.int64()),
        ("submission_time_ms", pa.int64()),
        ("completion_time_ms", pa.int64()),
        ("duration_ms", pa.float64()),
        ("stage_ids_json", pa.string()),
        ("num_stages", pa.int32()),
        ("job_result", pa.string()),
        ("failure_message", pa.string()),
    ]
)

STAGES_SCHEMA = pa.schema(
    [
        ("app_id", pa.string()),
        ("stage_id", pa.int32()),
        ("stage_attempt_id", pa.int32()),
        ("job_id", pa.int32()),
        ("sql_execution_id", pa.int64()),
        ("stage_name", pa.string()),
        ("num_tasks", pa.int32()),
        ("parent_stage_ids_json", pa.string()),
        ("submission_time_ms", pa.int64()),
        ("completion_time_ms", pa.int64()),
        ("duration_ms", pa.float64()),
        ("status", pa.string()),
        ("failure_reason", pa.string()),
        ("rdd_cached_count", pa.int32()),
        ("rdd_memory_bytes", pa.int64()),
        ("rdd_disk_bytes", pa.int64()),
        ("storage_levels_json", pa.string()),
        ("accumulables_json", pa.string()),
    ]
)

TASKS_SCHEMA = pa.schema(
    [
        ("app_id", pa.string()),
        ("stage_id", pa.int32()),
        ("stage_attempt_id", pa.int32()),
        ("task_id", pa.int64()),
        ("task_index", pa.int32()),
        ("task_attempt", pa.int32()),
        ("partition_id", pa.int32()),
        ("executor_id", pa.string()),
        ("host", pa.string()),
        ("locality", pa.string()),
        ("speculative", pa.bool_()),
        ("failed", pa.bool_()),
        ("killed", pa.bool_()),
        ("end_reason", pa.string()),
        ("launch_time_ms", pa.int64()),
        ("finish_time_ms", pa.int64()),
        ("duration_ms", pa.float64()),
        ("executor_run_time_ms", pa.float64()),
        ("executor_cpu_time_ms", pa.float64()),
        ("executor_deserialize_time_ms", pa.float64()),
        ("executor_deserialize_cpu_time_ms", pa.float64()),
        ("jvm_gc_time_ms", pa.float64()),
        ("result_serialization_time_ms", pa.float64()),
        ("getting_result_ms", pa.float64()),
        ("scheduler_delay_ms", pa.float64()),
        ("peak_execution_memory_bytes", pa.int64()),
        ("result_size_bytes", pa.int64()),
        ("memory_bytes_spilled", pa.int64()),
        ("disk_bytes_spilled", pa.int64()),
        ("input_bytes", pa.int64()),
        ("input_records", pa.int64()),
        ("output_bytes", pa.int64()),
        ("output_records", pa.int64()),
        ("shuffle_bytes_written", pa.int64()),
        ("shuffle_write_time_ms", pa.float64()),
        ("shuffle_records_written", pa.int64()),
        ("remote_blocks_fetched", pa.int64()),
        ("local_blocks_fetched", pa.int64()),
        ("remote_bytes_read", pa.int64()),
        ("remote_bytes_read_to_disk", pa.int64()),
        ("local_bytes_read", pa.int64()),
        ("total_shuffle_read_bytes", pa.int64()),
        ("shuffle_records_read", pa.int64()),
        ("fetch_wait_time_ms", pa.float64()),
        ("remote_reqs_duration_ms", pa.float64()),
        ("merged_blocks_fetched", pa.int64()),
    ]
)

SQL_EXECUTIONS_SCHEMA = pa.schema(
    [
        ("app_id", pa.string()),
        ("execution_id", pa.int64()),
        ("root_execution_id", pa.int64()),
        ("query_id", pa.string()),
        ("description", pa.string()),
        ("start_time_ms", pa.int64()),
        ("end_time_ms", pa.int64()),
        ("duration_ms", pa.float64()),
        ("aqe_update_count", pa.int32()),
        ("initial_physical_plan", pa.string()),
        ("final_physical_plan", pa.string()),
        ("error_message", pa.string()),
    ]
)

SQL_PLANS_SCHEMA = pa.schema(
    [
        ("app_id", pa.string()),
        ("execution_id", pa.int64()),
        ("plan_phase", pa.string()),
        ("node_id", pa.int32()),
        ("parent_node_id", pa.int32()),
        ("depth", pa.int32()),
        ("node_name", pa.string()),
        ("simple_string", pa.string()),
        ("metadata_json", pa.string()),
        ("metrics_json", pa.string()),
    ]
)

FAILURES_SCHEMA = pa.schema(
    [
        ("app_id", pa.string()),
        ("event_time_ms", pa.int64()),
        ("source_event", pa.string()),
        ("job_id", pa.int32()),
        ("stage_id", pa.int32()),
        ("stage_attempt_id", pa.int32()),
        ("task_id", pa.int64()),
        ("execution_id", pa.int64()),
        ("executor_id", pa.string()),
        ("reason_type", pa.string()),
        ("exception_class", pa.string()),
        ("error_signature", pa.string()),
        ("message", pa.string()),
        ("failed_bm_executor_id", pa.string()),
        ("shuffle_id", pa.int32()),
    ]
)

STORAGE_BLOCKS_SCHEMA = pa.schema(
    [
        ("app_id", pa.string()),
        ("rdd_id", pa.int32()),
        ("executor_id", pa.string()),
        ("use_disk", pa.bool_()),
        ("use_memory", pa.bool_()),
        ("use_off_heap", pa.bool_()),
        ("deserialized", pa.bool_()),
        ("replication", pa.int32()),
        ("peak_memory_bytes", pa.int64()),
        ("peak_disk_bytes", pa.int64()),
        ("was_unpersisted", pa.bool_()),
    ]
)

TABLE_SCHEMAS: dict[str, pa.Schema] = {
    "application": APPLICATION_SCHEMA,
    "configs": CONFIGS_SCHEMA,
    "executors": EXECUTORS_SCHEMA,
    "jobs": JOBS_SCHEMA,
    "stages": STAGES_SCHEMA,
    "tasks": TASKS_SCHEMA,
    "sql_executions": SQL_EXECUTIONS_SCHEMA,
    "sql_plans": SQL_PLANS_SCHEMA,
    "failures": FAILURES_SCHEMA,
    "storage_blocks": STORAGE_BLOCKS_SCHEMA,
}
