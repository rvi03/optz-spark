"""Bi-temporal Graphiti memory on Neo4j 5.x CE with group_id isolation."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder
from graphiti_core import Graphiti
from graphiti_core.cross_encoder.client import CrossEncoderClient
from graphiti_core.driver.neo4j_driver import Neo4jDriver
from graphiti_core.embedder.client import EmbedderClient
from graphiti_core.llm_client import LLMRuntime, LLMTransport
from graphiti_core.llm_client.client import LLMClient
from graphiti_core.llm_client.config import (
    DEFAULT_MAX_TOKENS,
    LLMConfig,
    ModelSize,
)
from graphiti_core.nodes import EpisodeType
from graphiti_core.prompts.models import Message
from pydantic import BaseModel

from optz_spark.config import Settings, get_settings
from optz_spark.contracts import TelemetryReport
from optz_spark.logging_utils import get_logger

logger = get_logger(__name__)

_JOB_ID_RE = re.compile(r'"job_id"\s*:\s*"([^"]+)"')
_APP_ID_RE = re.compile(r'"app_id"\s*:\s*"([^"]+)"')
_VARIANT_RE = re.compile(r'"variant"\s*:\s*"([^"]+)"')
_DURATION_RE = re.compile(r'"duration_ms"\s*:\s*([0-9.]+)')
_SPILL_RE = re.compile(r'"disk_spill_bytes"\s*:\s*([0-9]+)')
_RULES_RE = re.compile(r'"rules"\s*:\s*\[([^\]]*)\]')
_REF_TIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:[^\s\"',}]*)")


class FastEmbedGraphitiEmbedder(EmbedderClient):
    """CPU ONNX fastembed adapter for graphiti-core embeddings ($0 spend)."""

    def __init__(self, model_name: str, cache_dir: str) -> None:
        """Initialize fastembed dense embedding model.

        Args:
            model_name: FastEmbed model identifier.
            cache_dir: Local ONNX model cache directory.
        """
        self._model = TextEmbedding(model_name=model_name, cache_dir=cache_dir)

    async def create(
        self,
        input_data: str | list[str] | Iterable[int] | Iterable[Iterable[int]],
    ) -> list[float]:
        """Compute a single dense embedding vector."""
        if isinstance(input_data, str):
            text = input_data
        elif isinstance(input_data, list):
            text = " ".join(str(x) for x in input_data)
        else:
            text = str(input_data)

        def _embed() -> list[float]:
            vec = next(iter(self._model.embed([text])))
            return [float(x) for x in vec.tolist()]

        return await asyncio.to_thread(_embed)

    async def create_batch(
        self, input_data_list: list[str]
    ) -> list[list[float]]:
        """Compute a batch of dense embedding vectors."""
        if not input_data_list:
            return []

        def _embed_batch() -> list[list[float]]:
            return [
                [float(x) for x in vec.tolist()]
                for vec in self._model.embed(input_data_list)
            ]

        return await asyncio.to_thread(_embed_batch)


class FastEmbedGraphitiReranker(CrossEncoderClient):
    """CPU ONNX fastembed cross-encoder adapter for graphiti-core."""

    def __init__(self, model_name: str, cache_dir: str) -> None:
        """Initialize fastembed cross-encoder reranker.

        Args:
            model_name: FastEmbed cross-encoder identifier.
            cache_dir: Local ONNX cache directory.
        """
        self._reranker = TextCrossEncoder(
            model_name=model_name, cache_dir=cache_dir
        )

    async def rank(
        self, query: str, passages: list[str]
    ) -> list[tuple[str, float]]:
        """Score and rank passages against query using BGE cross-encoder."""
        if not passages:
            return []

        def _rank() -> list[tuple[str, float]]:
            scores = list(self._reranker.rerank(query, passages))
            paired = [
                (passage, float(score))
                for passage, score in zip(passages, scores, strict=True)
            ]
            paired.sort(key=lambda item: item[1], reverse=True)
            return paired

        return await asyncio.to_thread(_rank)


def _extract_spark_run_fields(content: str) -> dict[str, Any]:
    """Parse structured Spark run metadata from episode prompt content."""
    job_m = _JOB_ID_RE.search(content)
    app_m = _APP_ID_RE.search(content)
    var_m = _VARIANT_RE.search(content)
    dur_m = _DURATION_RE.search(content)
    spill_m = _SPILL_RE.search(content)
    rules_m = _RULES_RE.search(content)

    rules: list[str] = []
    if rules_m:
        rules = [
            tok.strip().strip('"').strip("'")
            for tok in rules_m.group(1).split(",")
            if tok.strip()
        ]
    return {
        "job_id": job_m.group(1) if job_m else "spark_workload",
        "app_id": app_m.group(1) if app_m else "app_unknown",
        "variant": var_m.group(1) if var_m else "baseline",
        "duration_ms": float(dur_m.group(1)) if dur_m else 0.0,
        "disk_spill_bytes": int(spill_m.group(1)) if spill_m else 0,
        "rules": rules,
    }


def _extract_existing_candidates(prompt: str) -> list[dict[str, Any]]:
    """Extract existing entity/edge candidate JSON lists embedded in prompts."""
    results: list[dict[str, Any]] = []
    for match in re.finditer(r"\{\s*\"id\"\s*:\s*(\d+)[^}]*\}", prompt):
        try:
            obj = json.loads(match.group(0))
            if isinstance(obj, dict):
                results.append(obj)
        except json.JSONDecodeError:
            continue
    return results


class DeterministicSparkLLMClient(LLMClient):
    """Zero-spend deterministic LLMClient for Graphiti Spark run extraction."""

    def __init__(self) -> None:
        """Initialize deterministic local extraction client."""
        super().__init__(
            LLMConfig(
                api_key="local-deterministic",
                model="optz-deterministic-extractor",
                small_model="optz-deterministic-extractor",
            )
        )

    async def _generate_response(
        self,
        messages: list[Message],
        response_model: type[BaseModel] | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        model_size: ModelSize = ModelSize.medium,
        *,
        model: str | None,
    ) -> dict[str, Any]:
        """Produce deterministic schema-valid responses for Graphiti steps."""
        _ = (max_tokens, model_size, model)
        full_text = "\n".join(m.content for m in messages)
        user_text = messages[-1].content if messages else ""
        model_name = response_model.__name__ if response_model else ""
        fields = _extract_spark_run_fields(user_text)

        job_id = str(fields["job_id"])
        app_id = str(fields["app_id"])
        variant = str(fields["variant"])
        duration_ms = float(fields["duration_ms"])
        spill_bytes = int(fields["disk_spill_bytes"])
        rules: list[str] = list(fields["rules"])
        ref_matches = _REF_TIME_RE.findall(user_text)
        valid_at = (
            ref_matches[-1] if ref_matches else datetime.now(UTC).isoformat()
        )

        if model_name == "ExtractedEntities":
            entities: list[dict[str, Any]] = [
                {"name": job_id, "entity_type_id": 0},
                {"name": app_id, "entity_type_id": 0},
                {"name": f"{job_id}:{variant}", "entity_type_id": 0},
            ]
            for rule in rules[:3]:
                entities.append({"name": rule, "entity_type_id": 0})
            return {"extracted_entities": entities}

        if model_name == "ExtractedEdges":
            edges: list[dict[str, Any]] = [
                {
                    "source_entity_name": job_id,
                    "target_entity_name": app_id,
                    "relation_type": "EXECUTED_RUN",
                    "fact": (
                        f"Spark job {job_id} executed {variant} run {app_id} "
                        f"in {duration_ms:.1f} ms ({spill_bytes} B spill)."
                    ),
                    "valid_at": valid_at,
                    "invalid_at": None,
                },
                {
                    "source_entity_name": job_id,
                    "target_entity_name": f"{job_id}:{variant}",
                    "relation_type": "ACTIVE_CONFIG_PROFILE",
                    "fact": (
                        f"Active configuration profile for {job_id} is "
                        f"{variant} ({duration_ms:.1f} ms wall time)."
                    ),
                    "valid_at": valid_at,
                    "invalid_at": None,
                },
            ]
            for rule in rules[:3]:
                edges.append(
                    {
                        "source_entity_name": app_id,
                        "target_entity_name": rule,
                        "relation_type": "TRIGGERED_RULE",
                        "fact": (
                            f"Run {app_id} ({variant}) triggered detection "
                            f"rule {rule}."
                        ),
                        "valid_at": valid_at,
                        "invalid_at": None,
                    }
                )
            return {"edges": edges}

        if model_name == "CombinedExtraction":
            ents = [
                {"name": job_id, "entity_type_id": 0},
                {"name": app_id, "entity_type_id": 0},
                {"name": f"{job_id}:{variant}", "entity_type_id": 0},
            ]
            for rule in rules[:3]:
                ents.append({"name": rule, "entity_type_id": 0})
            facts = [
                {
                    "source_entity_name": job_id,
                    "target_entity_name": app_id,
                    "relation_type": "EXECUTED_RUN",
                    "fact": (
                        f"Spark job {job_id} executed {variant} run {app_id} "
                        f"in {duration_ms:.1f} ms ({spill_bytes} B spill)."
                    ),
                },
                {
                    "source_entity_name": job_id,
                    "target_entity_name": f"{job_id}:{variant}",
                    "relation_type": "ACTIVE_CONFIG_PROFILE",
                    "fact": (
                        f"Active configuration profile for {job_id} is "
                        f"{variant} ({duration_ms:.1f} ms wall time)."
                    ),
                },
            ]
            return {"extracted_entities": ents, "edges": facts}

        if model_name == "NodeResolutions":
            extracted_section = ""
            if "<ENTITIES>" in user_text:
                extracted_section = user_text.split("<ENTITIES>", 1)[1]
            resolutions: list[dict[str, Any]] = []
            seen_ids: set[int] = set()
            existing_names: dict[str, int] = {}
            if "<EXISTING ENTITIES>" in user_text:
                existing_part = user_text.split("<EXISTING ENTITIES>", 1)[1]
                existing_part = existing_part.split("</EXISTING ENTITIES>", 1)[
                    0
                ]
                for cand in _extract_existing_candidates(existing_part):
                    cid = int(cand["id"])
                    cname = str(cand.get("name", ""))
                    if cname:
                        existing_names[cname.lower()] = cid

            for cand in _extract_existing_candidates(extracted_section):
                cid = int(cand["id"])
                if cid in seen_ids:
                    continue
                seen_ids.add(cid)
                cname = str(cand.get("name", f"entity_{cid}"))
                dup_idx = existing_names.get(cname.lower(), -1)
                resolutions.append(
                    {
                        "id": cid,
                        "name": cname,
                        "duplicate_name": cname if dup_idx >= 0 else "",
                        "duplicate_idx": dup_idx,
                        "duplicate_candidate_id": dup_idx,
                        "duplicates": [dup_idx] if dup_idx >= 0 else [],
                    }
                )
            return {"entity_resolutions": resolutions}

        if model_name == "EdgeDuplicate":
            contradicted: list[int] = []
            duplicates: list[int] = []
            new_job_m = re.search(
                r"Active configuration profile for\s+([A-Za-z0-9_.-]+)\s+"
                r"is\s+patched",
                user_text,
            )
            if new_job_m:
                target_job = new_job_m.group(1)
                for match in re.finditer(
                    r"\{\s*\"id\"\s*:\s*(\d+)\s*,\s*\"fact\"\s*:\s*\"([^\"]+)\"",
                    user_text,
                ):
                    idx = int(match.group(1))
                    fact_txt = match.group(2)
                    if (
                        f"Active configuration profile for {target_job}"
                        in fact_txt
                        and "baseline" in fact_txt
                    ):
                        contradicted.append(idx)
            return {
                "duplicate_facts": duplicates,
                "contradicted_facts": contradicted,
            }

        if model_name == "EdgeTimestamps":
            return {"valid_at": valid_at, "invalid_at": None}

        if model_name == "BatchEdgeTimestamps":
            return {"timestamps": [{"valid_at": valid_at, "invalid_at": None}]}

        if model_name == "Summary":
            return {"summary": f"Spark 3.5 entity {job_id} ({variant})."}

        if model_name == "SummaryDescription":
            return {"description": f"Spark 3.5 workload {job_id}."}

        if model_name == "SummarizedEntities":
            return {"summaries": []}

        if model_name in (
            "EntitySubtypeClassification",
            "EdgeSubtypeClassification",
        ):
            return {"subtype_index": 0}

        if model_name == "SagaSummary":
            return {"summary": f"Optimization history for {job_id}."}

        if response_model is not None:
            fallback: dict[str, Any] = {}
            for fname, finfo in response_model.model_fields.items():
                if finfo.default is not None:
                    fallback[fname] = finfo.default
                else:
                    fallback[fname] = ""
            return fallback

        return {"content": full_text[:120]}


class BiTemporalMemoryStore:
    """Tenant-isolated Graphiti bi-temporal memory over Neo4j 5.x CE."""

    def __init__(self, settings: Settings | None = None) -> None:
        """Initialize Graphiti with Neo4jDriver and local CPU ONNX adapters.

        Args:
            settings: Optional Settings override.
        """
        self._settings = settings or get_settings()
        self._driver = Neo4jDriver(
            uri=self._settings.neo4j_uri,
            user=self._settings.neo4j_user,
            password=self._settings.neo4j_password,
        )
        llm_client = DeterministicSparkLLMClient()
        transport = LLMTransport(
            llm_client, models=["optz-deterministic-extractor"]
        )
        runtime = LLMRuntime(
            model=transport.model("optz-deterministic-extractor")
        )
        embedder = FastEmbedGraphitiEmbedder(
            model_name=self._settings.fastembed_dense_model,
            cache_dir=self._settings.fastembed_cache_dir,
        )
        cross_encoder = FastEmbedGraphitiReranker(
            model_name=self._settings.fastembed_reranker_model,
            cache_dir=self._settings.fastembed_cache_dir,
        )
        self._graphiti = Graphiti(
            graph_driver=self._driver,
            embedder=embedder,
            cross_encoder=cross_encoder,
            llm_runtime=runtime,
        )
        self._indices_ready = False

    async def initialize(self) -> None:
        """Create required Graphiti Neo4j indices and constraints once."""
        if not self._indices_ready:
            await self._graphiti.build_indices_and_constraints()
            self._indices_ready = True

    async def close(self) -> None:
        """Close the underlying Graphiti Neo4j driver."""
        close_fn: Any = self._graphiti.close
        await close_fn()

    async def record_telemetry_run(
        self,
        group_id: str,
        report: TelemetryReport,
        reference_time: datetime | None = None,
    ) -> dict[str, Any]:
        """Store a scrubbed Spark 3.5 TelemetryReport as a bi-temporal episode.

        Args:
            group_id: Strict tenant or workspace isolation key.
            report: Scrubbed DuckDB TelemetryReport.
            reference_time: Real-world event timestamp (defaults to UTC now).

        Returns:
            Summary of created episode, entities, and edges.
        """
        await self.initialize()
        ref_ts = reference_time or datetime.now(UTC)
        job_id = report.job_id or report.application.app_name
        body = json.dumps(
            {
                "job_id": job_id,
                "app_id": report.application.app_id,
                "variant": report.run_variant,
                "spark_version": report.application.spark_version,
                "duration_ms": round(report.application.duration_ms, 2),
                "disk_spill_bytes": report.efficiency.total_disk_spill_bytes,
                "gc_overhead_pct": report.efficiency.gc_overhead_pct,
                "rules": [f.rule_id for f in report.findings],
                "bottlenecks": [f.bottleneck_id.value for f in report.findings],
                "reference_time": ref_ts.isoformat(),
            }
        )
        result = await self._graphiti.add_episode(
            name=f"{job_id}-{report.run_variant}-{report.application.app_id}",
            episode_body=body,
            source_description="optz-spark telemetry pipeline",
            reference_time=ref_ts,
            source=EpisodeType.json,
            group_id=group_id,
        )
        logger.info(
            "graphiti_episode_recorded",
            group_id=group_id,
            job_id=job_id,
            variant=report.run_variant,
            nodes=len(result.nodes),
            edges=len(result.edges),
        )
        return {
            "group_id": group_id,
            "episode_uuid": result.episode.uuid,
            "node_count": len(result.nodes),
            "edge_count": len(result.edges),
        }

    async def search_history(
        self, group_id: str, query: str, limit: int = 10
    ) -> list[dict[str, Any]]:
        """Retrieve tenant-isolated bi-temporal facts matching query.

        Args:
            group_id: Strict tenant isolation identifier.
            query: Natural-language or job-ID history query.
            limit: Maximum number of edges to return.

        Returns:
            List of bi-temporal edge facts with ``valid_at`` and ``invalid_at``.
        """
        await self.initialize()
        results = await self._graphiti.search(
            query=query,
            group_ids=[group_id],
            limit=limit,
        )
        edges: Any = getattr(results, "edges", results)
        output: list[dict[str, Any]] = []
        for edge in edges:
            valid_ts = getattr(edge, "valid_at", None)
            invalid_ts = getattr(edge, "invalid_at", None)
            output.append(
                {
                    "uuid": str(getattr(edge, "uuid", "")),
                    "group_id": str(getattr(edge, "group_id", "")),
                    "name": str(getattr(edge, "name", "")),
                    "fact": str(getattr(edge, "fact", "")),
                    "valid_at": (
                        valid_ts.isoformat() if valid_ts is not None else None
                    ),
                    "invalid_at": (
                        invalid_ts.isoformat()
                        if invalid_ts is not None
                        else None
                    ),
                }
            )
        return output
