"""Shared DuckDB connection, Parquet view registration, and query helpers."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlparse

import duckdb

from optz_spark.config import Settings, get_settings
from optz_spark.contracts import SeverityLevel
from optz_spark.telemetry.schemas import TABLE_SCHEMAS

SEVERITY_RANK: dict[SeverityLevel, int] = {
    SeverityLevel.CRITICAL: 0,
    SeverityLevel.HIGH: 1,
    SeverityLevel.MEDIUM: 2,
    SeverityLevel.LOW: 3,
    SeverityLevel.INFO: 4,
}


def configure_httpfs(
    conn: duckdb.DuckDBPyConnection, settings: Settings
) -> None:
    """Configure DuckDB httpfs extension for SeaweedFS or Amazon S3 reads.

    Args:
        conn: Open DuckDB connection.
        settings: Settings containing S3 endpoint and credentials.
    """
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


def register_parquet_views(
    conn: duckdb.DuckDBPyConnection,
    parquet_prefix: str,
    settings: Settings,
    *,
    tables: Sequence[str] | None = None,
) -> None:
    """Register DuckDB views over normalized Spark Parquet tables.

    Args:
        conn: Open DuckDB connection.
        parquet_prefix: Local directory path or ``s3://bucket/prefix`` URI.
        settings: Settings used for S3/httpfs configuration when needed.
        tables: Optional subset of table names to register; defaults to all 10.
    """
    clean_prefix = parquet_prefix.rstrip("/")
    if clean_prefix.startswith("s3://"):
        configure_httpfs(conn, settings)

    target_tables = (
        tuple(tables) if tables is not None else tuple(TABLE_SCHEMAS)
    )
    for table_name in target_tables:
        if table_name not in TABLE_SCHEMAS:
            raise ValueError(f"Unknown telemetry table: {table_name}")
        schema = TABLE_SCHEMAS[table_name]
        uri = f"{clean_prefix}/{table_name}.parquet"
        cols = ", ".join(field.name for field in schema)
        conn.read_parquet(uri).project(cols).create_view(
            table_name, replace=True
        )


@contextmanager
def open_parquet_connection(
    parquet_prefix: str,
    settings: Settings | None = None,
    *,
    tables: Sequence[str] | None = None,
    hardened: bool = False,
) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open an in-memory DuckDB connection with Parquet views registered.

    Args:
        parquet_prefix: Local directory path or ``s3://bucket/prefix`` URI.
        settings: Optional Settings override.
        tables: Optional subset of normalized Parquet tables to expose.
        hardened: When True, disables unsigned/community extensions and locks
            DuckDB configuration after view registration.

    Yields:
        Configured DuckDB connection that closes automatically on exit.
    """
    cfg = settings or get_settings()
    config: dict[str, str | bool | int | float | list[str]] = (
        {
            "allow_unsigned_extensions": "false",
            "allow_community_extensions": "false",
        }
        if hardened
        else {}
    )
    conn = duckdb.connect(database=":memory:", config=config)
    try:
        register_parquet_views(conn, parquet_prefix, cfg, tables=tables)
        if hardened:
            conn.execute("SET lock_configuration = true")
        yield conn
    finally:
        conn.close()


def fetch_dicts(
    conn: duckdb.DuckDBPyConnection,
    sql: str,
    params: dict[str, Any] | Sequence[Any],
) -> list[dict[str, Any]]:
    """Execute a parameterized DuckDB query and return rows as dictionaries."""
    cursor = conn.execute(sql, params)
    columns = [desc[0] for desc in cursor.description]
    rows = cursor.fetchall()
    return [dict(zip(columns, row, strict=True)) for row in rows]


def parse_severity(val: Any) -> SeverityLevel:
    """Parse a SQL severity string into a SeverityLevel enum."""
    try:
        return SeverityLevel(str(val).upper())
    except ValueError:
        return SeverityLevel.MEDIUM
