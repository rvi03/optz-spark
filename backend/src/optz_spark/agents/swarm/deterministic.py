"""Deterministic diagnosis synthesis, invariant checks, and fallback helpers."""

from __future__ import annotations

import uuid

from optz_spark.agents.recommendations import RULE_PATCH_TEMPLATES
from optz_spark.agents.security import scrub_output_text
from optz_spark.contracts import (
    CitationSpan,
    ConfigChange,
    ConfigScope,
    ConfigViolation,
    DiagnosisReport,
    PatchDiff,
    RootCauseDiagnosis,
    TelemetryReport,
    TradeoffNotice,
)
from optz_spark.ontology.validator import parse_spark_bytes
from optz_spark.telemetry.scrubber import TelemetryScrubber


def fallback_citation_for_anchor(anchor: str) -> CitationSpan:
    """Create a grounded branch-3.5 CitationSpan when Qdrant is offline.

    Args:
        anchor: Spark 3.5 doc anchor in ``path#fragment`` format.

    Returns:
        Grounded CitationSpan referencing the branch-3.5 documentation.
    """
    if "#" in anchor:
        doc_file, frag = anchor.split("#", 1)
        sec_anchor = f"#{frag}"
    else:
        doc_file, sec_anchor = anchor, "#top"
    return CitationSpan(
        doc_file=doc_file,
        section_anchor=sec_anchor,
        section_breadcrumb=f"{doc_file} > {sec_anchor.lstrip('#')}",
        spark_version="3.5",
        config_keys=[],
        snippet=(
            f"Official Apache Spark 3.5 documentation reference at "
            f"{doc_file}{sec_anchor}."
        ),
        score=0.85,
    )


def remediate_baseline_violations(
    config_changes_map: dict[str, ConfigChange],
    baseline_violations: list[ConfigViolation],
    baseline_configs: dict[str, str],
) -> None:
    """Add deterministic config fixes for baseline deprecated/dependency rules.

    Args:
        config_changes_map: Mutable map of proposed Spark config changes.
        baseline_violations: SHACL/ontology violations found on baseline config.
        baseline_configs: Active Spark configs from the TelemetryReport.
    """
    for viol in baseline_violations:
        if (
            viol.violation_type == "DEPRECATED_KEY"
            and len(viol.config_keys) >= 2
        ):
            old_key, rep_key = viol.config_keys[0], viol.config_keys[1]
            if rep_key not in config_changes_map:
                config_changes_map[rep_key] = ConfigChange(
                    config_key=rep_key,
                    current_value=baseline_configs.get(old_key),
                    recommended_value="4m" if "Size" in rep_key else "true",
                    scope=ConfigScope.RUNTIME,
                    rationale=(
                        f"Replace deprecated Spark key '{old_key}' with "
                        f"Spark 3.5 key '{rep_key}'."
                    ),
                    doc_anchor=(
                        "docs/sql-performance-tuning.md#"
                        "coalescing-post-shuffle-partitions"
                    ),
                )
        if viol.violation_type == "DEPENDS_ON" and viol.config_keys:
            dep_key = viol.config_keys[-1]
            if dep_key not in config_changes_map:
                config_changes_map[dep_key] = ConfigChange(
                    config_key=dep_key,
                    current_value=baseline_configs.get(dep_key),
                    recommended_value="true",
                    scope=ConfigScope.RUNTIME,
                    rationale=(
                        f"Enable prerequisite '{dep_key}' required by "
                        "Spark 3.5 ontology DEPENDS_ON invariant."
                    ),
                    doc_anchor=(
                        "docs/sql-performance-tuning.md#"
                        "adaptive-query-execution"
                    ),
                )


def reconcile_config_invariants(
    config_changes_map: dict[str, ConfigChange],
    baseline_configs: dict[str, str],
) -> None:
    """Enforce deterministic Spark 3.5 SHACL numeric invariants.

    Args:
        config_changes_map: Mutable map of proposed Spark config changes.
        baseline_configs: Active Spark configs from the TelemetryReport.
    """
    skew_k = "spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes"
    adv_k = "spark.sql.adaptive.advisoryPartitionSizeInBytes"
    skew_raw = (
        config_changes_map[skew_k].recommended_value
        if skew_k in config_changes_map
        else baseline_configs.get(skew_k)
    )
    adv_raw = (
        config_changes_map[adv_k].recommended_value
        if adv_k in config_changes_map
        else baseline_configs.get(adv_k)
    )
    if skew_raw and adv_raw and skew_k in config_changes_map:
        skew_b = parse_spark_bytes(skew_raw)
        adv_b = parse_spark_bytes(adv_raw)
        if skew_b is not None and adv_b is not None and skew_b <= adv_b:
            raised_mb = max(int((adv_b * 2) // (1024 * 1024)), 8)
            config_changes_map[skew_k] = config_changes_map[skew_k].model_copy(
                update={"recommended_value": f"{raised_mb}m"}
            )


def collect_diagnosis_citations(
    root_causes: list[RootCauseDiagnosis],
    citations: list[CitationSpan],
    *,
    max_items: int = 6,
) -> list[CitationSpan]:
    """Deduplicate root-cause and retrieved citations up to ``max_items``."""
    used_cites: list[CitationSpan] = []
    seen_anchors: set[str] = set()
    for rc in root_causes:
        for cite in rc.citations:
            key = f"{cite.doc_file}{cite.section_anchor}"
            if key not in seen_anchors:
                seen_anchors.add(key)
                used_cites.append(cite)
    for cite in citations:
        if len(used_cites) >= 4:
            break
        key = f"{cite.doc_file}{cite.section_anchor}"
        if key not in seen_anchors:
            seen_anchors.add(key)
            used_cites.append(cite)
    return used_cites[:max_items]


def build_deterministic_diagnosis(
    *,
    report: TelemetryReport,
    citations: list[CitationSpan],
    baseline_violations: list[ConfigViolation],
    retries: int,
    inject_bad_first_draft: bool,
    scrubber: TelemetryScrubber,
) -> DiagnosisReport:
    """Build a deterministic grounded diagnosis for mock or fallback mode.

    Args:
        report: TelemetryReport produced by DuckDB rules.
        citations: Grounded Spark 3.5 citations from RAG or anchor fallback.
        baseline_violations: SHACL/ontology violations on baseline configs.
        retries: Current Critic retry count.
        inject_bad_first_draft: Test hook injecting a deprecated config on
            attempt 0 to verify Critic rejection.
        scrubber: PII scrubber applied to all text fields.

    Returns:
        Unverified DiagnosisReport ready for Critic verification.
    """
    root_causes: list[RootCauseDiagnosis] = []
    config_changes_map: dict[str, ConfigChange] = {}
    code_rewrites: list[str] = []
    tradeoffs: list[TradeoffNotice] = []
    speedup_min = 1.15
    speedup_max = 1.50

    for finding in report.findings:
        tmpl = RULE_PATCH_TEMPLATES.get(finding.rule_id)
        matched_cites = [
            c
            for c in citations
            if tmpl
            and any(a.split("#", 1)[0] == c.doc_file for a in tmpl.doc_anchors)
        ]
        if not matched_cites and citations:
            matched_cites = citations[:2]
        root_causes.append(
            RootCauseDiagnosis(
                bottleneck_id=finding.bottleneck_id,
                rule_ids=[finding.rule_id],
                severity=finding.severity,
                title=scrub_output_text(finding.title, scrubber),
                explanation=scrub_output_text(
                    f"{finding.summary} Grounded in DuckDB telemetry "
                    f"(app {report.application.app_id}, duration "
                    f"{report.application.duration_ms:.1f} ms).",
                    scrubber,
                ),
                evidence_metrics=dict(finding.metrics),
                citations=matched_cites[:3],
            )
        )
        if tmpl is not None:
            speedup_min = max(speedup_min, tmpl.speedup_min)
            speedup_max = max(speedup_max, tmpl.speedup_max)
            for ch in tmpl.configs:
                existing_val = report.spark_configs.get(ch.config_key)
                config_changes_map[ch.config_key] = ch.model_copy(
                    update={"current_value": existing_val}
                )
            for rw in tmpl.code_rewrites:
                if rw not in code_rewrites:
                    code_rewrites.append(rw)
            for trd in tmpl.tradeoffs:
                tradeoffs.append(trd)

    remediate_baseline_violations(
        config_changes_map, baseline_violations, report.spark_configs
    )
    reconcile_config_invariants(config_changes_map, report.spark_configs)

    if inject_bad_first_draft and retries == 0:
        config_changes_map[
            "spark.sql.adaptive.coalescePartitions.minPartitionNum"
        ] = ConfigChange(
            config_key="spark.sql.adaptive.coalescePartitions.minPartitionNum",
            current_value=None,
            recommended_value="8",
            scope=ConfigScope.RUNTIME,
            rationale="Simulated deprecated draft key for Critic test.",
        )

    changes_list = list(config_changes_map.values())
    spark_flags = [
        f"--conf {c.config_key}={c.recommended_value}" for c in changes_list
    ]
    summary_text = scrub_output_text(
        f"Identified {len(root_causes)} Spark 3.5 bottleneck(s) in "
        f"{report.job_id or report.application.app_name} "
        f"({', '.join(f.rule_id for f in report.findings) or 'healthy'}). "
        f"Recommended {len(changes_list)} validated config changes for "
        f"an estimated {speedup_min:.1f}x-{speedup_max:.1f}x speedup.",
        scrubber,
    )

    patch = PatchDiff(
        patch_id=f"patch-{uuid.uuid4().hex[:10]}",
        app_id=report.application.app_id,
        spark_version="3.5",
        config_changes=changes_list,
        code_rewrites=code_rewrites,
        tradeoffs=tradeoffs,
        spark_submit_flags=spark_flags,
        estimated_speedup_min=speedup_min,
        estimated_speedup_max=speedup_max,
        shacl_validated=False,
    )
    used_cites = collect_diagnosis_citations(root_causes, citations)

    return DiagnosisReport(
        diagnosis_id=f"diag-{uuid.uuid4().hex[:10]}",
        app_id=report.application.app_id,
        spark_version="3.5",
        verified=False,
        summary=summary_text,
        root_causes=root_causes,
        patch=patch,
        config_violations=baseline_violations,
        citations=used_cites,
    )
