"""Spark 3.5 event-log parsing, scrubbing, and DuckDB diagnostics."""

from optz_spark.telemetry.duckdb_engine import DuckDBTelemetryEngine
from optz_spark.telemetry.parser import ParseResult, SparkEventLogParser
from optz_spark.telemetry.scrubber import TelemetryScrubber

__all__ = [
    "DuckDBTelemetryEngine",
    "ParseResult",
    "SparkEventLogParser",
    "TelemetryScrubber",
]
