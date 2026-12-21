"""Hybrid Qdrant RAG exports for official apache/spark branch-3.5 docs."""

from optz_spark.rag.chunker import DocChunk, chunk_spark_markdown
from optz_spark.rag.fetcher import SPARK_35_DOC_FILES, fetch_spark_35_docs
from optz_spark.rag.qdrant_rag import RetrievalResult, SparkDocsHybridRAG

__all__ = [
    "SPARK_35_DOC_FILES",
    "DocChunk",
    "RetrievalResult",
    "SparkDocsHybridRAG",
    "chunk_spark_markdown",
    "fetch_spark_35_docs",
]
