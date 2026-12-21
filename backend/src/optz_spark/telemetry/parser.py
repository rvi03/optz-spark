"""Streaming Apache Spark 3.5 JsonProtocol parser writing normalized Parquet."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import lz4.frame
import pyarrow as pa
import pyarrow.parquet as pq
import snappy
import zstandard as zstd

from optz_spark.contracts import ScrubAudit
from optz_spark.logging_utils import get_logger
from optz_spark.storage import S3Store
from optz_spark.telemetry.schemas import TABLE_SCHEMAS
from optz_spark.telemetry.scrubber import TelemetryScrubber

logger = get_logger(__name__)

_NS_PER_MS = 1_000_000.0
_TASK_FLUSH_BATCH_SIZE = 10_000
_RDD_BLOCK_RE = re.compile(r"^rdd_(\d+)_\d+$")
_OOM_LOST_RE = re.compile(
    r"exit code[: ]*137|oomkilled|container killed|exceeding .*memory limits|"
    r"outofmemory|heartbeat|lost executor|rpc client disassociated",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParseResult:
    """Result metadata returned after parsing an event log into Parquet."""

    app_id: str
    parquet_dir: Path
    s3_parquet_prefix: str | None
    events_parsed: int
    task_count: int
    scrub_audit: ScrubAudit


def _normalize_error_signature(
    reason_type: str, exception_class: str | None, message: str
) -> str:
    """Map raw failure metadata into a canonical Spark 3.5 error signature."""
    lower_msg = f"{exception_class or ''} {message}".lower()
    if reason_type == "FetchFailed" or "fetchfailed" in lower_msg:
        return "SIG_FETCH_FAILED"
    if "larger than 8gb" in lower_msg or "512m" in lower_msg:
        return "SIG_BROADCAST_8GB"
    if "broadcast" in lower_msg and (
        "timeout" in lower_msg or "futures timed out" in lower_msg
    ):
        return "SIG_BROADCAST_TIMEOUT"
    if (
        "broadcastexchange" in lower_msg or "hashedrelation" in lower_msg
    ) and "outofmemory" in lower_msg:
        return "SIG_DRIVER_OOM_BHJ"
    if (
        "exit code 137" in lower_msg
        or "exit code: 137" in lower_msg
        or "oomkilled" in lower_msg
        or "exceeding memory limits" in lower_msg
    ):
        return "SIG_OOM_EXIT_137"
    if "gc overhead limit exceeded" in lower_msg:
        return "SIG_GC_OVERHEAD_OOM"
    if "java heap space" in lower_msg or "outofmemoryerror" in lower_msg:
        return "SIG_HEAP_OOM"
    if "heartbeat" in lower_msg or "executorlostfailure" in lower_msg:
        return "SIG_EXECUTOR_LOST"
    if "kryoexception" in lower_msg:
        return "SIG_KRYO_BUFFER_OVERFLOW"
    if "picklingerror" in lower_msg or "pythonexception" in lower_msg:
        return "SIG_PYTHON_UDF_ERROR"
    return f"SIG_{reason_type.upper()}"


def _parse_int(val: Any, default: int = 0) -> int:
    """Safely coerce a JSON scalar to int."""
    if val is None or isinstance(val, bool):
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _parse_opt_int(val: Any) -> int | None:
    """Safely coerce a JSON scalar to optional int."""
    if val is None or isinstance(val, bool) or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _parse_float(val: Any, default: float = 0.0) -> float:
    """Safely coerce a JSON scalar to float."""
    if val is None or isinstance(val, bool):
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _iter_kv_pairs(section_data: Any) -> Iterator[tuple[str, str]]:
    """Yield (key, value) pairs from Spark EnvironmentUpdate dict or pairs."""
    if isinstance(section_data, dict):
        for k, v in section_data.items():
            yield (str(k), str(v))
    elif isinstance(section_data, list):
        for item in section_data:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                yield (str(item[0]), str(item[1]))


def _open_event_stream(path: Path) -> io.BufferedIOBase:
    """Open a potentially compressed Spark event-log file as a byte stream."""
    name = path.name.lower()
    raw_file = path.open("rb")
    if name.endswith(".zstd") or name.endswith(".zst"):
        dctx = zstd.ZstdDecompressor()
        reader = dctx.stream_reader(raw_file, read_across_frames=True)
        return io.BufferedReader(cast(Any, reader))
    if name.endswith(".gz") or name.endswith(".gzip"):
        return io.BufferedReader(
            cast(Any, gzip.GzipFile(fileobj=raw_file, mode="rb"))
        )
    if name.endswith(".lz4"):
        return io.BufferedReader(
            cast(Any, lz4.frame.LZ4FrameFile(raw_file, mode="rb"))
        )
    if name.endswith(".snappy"):
        compressed = raw_file.read()
        raw_file.close()
        return io.BytesIO(snappy.uncompress(compressed))
    return raw_file


def _resolve_input_files(source: Path) -> list[Path]:
    """Resolve a single event log file or rolling v2 directory into files."""
    if source.is_file():
        return [source]
    if not source.is_dir():
        raise FileNotFoundError(f"Event log path not found: {source}")

    candidates: list[Path] = []
    for item in sorted(source.iterdir()):
        if not item.is_file():
            continue
        if item.name.startswith("appstatus_") or item.name.startswith("."):
            continue
        candidates.append(item)
    return candidates


def _iter_ndjson_events(files: list[Path]) -> Iterator[dict[str, Any]]:
    """Stream parsed JSON objects line-by-line across event-log files."""
    for file_path in files:
        stream = _open_event_stream(file_path)
        try:
            for raw_line in stream:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    parsed = json.loads(line)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    logger.warning(
                        "event_log_corrupt_line_skipped",
                        file=str(file_path),
                    )
                    continue
                if isinstance(parsed, dict) and "Event" in parsed:
                    yield parsed
        finally:
            stream.close()


def _flatten_spark_plan(
    app_id: str,
    execution_id: int,
    plan_phase: str,
    root: dict[str, Any],
    accum_values: dict[int, int | float | str],
    scrubber: TelemetryScrubber,
) -> list[dict[str, Any]]:
    """Flatten a recursive SparkPlanInfo tree in deterministic pre-order."""
    rows: list[dict[str, Any]] = []
    next_id = 0

    def _visit(node: dict[str, Any], parent_id: int, depth: int) -> None:
        nonlocal next_id
        current_id = next_id
        next_id += 1

        raw_metrics = node.get("metrics") or []
        enriched_metrics: list[dict[str, Any]] = []
        for metric in raw_metrics:
            if not isinstance(metric, dict):
                continue
            acc_id = _parse_opt_int(metric.get("accumulatorId"))
            entry = dict(metric)
            if acc_id is not None and acc_id in accum_values:
                entry["value"] = accum_values[acc_id]
            enriched_metrics.append(entry)

        raw_metadata = node.get("metadata") or {}
        scrubbed_meta: dict[str, str] = {}
        if isinstance(raw_metadata, dict):
            for mk, mv in raw_metadata.items():
                scrubbed_meta[str(mk)] = scrubber.scrub_text(str(mv))

        rows.append(
            {
                "app_id": app_id,
                "execution_id": execution_id,
                "plan_phase": plan_phase,
                "node_id": current_id,
                "parent_node_id": parent_id,
                "depth": depth,
                "node_name": str(node.get("nodeName", "")),
                "simple_string": scrubber.scrub_text(
                    str(node.get("simpleString", ""))
                ),
                "metadata_json": json.dumps(
                    scrubbed_meta, separators=(",", ":")
                ),
                "metrics_json": json.dumps(
                    enriched_metrics, separators=(",", ":")
                ),
            }
        )

        for child in node.get("children") or []:
            if isinstance(child, dict):
                _visit(child, current_id, depth + 1)

    _visit(root, -1, 0)
    return rows


def _write_table_parquet(
    out_path: Path, schema: pa.Schema, rows: list[dict[str, Any]]
) -> None:
    """Write rows into a single zstd-compressed Parquet file using schema."""
    if rows:
        columns = {
            field.name: [row.get(field.name) for row in rows]
            for field in schema
        }
        table = pa.table(columns, schema=schema)
    else:
        empty_cols = [pa.array([], type=field.type) for field in schema]
        table = pa.Table.from_arrays(empty_cols, schema=schema)
    pq.write_table(table, out_path, compression="zstd")


class SparkEventLogParser:
    """Streaming parser converting Spark 3.5 JsonProtocol logs into Parquet."""

    def __init__(self, scrubber: TelemetryScrubber | None = None) -> None:
        """Initialize the parser with an optional custom Presidio scrubber.

        Args:
            scrubber: TelemetryScrubber instance for PII and secret redaction.
        """
        self._scrubber = scrubber or TelemetryScrubber()

    def parse_path(
        self,
        source_path: Path,
        output_root: Path,
        s3_store: S3Store | None = None,
        s3_bucket: str | None = None,
        s3_prefix_root: str = "parquet",
    ) -> ParseResult:
        """Parse a local Spark 3.5 event log (file or v2 dir) into Parquet.

        Args:
            source_path: Path to an event-log file or rolling v2 directory.
            output_root: Local directory where ``app_id=<id>/`` will be written.
            s3_store: Optional S3Store to upload generated Parquet files.
            s3_bucket: Target S3 bucket when uploading Parquet tables.
            s3_prefix_root: Prefix inside S3 bucket before ``app_id=<id>``.

        Returns:
            ParseResult containing app ID, output paths, and scrubbing stats.
        """
        files = _resolve_input_files(source_path)
        fallback_app_id = (
            "app-" + hashlib.sha256(source_path.name.encode()).hexdigest()[:12]
        )
        return self._parse_events(
            events=_iter_ndjson_events(files),
            fallback_app_id=fallback_app_id,
            output_root=output_root,
            s3_store=s3_store,
            s3_bucket=s3_bucket,
            s3_prefix_root=s3_prefix_root,
        )

    def parse_s3_key(
        self,
        s3_store: S3Store,
        logs_bucket: str,
        key: str,
        work_dir: Path,
        output_root: Path,
        parquet_bucket: str | None = None,
    ) -> ParseResult:
        """Download or stream an S3 event log key and parse into Parquet.

        Args:
            s3_store: Configured S3Store client.
            logs_bucket: Bucket holding raw Spark event logs.
            key: Object key or rolling event-log directory prefix.
            work_dir: Local scratch directory for streaming download.
            output_root: Local root directory for normalized Parquet tables.
            parquet_bucket: Optional bucket to upload normalized Parquet files.

        Returns:
            ParseResult containing app ID, local/S3 paths, and scrub audit.
        """
        work_dir.mkdir(parents=True, exist_ok=True)
        matched_keys = s3_store.list_keys(logs_bucket, prefix=key)
        if not matched_keys:
            raise FileNotFoundError(
                f"No event logs found at s3://{logs_bucket}/{key}"
            )

        local_files: list[Path] = []
        for obj_key in matched_keys:
            base = Path(obj_key).name
            if not base or base.startswith("appstatus_"):
                continue
            target = work_dir / base
            with target.open("wb") as fh:
                for chunk in s3_store.iter_object_chunks(logs_bucket, obj_key):
                    fh.write(chunk)
            local_files.append(target)

        fallback_app_id = "app-" + hashlib.sha256(key.encode()).hexdigest()[:12]
        return self._parse_events(
            events=_iter_ndjson_events(local_files),
            fallback_app_id=fallback_app_id,
            output_root=output_root,
            s3_store=s3_store if parquet_bucket else None,
            s3_bucket=parquet_bucket,
        )

    def _parse_events(
        self,
        events: Iterator[dict[str, Any]],
        fallback_app_id: str,
        output_root: Path,
        s3_store: S3Store | None = None,
        s3_bucket: str | None = None,
        s3_prefix_root: str = "parquet",
    ) -> ParseResult:
        """Core streaming state machine transforming events into Parquet."""
        scrubber = self._scrubber
        app_id = fallback_app_id
        app_meta: dict[str, Any] = {
            "app_id": app_id,
            "app_name": "",
            "app_attempt_id": None,
            "spark_user": "",
            "spark_version": "3.5.5",
            "java_version": "",
            "start_time_ms": 0,
            "end_time_ms": None,
            "duration_ms": 0.0,
            "exit_code": None,
            "master_url": "",
            "total_executor_cores": 0,
            "peak_executors": 0,
            "log_complete": False,
        }

        configs_rows: list[dict[str, Any]] = []
        executors_map: dict[str, dict[str, Any]] = {}
        active_executors: set[str] = set()
        peak_executors = 0
        peak_cores = 0
        active_cores = 0

        jobs_map: dict[int, dict[str, Any]] = {}
        stage_to_job: dict[int, int] = {}
        stages_map: dict[tuple[int, int], dict[str, Any]] = {}
        sql_execs_map: dict[int, dict[str, Any]] = {}
        sql_initial_trees: dict[int, dict[str, Any]] = {}
        sql_final_trees: dict[int, dict[str, Any]] = {}
        accum_values: dict[int, int | float | str] = {}
        failures_rows: list[dict[str, Any]] = []
        storage_map: dict[tuple[int, str], dict[str, Any]] = {}
        unpersisted_rdds: set[int] = set()

        task_buffer: list[dict[str, Any]] = []
        task_count = 0
        events_parsed = 0
        staging_dir = output_root / f"_staging_{fallback_app_id}"
        staging_dir.mkdir(parents=True, exist_ok=True)
        tasks_tmp_path = staging_dir / "tasks.parquet"
        tasks_writer = pq.ParquetWriter(
            tasks_tmp_path, TABLE_SCHEMAS["tasks"], compression="zstd"
        )

        def _flush_tasks() -> None:
            if not task_buffer:
                return
            schema = TABLE_SCHEMAS["tasks"]
            columns = {
                field.name: [row.get(field.name) for row in task_buffer]
                for field in schema
            }
            tasks_writer.write_table(pa.table(columns, schema=schema))
            task_buffer.clear()

        def _record_accumulables(accum_list: Any) -> None:
            if not isinstance(accum_list, list):
                return
            for item in accum_list:
                if not isinstance(item, dict):
                    continue
                acc_id = _parse_opt_int(item.get("ID"))
                if acc_id is None:
                    continue
                val = item.get("Value")
                if val is not None:
                    accum_values[acc_id] = val

        def _upsert_storage_block(
            rdd_id: int,
            executor_id: str,
            storage_level: dict[str, Any],
            mem_size: int,
            disk_size: int,
        ) -> None:
            key = (rdd_id, executor_id)
            rec = storage_map.get(key)
            if rec is None:
                rec = {
                    "app_id": app_id,
                    "rdd_id": rdd_id,
                    "executor_id": executor_id,
                    "use_disk": bool(storage_level.get("Use Disk", False)),
                    "use_memory": bool(storage_level.get("Use Memory", False)),
                    "use_off_heap": bool(
                        storage_level.get("Use Off Heap", False)
                    ),
                    "deserialized": bool(
                        storage_level.get("Deserialized", False)
                    ),
                    "replication": _parse_int(
                        storage_level.get("Replication"), 1
                    ),
                    "peak_memory_bytes": max(mem_size, 0),
                    "peak_disk_bytes": max(disk_size, 0),
                    "was_unpersisted": False,
                }
                storage_map[key] = rec
            else:
                rec["peak_memory_bytes"] = max(
                    int(rec["peak_memory_bytes"]), max(mem_size, 0)
                )
                rec["peak_disk_bytes"] = max(
                    int(rec["peak_disk_bytes"]), max(disk_size, 0)
                )

        try:
            for event in events:
                events_parsed += 1
                etype = str(event.get("Event", ""))

                if etype == "SparkListenerLogStart":
                    ver = event.get("Spark Version")
                    if ver:
                        app_meta["spark_version"] = str(ver)

                elif etype == "SparkListenerApplicationStart":
                    raw_app_id = event.get("App ID")
                    if raw_app_id:
                        app_id = str(raw_app_id)
                        app_meta["app_id"] = app_id
                    app_meta["app_name"] = scrubber.scrub_text(
                        str(event.get("App Name", ""))
                    )
                    attempt = event.get("App Attempt ID")
                    app_meta["app_attempt_id"] = (
                        str(attempt) if attempt is not None else None
                    )
                    app_meta["spark_user"] = scrubber.scrub_text(
                        str(event.get("User", ""))
                    )
                    app_meta["start_time_ms"] = _parse_int(
                        event.get("Timestamp")
                    )

                elif etype == "SparkListenerApplicationEnd":
                    end_ts = _parse_int(event.get("Timestamp"))
                    app_meta["end_time_ms"] = end_ts
                    app_meta["duration_ms"] = float(
                        max(end_ts - int(app_meta["start_time_ms"]), 0)
                    )
                    app_meta["exit_code"] = _parse_opt_int(
                        event.get("ExitCode")
                    )
                    app_meta["log_complete"] = True

                elif etype == "SparkListenerEnvironmentUpdate":
                    section_map = {
                        "Spark Properties": "spark_properties",
                        "Hadoop Properties": "hadoop_properties",
                        "JVM Information": "jvm_info",
                        "System Properties": "system_properties",
                        "Metrics Properties": "metrics_properties",
                    }
                    for raw_sec, norm_sec in section_map.items():
                        for k, v in _iter_kv_pairs(event.get(raw_sec)):
                            clean_val, is_red = scrubber.scrub_config(k, v)
                            configs_rows.append(
                                {
                                    "app_id": app_id,
                                    "source_section": norm_sec,
                                    "execution_id": None,
                                    "config_key": k,
                                    "config_value": clean_val,
                                    "is_redacted": is_red,
                                }
                            )
                            if (
                                norm_sec == "spark_properties"
                                and k == "spark.master"
                            ):
                                app_meta["master_url"] = clean_val
                            elif norm_sec == "jvm_info" and k == "Java Version":
                                app_meta["java_version"] = clean_val

                elif etype == "SparkListenerExecutorAdded":
                    exec_id = str(event.get("Executor ID", ""))
                    info = event.get("Executor Info") or {}
                    cores = _parse_int(info.get("Total Cores"))
                    added_ts = _parse_int(event.get("Timestamp"))
                    executors_map[exec_id] = {
                        "app_id": app_id,
                        "executor_id": exec_id,
                        "host": scrubber.scrub_text(str(info.get("Host", ""))),
                        "total_cores": cores,
                        "added_time_ms": added_ts,
                        "removed_time_ms": None,
                        "active_duration_ms": 0.0,
                        "removed_reason": None,
                        "is_oom_or_lost": False,
                        "resource_profile_id": _parse_int(
                            info.get("Resource Profile Id")
                        ),
                    }
                    if exec_id != "driver":
                        active_executors.add(exec_id)
                        active_cores += cores
                        peak_executors = max(
                            peak_executors, len(active_executors)
                        )
                        peak_cores = max(peak_cores, active_cores)

                elif etype == "SparkListenerExecutorRemoved":
                    exec_id = str(event.get("Executor ID", ""))
                    rem_ts = _parse_int(event.get("Timestamp"))
                    reason = scrubber.scrub_text(
                        str(event.get("Removed Reason", ""))
                    )
                    is_lost = bool(_OOM_LOST_RE.search(reason))
                    if exec_id in executors_map:
                        rec = executors_map[exec_id]
                        rec["removed_time_ms"] = rem_ts
                        rec["removed_reason"] = reason
                        rec["is_oom_or_lost"] = is_lost
                        if exec_id in active_executors:
                            active_executors.discard(exec_id)
                            active_cores = max(
                                active_cores - int(rec["total_cores"]), 0
                            )
                    if is_lost:
                        failures_rows.append(
                            {
                                "app_id": app_id,
                                "event_time_ms": rem_ts,
                                "source_event": "ExecutorRemoved",
                                "job_id": None,
                                "stage_id": None,
                                "stage_attempt_id": None,
                                "task_id": None,
                                "execution_id": None,
                                "executor_id": exec_id,
                                "reason_type": "ExecutorRemoved",
                                "exception_class": None,
                                "error_signature": _normalize_error_signature(
                                    "ExecutorRemoved", None, reason
                                ),
                                "message": reason[:2048],
                                "failed_bm_executor_id": None,
                                "shuffle_id": None,
                            }
                        )

                elif etype == "SparkListenerJobStart":
                    job_id = _parse_int(event.get("Job ID"))
                    props = event.get("Properties") or {}
                    sql_exec_id = _parse_opt_int(
                        props.get("spark.sql.execution.id")
                    )
                    stage_ids = [
                        _parse_int(sid)
                        for sid in (event.get("Stage IDs") or [])
                    ]
                    for sid in stage_ids:
                        stage_to_job[sid] = job_id
                    jobs_map[job_id] = {
                        "app_id": app_id,
                        "job_id": job_id,
                        "sql_execution_id": sql_exec_id,
                        "submission_time_ms": _parse_int(
                            event.get("Submission Time")
                        ),
                        "completion_time_ms": None,
                        "duration_ms": 0.0,
                        "stage_ids_json": json.dumps(
                            stage_ids, separators=(",", ":")
                        ),
                        "num_stages": len(stage_ids),
                        "job_result": "Incomplete",
                        "failure_message": None,
                    }

                elif etype == "SparkListenerJobEnd":
                    job_id = _parse_int(event.get("Job ID"))
                    comp_ts = _parse_int(event.get("Completion Time"))
                    res_obj = event.get("Job Result") or {}
                    result_str = str(res_obj.get("Result", "JobSucceeded"))
                    exc_obj = res_obj.get("Exception") or {}
                    fail_msg: str | None = None
                    if result_str == "JobFailed":
                        fail_msg = scrubber.scrub_text(
                            str(exc_obj.get("Message", ""))
                        )[:2048]
                        failures_rows.append(
                            {
                                "app_id": app_id,
                                "event_time_ms": comp_ts,
                                "source_event": "JobEnd",
                                "job_id": job_id,
                                "stage_id": None,
                                "stage_attempt_id": None,
                                "task_id": None,
                                "execution_id": jobs_map.get(job_id, {}).get(
                                    "sql_execution_id"
                                ),
                                "executor_id": None,
                                "reason_type": "JobFailed",
                                "exception_class": None,
                                "error_signature": _normalize_error_signature(
                                    "JobFailed", None, fail_msg
                                ),
                                "message": fail_msg,
                                "failed_bm_executor_id": None,
                                "shuffle_id": None,
                            }
                        )
                    if job_id in jobs_map:
                        job = jobs_map[job_id]
                        job["completion_time_ms"] = comp_ts
                        job["duration_ms"] = float(
                            max(comp_ts - int(job["submission_time_ms"]), 0)
                        )
                        job["job_result"] = result_str
                        job["failure_message"] = fail_msg

                elif etype in (
                    "SparkListenerStageSubmitted",
                    "SparkListenerStageCompleted",
                ):
                    sinfo = event.get("Stage Info") or {}
                    stage_id = _parse_int(sinfo.get("Stage ID"))
                    attempt_id = _parse_int(sinfo.get("Stage Attempt ID"))
                    props = event.get("Properties") or {}
                    sql_exec_id = _parse_opt_int(
                        props.get("spark.sql.execution.id")
                    )
                    rdd_infos = sinfo.get("RDD Info") or []
                    cached_count = 0
                    rdd_mem = 0
                    rdd_disk = 0
                    storage_levels: list[str] = []
                    for rinfo in rdd_infos:
                        if not isinstance(rinfo, dict):
                            continue
                        n_cached = _parse_int(
                            rinfo.get("Number of Cached Partitions")
                        )
                        mem_b = _parse_int(rinfo.get("Memory Size"))
                        disk_b = _parse_int(rinfo.get("Disk Size"))
                        slevel = rinfo.get("Storage Level") or {}
                        if n_cached > 0 or mem_b > 0 or disk_b > 0:
                            cached_count += 1
                            rdd_mem += mem_b
                            rdd_disk += disk_b
                            lvl_desc = json.dumps(slevel, separators=(",", ":"))
                            if lvl_desc not in storage_levels:
                                storage_levels.append(lvl_desc)
                            rdd_id = _parse_int(rinfo.get("RDD ID"), -1)
                            if rdd_id >= 0:
                                _upsert_storage_block(
                                    rdd_id, "stage_agg", slevel, mem_b, disk_b
                                )

                    key = (stage_id, attempt_id)
                    existing = stages_map.get(key)
                    sub_ts = _parse_int(sinfo.get("Submission Time"))
                    comp_ts_opt = _parse_opt_int(sinfo.get("Completion Time"))
                    fail_reason_raw = sinfo.get("Failure Reason")
                    fail_reason = (
                        scrubber.scrub_text(str(fail_reason_raw))[:2048]
                        if fail_reason_raw
                        else None
                    )
                    accums = sinfo.get("Accumulables") or []
                    _record_accumulables(accums)
                    internal_accums = [
                        a
                        for a in accums
                        if isinstance(a, dict) and a.get("Internal", False)
                    ]

                    if existing is None:
                        existing = {
                            "app_id": app_id,
                            "stage_id": stage_id,
                            "stage_attempt_id": attempt_id,
                            "job_id": stage_to_job.get(stage_id),
                            "sql_execution_id": sql_exec_id,
                            "stage_name": scrubber.scrub_text(
                                str(sinfo.get("Stage Name", ""))
                            ),
                            "num_tasks": _parse_int(
                                sinfo.get("Number of Tasks")
                            ),
                            "parent_stage_ids_json": json.dumps(
                                sinfo.get("Parent IDs") or [],
                                separators=(",", ":"),
                            ),
                            "submission_time_ms": sub_ts,
                            "completion_time_ms": comp_ts_opt,
                            "duration_ms": 0.0,
                            "status": "INCOMPLETE",
                            "failure_reason": fail_reason,
                            "rdd_cached_count": cached_count,
                            "rdd_memory_bytes": rdd_mem,
                            "rdd_disk_bytes": rdd_disk,
                            "storage_levels_json": json.dumps(
                                storage_levels, separators=(",", ":")
                            ),
                            "accumulables_json": json.dumps(
                                internal_accums, separators=(",", ":")
                            ),
                        }
                        stages_map[key] = existing
                    else:
                        if sql_exec_id is not None:
                            existing["sql_execution_id"] = sql_exec_id
                        if existing["job_id"] is None:
                            existing["job_id"] = stage_to_job.get(stage_id)
                        if sub_ts > 0 and existing["submission_time_ms"] == 0:
                            existing["submission_time_ms"] = sub_ts
                        if comp_ts_opt is not None:
                            existing["completion_time_ms"] = comp_ts_opt
                        if cached_count > 0:
                            existing["rdd_cached_count"] = max(
                                int(existing["rdd_cached_count"]), cached_count
                            )
                            existing["rdd_memory_bytes"] = max(
                                int(existing["rdd_memory_bytes"]), rdd_mem
                            )
                            existing["rdd_disk_bytes"] = max(
                                int(existing["rdd_disk_bytes"]), rdd_disk
                            )
                            existing["storage_levels_json"] = json.dumps(
                                storage_levels, separators=(",", ":")
                            )
                        if internal_accums:
                            existing["accumulables_json"] = json.dumps(
                                internal_accums, separators=(",", ":")
                            )

                    if etype == "SparkListenerStageCompleted":
                        if comp_ts_opt is not None:
                            existing["duration_ms"] = float(
                                max(
                                    comp_ts_opt
                                    - int(existing["submission_time_ms"]),
                                    0,
                                )
                            )
                        if fail_reason:
                            existing["status"] = "FAILED"
                            existing["failure_reason"] = fail_reason
                            failures_rows.append(
                                {
                                    "app_id": app_id,
                                    "event_time_ms": comp_ts_opt or sub_ts,
                                    "source_event": "StageCompleted",
                                    "job_id": existing["job_id"],
                                    "stage_id": stage_id,
                                    "stage_attempt_id": attempt_id,
                                    "task_id": None,
                                    "execution_id": existing[
                                        "sql_execution_id"
                                    ],
                                    "executor_id": None,
                                    "reason_type": "StageFailed",
                                    "exception_class": None,
                                    "error_signature": (
                                        _normalize_error_signature(
                                            "StageFailed", None, fail_reason
                                        )
                                    ),
                                    "message": fail_reason,
                                    "failed_bm_executor_id": None,
                                    "shuffle_id": None,
                                }
                            )
                        else:
                            existing["status"] = "COMPLETED"

                elif etype == "SparkListenerTaskEnd":
                    stage_id = _parse_int(event.get("Stage ID"))
                    attempt_id = _parse_int(event.get("Stage Attempt ID"))
                    tinfo = event.get("Task Info") or {}
                    tmetrics = event.get("Task Metrics") or {}
                    end_reason_obj = event.get("Task End Reason") or {}
                    end_reason = str(end_reason_obj.get("Reason", "Success"))

                    _record_accumulables(tinfo.get("Accumulables"))

                    launch_ts = _parse_int(tinfo.get("Launch Time"))
                    finish_ts = _parse_int(tinfo.get("Finish Time"))
                    duration_ms = float(max(finish_ts - launch_ts, 0))
                    getting_res_ts = _parse_int(
                        tinfo.get("Getting Result Time")
                    )
                    getting_result_ms = (
                        float(max(finish_ts - getting_res_ts, 0))
                        if getting_res_ts > 0
                        else 0.0
                    )

                    exec_run_ms = _parse_float(
                        tmetrics.get("Executor Run Time")
                    )
                    exec_cpu_ms = (
                        _parse_float(tmetrics.get("Executor CPU Time"))
                        / _NS_PER_MS
                    )
                    deser_ms = _parse_float(
                        tmetrics.get("Executor Deserialize Time")
                    )
                    deser_cpu_ms = (
                        _parse_float(
                            tmetrics.get("Executor Deserialize CPU Time")
                        )
                        / _NS_PER_MS
                    )
                    gc_ms = _parse_float(tmetrics.get("JVM GC Time"))
                    res_ser_ms = _parse_float(
                        tmetrics.get("Result Serialization Time")
                    )
                    scheduler_delay_ms = max(
                        duration_ms
                        - exec_run_ms
                        - deser_ms
                        - res_ser_ms
                        - getting_result_ms,
                        0.0,
                    )

                    in_m = tmetrics.get("Input Metrics") or {}
                    out_m = tmetrics.get("Output Metrics") or {}
                    sw_m = tmetrics.get("Shuffle Write Metrics") or {}
                    sr_m = tmetrics.get("Shuffle Read Metrics") or {}
                    push_m = sr_m.get("Shuffle Push Read Metrics") or {}

                    remote_bytes = _parse_int(sr_m.get("Remote Bytes Read"))
                    local_bytes = _parse_int(sr_m.get("Local Bytes Read"))
                    merged_blocks = _parse_int(
                        push_m.get("Remote Merged Blocks Fetched")
                    ) + _parse_int(push_m.get("Local Merged Blocks Fetched"))

                    exec_id = str(tinfo.get("Executor ID", ""))
                    for upd_block in tmetrics.get("Updated Blocks") or []:
                        if not isinstance(upd_block, dict):
                            continue
                        bid = str(upd_block.get("Block ID", ""))
                        match = _RDD_BLOCK_RE.match(bid)
                        if match:
                            status = upd_block.get("Status") or {}
                            _upsert_storage_block(
                                int(match.group(1)),
                                exec_id,
                                status.get("Storage Level") or {},
                                _parse_int(status.get("Memory Size")),
                                _parse_int(status.get("Disk Size")),
                            )

                    task_id = _parse_int(tinfo.get("Task ID"))
                    task_buffer.append(
                        {
                            "app_id": app_id,
                            "stage_id": stage_id,
                            "stage_attempt_id": attempt_id,
                            "task_id": task_id,
                            "task_index": _parse_int(tinfo.get("Index")),
                            "task_attempt": _parse_int(tinfo.get("Attempt")),
                            "partition_id": _parse_int(
                                tinfo.get("Partition ID")
                            ),
                            "executor_id": exec_id,
                            "host": scrubber.scrub_text(
                                str(tinfo.get("Host", ""))
                            ),
                            "locality": str(tinfo.get("Locality", "")),
                            "speculative": bool(
                                tinfo.get("Speculative", False)
                            ),
                            "failed": bool(tinfo.get("Failed", False)),
                            "killed": bool(tinfo.get("Killed", False)),
                            "end_reason": end_reason,
                            "launch_time_ms": launch_ts,
                            "finish_time_ms": finish_ts,
                            "duration_ms": duration_ms,
                            "executor_run_time_ms": exec_run_ms,
                            "executor_cpu_time_ms": exec_cpu_ms,
                            "executor_deserialize_time_ms": deser_ms,
                            "executor_deserialize_cpu_time_ms": deser_cpu_ms,
                            "jvm_gc_time_ms": gc_ms,
                            "result_serialization_time_ms": res_ser_ms,
                            "getting_result_ms": getting_result_ms,
                            "scheduler_delay_ms": scheduler_delay_ms,
                            "peak_execution_memory_bytes": _parse_int(
                                tmetrics.get("Peak Execution Memory")
                            ),
                            "result_size_bytes": _parse_int(
                                tmetrics.get("Result Size")
                            ),
                            "memory_bytes_spilled": _parse_int(
                                tmetrics.get("Memory Bytes Spilled")
                            ),
                            "disk_bytes_spilled": _parse_int(
                                tmetrics.get("Disk Bytes Spilled")
                            ),
                            "input_bytes": _parse_int(in_m.get("Bytes Read")),
                            "input_records": _parse_int(
                                in_m.get("Records Read")
                            ),
                            "output_bytes": _parse_int(
                                out_m.get("Bytes Written")
                            ),
                            "output_records": _parse_int(
                                out_m.get("Records Written")
                            ),
                            "shuffle_bytes_written": _parse_int(
                                sw_m.get("Shuffle Bytes Written")
                            ),
                            "shuffle_write_time_ms": (
                                _parse_float(sw_m.get("Shuffle Write Time"))
                                / _NS_PER_MS
                            ),
                            "shuffle_records_written": _parse_int(
                                sw_m.get("Shuffle Records Written")
                            ),
                            "remote_blocks_fetched": _parse_int(
                                sr_m.get("Remote Blocks Fetched")
                            ),
                            "local_blocks_fetched": _parse_int(
                                sr_m.get("Local Blocks Fetched")
                            ),
                            "remote_bytes_read": remote_bytes,
                            "remote_bytes_read_to_disk": _parse_int(
                                sr_m.get("Remote Bytes Read To Disk")
                            ),
                            "local_bytes_read": local_bytes,
                            "total_shuffle_read_bytes": (
                                remote_bytes + local_bytes
                            ),
                            "shuffle_records_read": _parse_int(
                                sr_m.get("Total Records Read")
                            ),
                            "fetch_wait_time_ms": _parse_float(
                                sr_m.get("Fetch Wait Time")
                            ),
                            "remote_reqs_duration_ms": _parse_float(
                                sr_m.get("Remote Reqs Duration")
                            ),
                            "merged_blocks_fetched": merged_blocks,
                        }
                    )
                    task_count += 1
                    if len(task_buffer) >= _TASK_FLUSH_BATCH_SIZE:
                        _flush_tasks()

                    if end_reason != "Success":
                        exc_cls_raw = end_reason_obj.get("Class Name")
                        exc_cls = str(exc_cls_raw) if exc_cls_raw else None
                        raw_msg = (
                            end_reason_obj.get("Description")
                            or end_reason_obj.get("Message")
                            or end_reason_obj.get("Loss Reason")
                            or end_reason_obj.get("Reason")
                            or ""
                        )
                        clean_msg = scrubber.scrub_text(str(raw_msg))[:2048]
                        bm_addr = (
                            end_reason_obj.get("Block Manager Address") or {}
                        )
                        failed_bm_exec = bm_addr.get("Executor ID")
                        failures_rows.append(
                            {
                                "app_id": app_id,
                                "event_time_ms": finish_ts or launch_ts,
                                "source_event": "TaskEnd",
                                "job_id": stage_to_job.get(stage_id),
                                "stage_id": stage_id,
                                "stage_attempt_id": attempt_id,
                                "task_id": task_id,
                                "execution_id": stages_map.get(
                                    (stage_id, attempt_id), {}
                                ).get("sql_execution_id"),
                                "executor_id": exec_id,
                                "reason_type": end_reason,
                                "exception_class": exc_cls,
                                "error_signature": _normalize_error_signature(
                                    end_reason, exc_cls, clean_msg
                                ),
                                "message": clean_msg,
                                "failed_bm_executor_id": (
                                    str(failed_bm_exec)
                                    if failed_bm_exec
                                    else None
                                ),
                                "shuffle_id": _parse_opt_int(
                                    end_reason_obj.get("Shuffle ID")
                                ),
                            }
                        )

                elif etype == "SparkListenerBlockUpdated":
                    binfo = event.get("Block Updated Info") or {}
                    bid = str(binfo.get("Block ID", ""))
                    match = _RDD_BLOCK_RE.match(bid)
                    if match:
                        bm = binfo.get("Block Manager ID") or {}
                        _upsert_storage_block(
                            int(match.group(1)),
                            str(bm.get("Executor ID", "")),
                            binfo.get("Storage Level") or {},
                            _parse_int(binfo.get("Memory Size")),
                            _parse_int(binfo.get("Disk Size")),
                        )

                elif etype == "SparkListenerUnpersistRDD":
                    unp_rdd_id = _parse_opt_int(event.get("RDD ID"))
                    if unp_rdd_id is not None:
                        unpersisted_rdds.add(unp_rdd_id)

                elif (
                    etype
                    == (
                        "org.apache.spark.sql.execution.ui."
                        "SparkListenerSQLExecutionStart"
                    )
                    or etype == "SparkListenerSQLExecutionStart"
                ):
                    exec_id_int = _parse_int(event.get("executionId"))
                    root_id = _parse_opt_int(event.get("rootExecutionId"))
                    plan_desc = scrubber.scrub_text(
                        str(event.get("physicalPlanDescription", ""))
                    )
                    sql_execs_map[exec_id_int] = {
                        "app_id": app_id,
                        "execution_id": exec_id_int,
                        "root_execution_id": (
                            root_id if root_id is not None else exec_id_int
                        ),
                        "query_id": None,
                        "description": scrubber.scrub_text(
                            str(event.get("description", ""))
                        ),
                        "start_time_ms": _parse_int(event.get("time")),
                        "end_time_ms": None,
                        "duration_ms": 0.0,
                        "aqe_update_count": 0,
                        "initial_physical_plan": plan_desc,
                        "final_physical_plan": plan_desc,
                        "error_message": None,
                    }
                    tree = event.get("sparkPlanInfo")
                    if isinstance(tree, dict):
                        sql_initial_trees[exec_id_int] = tree
                        sql_final_trees[exec_id_int] = tree

                    mod_cfg = event.get("modifiedConfigs") or {}
                    for k, v in _iter_kv_pairs(mod_cfg):
                        clean_val, is_red = scrubber.scrub_config(k, v)
                        configs_rows.append(
                            {
                                "app_id": app_id,
                                "source_section": "sql_modified",
                                "execution_id": exec_id_int,
                                "config_key": k,
                                "config_value": clean_val,
                                "is_redacted": is_red,
                            }
                        )

                elif etype in (
                    "org.apache.spark.sql.execution.ui."
                    "SparkListenerSQLAdaptiveExecutionUpdate",
                    "SparkListenerSQLAdaptiveExecutionUpdate",
                ):
                    exec_id_int = _parse_int(event.get("executionId"))
                    if exec_id_int in sql_execs_map:
                        rec = sql_execs_map[exec_id_int]
                        rec["aqe_update_count"] = (
                            int(rec["aqe_update_count"]) + 1
                        )
                        rec["final_physical_plan"] = scrubber.scrub_text(
                            str(event.get("physicalPlanDescription", ""))
                        )
                    tree = event.get("sparkPlanInfo")
                    if isinstance(tree, dict):
                        sql_final_trees[exec_id_int] = tree

                elif etype in (
                    "org.apache.spark.sql.execution.ui."
                    "SparkListenerSQLExecutionEnd",
                    "SparkListenerSQLExecutionEnd",
                ):
                    exec_id_int = _parse_int(event.get("executionId"))
                    end_ts = _parse_int(event.get("time"))
                    err_raw = event.get("errorMessage")
                    err_msg = (
                        scrubber.scrub_text(str(err_raw))[:2048]
                        if err_raw
                        else None
                    )
                    if exec_id_int in sql_execs_map:
                        rec = sql_execs_map[exec_id_int]
                        rec["end_time_ms"] = end_ts
                        rec["duration_ms"] = float(
                            max(end_ts - int(rec["start_time_ms"]), 0)
                        )
                        qid = event.get("queryId")
                        rec["query_id"] = str(qid) if qid else None
                        rec["error_message"] = err_msg
                    if err_msg:
                        failures_rows.append(
                            {
                                "app_id": app_id,
                                "event_time_ms": end_ts,
                                "source_event": "SQLExecutionEnd",
                                "job_id": None,
                                "stage_id": None,
                                "stage_attempt_id": None,
                                "task_id": None,
                                "execution_id": exec_id_int,
                                "executor_id": None,
                                "reason_type": "SQLError",
                                "exception_class": None,
                                "error_signature": _normalize_error_signature(
                                    "SQLError", None, err_msg
                                ),
                                "message": err_msg,
                                "failed_bm_executor_id": None,
                                "shuffle_id": None,
                            }
                        )

            _flush_tasks()
        finally:
            tasks_writer.close()

        # Finalize application and executor aggregates.
        app_end_ms = app_meta["end_time_ms"]
        if app_end_ms is None:
            latest_ts = max(
                [int(app_meta["start_time_ms"])]
                + [
                    int(s["completion_time_ms"])
                    for s in stages_map.values()
                    if s["completion_time_ms"] is not None
                ]
            )
            app_end_ms = latest_ts
            app_meta["duration_ms"] = float(
                max(latest_ts - int(app_meta["start_time_ms"]), 0)
            )

        app_meta["peak_executors"] = peak_executors
        app_meta["total_executor_cores"] = peak_cores

        for rec in executors_map.values():
            rec["app_id"] = app_id
            end_ref = (
                int(rec["removed_time_ms"])
                if rec["removed_time_ms"] is not None
                else int(app_end_ms)
            )
            rec["active_duration_ms"] = float(
                max(end_ref - int(rec["added_time_ms"]), 0)
            )

        for row in configs_rows:
            row["app_id"] = app_id
        for row in jobs_map.values():
            row["app_id"] = app_id
        for row in stages_map.values():
            row["app_id"] = app_id
            if row["job_id"] is None:
                row["job_id"] = stage_to_job.get(int(row["stage_id"]))
        for row in sql_execs_map.values():
            row["app_id"] = app_id
        for row in failures_rows:
            row["app_id"] = app_id

        for (rdd_id, _exec_id), rec in storage_map.items():
            rec["app_id"] = app_id
            rec["was_unpersisted"] = rdd_id in unpersisted_rdds

        sql_plans_rows: list[dict[str, Any]] = []
        for exec_id_int, tree in sorted(sql_initial_trees.items()):
            sql_plans_rows.extend(
                _flatten_spark_plan(
                    app_id,
                    exec_id_int,
                    "initial",
                    tree,
                    accum_values,
                    scrubber,
                )
            )
        for exec_id_int, tree in sorted(sql_final_trees.items()):
            sql_plans_rows.extend(
                _flatten_spark_plan(
                    app_id,
                    exec_id_int,
                    "final",
                    tree,
                    accum_values,
                    scrubber,
                )
            )

        parquet_dir = output_root / f"app_id={app_id}"
        parquet_dir.mkdir(parents=True, exist_ok=True)

        # Rewrite tasks.parquet with the resolved app_id if it changed after
        # ApplicationStart appeared.
        final_tasks_path = parquet_dir / "tasks.parquet"
        if task_count > 0:
            task_table = pq.read_table(tasks_tmp_path)
            if app_id != fallback_app_id:
                app_col = pa.array(
                    [app_id] * task_table.num_rows, type=pa.string()
                )
                col_idx = task_table.schema.get_field_index("app_id")
                task_table = task_table.set_column(col_idx, "app_id", app_col)
            pq.write_table(task_table, final_tasks_path, compression="zstd")
        else:
            _write_table_parquet(final_tasks_path, TABLE_SCHEMAS["tasks"], [])
        tasks_tmp_path.unlink(missing_ok=True)
        staging_dir.rmdir()

        table_payloads: dict[str, list[dict[str, Any]]] = {
            "application": [app_meta],
            "configs": configs_rows,
            "executors": list(executors_map.values()),
            "jobs": list(jobs_map.values()),
            "stages": list(stages_map.values()),
            "sql_executions": list(sql_execs_map.values()),
            "sql_plans": sql_plans_rows,
            "failures": failures_rows,
            "storage_blocks": list(storage_map.values()),
        }
        for table_name, rows in table_payloads.items():
            _write_table_parquet(
                parquet_dir / f"{table_name}.parquet",
                TABLE_SCHEMAS[table_name],
                rows,
            )

        s3_parquet_prefix: str | None = None
        if s3_store is not None and s3_bucket:
            prefix = f"{s3_prefix_root.strip('/')}/app_id={app_id}"
            s3_store.upload_directory(parquet_dir, s3_bucket, prefix)
            s3_parquet_prefix = f"s3://{s3_bucket}/{prefix}"

        audit = scrubber.build_audit()
        logger.info(
            "spark_event_log_parsed",
            app_id=app_id,
            events_parsed=events_parsed,
            tasks=task_count,
            redactions=audit.total_redactions,
            parquet_dir=str(parquet_dir),
            s3_prefix=s3_parquet_prefix,
        )
        return ParseResult(
            app_id=app_id,
            parquet_dir=parquet_dir,
            s3_parquet_prefix=s3_parquet_prefix,
            events_parsed=events_parsed,
            task_count=task_count,
            scrub_audit=audit,
        )
