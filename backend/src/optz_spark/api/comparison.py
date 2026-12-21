"""Before-vs-After run comparison builder (telemetry, configs, code diff)."""

from __future__ import annotations

import ast
import difflib
import json
import textwrap
from pathlib import Path
from typing import Any, Literal

from optz_spark.agents.recommendations import RULE_PATCH_TEMPLATES
from optz_spark.api.schemas import (
    BeforeAfterComparison,
    CodeFixComparison,
    ComparisonConfigItem,
    ComparisonMetrics,
    ConfigFixComparison,
    RunComparisonResponse,
    RunSummaryItem,
    WhatHappenedSummary,
)
from optz_spark.db.models import SparkRunRecord

_TUNING_CONFIG_PREFIXES: tuple[str, ...] = (
    "spark.sql.",
    "spark.memory.",
    "spark.serializer",
    "spark.io.compression.",
    "spark.shuffle.",
    "spark.executor.memory",
    "spark.executor.cores",
    "spark.executor.instances",
    "spark.driver.memory",
    "spark.kryo",
)


def _parse_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _is_variant_patched_test(node: ast.expr) -> bool:
    """Return True if AST test is ``args.variant == 'patched'``."""
    if not isinstance(node, ast.Compare):
        return False
    if len(node.ops) != 1 or len(node.comparators) != 1:
        return False
    if not isinstance(node.ops[0], ast.Eq):
        return False
    left = node.left
    right = node.comparators[0]
    is_variant_attr = isinstance(left, ast.Attribute) and left.attr == "variant"
    is_patched_const = (
        isinstance(right, ast.Constant) and right.value == "patched"
    )
    return is_variant_attr and is_patched_const


def _slice_stmt_block(source_lines: list[str], stmts: list[ast.stmt]) -> str:
    """Extract and dedent source lines spanning a list of AST statements."""
    if not stmts:
        return ""
    start = min(s.lineno for s in stmts) - 1
    end = max((s.end_lineno or s.lineno) for s in stmts)
    chunk = "".join(source_lines[start:end])
    return textwrap.dedent(chunk).strip()


def extract_job_code_diff(
    repo_root: Path,
    script_name: str,
) -> tuple[str | None, bool, str, str, str]:
    """Extract baseline vs patched PySpark code snippets and unified diff.

    Inspects ``spark-jobs/<script_name>`` using ``ast`` to pull every
    ``if args.variant == "patched": ... else: ...`` branch cleanly.

    Returns:
        Tuple of ``(relative_script_path, has_code_changes, baseline_code,
        patched_code, unified_diff)``.
    """
    script_path = repo_root / "spark-jobs" / script_name
    rel_path = f"spark-jobs/{script_name}"
    if not script_path.is_file():
        return (None, False, "", "", "")

    try:
        source = script_path.read_text(encoding="utf-8")
        tree = ast.parse(source)
    except (OSError, SyntaxError):
        return (rel_path, False, "", "", "")

    source_lines = source.splitlines(keepends=True)
    baseline_blocks: list[str] = []
    patched_blocks: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.If) and _is_variant_patched_test(node.test):
            patched_chunk = _slice_stmt_block(source_lines, node.body)
            baseline_chunk = (
                _slice_stmt_block(source_lines, node.orelse)
                if node.orelse
                else "# (no additional transform in baseline)"
            )
            if patched_chunk:
                patched_blocks.append(patched_chunk)
                baseline_blocks.append(baseline_chunk)

    if not patched_blocks:
        return (rel_path, False, "", "", "")

    baseline_code = "\n\n".join(baseline_blocks)
    patched_code = "\n\n".join(patched_blocks)
    diff_lines = list(
        difflib.unified_diff(
            baseline_code.splitlines(),
            patched_code.splitlines(),
            fromfile=f"{rel_path} (baseline)",
            tofile=f"{rel_path} (patched)",
            lineterm="",
            n=3,
        )
    )
    unified_diff = "\n".join(diff_lines)
    return (rel_path, True, baseline_code, patched_code, unified_diff)


def _max_stage_skew(telemetry: dict[str, Any]) -> float | None:
    stages = telemetry.get("top_stages")
    if not isinstance(stages, list) or not stages:
        return None
    skews = [
        float(s.get("duration_skew_ratio") or 0.0)
        for s in stages
        if isinstance(s, dict)
    ]
    return round(max(skews), 2) if skews else None


def _pct_reduction(
    before: int | float | None, after: int | float | None
) -> float | None:
    if before is None or after is None or before <= 0:
        return None
    return round(((float(before) - float(after)) / float(before)) * 100.0, 1)


def _extract_tuning_configs(
    telemetry: dict[str, Any],
    fallback_configs: dict[str, str],
) -> dict[str, str]:
    merged: dict[str, str] = dict(fallback_configs)
    raw_cfgs = telemetry.get("spark_configs")
    if isinstance(raw_cfgs, dict):
        for k, v in raw_cfgs.items():
            key = str(k)
            if (
                key.startswith(_TUNING_CONFIG_PREFIXES)
                or key in fallback_configs
            ):
                merged[key] = str(v)
    return merged


def _build_config_fix(
    *,
    baseline_telemetry: dict[str, Any],
    patched_telemetry: dict[str, Any],
    baseline_diagnosis: dict[str, Any],
    job_spec: Any | None,
) -> ConfigFixComparison:
    raw_patch = baseline_diagnosis.get("patch")
    patch_dict: dict[str, Any] = (
        raw_patch if isinstance(raw_patch, dict) else {}
    )
    patch_id = (
        str(patch_dict.get("patch_id")) if patch_dict.get("patch_id") else None
    )
    shacl_validated = bool(patch_dict.get("shacl_validated", False))

    spec_base_cfg: dict[str, str] = (
        dict(job_spec.baseline_configs) if job_spec is not None else {}
    )
    spec_patch_cfg: dict[str, str] = (
        dict(job_spec.patched_configs) if job_spec is not None else {}
    )
    default_doc = (
        job_spec.doc_anchors[0]
        if job_spec is not None and job_spec.doc_anchors
        else None
    )

    ai_by_key: dict[str, dict[str, Any]] = {}
    for ch in patch_dict.get("config_changes") or []:
        if isinstance(ch, dict) and ch.get("config_key"):
            ai_by_key[str(ch["config_key"])] = ch

    base_actual = _extract_tuning_configs(baseline_telemetry, spec_base_cfg)
    patch_actual = _extract_tuning_configs(patched_telemetry, spec_patch_cfg)

    all_keys = sorted(
        set(ai_by_key.keys())
        | set(spec_base_cfg.keys())
        | set(spec_patch_cfg.keys())
        | (
            {
                k
                for k in (set(base_actual.keys()) | set(patch_actual.keys()))
                if base_actual.get(k) != patch_actual.get(k)
            }
            if patched_telemetry
            else set()
        )
    )

    items: list[ComparisonConfigItem] = []
    for key in all_keys:
        ai_ch = ai_by_key.get(key)
        before_val = base_actual.get(key)
        if (
            before_val is None
            and ai_ch is not None
            and ai_ch.get("current_value")
        ):
            before_val = str(ai_ch["current_value"])

        if patched_telemetry and key in patch_actual:
            after_val = patch_actual[key]
            source: Literal["ai_patch", "applied_runtime", "catalog_preset"] = (
                "ai_patch" if ai_ch is not None else "applied_runtime"
            )
        elif ai_ch is not None and ai_ch.get("recommended_value") is not None:
            after_val = str(ai_ch["recommended_value"])
            source = "ai_patch"
        elif key in spec_patch_cfg:
            after_val = spec_patch_cfg[key]
            source = "catalog_preset"
        else:
            continue

        if (before_val or "").strip().lower() == after_val.strip().lower():
            continue

        scope = str(ai_ch.get("scope", "RUNTIME")) if ai_ch else "RUNTIME"
        job_label = (
            str(job_spec.title) if job_spec is not None else "this workload"
        )
        rationale = (
            str(ai_ch.get("rationale", ""))
            if ai_ch and ai_ch.get("rationale")
            else f"Applied Spark 3.5 optimization for {job_label}."
        )
        doc_anchor = (
            str(ai_ch.get("doc_anchor"))
            if ai_ch and ai_ch.get("doc_anchor")
            else default_doc
        )

        items.append(
            ComparisonConfigItem(
                config_key=key,
                before_value=before_val,
                after_value=after_val,
                scope=scope,
                rationale=rationale,
                doc_anchor=doc_anchor,
                source=source,
            )
        )

    flags = [f"--conf {c.config_key}={c.after_value}" for c in items]
    return ConfigFixComparison(
        patch_id=patch_id,
        shacl_validated=shacl_validated,
        changes=items,
        spark_submit_flags=flags,
    )


def build_run_comparison(
    *,
    target_run: SparkRunRecord,
    baseline_rec: SparkRunRecord | None,
    patched_rec: SparkRunRecord | None,
    pair_status: Literal[
        "direct_pair",
        "custom_pair",
        "latest_job_pair",
        "baseline_only",
        "patched_only",
    ],
    comparison: BeforeAfterComparison | None,
    baseline_summary_item: RunSummaryItem | None,
    patched_summary_item: RunSummaryItem | None,
    job_spec: Any | None,
    repo_root: Path,
) -> RunComparisonResponse:
    """Assemble before/after comparison payload with code and config diffs."""
    base_tel = (
        _parse_json_dict(baseline_rec.telemetry_report_json)
        if baseline_rec is not None
        else {}
    )
    patch_tel = (
        _parse_json_dict(patched_rec.telemetry_report_json)
        if patched_rec is not None
        else {}
    )
    base_diag = (
        _parse_json_dict(baseline_rec.diagnosis_report_json)
        if baseline_rec is not None
        else {}
    )
    patch_diag = (
        _parse_json_dict(patched_rec.diagnosis_report_json)
        if patched_rec is not None
        else {}
    )

    raw_base_eff = base_tel.get("efficiency")
    base_eff: dict[str, Any] = (
        raw_base_eff if isinstance(raw_base_eff, dict) else {}
    )
    raw_patch_eff = patch_tel.get("efficiency")
    patch_eff: dict[str, Any] = (
        raw_patch_eff if isinstance(raw_patch_eff, dict) else {}
    )

    base_dur = (
        float(baseline_rec.duration_ms)
        if baseline_rec is not None and baseline_rec.duration_ms > 0
        else None
    )
    patch_dur = (
        float(patched_rec.duration_ms)
        if patched_rec is not None and patched_rec.duration_ms > 0
        else None
    )
    base_spill = (
        int(baseline_rec.disk_spill_bytes) if baseline_rec is not None else None
    )
    patch_spill = (
        int(patched_rec.disk_spill_bytes) if patched_rec is not None else None
    )
    base_mem_spill = (
        int(base_eff.get("total_memory_spill_bytes") or 0) if base_tel else None
    )
    patch_mem_spill = (
        int(patch_eff.get("total_memory_spill_bytes") or 0)
        if patch_tel
        else None
    )
    base_shuf_w = (
        int(base_eff.get("total_shuffle_write_bytes") or 0)
        if base_tel
        else None
    )
    patch_shuf_w = (
        int(patch_eff.get("total_shuffle_write_bytes") or 0)
        if patch_tel
        else None
    )
    base_shuf_r = (
        int(base_eff.get("total_shuffle_read_bytes") or 0) if base_tel else None
    )
    patch_shuf_r = (
        int(patch_eff.get("total_shuffle_read_bytes") or 0)
        if patch_tel
        else None
    )

    def _opt_float(src: dict[str, Any], key: str) -> float | None:
        raw = src.get(key)
        return round(float(raw), 1) if isinstance(raw, (int, float)) else None

    stages_before = (
        list(base_tel.get("top_stages") or [])[:8]
        if isinstance(base_tel.get("top_stages"), list)
        else []
    )
    stages_after = (
        list(patch_tel.get("top_stages") or [])[:8]
        if isinstance(patch_tel.get("top_stages"), list)
        else []
    )

    metrics = ComparisonMetrics(
        baseline_duration_ms=base_dur,
        patched_duration_ms=patch_dur,
        speedup_ratio=comparison.speedup_ratio if comparison else None,
        time_saved_ms=comparison.time_saved_ms if comparison else None,
        time_saved_pct=comparison.time_saved_pct if comparison else None,
        baseline_disk_spill_bytes=base_spill,
        patched_disk_spill_bytes=patch_spill,
        spill_reduction_pct=(
            comparison.spill_reduction_pct
            if comparison
            else _pct_reduction(base_spill, patch_spill)
        ),
        baseline_memory_spill_bytes=base_mem_spill,
        patched_memory_spill_bytes=patch_mem_spill,
        baseline_shuffle_write_bytes=base_shuf_w,
        patched_shuffle_write_bytes=patch_shuf_w,
        shuffle_reduction_pct=_pct_reduction(base_shuf_w, patch_shuf_w),
        baseline_shuffle_read_bytes=base_shuf_r,
        patched_shuffle_read_bytes=patch_shuf_r,
        baseline_cpu_efficiency_pct=_opt_float(base_eff, "cpu_efficiency_pct"),
        patched_cpu_efficiency_pct=_opt_float(patch_eff, "cpu_efficiency_pct"),
        baseline_gc_overhead_pct=_opt_float(base_eff, "gc_overhead_pct"),
        patched_gc_overhead_pct=_opt_float(patch_eff, "gc_overhead_pct"),
        baseline_cluster_utilization_pct=_opt_float(
            base_eff, "cluster_utilization_pct"
        ),
        patched_cluster_utilization_pct=_opt_float(
            patch_eff, "cluster_utilization_pct"
        ),
        baseline_max_skew_ratio=_max_stage_skew(base_tel),
        patched_max_skew_ratio=_max_stage_skew(patch_tel),
        baseline_stage_count=len(base_tel.get("top_stages") or []),
        patched_stage_count=len(patch_tel.get("top_stages") or []),
        baseline_failure_count=int(base_tel.get("failure_count") or 0),
        patched_failure_count=int(patch_tel.get("failure_count") or 0),
    )

    findings_before = (
        list(base_tel.get("findings") or [])
        if isinstance(base_tel.get("findings"), list)
        else []
    )
    findings_after = (
        list(patch_tel.get("findings") or [])
        if isinstance(patch_tel.get("findings"), list)
        else []
    )
    before_bns = {
        str(f.get("bottleneck_id"))
        for f in findings_before
        if isinstance(f, dict) and f.get("bottleneck_id")
    }
    after_bns = {
        str(f.get("bottleneck_id"))
        for f in findings_after
        if isinstance(f, dict) and f.get("bottleneck_id")
    }
    resolved_bns = (
        sorted(before_bns - after_bns) if patched_rec is not None else []
    )
    remaining_bns = sorted(after_bns) if patched_rec is not None else []

    what_happened = WhatHappenedSummary(
        baseline_summary=str(base_diag.get("summary") or ""),
        patched_summary=str(patch_diag.get("summary") or ""),
        root_causes=(
            list(base_diag.get("root_causes") or [])
            if isinstance(base_diag.get("root_causes"), list)
            else []
        ),
        findings_before=findings_before,
        findings_after=findings_after,
        resolved_bottlenecks=resolved_bns,
        remaining_bottlenecks=remaining_bns,
    )

    config_fix = _build_config_fix(
        baseline_telemetry=base_tel,
        patched_telemetry=patch_tel,
        baseline_diagnosis=base_diag,
        job_spec=job_spec,
    )

    script_path: str | None = None
    has_code_changes = False
    baseline_code = ""
    patched_code = ""
    unified_diff = ""
    if job_spec is not None and getattr(job_spec, "script_name", None):
        (
            script_path,
            has_code_changes,
            baseline_code,
            patched_code,
            unified_diff,
        ) = extract_job_code_diff(repo_root, str(job_spec.script_name))

    raw_base_patch = base_diag.get("patch")
    raw_patch_patch = patch_diag.get("patch")
    diag_patch: dict[str, Any] = (
        raw_base_patch
        if isinstance(raw_base_patch, dict)
        else (raw_patch_patch if isinstance(raw_patch_patch, dict) else {})
    )
    code_rewrites = [
        str(rw)
        for rw in (diag_patch.get("code_rewrites") or [])
        if str(rw).strip()
    ]
    tradeoffs = [
        t for t in (diag_patch.get("tradeoffs") or []) if isinstance(t, dict)
    ]

    if not code_rewrites and job_spec is not None:
        for rule_id in getattr(job_spec, "expected_rules", ()):
            tmpl = RULE_PATCH_TEMPLATES.get(str(rule_id))
            if tmpl:
                for rw in tmpl.code_rewrites:
                    if rw not in code_rewrites:
                        code_rewrites.append(rw)
                if not tradeoffs:
                    tradeoffs.extend(
                        t.model_dump(mode="json") for t in tmpl.tradeoffs
                    )

    code_fix = CodeFixComparison(
        script_path=script_path,
        has_code_changes=has_code_changes,
        baseline_code=baseline_code,
        patched_code=patched_code,
        unified_diff=unified_diff,
        code_rewrites=code_rewrites,
        tradeoffs=tradeoffs,
    )

    fix_scope: Literal["config_and_code", "config_only"] = (
        "config_and_code"
        if (has_code_changes or bool(code_rewrites))
        else "config_only"
    )

    return RunComparisonResponse(
        run_id=target_run.run_id,
        job_id=target_run.job_id,
        job_title=(
            str(job_spec.title) if job_spec is not None else target_run.job_id
        ),
        domain=(
            str(job_spec.domain) if job_spec is not None else "Apache Spark 3.5"
        ),
        pair_status=pair_status,
        fix_scope=fix_scope,
        baseline_run=baseline_summary_item,
        patched_run=patched_summary_item,
        comparison=comparison,
        metrics=metrics,
        what_happened=what_happened,
        config_fix=config_fix,
        code_fix=code_fix,
        stages_before=stages_before,
        stages_after=stages_after,
    )
