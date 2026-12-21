"""Unit tests for markdown-it-py structure-aware Spark 3.5 doc chunker."""

from __future__ import annotations

from pathlib import Path

from optz_spark.rag.chunker import chunk_spark_markdown


def test_chunker_splits_html_and_markdown_config_tables_atomically(
    tmp_path: Path,
) -> None:
    sample_md = tmp_path / "sql-performance-tuning.md"
    sample_md.write_text(
        """---
title: SQL Performance Tuning
---

## Adaptive Query Execution

### Optimizing Skew Join

AQE dynamically handles skew in sort-merge join by splitting skewed partitions.

<table class="spark-config-table">
<tr><th>Property Name</th><th>Default</th><th>Meaning</th></tr>
<tr>
  <td><code>spark.sql.adaptive.skewJoin.enabled</code></td>
  <td>true</td>
  <td>When true, Spark dynamically handles skew in sort-merge join.</td>
</tr>
<tr>
  <td><code>spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes</code></td>
  <td>256MB</td>
  <td>A partition is considered skewed if its size exceeds this threshold.</td>
</tr>
</table>

```python
spark.conf.set("spark.sql.adaptive.skewJoin.enabled", "true")
```
""",
        encoding="utf-8",
    )

    chunks = chunk_spark_markdown(sample_md)
    config_chunks = [c for c in chunks if c.chunk_type == "config_row"]
    code_chunks = [c for c in chunks if c.chunk_type == "code_example"]

    assert len(config_chunks) == 2
    assert len(code_chunks) == 1
    assert code_chunks[0].has_code_block is True
    assert all(c.spark_version == "3.5" for c in chunks)
    assert all(c.section_anchor == "#optimizing-skew-join" for c in chunks)
    assert any(
        "spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes"
        in c.config_keys
        for c in config_chunks
    )
    assert all(
        "Adaptive Query Execution > Optimizing Skew Join"
        in c.section_breadcrumb
        for c in chunks
    )
