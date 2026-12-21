"""Official apache/spark branch-3.5 Markdown documentation fetcher."""

from __future__ import annotations

from pathlib import Path

import httpx

from optz_spark.logging_utils import get_logger

logger = get_logger(__name__)

SPARK_35_REPO_BASE = "https://raw.githubusercontent.com/apache/spark/branch-3.5"

SPARK_35_DOC_FILES: tuple[str, ...] = (
    "docs/configuration.md",
    "docs/sql-performance-tuning.md",
    "docs/sql-data-sources-parquet.md",
    "docs/sql-pyspark-pandas-with-arrow.md",
    "docs/tuning.md",
    "docs/monitoring.md",
    "docs/job-scheduling.md",
    "docs/running-on-kubernetes.md",
    "docs/running-on-yarn.md",
    "docs/rdd-programming-guide.md",
    "python/docs/source/user_guide/sql/arrow_pandas.rst",
)


def fetch_spark_35_docs(
    dest_dir: Path,
    doc_files: tuple[str, ...] = SPARK_35_DOC_FILES,
    force: bool = False,
) -> list[Path]:
    """Download official apache/spark branch-3.5 docs into dest_dir.

    Args:
        dest_dir: Directory where documentation files will be cached.
        doc_files: Repo-relative paths under ``apache/spark/branch-3.5``.
        force: Re-download even if cached locally.

    Returns:
        List of local Paths to downloaded documentation files.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        for rel_path in doc_files:
            filename = Path(rel_path).name
            target = dest_dir / filename
            if target.exists() and not force and target.stat().st_size > 100:
                paths.append(target)
                continue
            url = f"{SPARK_35_REPO_BASE}/{rel_path}"
            resp = client.get(url)
            resp.raise_for_status()
            target.write_text(resp.text, encoding="utf-8")
            logger.info(
                "spark_35_doc_fetched",
                doc_file=rel_path,
                bytes=len(resp.content),
            )
            paths.append(target)
    return paths
