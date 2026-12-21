"""Read-only sandboxing guardrails for Optz-Spark FastMCP tool servers."""

from __future__ import annotations

import re
from typing import Any

from optz_spark.logging_utils import get_logger

logger = get_logger(__name__)

_SQL_FORBIDDEN_RE = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|"
    r"COPY|EXPORT|IMPORT|PRAGMA|CALL|MERGE|GRANT|REVOKE|VACUUM|INSTALL|LOAD|"
    r"SET|RESET|EXEC|EXECUTE|FORCE"
    r")\b",
    re.IGNORECASE,
)

_SQL_COMMENT_OR_MULTI_RE = re.compile(r"(--|/\*|\*/|;)")

_CYPHER_FORBIDDEN_RE = re.compile(
    r"\b("
    r"CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD\s+CSV|FOREACH|"
    r"CALL\s+dbms|CALL\s+apoc|CALL\s+db\.|CALL\s+\{|ALTER|GRANT|DENY|REVOKE"
    r")\b",
    re.IGNORECASE,
)

_SAFE_PREFIX_FORBIDDEN_RE = re.compile(r"(\.\.|[\x00;\'\"`\\\r\n|&$])")


class ReadOnlyViolationError(PermissionError):
    """Raised when a query or path violates MCP read-only sandboxing."""


def assert_read_only_sql(sql: str) -> None:
    """Ensure a DuckDB SQL statement is strictly read-only.

    Args:
        sql: Candidate SQL query string.

    Raises:
        ReadOnlyViolationError: If the query is empty, mutating, stacked, or
            non-SELECT.
    """
    stripped = sql.strip()
    if not stripped:
        raise ReadOnlyViolationError("Empty SQL query is not allowed.")
    if _SQL_COMMENT_OR_MULTI_RE.search(stripped):
        raise ReadOnlyViolationError(
            "Stacked SQL statements and inline SQL comments are blocked."
        )
    upper = stripped.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise ReadOnlyViolationError(
            "Only SELECT or WITH read-only SQL queries are permitted."
        )
    if _SQL_FORBIDDEN_RE.search(stripped):
        raise ReadOnlyViolationError(
            "Mutating or administrative SQL keyword blocked in read-only MCP."
        )


def assert_read_only_cypher(cypher: str) -> None:
    """Ensure a Neo4j Cypher statement is strictly read-only.

    Args:
        cypher: Candidate Cypher query string.

    Raises:
        ReadOnlyViolationError: If the query contains write or admin clauses.
    """
    stripped = cypher.strip()
    if not stripped:
        raise ReadOnlyViolationError("Empty Cypher query is not allowed.")
    if ";" in stripped:
        raise ReadOnlyViolationError(
            "Multi-statement Cypher queries are blocked in read-only MCP."
        )
    if _CYPHER_FORBIDDEN_RE.search(stripped):
        raise ReadOnlyViolationError(
            "Mutating Cypher clause blocked in read-only MCP."
        )


def assert_safe_parquet_prefix(parquet_prefix: str) -> str:
    """Validate Parquet path or S3 URI against traversal and injection.

    Args:
        parquet_prefix: Local directory path or ``s3://`` URI.

    Returns:
        Normalized prefix string without trailing slash.

    Raises:
        ReadOnlyViolationError: If path traversal or unsafe chars are detected.
    """
    clean = parquet_prefix.strip().rstrip("/")
    if not clean:
        raise ReadOnlyViolationError("parquet_prefix must not be empty.")
    if _SAFE_PREFIX_FORBIDDEN_RE.search(clean):
        raise ReadOnlyViolationError(
            f"Unsafe characters or path traversal rejected: {clean}"
        )
    lower = clean.lower()
    if "://" in clean and not lower.startswith("s3://"):
        raise ReadOnlyViolationError(
            f"Unsupported URI scheme rejected in read-only MCP: {clean}"
        )
    return clean


def assert_tenant_group_id(group_id: str) -> str:
    """Require a valid non-empty tenant isolation ``group_id``.

    Args:
        group_id: Tenant or workspace identifier.

    Returns:
        Sanitized tenant group identifier.

    Raises:
        ReadOnlyViolationError: If ``group_id`` is missing or wildcarded.
    """
    clean = group_id.strip()
    if not clean or clean in ("*", "all", "ALL"):
        raise ReadOnlyViolationError(
            "Explicit non-wildcard group_id is required for memory access."
        )
    return clean


def clamp_limit(limit: int, default: int = 5, maximum: int = 25) -> int:
    """Clamp pagination limits to keep tool responses compact.

    Args:
        limit: Requested maximum item count.
        default: Fallback when requested value is non-positive.
        maximum: Hard upper bound.

    Returns:
        Bounded positive integer limit.
    """
    if limit <= 0:
        return default
    return min(limit, maximum)


def log_mcp_tool_call(
    server_name: str,
    tool_name: str,
    params: dict[str, Any],
) -> None:
    """Emit structured audit telemetry for a read-only MCP tool invocation.

    Args:
        server_name: FastMCP server identifier.
        tool_name: Invoked MCP tool name.
        params: Non-sensitive tool parameter summary.
    """
    logger.info(
        "mcp_tool_invoked",
        mcp_server=server_name,
        tool_name=tool_name,
        param_keys=sorted(params.keys()),
    )
