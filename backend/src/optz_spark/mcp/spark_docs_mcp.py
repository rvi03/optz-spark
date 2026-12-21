"""Strictly read-only FastMCP server over Qdrant Spark 3.5 Hybrid RAG."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from fastmcp import FastMCP

from optz_spark.config import get_settings
from optz_spark.logging_utils import get_logger
from optz_spark.mcp.guardrails import clamp_limit, log_mcp_tool_call
from optz_spark.rag.qdrant_rag import SparkDocsHybridRAG

logger = get_logger(__name__)
SERVER_NAME = "spark-docs-mcp"


@lru_cache(maxsize=1)
def _get_rag() -> SparkDocsHybridRAG:
    """Return process-wide cached Qdrant + ONNX fastembed hybrid RAG client."""
    return SparkDocsHybridRAG(get_settings())


def spark_docs_hybrid_search(
    query: str,
    top_k: int = 3,
    config_key: str | None = None,
    bottleneck_id: str | None = None,
    doc_file: str | None = None,
) -> dict[str, Any]:
    """Run read-only Dense + BM25 RRF + Cross-Encoder search on Spark 3.5 docs.

    Args:
        query: Natural-language query or Spark configuration name.
        top_k: Number of reranked citation spans (default 3, max 10).
        config_key: Optional exact Spark 3.5 configuration key filter.
        bottleneck_id: Optional bottleneck family filter (e.g. ``BN-01``).
        doc_file: Optional documentation file filter.

    Returns:
        Dictionary containing verified ``branch-3.5`` CitationSpan dicts.
    """
    capped = clamp_limit(top_k, default=3, maximum=10)
    log_mcp_tool_call(
        SERVER_NAME,
        "spark_docs_hybrid_search",
        {
            "top_k": capped,
            "config_key": config_key,
            "bottleneck_id": bottleneck_id,
        },
    )
    rag = _get_rag()
    citations = rag.hybrid_search(
        query=query,
        top_k=capped,
        config_key=config_key,
        bottleneck_id=bottleneck_id,
        doc_file=doc_file,
    )
    return {
        "spark_version": "3.5",
        "query": query,
        "count": len(citations),
        "citations": [c.model_dump(mode="json") for c in citations],
    }


def spark_docs_corrective_retrieve(
    query: str,
    top_k: int = 3,
    bottleneck_id: str | None = None,
) -> dict[str, Any]:
    """Run Corrective RAG with sufficiency grading and query expansion.

    Args:
        query: Initial search query.
        top_k: Maximum citation spans to return (default 3, max 10).
        bottleneck_id: Optional bottleneck hint for filtered search.

    Returns:
        Dictionary with sufficiency status, effective query, and citations.
    """
    capped = clamp_limit(top_k, default=3, maximum=10)
    log_mcp_tool_call(
        SERVER_NAME,
        "spark_docs_corrective_retrieve",
        {"top_k": capped, "bottleneck_id": bottleneck_id},
    )
    rag = _get_rag()
    res = rag.retrieve_with_crag(
        query=query,
        top_k=capped,
        bottleneck_id=bottleneck_id,
    )
    return {
        "spark_version": "3.5",
        "query": res.query,
        "effective_query": res.effective_query,
        "sufficient": res.sufficient,
        "reformulated": res.reformulated,
        "citations": [c.model_dump(mode="json") for c in res.citations],
    }


def create_spark_docs_mcp() -> FastMCP:
    """Create and configure the read-only ``spark-docs-mcp`` FastMCP server.

    Returns:
        Configured FastMCP instance exposing read-only Spark 3.5 doc search.
    """
    server = FastMCP(
        name=SERVER_NAME,
        instructions=(
            "Strictly read-only Apache Spark 3.5 hybrid Vector + BM25 + "
            "cross-encoder documentation search server."
        ),
    )
    server.tool()(spark_docs_hybrid_search)
    server.tool()(spark_docs_corrective_retrieve)
    return server


spark_docs_mcp = create_spark_docs_mcp()

if __name__ == "__main__":
    spark_docs_mcp.run()
