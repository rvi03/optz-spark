"""Modular DuckDB SQL detection rule registry (DR-01 through DR-14)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import duckdb

from optz_spark.contracts import DetectionFinding
from optz_spark.telemetry.duckdb_utils import SEVERITY_RANK
from optz_spark.telemetry.rules.execution_failures import (
    rule_dr07_broadcast_failures,
    rule_dr09_executor_loss,
    rule_dr11_fetch_failed,
    rule_dr14_driver_bottleneck,
)
from optz_spark.telemetry.rules.io_scan import (
    rule_dr06_missed_broadcast,
    rule_dr10_small_files,
    rule_dr12_python_udf,
    run_plan_heuristics,
)
from optz_spark.telemetry.rules.memory_gc import (
    rule_dr02_spill,
    rule_dr08_gc_pressure,
    rule_dr13_cache_misuse,
)
from optz_spark.telemetry.rules.shuffle_skew import (
    rule_dr01_skew,
    rule_dr03_shuffle_amp,
    rule_dr04_tiny_shuffle,
    rule_dr05_fetch_wait,
)

RuleFn = Callable[
    [duckdb.DuckDBPyConnection, dict[str, Any]], list[DetectionFinding]
]

ALL_DETECTION_RULES: tuple[RuleFn, ...] = (
    rule_dr01_skew,
    rule_dr02_spill,
    rule_dr03_shuffle_amp,
    rule_dr04_tiny_shuffle,
    rule_dr05_fetch_wait,
    rule_dr06_missed_broadcast,
    rule_dr07_broadcast_failures,
    rule_dr08_gc_pressure,
    rule_dr09_executor_loss,
    rule_dr10_small_files,
    rule_dr11_fetch_failed,
    rule_dr12_python_udf,
    rule_dr13_cache_misuse,
    rule_dr14_driver_bottleneck,
)


def run_all_detection_rules(
    conn: duckdb.DuckDBPyConnection, params: dict[str, Any]
) -> list[DetectionFinding]:
    """Execute all 14 DuckDB detection rules and sort findings by severity."""
    findings: list[DetectionFinding] = []
    for rule_fn in ALL_DETECTION_RULES:
        findings.extend(rule_fn(conn, params))
    findings.sort(key=lambda item: (SEVERITY_RANK[item.severity], item.rule_id))
    return findings


__all__ = [
    "ALL_DETECTION_RULES",
    "RuleFn",
    "rule_dr01_skew",
    "rule_dr02_spill",
    "rule_dr03_shuffle_amp",
    "rule_dr04_tiny_shuffle",
    "rule_dr05_fetch_wait",
    "rule_dr06_missed_broadcast",
    "rule_dr07_broadcast_failures",
    "rule_dr08_gc_pressure",
    "rule_dr09_executor_loss",
    "rule_dr10_small_files",
    "rule_dr11_fetch_failed",
    "rule_dr12_python_udf",
    "rule_dr13_cache_misuse",
    "rule_dr14_driver_bottleneck",
    "run_all_detection_rules",
    "run_plan_heuristics",
]
