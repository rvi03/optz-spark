"""Structure-aware markdown-it-py chunker for apache/spark branch-3.5 docs."""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass, field
from pathlib import Path

from markdown_it import MarkdownIt

_FRONTMATTER_RE = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.DOTALL)
_LIQUID_TAG_RE = re.compile(r"\{%.*?%\}|\{\{.*?\}\}", re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_HTML_ROW_RE = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.IGNORECASE | re.DOTALL)
_HTML_CELL_RE = re.compile(
    r"<t[hd]\b[^>]*>(.*?)</t[hd]>", re.IGNORECASE | re.DOTALL
)
_SPARK_KEY_RE = re.compile(r"\bspark\.[a-zA-Z0-9._-]+\b")
_ANCHOR_STRIP_RE = re.compile(r"[^a-z0-9\s-]")
_WHITESPACE_RE = re.compile(r"\s+")

_BOTTLENECK_KEYWORDS: dict[str, tuple[str, ...]] = {
    "BN-01": ("skew", "skewjoin", "skewedpartition", "rebalance"),
    "BN-02": (
        "spill",
        "memory.fraction",
        "storagefraction",
        "sortbeforerepartition",
    ),
    "BN-03": (
        "shuffle",
        "coalescepartitions",
        "advisorypartitionsize",
        "bypassmergethreshold",
        "maxsizeinflight",
    ),
    "BN-04": ("broadcast", "autobroadcastjointhreshold", "shuffledhashjoin"),
    "BN-05": (
        "garbage collection",
        "gc ",
        "memoryoverhead",
        "offheap",
        "kryo",
    ),
    "BN-06": (
        "maxpartitionbytes",
        "opencostinbytes",
        "maxrecordsperfile",
        "mergeschema",
    ),
    "BN-07": (
        "crossjoin",
        "filterpushdown",
        "vectorizedreader",
        "dynamicpartitionpruning",
        "cbo",
    ),
    "BN-08": (
        "dynamicallocation",
        "shuffletracking",
        "network.timeout",
        "heartbeatinterval",
        "maxresultsize",
    ),
    "BN-09": ("pythonudf", "arrow", "pandas", "serializer", "pyspark.memory"),
    "BN-10": ("cache", "persist", "storagelevel", "unpersist", "inmemory"),
}


@dataclass(frozen=True)
class DocChunk:
    """Atomic, citation-ready chunk extracted from Spark 3.5 documentation."""

    chunk_id: str
    doc_file: str
    section_anchor: str
    section_breadcrumb: str
    spark_version: str
    chunk_type: str
    has_code_block: bool
    text: str
    config_keys: list[str] = field(default_factory=list)
    bottleneck_ids: list[str] = field(default_factory=list)


def _slugify_anchor(heading: str) -> str:
    """Convert a Markdown heading into a Kramdown/GitHub section anchor."""
    cleaned = _HTML_TAG_RE.sub("", heading)
    cleaned = cleaned.replace("`", "").strip().lower()
    cleaned = _ANCHOR_STRIP_RE.sub("", cleaned)
    slug = re.sub(r"\s+", "-", cleaned).strip("-")
    return f"#{slug}" if slug else "#top"


def _clean_html_cell(raw_cell: str) -> str:
    """Strip HTML tags and normalize whitespace inside a config table cell."""
    text = _LIQUID_TAG_RE.sub(" ", raw_cell)
    text = _HTML_TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def _extract_config_keys(text: str) -> list[str]:
    """Return sorted unique spark.* configuration keys present in text."""
    keys = {
        k.rstrip(".")
        for k in _SPARK_KEY_RE.findall(text)
        if len(k) > 7 and not k.endswith("..")
    }
    return sorted(keys)


def _infer_bottlenecks(text: str, config_keys: list[str]) -> list[str]:
    """Infer relevant Spark 3.5 bottleneck family tags for a chunk."""
    haystack = f"{text} {' '.join(config_keys)}".lower()
    matched = [
        bn_id
        for bn_id, terms in _BOTTLENECK_KEYWORDS.items()
        if any(term in haystack for term in terms)
    ]
    return sorted(matched)


def _make_chunk(
    doc_file: str,
    anchor: str,
    breadcrumb: str,
    chunk_type: str,
    text: str,
    has_code_block: bool,
    seq: int,
) -> DocChunk:
    """Construct a deterministically-IDed DocChunk with extracted metadata."""
    body = text.strip()
    config_keys = _extract_config_keys(body)
    bottlenecks = _infer_bottlenecks(f"{breadcrumb} {body}", config_keys)
    digest = hashlib.sha256(
        f"{doc_file}|{anchor}|{chunk_type}|{seq}|{body[:200]}".encode()
    ).hexdigest()[:24]
    return DocChunk(
        chunk_id=digest,
        doc_file=doc_file,
        section_anchor=anchor,
        section_breadcrumb=breadcrumb,
        spark_version="3.5",
        chunk_type=chunk_type,
        has_code_block=has_code_block,
        text=body,
        config_keys=config_keys,
        bottleneck_ids=bottlenecks,
    )


def _extract_html_table_chunks(
    html_block: str,
    doc_file: str,
    anchor: str,
    breadcrumb: str,
    seq_start: int,
) -> list[DocChunk]:
    """Split Spark HTML configuration tables into 1 atomic chunk per row."""
    rows = _HTML_ROW_RE.findall(html_block)
    if not rows:
        return []

    headers: list[str] = []
    chunks: list[DocChunk] = []
    seq = seq_start
    for row_html in rows:
        cells = [_clean_html_cell(c) for c in _HTML_CELL_RE.findall(row_html)]
        if not cells:
            continue
        if "<th" in row_html.lower() and not headers:
            headers = cells
            continue
        if headers and len(headers) == len(cells):
            parts = [
                f"{hdr}: {val}"
                for hdr, val in zip(headers, cells, strict=True)
                if val
            ]
            row_text = f"[{breadcrumb}] " + " | ".join(parts)
        else:
            row_text = f"[{breadcrumb}] " + " | ".join(c for c in cells if c)
        if len(row_text) < 20:
            continue
        chunks.append(
            _make_chunk(
                doc_file=doc_file,
                anchor=anchor,
                breadcrumb=breadcrumb,
                chunk_type="config_row",
                text=row_text,
                has_code_block=False,
                seq=seq,
            )
        )
        seq += 1
    return chunks


def _chunk_spark_rst(doc_path: Path, max_prose_chars: int) -> list[DocChunk]:
    """Chunk an official Spark 3.5 PySpark RST guide preserving headings."""
    raw = doc_path.read_text(encoding="utf-8")
    # Rejoin Spark RST inline code literals wrapped across lines (for example
    # ``spark.sql\n.execution.pythonUDF.arrow.enabled``).
    raw = re.sub(
        r"``([^`]+?)``",
        lambda m: "``" + re.sub(r"\s*\n\s*", "", m.group(1)) + "``",
        raw,
    )
    doc_file = f"docs/{doc_path.name}"
    if doc_path.name in ("arrow_pandas.rst", "python_udf.rst"):
        doc_file = "docs/sql-pyspark-pandas-with-arrow.md"

    lines = raw.splitlines()
    title = doc_path.stem.replace("_", " ").title()
    heading_stack: list[tuple[int, str]] = [(0, title)]
    current_anchor = "#top"
    buf: list[str] = []
    chunks: list[DocChunk] = []
    seq = 0
    underline_level = {"=": 1, "-": 2, "~": 3, "^": 4}

    def _breadcrumb() -> str:
        return " > ".join(t for _, t in heading_stack)

    def _flush() -> None:
        nonlocal seq
        text = "\n".join(buf).strip()
        buf.clear()
        if len(text) < 25:
            return
        has_code = ".. code-block::" in text
        ctype = "code_example" if has_code else "prose"
        chunks.append(
            _make_chunk(
                doc_file=doc_file,
                anchor=current_anchor,
                breadcrumb=_breadcrumb(),
                chunk_type=ctype,
                text=f"[{_breadcrumb()}]\n{text}",
                has_code_block=has_code,
                seq=seq,
            )
        )
        seq += 1

    idx = 0
    while idx < len(lines):
        line = lines[idx]
        if (
            idx + 1 < len(lines)
            and line.strip()
            and lines[idx + 1].strip()
            and len(set(lines[idx + 1].strip())) == 1
            and lines[idx + 1].strip()[0] in underline_level
            and len(lines[idx + 1].strip()) >= min(len(line.strip()), 3)
        ):
            _flush()
            lvl = underline_level[lines[idx + 1].strip()[0]]
            heading = line.strip()
            while heading_stack and heading_stack[-1][0] >= lvl:
                heading_stack.pop()
            heading_stack.append((lvl, heading))
            current_anchor = _slugify_anchor(heading)
            idx += 2
            continue
        buf.append(line)
        if sum(len(x) for x in buf) >= max_prose_chars and not line.strip():
            _flush()
        idx += 1

    _flush()
    return chunks


def chunk_spark_markdown(
    doc_path: Path, max_prose_chars: int = 1200
) -> list[DocChunk]:
    """Chunk an apache/spark branch-3.5 Markdown or RST file.

    Splits configuration tables (both Markdown and HTML) into one atomic chunk
    per row, keeps fenced code blocks completely intact, and attaches heading
    breadcrumbs and exact section anchors to every chunk.

    Args:
        doc_path: Path to a local Spark 3.5 documentation file.
        max_prose_chars: Soft character limit for merging adjacent prose blocks.

    Returns:
        List of atomic DocChunk instances.
    """
    if doc_path.suffix.lower() == ".rst":
        return _chunk_spark_rst(doc_path, max_prose_chars)

    raw = doc_path.read_text(encoding="utf-8")
    doc_file = f"docs/{doc_path.name}"
    title_match = re.search(r"^title:\s*(.+)$", raw[:1000], re.MULTILINE)
    doc_title = (
        title_match.group(1).strip().strip('"').strip("'")
        if title_match
        else doc_path.stem.replace("-", " ").title()
    )

    body = _FRONTMATTER_RE.sub("", raw)
    md = MarkdownIt("commonmark").enable("table")
    tokens = md.parse(body)

    heading_stack: list[tuple[int, str]] = [(0, doc_title)]
    current_anchor = "#top"
    prose_buf: list[str] = []
    chunks: list[DocChunk] = []
    seq = 0

    def _breadcrumb() -> str:
        return " > ".join(text for _, text in heading_stack)

    def _flush_prose() -> None:
        nonlocal seq
        if not prose_buf:
            return
        combined = "\n\n".join(prose_buf).strip()
        prose_buf.clear()
        if len(combined) < 25:
            return
        chunks.append(
            _make_chunk(
                doc_file=doc_file,
                anchor=current_anchor,
                breadcrumb=_breadcrumb(),
                chunk_type="prose",
                text=f"[{_breadcrumb()}]\n{combined}",
                has_code_block=False,
                seq=seq,
            )
        )
        seq += 1

    i = 0
    total = len(tokens)
    while i < total:
        tok = tokens[i]

        if tok.type == "heading_open":
            _flush_prose()
            level = int(tok.tag[1]) if len(tok.tag) > 1 else 2
            heading_text = ""
            if i + 1 < total and tokens[i + 1].type == "inline":
                heading_text = _clean_html_cell(tokens[i + 1].content)
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            if heading_text:
                heading_stack.append((level, heading_text))
                current_anchor = _slugify_anchor(heading_text)
            i += 3
            continue

        if tok.type == "fence":
            _flush_prose()
            code_text = tok.content.strip()
            if code_text:
                lang = tok.info.strip()
                fenced = f"[{_breadcrumb()}]\n```{lang}\n{code_text}\n```"
                chunks.append(
                    _make_chunk(
                        doc_file=doc_file,
                        anchor=current_anchor,
                        breadcrumb=_breadcrumb(),
                        chunk_type="code_example",
                        text=fenced,
                        has_code_block=True,
                        seq=seq,
                    )
                )
                seq += 1
            i += 1
            continue

        if tok.type == "table_open":
            _flush_prose()
            headers: list[str] = []
            in_head = False
            curr_row: list[str] = []
            i += 1
            while i < total and tokens[i].type != "table_close":
                sub = tokens[i]
                if sub.type == "thead_open":
                    in_head = True
                elif sub.type == "thead_close":
                    in_head = False
                elif sub.type == "tr_open":
                    curr_row = []
                elif sub.type == "inline":
                    curr_row.append(_clean_html_cell(sub.content))
                elif sub.type == "tr_close":
                    if in_head and not headers:
                        headers = curr_row
                    elif curr_row:
                        if headers and len(headers) == len(curr_row):
                            row_str = f"[{_breadcrumb()}] " + " | ".join(
                                f"{h}: {v}"
                                for h, v in zip(headers, curr_row, strict=True)
                                if v
                            )
                        else:
                            row_str = f"[{_breadcrumb()}] " + " | ".join(
                                c for c in curr_row if c
                            )
                        if len(row_str) >= 20:
                            chunks.append(
                                _make_chunk(
                                    doc_file=doc_file,
                                    anchor=current_anchor,
                                    breadcrumb=_breadcrumb(),
                                    chunk_type="config_row",
                                    text=row_str,
                                    has_code_block=False,
                                    seq=seq,
                                )
                            )
                            seq += 1
                i += 1
            i += 1
            continue

        if tok.type == "html_block":
            content = tok.content
            if "<table" in content.lower() or "<tr" in content.lower():
                _flush_prose()
                html_chunks = _extract_html_table_chunks(
                    content, doc_file, current_anchor, _breadcrumb(), seq
                )
                chunks.extend(html_chunks)
                seq += len(html_chunks)
            else:
                cleaned = _clean_html_cell(content)
                if len(cleaned) >= 30:
                    prose_buf.append(cleaned)
                    if sum(len(p) for p in prose_buf) >= max_prose_chars:
                        _flush_prose()
            i += 1
            continue

        if tok.type == "inline":
            cleaned = _clean_html_cell(tok.content)
            if cleaned:
                prose_buf.append(cleaned)
                if sum(len(p) for p in prose_buf) >= max_prose_chars:
                    _flush_prose()
            i += 1
            continue

        i += 1

    _flush_prose()
    return chunks
