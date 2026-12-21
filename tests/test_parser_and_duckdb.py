"""Unit tests for streaming Spark 3.5 JsonProtocol parser and DuckDB rules."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import zstandard as zstd

from optz_spark.telemetry import DuckDBTelemetryEngine, SparkEventLogParser


def _build_synthetic_skew_and_udf_events() -> list[dict[str, Any]]:
    """Build deterministic Spark 3.5 JsonProtocol events with unit guards."""
    base_ts = 1_735_689_600_000
    events: list[dict[str, Any]] = [
        {"Event": "SparkListenerLogStart", "Spark Version": "3.5.5"},
        {
            "Event": "SparkListenerApplicationStart",
            "App Name": "orders_audit_canary.auditor@example.com",
            "App ID": "app-unit-test-001",
            "Timestamp": base_ts,
            "User": "spark",
        },
        {
            "Event": "SparkListenerEnvironmentUpdate",
            "Spark Properties": [
                ["spark.master", "spark://spark-master:7077"],
                ["spark.sql.adaptive.enabled", "true"],
                ["spark.sql.adaptive.skewJoin.enabled", "false"],
                ["spark.optz.canary.secret.token", "AKIAIOSFODNN7EXAMPLE"],
                [
                    "spark.optz.canary.jdbc.url",
                    "jdbc:postgresql://u:super_secret_pw_99@db:5432/app",
                ],
            ],
            "JVM Information": [["Java Version", "17.0.12"]],
        },
        {
            "Event": "SparkListenerExecutorAdded",
            "Timestamp": base_ts + 100,
            "Executor ID": "0",
            "Executor Info": {"Host": "worker-1", "Total Cores": 2},
        },
        {
            "Event": "SparkListenerJobStart",
            "Job ID": 0,
            "Submission Time": base_ts + 200,
            "Stage IDs": [0],
            "Properties": {"spark.sql.execution.id": "0"},
        },
        {
            "Event": "SparkListenerStageSubmitted",
            "Stage Info": {
                "Stage ID": 0,
                "Stage Attempt ID": 0,
                "Stage Name": "count at job_skew_issue.py:90",
                "Number of Tasks": 10,
                "Parent IDs": [],
                "Submission Time": base_ts + 250,
                "RDD Info": [],
            },
            "Properties": {"spark.sql.execution.id": "0"},
        },
    ]

    # 9 fast median tasks + 1 massive skewed straggler task with spill + ns CPU.
    for idx in range(10):
        is_straggler = idx == 9
        dur = 12_000 if is_straggler else 400
        exec_run = 11_500 if is_straggler else 350
        # Raw nanoseconds: 2,000,000,000 ns == 2000 ms (low JVM CPU for UDF).
        cpu_ns = 1_500_000_000 if is_straggler else 100_000_000
        shuffle_write_ns = 250_000_000
        read_bytes = 80_000_000 if is_straggler else 1_000_000
        records = 500_000 if is_straggler else 5_000
        disk_spill = 120_000_000 if is_straggler else 0
        mem_spill = 240_000_000 if is_straggler else 0
        launch = base_ts + 300
        finish = launch + dur
        events.append(
            {
                "Event": "SparkListenerTaskEnd",
                "Stage ID": 0,
                "Stage Attempt ID": 0,
                "Task Type": "ResultTask",
                "Task End Reason": {"Reason": "Success"},
                "Task Info": {
                    "Task ID": idx,
                    "Index": idx,
                    "Attempt": 0,
                    "Partition ID": idx,
                    "Launch Time": launch,
                    "Finish Time": finish,
                    "Getting Result Time": finish - 10,
                    "Executor ID": "0",
                    "Host": "worker-1",
                    "Locality": "PROCESS_LOCAL",
                    "Speculative": False,
                    "Failed": False,
                    "Killed": False,
                    "Accumulables": [],
                },
                "Task Metrics": {
                    "Executor Deserialize Time": 15,
                    "Executor Deserialize CPU Time": 5_000_000,
                    "Executor Run Time": exec_run,
                    "Executor CPU Time": cpu_ns,
                    "Peak Execution Memory": 64_000_000,
                    "Result Size": 2048,
                    "JVM GC Time": 2500 if is_straggler else 10,
                    "Result Serialization Time": 5,
                    "Memory Bytes Spilled": mem_spill,
                    "Disk Bytes Spilled": disk_spill,
                    "Input Metrics": {
                        "Bytes Read": 10_000_000,
                        "Records Read": 10_000,
                    },
                    "Output Metrics": {
                        "Bytes Written": 0,
                        "Records Written": 0,
                    },
                    "Shuffle Write Metrics": {
                        "Shuffle Bytes Written": 5_000_000,
                        "Shuffle Write Time": shuffle_write_ns,
                        "Shuffle Records Written": 5000,
                    },
                    "Shuffle Read Metrics": {
                        "Remote Blocks Fetched": 4,
                        "Local Blocks Fetched": 4,
                        "Remote Bytes Read": read_bytes // 2,
                        "Remote Bytes Read To Disk": 0,
                        "Local Bytes Read": read_bytes // 2,
                        "Total Records Read": records,
                        "Fetch Wait Time": 20,
                    },
                },
            }
        )

    events.extend(
        [
            {
                "Event": "SparkListenerStageCompleted",
                "Stage Info": {
                    "Stage ID": 0,
                    "Stage Attempt ID": 0,
                    "Stage Name": "count at job_skew_issue.py:90",
                    "Number of Tasks": 10,
                    "Parent IDs": [],
                    "Submission Time": base_ts + 250,
                    "Completion Time": base_ts + 12_500,
                    "RDD Info": [],
                    "Accumulables": [],
                },
            },
            {
                "Event": "SparkListenerJobEnd",
                "Job ID": 0,
                "Completion Time": base_ts + 12_600,
                "Job Result": {"Result": "JobSucceeded"},
            },
            {
                "Event": (
                    "org.apache.spark.sql.execution.ui."
                    "SparkListenerSQLExecutionStart"
                ),
                "executionId": 0,
                "description": "skew and udf test",
                "physicalPlanDescription": (
                    "== Physical Plan ==\nBatchEvalPython"
                ),
                "sparkPlanInfo": {
                    "nodeName": "BatchEvalPython",
                    "simpleString": "BatchEvalPython [fare_udf]",
                    "children": [],
                    "metadata": {},
                    "metrics": [],
                },
                "time": base_ts + 200,
            },
            {
                "Event": (
                    "org.apache.spark.sql.execution.ui."
                    "SparkListenerSQLExecutionEnd"
                ),
                "executionId": 0,
                "time": base_ts + 12_600,
            },
            {
                "Event": "SparkListenerApplicationEnd",
                "Timestamp": base_ts + 13_000,
            },
        ]
    )
    return events


def test_parser_and_duckdb_detect_skew_spill_gc_udf_and_scrub_canaries(
    tmp_path: Path,
) -> None:
    events = _build_synthetic_skew_and_udf_events()
    raw_ndjson = ("\n".join(json.dumps(e) for e in events) + "\n").encode(
        "utf-8"
    )
    zst_log = tmp_path / "app-unit-test-001.zstd"
    zst_log.write_bytes(zstd.ZstdCompressor().compress(raw_ndjson))

    parser = SparkEventLogParser()
    parse_res = parser.parse_path(zst_log, tmp_path / "parquet")
    engine = DuckDBTelemetryEngine()
    report = engine.analyze(
        parquet_prefix=parse_res.parquet_dir,
        app_id=parse_res.app_id,
        job_id="unit_skew_udf",
        scrub_audit=parse_res.scrub_audit,
    )

    rule_ids = {f.rule_id for f in report.findings}
    assert "DR-01" in rule_ids
    assert "DR-02" in rule_ids
    assert "DR-08" in rule_ids
    assert "DR-12" in rule_ids
    # Unit guard: CPU efficiency must be < 25%, never inflated by 1e6.
    assert 0.0 < report.efficiency.cpu_efficiency_pct < 25.0

    serialized = report.model_dump_json()
    assert "AKIAIOSFODNN7EXAMPLE" not in serialized
    assert "super_secret_pw_99" not in serialized
    assert "canary.auditor@example.com" not in serialized
    assert report.scrub_audit.total_redactions >= 3


def test_parser_supports_gzip_compressed_event_logs(tmp_path: Path) -> None:
    events = _build_synthetic_skew_and_udf_events()
    raw_ndjson = ("\n".join(json.dumps(e) for e in events) + "\n").encode(
        "utf-8"
    )
    gz_log = tmp_path / "app-unit-test-001.gz"
    gz_log.write_bytes(gzip.compress(raw_ndjson))

    parse_res = SparkEventLogParser().parse_path(gz_log, tmp_path / "parquet")

    assert parse_res.app_id == "app-unit-test-001"
    assert parse_res.task_count == 10
