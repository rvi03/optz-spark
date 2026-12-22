"""Read-only ontology, memory, RAG, swarm topology, and eval routes."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, status

from optz_spark.api.state import CurrentUser, RuntimeDep
from optz_spark.contracts import EvalScorecard
from optz_spark.db.repository import (
    get_latest_eval_scorecard,
    get_run_record,
    save_eval_scorecard,
)
from optz_spark.logging_utils import get_logger
from optz_spark.mcp import (
    memory_list_playbooks,
    memory_search_job_history,
    ontology_get_graph_snapshot,
    spark_docs_hybrid_search,
)

logger = get_logger(__name__)
router = APIRouter(tags=["knowledge"])

_SWARM_TOPOLOGY: list[dict[str, Any]] = [
    {
        "id": "deterministic_gate",
        "label": "Deterministic Gate",
        "model_tier": "deterministic ($0)",
        "next": ["telemetry_investigator"],
    },
    {
        "id": "telemetry_investigator",
        "label": "Telemetry Investigator",
        "model_tier": "fast (gpt-4.1-nano)",
        "mcp_server": "telemetry-mcp + memory-mcp",
        "next": ["docs_ontology_researcher"],
    },
    {
        "id": "docs_ontology_researcher",
        "label": "Docs & Ontology Researcher",
        "model_tier": "fast (gpt-4.1-nano)",
        "mcp_server": "spark-docs-mcp + ontology-mcp",
        "next": ["patch_architect"],
    },
    {
        "id": "patch_architect",
        "label": "Patch Architect",
        "model_tier": "reasoning (gpt-4.1-mini)",
        "next": ["critic_verifier"],
    },
    {
        "id": "critic_verifier",
        "label": "Critic Verifier (PySHACL + LLM)",
        "model_tier": "reasoning (gpt-4.1-mini) + PySHACL",
        "mcp_server": "ontology-mcp",
        "next": ["patch_architect (on violation)", "END (verified)"],
    },
]


@router.get("/api/v1/architecture/overview")
def architecture_overview(
    user: CurrentUser,
    runtime: RuntimeDep,
) -> dict[str, Any]:
    """Return strictly read-only 5-stage pipeline architecture summary."""
    _ = user
    cfg = runtime.settings
    return {
        "read_only": True,
        "spark_version": "3.5",
        "eval_framework": "pydantic-evals",
        "stages": [
            {
                "id": "telemetry",
                "name": "Spark Telemetry & DuckDB",
                "engine": "PyArrow Parquet + DuckDB + Presidio",
                "mcp_server": "telemetry-mcp",
            },
            {
                "id": "ontology",
                "name": "LinkML + PySHACL Ontology KG",
                "engine": "Neo4j 5.x CE (:Ontology_*)",
                "mcp_server": "ontology-mcp",
            },
            {
                "id": "memory",
                "name": "Bi-Temporal Graph Memory",
                "engine": "graphiti-core + PostgreSQL playbooks",
                "mcp_server": "memory-mcp",
            },
            {
                "id": "rag",
                "name": "Spark 3.5 Hybrid RAG",
                "engine": "Qdrant BGE Dense + BM25 + RRF + Reranker",
                "mcp_server": "spark-docs-mcp",
            },
            {
                "id": "swarm",
                "name": "LangGraph 7-Agent Swarm + Critic",
                "engine": "LangGraph + LiteLLM + Pydantic Evals",
                "models": {
                    "fast": cfg.llm_fast_model,
                    "reasoning": cfg.llm_reasoning_model,
                },
            },
        ],
    }


@router.get("/api/v1/architecture/ontology")
def architecture_ontology_inspector(
    user: CurrentUser,
    runtime: RuntimeDep,
) -> dict[str, Any]:
    """Read-only Spark 3.5 LinkML/PySHACL/Neo4j ontology inspector."""
    _ = user
    return ontology_get_graph_snapshot(use_neo4j=runtime.use_live_stores)


@router.get("/api/v1/architecture/memory")
async def architecture_memory_inspector(
    user: CurrentUser,
    runtime: RuntimeDep,
    q: Annotated[str, Query(max_length=200)] = "baseline patched",
) -> dict[str, Any]:
    """Read-only tenant-scoped Graphiti bi-temporal memory inspector."""
    facts_res: dict[str, Any] = {"facts": [], "source": "offline"}
    if runtime.use_live_stores:
        facts_res = await memory_search_job_history(
            group_id=user.tenant_id,
            query=q,
            limit=15,
            settings=runtime.settings,
        )
    playbooks = memory_list_playbooks(group_id=user.tenant_id, limit=10)
    return {
        "read_only": True,
        "tenant_id": user.tenant_id,
        "query": q,
        "source": facts_res.get("source", "offline"),
        "facts": facts_res.get("facts", []),
        "playbooks": playbooks.get("playbooks", []),
    }


@router.get("/api/v1/architecture/rag")
def architecture_rag_inspector(
    user: CurrentUser,
    runtime: RuntimeDep,
    q: Annotated[
        str, Query(min_length=2, max_length=256)
    ] = "spark.sql.adaptive.skewJoin.enabled",
    top_k: Annotated[int, Query(ge=1, le=10)] = 5,
) -> dict[str, Any]:
    """Read-only Qdrant Spark 3.5 hybrid RAG search preview inspector."""
    _ = user
    if not runtime.use_live_stores:
        return {
            "read_only": True,
            "spark_version": "3.5",
            "query": q,
            "fusion": "RRF (Dense BGE + BM25 Sparse + BGE Reranker)",
            "citations": [],
        }
    res = spark_docs_hybrid_search(query=q, top_k=top_k)
    return {
        "read_only": True,
        "spark_version": "3.5",
        "query": q,
        "fusion": "RRF (Dense BGE + BM25 Sparse + BGE Reranker)",
        "citations": res.get("citations", []),
    }


@router.get("/api/v1/architecture/swarm/{run_id}")
def architecture_swarm_inspector(
    run_id: str,
    user: CurrentUser,
) -> dict[str, Any]:
    """Read-only LangGraph swarm topology and trace inspector."""
    rec = get_run_record(run_id, tenant_id=user.tenant_id)
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run '{run_id}' not found.",
        )
    return {
        "read_only": True,
        "run_id": run_id,
        "status": rec.status,
        "verified": rec.verified,
        "critic_retries": rec.critic_retries,
        "cost_usd": rec.cost_usd,
        "total_tokens": rec.total_tokens,
        "eval_framework": "pydantic-evals",
        "topology": _SWARM_TOPOLOGY,
        "trace_events": json.loads(rec.trace_events_json or "[]"),
    }


def _scorecard_rank(sc: EvalScorecard) -> tuple[int, datetime]:
    has_domain_schema = int(
        any(layer.layer_id.startswith("D") for layer in sc.layers)
    )
    ts = (
        sc.created_at.replace(tzinfo=UTC)
        if sc.created_at.tzinfo is None
        else sc.created_at
    )
    return (has_domain_schema, ts)


@router.get("/api/v1/evals/latest")
def evals_latest(
    user: CurrentUser,
    runtime: RuntimeDep,
) -> dict[str, Any]:
    """Return latest read-only 8-domain Pydantic Evals scorecard."""
    _ = user
    db_scorecard = get_latest_eval_scorecard()
    file_scorecard: EvalScorecard | None = None
    file_path = (
        runtime.settings.repo_root / "data" / "evals" / "latest_scorecard.json"
    )
    if file_path.exists():
        try:
            file_scorecard = EvalScorecard.model_validate_json(
                file_path.read_text(encoding="utf-8")
            )
        except Exception as exc:
            logger.warning("eval_scorecard_file_parse_failed", error=str(exc))

    candidates = [sc for sc in (db_scorecard, file_scorecard) if sc is not None]
    scorecard = max(candidates, key=_scorecard_rank) if candidates else None
    if (
        scorecard is not None
        and file_scorecard is not None
        and scorecard.run_id == file_scorecard.run_id
        and (
            db_scorecard is None or db_scorecard.run_id != file_scorecard.run_id
        )
    ):
        try:
            save_eval_scorecard(file_scorecard)
        except Exception as exc:
            logger.warning("eval_scorecard_db_sync_failed", error=str(exc))

    return {
        "read_only": True,
        "eval_framework": "pydantic-evals",
        "scorecard": scorecard.model_dump(mode="json") if scorecard else None,
    }


@router.get("/api/v1/evals/golden")
def evals_golden_dataset(
    user: CurrentUser,
    runtime: RuntimeDep,
) -> dict[str, Any]:
    """Return read-only Golden Spark 3.5 incident benchmark cases."""
    _ = user
    golden_path = (
        runtime.settings.repo_root
        / "evals"
        / "golden"
        / "spark_35_golden.jsonl"
    )
    cases: list[dict[str, Any]] = []
    if golden_path.exists():
        for line in golden_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                cases.append(json.loads(line))
    return {
        "read_only": True,
        "spark_version": "3.5",
        "case_count": len(cases),
        "cases": cases,
    }
