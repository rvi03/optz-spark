"""Qdrant Hybrid RAG engine (BGE dense + BM25 sparse + RRF + BGE reranker)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastembed import SparseTextEmbedding, TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder
from qdrant_client import QdrantClient, models

from optz_spark.config import Settings, get_settings
from optz_spark.contracts import CitationSpan
from optz_spark.logging_utils import get_logger
from optz_spark.rag.chunker import DocChunk, chunk_spark_markdown
from optz_spark.rag.fetcher import fetch_spark_35_docs

logger = get_logger(__name__)

DENSE_VECTOR_NAME = "dense_bge"
SPARSE_VECTOR_NAME = "sparse_bm25"
_DENSE_DIM = 768
_UPSERT_BATCH_SIZE = 64


@dataclass(frozen=True)
class RetrievalResult:
    """Result returned by hybrid search and corrective RAG verification."""

    query: str
    effective_query: str
    sufficient: bool
    reformulated: bool
    citations: list[CitationSpan]


class SparkDocsHybridRAG:
    """Hybrid Vector + BM25 + Cross-Encoder RAG over Spark 3.5 documentation."""

    def __init__(self, settings: Settings | None = None) -> None:
        """Initialize Qdrant client and lazy-loaded CPU ONNX fastembed models.

        Args:
            settings: Optional Settings override.
        """
        self._settings = settings or get_settings()
        self._client = QdrantClient(
            url=self._settings.qdrant_url,
            timeout=self._settings.qdrant_timeout_seconds,
            check_compatibility=False,
        )
        self._collection = self._settings.qdrant_collection
        self._dense_model: TextEmbedding | None = None
        self._sparse_model: SparseTextEmbedding | None = None
        self._reranker: TextCrossEncoder | None = None

    def _get_dense_model(self) -> TextEmbedding:
        if self._dense_model is None:
            self._dense_model = TextEmbedding(
                model_name=self._settings.fastembed_dense_model,
                cache_dir=self._settings.fastembed_cache_dir,
            )
        return self._dense_model

    def _get_sparse_model(self) -> SparseTextEmbedding:
        if self._sparse_model is None:
            self._sparse_model = SparseTextEmbedding(
                model_name=self._settings.fastembed_sparse_model,
                cache_dir=self._settings.fastembed_cache_dir,
            )
        return self._sparse_model

    def _get_reranker(self) -> TextCrossEncoder:
        if self._reranker is None:
            self._reranker = TextCrossEncoder(
                model_name=self._settings.fastembed_reranker_model,
                cache_dir=self._settings.fastembed_cache_dir,
            )
        return self._reranker

    def ensure_collection(self, recreate: bool = False) -> None:
        """Create the single hybrid Qdrant collection with payload indices.

        Args:
            recreate: Drop and recreate the collection when True.
        """
        exists = self._client.collection_exists(self._collection)
        if exists and recreate:
            self._client.delete_collection(self._collection)
            exists = False

        if not exists:
            self._client.create_collection(
                collection_name=self._collection,
                vectors_config={
                    DENSE_VECTOR_NAME: models.VectorParams(
                        size=_DENSE_DIM,
                        distance=models.Distance.COSINE,
                    )
                },
                sparse_vectors_config={
                    SPARSE_VECTOR_NAME: models.SparseVectorParams(
                        modifier=models.Modifier.IDF
                    )
                },
            )
            for field_name in (
                "spark_version",
                "doc_file",
                "config_keys",
                "bottleneck_ids",
                "chunk_type",
            ):
                self._client.create_payload_index(
                    collection_name=self._collection,
                    field_name=field_name,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                )
            logger.info(
                "qdrant_collection_created", collection=self._collection
            )

    def ingest_docs_dir(
        self,
        docs_dir: Path,
        fetch_if_missing: bool = True,
        recreate: bool = False,
    ) -> dict[str, int]:
        """Chunk and index official apache/spark branch-3.5 docs into Qdrant.

        Args:
            docs_dir: Local directory holding ``branch-3.5`` Markdown files.
            fetch_if_missing: Download from GitHub if files are absent.
            recreate: Recreate Qdrant collection before indexing.

        Returns:
            Summary counts of files processed and chunks indexed.
        """
        if fetch_if_missing:
            doc_paths = fetch_spark_35_docs(docs_dir)
        else:
            doc_paths = sorted(docs_dir.glob("*.md"))

        all_chunks: list[DocChunk] = []
        for path in doc_paths:
            all_chunks.extend(chunk_spark_markdown(path))

        self.ensure_collection(recreate=recreate)
        dense_model = self._get_dense_model()
        sparse_model = self._get_sparse_model()

        indexed = 0
        for start in range(0, len(all_chunks), _UPSERT_BATCH_SIZE):
            batch = all_chunks[start : start + _UPSERT_BATCH_SIZE]
            texts = [c.text for c in batch]
            dense_vecs = list(dense_model.embed(texts))
            sparse_vecs = list(sparse_model.embed(texts))

            points: list[models.PointStruct] = []
            for chunk, d_vec, s_vec in zip(
                batch, dense_vecs, sparse_vecs, strict=True
            ):
                point_uuid = str(uuid.uuid5(uuid.NAMESPACE_URL, chunk.chunk_id))
                points.append(
                    models.PointStruct(
                        id=point_uuid,
                        vector={
                            DENSE_VECTOR_NAME: [
                                float(x) for x in d_vec.tolist()
                            ],
                            SPARSE_VECTOR_NAME: models.SparseVector(
                                indices=[
                                    int(i) for i in s_vec.indices.tolist()
                                ],
                                values=[
                                    float(v) for v in s_vec.values.tolist()
                                ],
                            ),
                        },
                        payload={
                            "chunk_id": chunk.chunk_id,
                            "doc_file": chunk.doc_file,
                            "section_anchor": chunk.section_anchor,
                            "section_breadcrumb": chunk.section_breadcrumb,
                            "spark_version": chunk.spark_version,
                            "chunk_type": chunk.chunk_type,
                            "has_code_block": chunk.has_code_block,
                            "config_keys": chunk.config_keys,
                            "bottleneck_ids": chunk.bottleneck_ids,
                            "text": chunk.text,
                        },
                    )
                )

            self._client.upsert(
                collection_name=self._collection,
                points=points,
                wait=True,
            )
            indexed += len(points)

        config_rows = sum(1 for c in all_chunks if c.chunk_type == "config_row")
        logger.info(
            "qdrant_docs_ingested",
            collection=self._collection,
            files=len(doc_paths),
            total_chunks=indexed,
            config_rows=config_rows,
        )
        return {
            "files": len(doc_paths),
            "total_chunks": indexed,
            "config_rows": config_rows,
        }

    def hybrid_search(
        self,
        query: str,
        top_k: int = 5,
        prefetch_limit: int = 20,
        config_key: str | None = None,
        bottleneck_id: str | None = None,
        doc_file: str | None = None,
    ) -> list[CitationSpan]:
        """Run Dense + Sparse BM25 RRF fusion followed by cross-encoder rerank.

        Always enforces strict ``spark_version == "3.5"`` metadata filtering.

        Args:
            query: User or agent search query.
            top_k: Number of reranked citation spans to return.
            prefetch_limit: Candidates fetched per retrieval branch before RRF.
            config_key: Optional exact Spark config key metadata filter.
            bottleneck_id: Optional bottleneck family filter (e.g. ``BN-01``).
            doc_file: Optional exact documentation file filter.

        Returns:
            Top-K reranked verifiable CitationSpan objects.
        """
        must_conditions: list[models.Condition] = [
            models.FieldCondition(
                key="spark_version",
                match=models.MatchValue(value="3.5"),
            )
        ]
        if config_key:
            must_conditions.append(
                models.FieldCondition(
                    key="config_keys",
                    match=models.MatchValue(value=config_key),
                )
            )
        if bottleneck_id:
            must_conditions.append(
                models.FieldCondition(
                    key="bottleneck_ids",
                    match=models.MatchValue(value=bottleneck_id),
                )
            )
        if doc_file:
            must_conditions.append(
                models.FieldCondition(
                    key="doc_file",
                    match=models.MatchValue(value=doc_file),
                )
            )
        q_filter = models.Filter(must=must_conditions)

        dense_vec = next(iter(self._get_dense_model().embed([query])))
        sparse_vec = next(iter(self._get_sparse_model().embed([query])))
        sparse_query = models.SparseVector(
            indices=[int(i) for i in sparse_vec.indices.tolist()],
            values=[float(v) for v in sparse_vec.values.tolist()],
        )

        response = self._client.query_points(
            collection_name=self._collection,
            prefetch=[
                models.Prefetch(
                    query=[float(x) for x in dense_vec.tolist()],
                    using=DENSE_VECTOR_NAME,
                    filter=q_filter,
                    limit=prefetch_limit,
                ),
                models.Prefetch(
                    query=sparse_query,
                    using=SPARSE_VECTOR_NAME,
                    filter=q_filter,
                    limit=prefetch_limit,
                ),
            ],
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            limit=prefetch_limit,
            with_payload=True,
        )
        candidates = response.points
        if not candidates:
            return []

        passages = [
            str((pt.payload or {}).get("text", "")) for pt in candidates
        ]
        rerank_scores = list(self._get_reranker().rerank(query, passages))

        ranked: list[tuple[float, dict[str, Any]]] = []
        for pt, score in zip(candidates, rerank_scores, strict=True):
            payload = dict(pt.payload or {})
            ranked.append((float(score), payload))
        ranked.sort(key=lambda item: item[0], reverse=True)

        citations: list[CitationSpan] = []
        for score, payload in ranked[:top_k]:
            citations.append(
                CitationSpan(
                    doc_file=str(payload.get("doc_file", "")),
                    section_anchor=str(payload.get("section_anchor", "#top")),
                    section_breadcrumb=str(
                        payload.get("section_breadcrumb", "")
                    ),
                    spark_version=str(payload.get("spark_version", "3.5")),
                    config_keys=[
                        str(k) for k in (payload.get("config_keys") or [])
                    ],
                    snippet=str(payload.get("text", ""))[:500],
                    score=round(score, 4),
                )
            )
        return citations

    def retrieve_with_crag(
        self,
        query: str,
        top_k: int = 5,
        min_score: float = -2.0,
        bottleneck_id: str | None = None,
    ) -> RetrievalResult:
        """Perform Corrective RAG sufficiency grading and query expansion.

        Args:
            query: Initial search query.
            top_k: Maximum citations to return.
            min_score: Minimum cross-encoder logit threshold for sufficiency.
            bottleneck_id: Optional bottleneck hint for fallback expansion.

        Returns:
            RetrievalResult containing graded citations and reformulation flag.
        """
        initial = self.hybrid_search(
            query=query, top_k=top_k, bottleneck_id=bottleneck_id
        )
        if initial and initial[0].score >= min_score:
            return RetrievalResult(
                query=query,
                effective_query=query,
                sufficient=True,
                reformulated=False,
                citations=initial,
            )

        expanded_query = f"Apache Spark 3.5 configuration tuning {query}"
        retry = self.hybrid_search(query=expanded_query, top_k=top_k)
        sufficient = bool(retry and retry[0].score >= min_score)
        return RetrievalResult(
            query=query,
            effective_query=expanded_query,
            sufficient=sufficient,
            reformulated=True,
            citations=retry or initial,
        )

    def collection_point_count(self) -> int:
        """Return total indexed chunk count in the Qdrant collection."""
        info = self._client.get_collection(self._collection)
        return int(info.points_count or 0)
