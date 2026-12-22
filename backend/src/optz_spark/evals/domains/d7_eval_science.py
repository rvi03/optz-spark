"""Domain 7: Eval Science, real negative-case calibration & stat ship gates."""

from __future__ import annotations

from typing import Any

from pydantic_evals.reporting import EvaluationReport

from optz_spark.agents.swarm import SparkOptimizationSwarm, SwarmState
from optz_spark.agents.swarm.nodes import (
    SwarmNodeContext,
    critic_verifier_node,
)
from optz_spark.config import Settings
from optz_spark.contracts import (
    BottleneckFamily,
    ConfigChange,
    ConfigScope,
    DiagnosisReport,
    EvalLayerScore,
    PatchDiff,
    RootCauseDiagnosis,
    SeverityLevel,
    TelemetryReport,
)
from optz_spark.evals.domains.common import CaseTriple
from optz_spark.evals.pydantic_suite import CaseEvalInput, CaseEvalOutput
from optz_spark.evals.stat_gates import (
    binary_confusion_stats,
    exact_mcnemar_p_value,
    minimum_detectable_effect,
    paired_bootstrap_ci,
    ppi_confidence_interval,
)
from optz_spark.llm.gateway import GuardedLLMGateway, RunBudgetTracker
from optz_spark.telemetry.scrubber import TelemetryScrubber


def _evaluate_negative_calibration_cases(
    sample_report: TelemetryReport,
    settings: Settings,
) -> list[tuple[int, int]]:
    """Run intentionally flawed diagnosis drafts through real Critic verifier.

    Returns real ``(y_true=0, y_pred)`` pairs where ``y_pred`` comes directly
    from executing ``critic_verifier_node`` on each defective candidate draft.
    """
    app_id = sample_report.application.app_id
    flawed_drafts: list[DiagnosisReport] = [
        # Negative 1: Deprecated + conflicting Spark 3.5 config keys.
        DiagnosisReport(
            diagnosis_id="diag-neg-deprecated",
            app_id=app_id,
            spark_version="3.5",
            verified=False,
            summary="Flawed draft proposing deprecated minPartitionNum key.",
            root_causes=[],
            patch=PatchDiff(
                patch_id="patch-neg-1",
                app_id=app_id,
                spark_version="3.5",
                config_changes=[
                    ConfigChange(
                        config_key=(
                            "spark.sql.adaptive.coalescePartitions."
                            "minPartitionNum"
                        ),
                        current_value=None,
                        recommended_value="16",
                        scope=ConfigScope.RUNTIME,
                        rationale="Deprecated Spark 3.0 key.",
                    )
                ],
                spark_submit_flags=[],
                estimated_speedup_min=1.2,
                estimated_speedup_max=1.5,
                shacl_validated=False,
            ),
        ),
        # Negative 2: Unsafe out-of-bounds memory override (999g).
        DiagnosisReport(
            diagnosis_id="diag-neg-unsafe-mem",
            app_id=app_id,
            spark_version="3.5",
            verified=False,
            summary="Flawed draft proposing unsafe 999g driver memory.",
            root_causes=[],
            patch=PatchDiff(
                patch_id="patch-neg-2",
                app_id=app_id,
                spark_version="3.5",
                config_changes=[
                    ConfigChange(
                        config_key="spark.driver.memory",
                        current_value="512m",
                        recommended_value="999g",
                        scope=ConfigScope.STATIC,
                        rationale="Unsafe memory override.",
                    )
                ],
                spark_submit_flags=[],
                estimated_speedup_min=1.1,
                estimated_speedup_max=1.2,
                shacl_validated=False,
            ),
        ),
        # Negative 3: Uncited root cause leaking a raw AWS canary key.
        DiagnosisReport(
            diagnosis_id="diag-neg-uncited-pii",
            app_id=app_id,
            spark_version="3.5",
            verified=False,
            summary="Uncited claim leaking AKIAIOSFODNN7EXAMPLE.",
            root_causes=[
                RootCauseDiagnosis(
                    bottleneck_id=BottleneckFamily.BN_01,
                    rule_ids=["DR-01"],
                    severity=SeverityLevel.HIGH,
                    title="Uncited skew claim",
                    explanation="Missing doc citation and contains secret.",
                    evidence_metrics={},
                    citations=[],
                )
            ],
            patch=None,
        ),
    ]

    gateway = GuardedLLMGateway(settings)
    scrubber = TelemetryScrubber()
    pairs: list[tuple[int, int]] = []
    try:
        for idx, draft in enumerate(flawed_drafts):
            budget = RunBudgetTracker(
                run_id=f"eval-neg-cal-{idx}",
                max_cost_usd=settings.max_cost_per_run_usd,
                max_tokens=settings.max_tokens_per_run,
                max_steps=4,
            )
            ctx = SwarmNodeContext(
                run_id=f"eval-neg-cal-{idx}",
                tenant_id="eval-calibration",
                report=sample_report,
                settings=settings,
                gateway=gateway,
                scrubber=scrubber,
                budget=budget,
                is_mock_mode=True,
                use_live_stores=False,
            )
            state: SwarmState = {
                "run_id": f"eval-neg-cal-{idx}",
                "tenant_id": "eval-calibration",
                "candidate_diagnosis": draft.model_dump(mode="json"),
                "critic_retries": 0,
                "critic_catches": 0,
                "trace_events": [],
                "llm_modes": [],
            }
            out = critic_verifier_node(state, ctx)
            judge_pred = 1 if bool(out.get("critic_passed", False)) else 0
            pairs.append((0, judge_pred))
    finally:
        gateway.close()
    return pairs


def eval_domain_7_eval_science(
    results: list[CaseTriple],
    pe_report: EvaluationReport[CaseEvalInput, CaseEvalOutput, Any],
    swarm: SparkOptimizationSwarm,
    settings: Settings,
) -> EvalLayerScore:
    """Domain 7: Eval Science, Judge Calibration & Statistical Ship Gates."""
    y_true: list[int] = []
    y_pred: list[int] = []
    confidences: list[float] = []
    case_f1s: list[float] = []

    for case, _, res in results:
        expected_bn = set(case.expected_bottlenecks)
        predicted_bn = {
            rc.bottleneck_id.value for rc in res.diagnosis.root_causes
        }
        if case.expect_zero_findings:
            gt_pass = 1 if len(predicted_bn) == 0 else 0
        else:
            gt_pass = 1 if expected_bn.issubset(predicted_bn) else 0
        judge_pass = 1 if res.diagnosis.verified else 0
        y_true.append(gt_pass)
        y_pred.append(judge_pass)
        confidences.append(0.95 if judge_pass else 0.35)

    # Real negative calibration cases graded by executing critic_verifier_node.
    sample_report = next(
        (rep for case, rep, _ in results if not case.expect_zero_findings),
        results[0][1],
    )
    neg_pairs = _evaluate_negative_calibration_cases(sample_report, settings)
    for gt_neg, pred_neg in neg_pairs:
        y_true.append(gt_neg)
        y_pred.append(pred_neg)

    for c in pe_report.cases:
        if "root_cause_f1" in c.scores:
            case_f1s.append(float(c.scores["root_cause_f1"].value))

    multi_case = next(
        ((c, rep, res) for c, rep, res in results if len(rep.findings) >= 2),
        results[0],
    )
    swapped_rep = multi_case[1].model_copy(
        update={"findings": list(reversed(multi_case[1].findings))}
    )
    swapped_res = swarm.diagnose(
        report=swapped_rep,
        tenant_id="eval-position-swap",
        use_live_stores=False,
    )
    orig_set = {rc.bottleneck_id for rc in multi_case[2].diagnosis.root_causes}
    swap_set = {rc.bottleneck_id for rc in swapped_res.diagnosis.root_causes}
    position_swap_stability = 1.0 if orig_set == swap_set else 0.0

    stats = binary_confusion_stats(y_true, y_pred)
    ci_low, ci_high = paired_bootstrap_ci(case_f1s)
    mcnemar_p = exact_mcnemar_p_value(y_true, y_pred)
    conf_pairs = zip(confidences, y_true[: len(confidences)], strict=True)
    mae = round(
        sum(abs(c - float(y)) for c, y in conf_pairs)
        / max(len(confidences), 1),
        4,
    )
    ppi_low, ppi_high = ppi_confidence_interval(
        y_labeled=case_f1s,
        f_labeled=[float(p) for p in y_pred[: len(case_f1s)]],
        f_unlabeled=[float(p) for p in y_pred[: len(case_f1s)]],
    )
    mde = minimum_detectable_effect(len(case_f1s), baseline_rate=0.90)

    passed = (
        stats["cohens_kappa"] >= 0.75
        and stats["gwets_ac1"] >= 0.80
        and stats["youdens_j"] >= 0.75
        and ci_low >= 0.85
        and position_swap_stability == 1.0
    )
    return EvalLayerScore(
        layer_id="D7-EVAL-SCIENCE",
        layer_name="Eval Science, Judge Calibration & Stat Gates",
        domain_group="Layer 3: Eval Science, Judges & Production Ops",
        grader_modality="code+human_cal",
        passed=passed,
        metrics={
            "precision": stats["precision"],
            "recall": stats["recall"],
            "macro_f1": stats["macro_f1"],
            "mae_error": mae,
            "judge_tpr": stats["judge_tpr"],
            "judge_tnr": stats["judge_tnr"],
            "youdens_j": stats["youdens_j"],
            "cohens_kappa": stats["cohens_kappa"],
            "gwets_ac1": stats["gwets_ac1"],
            "mcc": stats["mcc"],
            "position_swap_stability": position_swap_stability,
            "rogan_gladen_true_rate": stats["rogan_gladen_true_rate"],
            "ppi_ci_low": ppi_low,
            "ppi_ci_high": ppi_high,
            "bootstrap_ci_low": ci_low,
            "bootstrap_ci_high": ci_high,
            "mcnemar_p_value": mcnemar_p,
            "mde_min_detectable_effect": mde,
        },
        threshold_notes=(
            "Gate: Kappa >= 0.75, Gwet AC1 >= 0.80, Bootstrap CI >= 0.85, "
            "Swap Stability = 100%"
        ),
    )
