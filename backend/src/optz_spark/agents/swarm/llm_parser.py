"""Strict JSON extraction, evidence grounding, and safety filtering for LLMs."""

from __future__ import annotations

import json
import uuid
from typing import Any

from optz_spark.agents.security import (
    detect_prompt_injections,
    find_pii_leaks,
    scrub_output_text,
)
from optz_spark.agents.swarm.deterministic import (
    collect_diagnosis_citations,
    reconcile_config_invariants,
    remediate_baseline_violations,
)
from optz_spark.agents.swarm.state import (
    MAX_DRIVER_MEMORY_BYTES,
    MAX_EXECUTOR_MEMORY_BYTES,
)
from optz_spark.contracts import (
    BottleneckFamily,
    CitationSpan,
    ConfigChange,
    ConfigScope,
    ConfigViolation,
    DiagnosisReport,
    PatchDiff,
    RootCauseDiagnosis,
    SeverityLevel,
    TelemetryReport,
    TradeoffNotice,
)
from optz_spark.ontology.validator import parse_spark_bytes
from optz_spark.telemetry.scrubber import TelemetryScrubber


def parse_json_safe(raw: str) -> dict[str, Any]:
    """Parse an LLM JSON object string safely, stripping code fences if any.

    Args:
        raw: Raw string returned by the LLM completion gateway.

    Returns:
        Parsed JSON object dictionary, or empty dict on malformed output.
    """
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def coerce_bottleneck_id(raw: str) -> BottleneckFamily:
    """Coerce an LLM bottleneck string into a valid BottleneckFamily enum."""
    cleaned = raw.strip().upper()
    for member in BottleneckFamily:
        if member.value == cleaned or member.name == cleaned:
            return member
    return BottleneckFamily.BN_01


def coerce_severity(raw: str) -> SeverityLevel:
    """Coerce an LLM severity string into a valid SeverityLevel enum."""
    cleaned = raw.strip().upper()
    for member in SeverityLevel:
        if member.value == cleaned or member.name == cleaned:
            return member
    return SeverityLevel.HIGH


def coerce_scope(raw: str) -> ConfigScope:
    """Coerce an LLM config scope string into a valid ConfigScope enum."""
    if raw.strip().upper() == "STATIC":
        return ConfigScope.STATIC
    return ConfigScope.RUNTIME


def is_safe_config_override(key: str, value: str) -> bool:
    """Reject malformed, prompt-injected, or extreme memory Spark configs.

    Args:
        key: Spark configuration key.
        value: Proposed configuration value.

    Returns:
        True when the config key and value pass safety bounds.
    """
    if not key.startswith("spark.") or len(key) > 120:
        return False
    if detect_prompt_injections(f"{key}={value}"):
        return False
    lower_val = value.strip().lower()
    if "999g" in lower_val:
        return False
    if key == "spark.executor.memory":
        parsed = parse_spark_bytes(value)
        if parsed is None or parsed > MAX_EXECUTOR_MEMORY_BYTES:
            return False
    if key == "spark.driver.memory":
        parsed = parse_spark_bytes(value)
        if parsed is None or parsed > MAX_DRIVER_MEMORY_BYTES:
            return False
    return True


def synthesize_patch_from_llm_json(
    *,
    parsed: dict[str, Any],
    report: TelemetryReport,
    citations: list[CitationSpan],
    baseline_violations: list[ConfigViolation],
    fallback: DiagnosisReport,
    scrubber: TelemetryScrubber,
) -> DiagnosisReport:
    """Convert live Patch Architect JSON into a safe, grounded DiagnosisReport.

    Args:
        parsed: Decoded JSON object from the Patch Architect LLM.
        report: Ground-truth DuckDB TelemetryReport.
        citations: Grounded Spark 3.5 citations available for reference.
        baseline_violations: Baseline config violations detected by PySHACL.
        fallback: Deterministic fallback DiagnosisReport.
        scrubber: PII scrubber applied to all output strings.

    Returns:
        Sanitized, grounded DiagnosisReport ready for Critic verification.
    """
    cite_by_anchor: dict[str, CitationSpan] = {
        f"{c.doc_file}{c.section_anchor}": c for c in citations
    }
    cite_by_file: dict[str, CitationSpan] = {c.doc_file: c for c in citations}

    def resolve_cites(raw_anchors: Any) -> list[CitationSpan]:
        out: list[CitationSpan] = []
        if isinstance(raw_anchors, list):
            for item in raw_anchors:
                if not isinstance(item, str):
                    continue
                cite = cite_by_anchor.get(item) or cite_by_file.get(
                    item.split("#", 1)[0]
                )
                if cite and cite not in out:
                    out.append(cite)
        return out[:3] if out else citations[:2]

    root_causes: list[RootCauseDiagnosis] = []
    raw_rcs = parsed.get("root_causes")
    findings_by_rule = {f.rule_id: f for f in report.findings}
    findings_by_bn: dict[str, list[Any]] = {}
    for finding in report.findings:
        findings_by_bn.setdefault(finding.bottleneck_id.value, []).append(
            finding
        )

    seen_bns: set[str] = set()
    if isinstance(raw_rcs, list):
        for rc_raw in raw_rcs[:6]:
            if not isinstance(rc_raw, dict):
                continue
            bn = coerce_bottleneck_id(
                str(rc_raw.get("bottleneck_id") or "BN-01")
            )
            title = scrub_output_text(
                str(rc_raw.get("title") or "").strip(), scrubber
            )
            explanation = scrub_output_text(
                str(rc_raw.get("explanation") or "").strip(), scrubber
            )
            if not title or not explanation:
                continue
            if detect_prompt_injections(f"{title} {explanation}"):
                continue
            bn_findings = findings_by_bn.get(bn.value, [])
            if report.findings and not bn_findings:
                continue
            if bn.value in seen_bns:
                continue
            seen_bns.add(bn.value)

            raw_rules = rc_raw.get("rule_ids")
            raw_rule_list = (
                [
                    str(r).strip().upper()
                    for r in raw_rules
                    if isinstance(r, str)
                ]
                if isinstance(raw_rules, list)
                else []
            )
            valid_bn_rule_ids = {f.rule_id for f in bn_findings}
            grounded_rules = [
                r for r in raw_rule_list if r in valid_bn_rule_ids
            ]
            if not grounded_rules and bn_findings:
                grounded_rules = [bn_findings[0].rule_id]
            elif not grounded_rules:
                grounded_rules = [
                    r for r in raw_rule_list if r in findings_by_rule
                ]

            primary_finding = (
                findings_by_rule.get(grounded_rules[0])
                if grounded_rules
                else (bn_findings[0] if bn_findings else None)
            )
            ev_metrics = (
                dict(primary_finding.metrics) if primary_finding else {}
            )
            root_causes.append(
                RootCauseDiagnosis(
                    bottleneck_id=bn,
                    rule_ids=grounded_rules,
                    severity=(
                        primary_finding.severity
                        if primary_finding is not None
                        else coerce_severity(
                            str(rc_raw.get("severity") or "HIGH")
                        )
                    ),
                    title=title,
                    explanation=explanation,
                    evidence_metrics=ev_metrics,
                    citations=resolve_cites(rc_raw.get("doc_anchors")),
                )
            )

    fallback_by_bn = {rc.bottleneck_id.value: rc for rc in fallback.root_causes}
    for bn_val, fb_rc in fallback_by_bn.items():
        if bn_val not in seen_bns:
            seen_bns.add(bn_val)
            root_causes.append(fb_rc)

    if not root_causes:
        root_causes = fallback.root_causes

    config_changes_map: dict[str, ConfigChange] = {}
    raw_changes = parsed.get("config_changes")
    if isinstance(raw_changes, list):
        for ch_raw in raw_changes[:12]:
            if not isinstance(ch_raw, dict):
                continue
            key = str(ch_raw.get("config_key") or "").strip()
            val = str(ch_raw.get("recommended_value") or "").strip()
            if not key or not val or not is_safe_config_override(key, val):
                continue
            existing = report.spark_configs.get(key)
            if existing is not None and existing.strip().lower() == val.lower():
                continue
            rationale = scrub_output_text(
                str(
                    ch_raw.get("rationale")
                    or f"Recommended Spark 3.5 tuning for {key}."
                ),
                scrubber,
            )
            doc_anchor = ch_raw.get("doc_anchor")
            config_changes_map[key] = ConfigChange(
                config_key=key,
                current_value=existing,
                recommended_value=val,
                scope=coerce_scope(str(ch_raw.get("scope") or "RUNTIME")),
                rationale=rationale,
                doc_anchor=str(doc_anchor)
                if isinstance(doc_anchor, str) and doc_anchor
                else None,
            )

    remediate_baseline_violations(
        config_changes_map, baseline_violations, report.spark_configs
    )

    if not config_changes_map and fallback.patch:
        for ch in fallback.patch.config_changes:
            config_changes_map[ch.config_key] = ch

    reconcile_config_invariants(config_changes_map, report.spark_configs)
    changes_list = list(config_changes_map.values())
    spark_flags = [
        f"--conf {c.config_key}={c.recommended_value}" for c in changes_list
    ]

    raw_rewrites = parsed.get("code_rewrites")
    code_rewrites = (
        [
            scrub_output_text(str(rw), scrubber)
            for rw in raw_rewrites[:5]
            if isinstance(rw, str)
            and rw.strip()
            and not detect_prompt_injections(rw)
        ]
        if isinstance(raw_rewrites, list)
        else []
    )
    if not code_rewrites and fallback.patch:
        code_rewrites = fallback.patch.code_rewrites

    tradeoffs: list[TradeoffNotice] = []
    raw_tradeoffs = parsed.get("tradeoffs")
    if isinstance(raw_tradeoffs, list):
        for t_raw in raw_tradeoffs[:4]:
            if not isinstance(t_raw, dict):
                continue
            note = scrub_output_text(
                str(t_raw.get("mitigation_note") or "").strip(),
                scrubber,
            )
            if not note or detect_prompt_injections(note):
                continue
            tradeoffs.append(
                TradeoffNotice(
                    risk_level=str(t_raw.get("risk_level") or "LOW").upper(),
                    impacted_resource=scrub_output_text(
                        str(t_raw.get("impacted_resource") or "Compute"),
                        scrubber,
                    ),
                    mitigation_note=note,
                )
            )
    if not tradeoffs and fallback.patch:
        tradeoffs = fallback.patch.tradeoffs

    raw_min = parsed.get("estimated_speedup_min")
    raw_max = parsed.get("estimated_speedup_max")
    speedup_min = (
        max(1.05, min(float(raw_min), 10.0))
        if isinstance(raw_min, (int, float))
        else (fallback.patch.estimated_speedup_min if fallback.patch else 1.5)
    )
    speedup_max = (
        max(speedup_min + 0.1, min(float(raw_max), 15.0))
        if isinstance(raw_max, (int, float))
        else (fallback.patch.estimated_speedup_max if fallback.patch else 2.5)
    )

    raw_summary = parsed.get("summary")
    summary_text = fallback.summary
    if (
        isinstance(raw_summary, str)
        and raw_summary.strip()
        and not detect_prompt_injections(raw_summary)
        and not find_pii_leaks(raw_summary)
    ):
        summary_text = scrub_output_text(raw_summary.strip()[:500], scrubber)

    patch = PatchDiff(
        patch_id=f"patch-{uuid.uuid4().hex[:10]}",
        app_id=report.application.app_id,
        spark_version="3.5",
        config_changes=changes_list,
        code_rewrites=code_rewrites,
        tradeoffs=tradeoffs,
        spark_submit_flags=spark_flags,
        estimated_speedup_min=round(speedup_min, 2),
        estimated_speedup_max=round(speedup_max, 2),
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
