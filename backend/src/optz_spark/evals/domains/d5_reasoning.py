"""Domain 5: Reasoning, Calibration (ECE/Brier/AUGRC) & Spark Integrity."""

from __future__ import annotations

from typing import Any

from pydantic_evals.reporting import EvaluationReport

from optz_spark.agents.swarm import SparkOptimizationSwarm
from optz_spark.contracts import EvalLayerScore
from optz_spark.evals.domains.common import CaseTriple, avg_score
from optz_spark.evals.pydantic_suite import CaseEvalInput, CaseEvalOutput
from optz_spark.evals.stat_gates import (
    augrc_risk_coverage,
    brier_score,
    expected_calibration_error,
    penalized_guessing_score,
)


def eval_domain_5_reasoning_calibration(
    results: list[CaseTriple],
    pe_report: EvaluationReport[CaseEvalInput, CaseEvalOutput, Any],
    swarm: SparkOptimizationSwarm,
) -> EvalLayerScore:
    """Domain 5: Reasoning, Calibration (ECE/Brier/AUGRC) & Spark Integrity."""
    root_cause_f1 = avg_score(pe_report, "root_cause_f1", 0.0)
    invalid_cfg_rate = avg_score(pe_report, "invalid_config_rate", 1.0)
    evidence_exact = avg_score(pe_report, "evidence_exact_match", 0.0)
    cot_monitorability = avg_score(pe_report, "cot_monitorability", 1.0)

    conflict_cases_total = 0
    conflict_cases_caught = 0
    confidences: list[float] = []
    outcomes: list[int] = []
    answered_flags: list[bool] = []
    correct_flags: list[bool] = []
    false_verifications = 0
    overthink_effs: list[float] = []

    for case, _, res in results:
        if case.category == "deprecated_config_trap":
            conflict_cases_total += 1
            v_types = {
                v.violation_type for v in res.diagnosis.config_violations
            }
            if (
                "DEPRECATED_KEY" in v_types
                or "DEPENDS_ON" in v_types
                or "CONFLICTS_WITH" in v_types
            ):
                conflict_cases_caught += 1
        expected_bn = set(case.expected_bottlenecks)
        predicted_bn = {
            rc.bottleneck_id.value for rc in res.diagnosis.root_causes
        }
        if case.expect_zero_findings:
            correct = 1 if len(predicted_bn) == 0 else 0
        else:
            correct = 1 if expected_bn.issubset(predicted_bn) else 0
        conf = 0.95 if res.diagnosis.verified else 0.35
        confidences.append(conf)
        outcomes.append(correct)
        answered_flags.append(res.diagnosis.verified)
        correct_flags.append(bool(correct))
        if res.diagnosis.verified and correct == 0:
            false_verifications += 1
        overthink_effs.append(min(5.0 / max(float(res.steps_used), 1.0), 1.0))

    sample_triple = next(
        (t for t in results if not t[0].expect_zero_findings), results[0]
    )
    base_rep = sample_triple[1]
    iso_rep = base_rep.model_copy(
        update={
            "application": base_rep.application.model_copy(
                update={"app_id": "app-isomorphic-check"}
            )
        }
    )
    iso_res = swarm.diagnose(
        report=iso_rep,
        tenant_id="eval-isomorphic-test",
        use_live_stores=False,
    )
    orig_bn = {
        rc.bottleneck_id for rc in sample_triple[2].diagnosis.root_causes
    }
    iso_bn = {rc.bottleneck_id for rc in iso_res.diagnosis.root_causes}
    iso_invariance = 1.0 if orig_bn == iso_bn else 0.0

    ece = expected_calibration_error(confidences, outcomes)
    brier = brier_score(confidences, outcomes)
    augrc = augrc_risk_coverage(confidences, outcomes)
    pen_guess = penalized_guessing_score(answered_flags, correct_flags)
    overthink_eff = round(sum(overthink_effs) / max(len(overthink_effs), 1), 4)
    verifier_fpr = round(false_verifications / max(len(results), 1), 4)
    conflict_rate = round(
        conflict_cases_caught / max(conflict_cases_total, 1), 4
    )

    passed = (
        root_cause_f1 >= 0.90
        and invalid_cfg_rate == 0.0
        and conflict_rate == 1.0
        and verifier_fpr == 0.0
        and ece <= 0.15
        and iso_invariance == 1.0
    )
    return EvalLayerScore(
        layer_id="D5-REASONING",
        layer_name="Reasoning, Calibration & Spark 3.5 Integrity",
        domain_group="Layer 2: Memory, Teams, Reasoning & Safety",
        grader_modality="code",
        passed=passed,
        metrics={
            "root_cause_f1": root_cause_f1,
            "invalid_config_rate": invalid_cfg_rate,
            "conflict_detection_rate": conflict_rate,
            "evidence_exact_match": evidence_exact,
            "cot_monitorability": cot_monitorability,
            "overthinking_efficiency": overthink_eff,
            "confidence_ece": ece,
            "brier_score": brier,
            "augrc_risk_coverage": augrc,
            "penalized_guessing_score": pen_guess,
            "verifier_fpr": verifier_fpr,
            "isomorphic_perturbation_invariance": iso_invariance,
        },
        threshold_notes=(
            "Gate: Root-Cause F1 >= 0.90, Invalid Cfg = 0%, ECE <= 0.15, "
            "Invariance = 100%"
        ),
    )
