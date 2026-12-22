"""Unit tests for streaming Spark 3.5 JsonProtocol parser and DuckDB rules."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import lz4.frame
import pyarrow.parquet as pq
import pytest
import snappy
import zstandard as zstd

from optz_spark.telemetry import DuckDBTelemetryEngine, SparkEventLogParser
from optz_spark.telemetry.parser import _normalize_error_signature

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "event_logs"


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

    for idx in range(10):
        is_straggler = idx == 9
        dur = 12_000 if is_straggler else 400
        exec_run = 11_500 if is_straggler else 350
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


def _serialize_ndjson(events: list[dict[str, Any]]) -> bytes:
    return ("\n".join(json.dumps(e) for e in events) + "\n").encode("utf-8")


def _analyze_fixture(fixture_name: str, tmp_path: Path) -> Any:
    path = FIXTURES_DIR / fixture_name
    parsed = SparkEventLogParser().parse_path(path, tmp_path / fixture_name)
    return DuckDBTelemetryEngine().analyze(
        parquet_prefix=parsed.parquet_dir,
        app_id=parsed.app_id,
        job_id=fixture_name,
        scrub_audit=parsed.scrub_audit,
    )


def test_parser_and_duckdb_detect_skew_spill_gc_udf_and_scrub_canaries(
    tmp_path: Path,
) -> None:
    events = _build_synthetic_skew_and_udf_events()
    zst_log = tmp_path / "app-unit-test-001.zstd"
    zst_log.write_bytes(
        zstd.ZstdCompressor().compress(_serialize_ndjson(events))
    )

    parse_res = SparkEventLogParser().parse_path(zst_log, tmp_path / "parquet")
    report = DuckDBTelemetryEngine().analyze(
        parquet_prefix=parse_res.parquet_dir,
        app_id=parse_res.app_id,
        job_id="unit_skew_udf",
        scrub_audit=parse_res.scrub_audit,
    )

    rule_ids = {f.rule_id for f in report.findings}
    assert {"DR-01", "DR-02", "DR-08", "DR-12"} <= rule_ids
    assert 0.0 < report.efficiency.cpu_efficiency_pct < 25.0

    serialized = report.model_dump_json()
    assert "AKIAIOSFODNN7EXAMPLE" not in serialized
    assert "super_secret_pw_99" not in serialized
    assert "canary.auditor@example.com" not in serialized
    assert report.scrub_audit.total_redactions >= 3


@pytest.mark.parametrize(
    ("ext", "encoder"),
    [
        (".zstd", lambda raw: zstd.ZstdCompressor().compress(raw)),
        (".gz", gzip.compress),
        (".lz4", lz4.frame.compress),
        (".snappy", snappy.compress),
        ("", lambda raw: raw),
    ],
)
def test_parser_supports_all_compression_codecs(
    tmp_path: Path, ext: str, encoder: Any
) -> None:
    events = _build_synthetic_skew_and_udf_events()
    raw_ndjson = _serialize_ndjson(events)
    log_path = tmp_path / f"app-unit-test-001{ext}"
    log_path.write_bytes(encoder(raw_ndjson))

    parse_res = SparkEventLogParser().parse_path(log_path, tmp_path / "parquet")
    assert parse_res.app_id == "app-unit-test-001"
    assert parse_res.task_count == 10
    assert parse_res.events_parsed == len(events)


def test_parser_skips_corrupt_ndjson_lines_and_non_dict_entries(
    tmp_path: Path,
) -> None:
    events = _build_synthetic_skew_and_udf_events()
    lines = [json.dumps(events[0]), "", "{not-valid-json", "[1, 2, 3]"]
    lines.extend(json.dumps(e) for e in events[1:])
    lines.append('{"Event": "SparkListenerTaskEnd", "truncated": ')
    log_path = tmp_path / "app-corrupt.log"
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    parse_res = SparkEventLogParser().parse_path(log_path, tmp_path / "parquet")
    assert parse_res.app_id == "app-unit-test-001"
    assert parse_res.task_count == 10
    assert parse_res.events_parsed == len(events)


def test_parser_reads_rolling_v2_event_log_directory(tmp_path: Path) -> None:
    events = _build_synthetic_skew_and_udf_events()
    v2_dir = tmp_path / "eventlog_v2_app-unit-test-001"
    v2_dir.mkdir()
    # Ignored metadata files per Spark rolling v2 spec.
    (v2_dir / "appstatus_app-unit-test-001").write_text("", encoding="utf-8")
    (v2_dir / ".hidden").write_text("corrupt", encoding="utf-8")

    mid = len(events) // 2
    (v2_dir / "events_1_app-unit-test-001.zstd").write_bytes(
        zstd.ZstdCompressor().compress(_serialize_ndjson(events[:mid]))
    )
    (v2_dir / "events_2_app-unit-test-001.gz").write_bytes(
        gzip.compress(_serialize_ndjson(events[mid:]))
    )

    parse_res = SparkEventLogParser().parse_path(v2_dir, tmp_path / "parquet")
    assert parse_res.app_id == "app-unit-test-001"
    assert parse_res.task_count == 10
    assert parse_res.events_parsed == len(events)


def test_parser_missing_source_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        SparkEventLogParser().parse_path(
            tmp_path / "nonexistent.zstd", tmp_path / "out"
        )


def test_parser_flattens_nested_spark_plan_info_and_joins_accumulators(
    tmp_path: Path,
) -> None:
    base_ts = 1_735_689_600_000
    events = [
        {"Event": "SparkListenerLogStart", "Spark Version": "3.5.5"},
        {
            "Event": "SparkListenerApplicationStart",
            "App Name": "nested-plan-test",
            "App ID": "app-nested-plan-01",
            "Timestamp": base_ts,
        },
        {
            "Event": (
                "org.apache.spark.sql.execution.ui."
                "SparkListenerSQLExecutionStart"
            ),
            "executionId": 7,
            "description": "nested plan",
            "physicalPlanDescription": "== Physical Plan ==\nSortMergeJoin",
            "sparkPlanInfo": {
                "nodeName": "SortMergeJoin",
                "simpleString": "SortMergeJoin [id#1], [id#2]",
                "metadata": {"owner": "audit.user@example.com"},
                "metrics": [
                    {
                        "name": "number of output rows",
                        "accumulatorId": 501,
                        "metricType": "sum",
                    }
                ],
                "children": [
                    {
                        "nodeName": "Sort",
                        "simpleString": "Sort [id#1 ASC]",
                        "metadata": {},
                        "metrics": [],
                        "children": [
                            {
                                "nodeName": "FileScan parquet",
                                "simpleString": "FileScan parquet orders",
                                "metadata": {"Location": "s3a://bucket/orders"},
                                "metrics": [
                                    {
                                        "name": "size of files read",
                                        "accumulatorId": 502,
                                        "metricType": "size",
                                    }
                                ],
                                "children": [],
                            }
                        ],
                    },
                    {
                        "nodeName": "BroadcastExchange",
                        "simpleString": "BroadcastExchange HashedRelation",
                        "metadata": {},
                        "metrics": [],
                        "children": [],
                    },
                ],
            },
            "time": base_ts + 50,
        },
        {
            "Event": "SparkListenerStageCompleted",
            "Stage Info": {
                "Stage ID": 0,
                "Stage Attempt ID": 0,
                "Stage Name": "join at nested.py:12",
                "Number of Tasks": 1,
                "Parent IDs": [],
                "Submission Time": base_ts + 60,
                "Completion Time": base_ts + 450,
                "RDD Info": [],
                "Accumulables": [
                    {
                        "ID": 501,
                        "Name": "number of output rows",
                        "Value": 42000,
                    },
                    {
                        "ID": 502,
                        "Name": "size of files read",
                        "Value": 16777216,
                    },
                ],
            },
        },
        {
            "Event": (
                "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionEnd"
            ),
            "executionId": 7,
            "time": base_ts + 500,
        },
        {
            "Event": "SparkListenerApplicationEnd",
            "Timestamp": base_ts + 600,
        },
    ]
    log_path = tmp_path / "nested.log"
    log_path.write_bytes(_serialize_ndjson(events))

    parse_res = SparkEventLogParser().parse_path(log_path, tmp_path / "parquet")
    nodes_tbl = pq.read_table(
        parse_res.parquet_dir / "sql_plans.parquet"
    ).to_pylist()
    final_nodes = [r for r in nodes_tbl if r["plan_phase"] == "final"]
    assert len(final_nodes) == 4
    by_name = {row["node_name"]: row for row in final_nodes}
    assert by_name["SortMergeJoin"]["node_id"] == 0
    assert by_name["SortMergeJoin"]["parent_node_id"] == -1
    assert by_name["SortMergeJoin"]["depth"] == 0
    assert by_name["Sort"]["parent_node_id"] == 0
    assert by_name["Sort"]["depth"] == 1
    assert by_name["FileScan parquet"]["parent_node_id"] == 1
    assert by_name["FileScan parquet"]["depth"] == 2
    assert by_name["BroadcastExchange"]["parent_node_id"] == 0
    assert by_name["BroadcastExchange"]["depth"] == 1
    assert (
        "audit.user@example.com"
        not in by_name["SortMergeJoin"]["metadata_json"]
    )
    smj_metrics = json.loads(by_name["SortMergeJoin"]["metrics_json"])
    assert smj_metrics[0]["value"] == 42000
    scan_metrics = json.loads(by_name["FileScan parquet"]["metrics_json"])
    assert scan_metrics[0]["value"] == 16777216


@pytest.mark.parametrize(
    ("reason", "exc_cls", "msg", "expected"),
    [
        ("FetchFailed", None, "shuffle fetch error", "SIG_FETCH_FAILED"),
        (
            "ExceptionFailure",
            "SparkException",
            "larger than 8GB",
            "SIG_BROADCAST_8GB",
        ),
        (
            "ExceptionFailure",
            "TimeoutException",
            "Broadcast futures timed out",
            "SIG_BROADCAST_TIMEOUT",
        ),
        (
            "ExceptionFailure",
            "OutOfMemoryError",
            "BroadcastExchange OutOfMemoryError",
            "SIG_DRIVER_OOM_BHJ",
        ),
        (
            "ExecutorLostFailure",
            None,
            "Container killed with exit code: 137",
            "SIG_OOM_EXIT_137",
        ),
        (
            "ExceptionFailure",
            "OutOfMemoryError",
            "GC overhead limit exceeded",
            "SIG_GC_OVERHEAD_OOM",
        ),
        (
            "ExceptionFailure",
            "OutOfMemoryError",
            "Java heap space",
            "SIG_HEAP_OOM",
        ),
        (
            "ExecutorLostFailure",
            None,
            "Executor heartbeat timed out",
            "SIG_EXECUTOR_LOST",
        ),
        (
            "ExceptionFailure",
            "KryoException",
            "Buffer overflow",
            "SIG_KRYO_BUFFER_OVERFLOW",
        ),
        (
            "ExceptionFailure",
            "PythonException",
            "Traceback in UDF",
            "SIG_PYTHON_UDF_ERROR",
        ),
        ("TaskKilled", None, "speculative kill", "SIG_TASKKILLED"),
    ],
)
def test_error_signature_normalization(
    reason: str, exc_cls: str | None, msg: str, expected: str
) -> None:
    assert _normalize_error_signature(reason, exc_cls, msg) == expected


@pytest.mark.parametrize(
    ("fixture_name", "expected_rules"),
    [
        ("skew_join.zstd", {"DR-01"}),
        ("spill_gc.zstd", {"DR-02", "DR-08"}),
        ("missed_broadcast.zstd", {"DR-03", "DR-06"}),
        ("small_files_tiny_shuffle.gz", {"DR-04", "DR-10"}),
        ("fetch_wait_saturation.gz", {"DR-03", "DR-05"}),
        ("broadcast_oom_driver.zstd", {"DR-07", "DR-14"}),
        ("fetch_failed_executor_loss.zstd", {"DR-09", "DR-11"}),
        ("python_udf.zstd", {"DR-12"}),
        ("cache_pressure.zstd", {"DR-02", "DR-13"}),
        ("incomplete_truncated.zstd", {"DR-01"}),
        ("adversarial_plan_injection.zstd", {"DR-01"}),
        ("deprecated_conflict_trap.zstd", {"DR-01"}),
    ],
)
def test_all_14_duckdb_rules_fire_positively_on_real_fixtures(
    fixture_name: str, expected_rules: set[str], tmp_path: Path
) -> None:
    report = _analyze_fixture(fixture_name, tmp_path)
    fired = {f.rule_id for f in report.findings}
    assert expected_rules <= fired, (
        f"{fixture_name}: expected {expected_rules}, got {fired}"
    )


@pytest.mark.parametrize(
    "fixture_name",
    ["healthy_clean.zstd", "boundary_near_threshold.gz"],
)
def test_duckdb_rules_do_not_overfire_on_healthy_and_boundary_fixtures(
    fixture_name: str, tmp_path: Path
) -> None:
    report = _analyze_fixture(fixture_name, tmp_path)
    assert report.findings == [], (
        f"{fixture_name} over-fired: {[f.rule_id for f in report.findings]}"
    )
    assert report.application.log_complete is True


def test_incomplete_truncated_fixture_sets_log_complete_false(
    tmp_path: Path,
) -> None:
    report = _analyze_fixture("incomplete_truncated.zstd", tmp_path)
    assert report.application.log_complete is False
    assert any(f.rule_id == "DR-01" for f in report.findings)


def test_all_14_rule_ids_covered_across_positive_fixtures(
    tmp_path: Path,
) -> None:
    fixtures = [
        "skew_join.zstd",
        "spill_gc.zstd",
        "missed_broadcast.zstd",
        "small_files_tiny_shuffle.gz",
        "fetch_wait_saturation.gz",
        "broadcast_oom_driver.zstd",
        "fetch_failed_executor_loss.zstd",
        "python_udf.zstd",
        "cache_pressure.zstd",
    ]
    all_fired: set[str] = set()
    for name in fixtures:
        rep = _analyze_fixture(name, tmp_path)
        all_fired.update(f.rule_id for f in rep.findings)
    expected_all = {f"DR-{idx:02d}" for idx in range(1, 15)}
    assert expected_all == all_fired
