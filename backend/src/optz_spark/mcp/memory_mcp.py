"""Strictly read-only FastMCP server for bi-temporal and procedural memory."""

from __future__ import annotations

import contextlib
from typing import Any

from fastmcp import FastMCP
from neo4j.exceptions import Neo4jError, ServiceUnavailable

from optz_spark.config import Settings, get_settings
from optz_spark.logging_utils import get_logger
from optz_spark.mcp.guardrails import (
    assert_tenant_group_id,
    clamp_limit,
    log_mcp_tool_call,
)
from optz_spark.memory.graphiti_memory import BiTemporalMemoryStore

logger = get_logger(__name__)
SERVER_NAME = "memory-mcp"


async def memory_search_job_history(
    group_id: str,
    query: str,
    limit: int = 8,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Search tenant-isolated Graphiti bi-temporal memory facts read-only.

    Args:
        group_id: Strict tenant isolation identifier.
        query: Natural-language or Spark job query string.
        limit: Maximum bi-temporal facts to return.
        settings: Optional Settings override.

    Returns:
        Dictionary of tenant-isolated facts with ``valid_at`` and
        ``invalid_at`` timestamps.
    """
    tenant = assert_tenant_group_id(group_id)
    capped = clamp_limit(limit, default=8, maximum=20)
    log_mcp_tool_call(
        SERVER_NAME,
        "memory_search_job_history",
        {"group_id": tenant, "limit": capped},
    )
    cfg = settings or get_settings()
    store = BiTemporalMemoryStore(cfg)
    try:
        facts = await store.search_history(
            group_id=tenant, query=query, limit=capped
        )
        return {
            "group_id": tenant,
            "query": query,
            "facts": facts,
            "source": "graphiti",
        }
    except (Neo4jError, ServiceUnavailable, OSError, RuntimeError) as exc:
        logger.warning(
            "memory_search_unavailable", group_id=tenant, error=str(exc)
        )
        return {
            "group_id": tenant,
            "query": query,
            "facts": [],
            "source": "unavailable",
        }
    finally:
        with contextlib.suppress(Exception):
            await store.close()


async def memory_get_before_after_runs(
    group_id: str,
    job_id: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Compare baseline and patched bi-temporal run facts for a Spark job.

    Args:
        group_id: Strict tenant isolation identifier.
        job_id: Curated Spark 3.5 workload identifier.
        settings: Optional Settings override.

    Returns:
        Structured before/after timeline of active and superseded facts.
    """
    tenant = assert_tenant_group_id(group_id)
    log_mcp_tool_call(
        SERVER_NAME,
        "memory_get_before_after_runs",
        {"group_id": tenant, "job_id": job_id},
    )
    search_res = await memory_search_job_history(
        group_id=tenant,
        query=f"{job_id} baseline patched",
        limit=12,
        settings=settings,
    )
    facts: list[dict[str, Any]] = list(search_res.get("facts") or [])
    active = [f for f in facts if not f.get("invalid_at")]
    superseded = [f for f in facts if f.get("invalid_at")]
    return {
        "group_id": tenant,
        "job_id": job_id,
        "active_facts": active,
        "superseded_facts": superseded,
        "total_facts": len(facts),
    }


def memory_list_playbooks(
    group_id: str,
    bottleneck_id: str | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    """List verified read-only procedural optimization playbooks for a tenant.

    Args:
        group_id: Strict tenant isolation identifier.
        bottleneck_id: Optional bottleneck family filter such as ``BN-01``.
        limit: Maximum playbooks to return.

    Returns:
        Dictionary of verified procedural playbooks.
    """
    tenant = assert_tenant_group_id(group_id)
    capped = clamp_limit(limit, default=5, maximum=20)
    log_mcp_tool_call(
        SERVER_NAME,
        "memory_list_playbooks",
        {"group_id": tenant, "bottleneck_id": bottleneck_id},
    )
    try:
        from optz_spark.db.repository import list_verified_playbooks

        playbooks = list_verified_playbooks(
            tenant_id=tenant,
            bottleneck_id=bottleneck_id,
            limit=capped,
        )
        return {
            "group_id": tenant,
            "bottleneck_id": bottleneck_id,
            "playbooks": playbooks,
        }
    except Exception as exc:
        logger.warning(
            "procedural_playbooks_unavailable",
            group_id=tenant,
            error=str(exc),
        )
        return {
            "group_id": tenant,
            "bottleneck_id": bottleneck_id,
            "playbooks": [],
        }


def create_memory_mcp() -> FastMCP:
    """Create and configure the read-only ``memory-mcp`` FastMCP server.

    Returns:
        Configured FastMCP instance exposing read-only memory tools.
    """
    server = FastMCP(
        name=SERVER_NAME,
        instructions=(
            "Strictly read-only tenant-isolated Graphiti bi-temporal memory "
            "and verified procedural playbook lookup server."
        ),
    )
    server.tool()(memory_search_job_history)
    server.tool()(memory_get_before_after_runs)
    server.tool()(memory_list_playbooks)
    return server


memory_mcp = create_memory_mcp()

if __name__ == "__main__":
    memory_mcp.run()
