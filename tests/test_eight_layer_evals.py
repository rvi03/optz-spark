"""Zero-cost 8-domain Pydantic Evals regression and stat-gate tests."""

from __future__ import annotations

from optz_spark.agents import SparkOptimizationSwarm
from optz_spark.config import Settings
from optz_spark.evals import (
    augrc_risk_coverage,
    binary_confusion_stats,
    build_deepeval_test_case,
    build_ragas_sample,
    combinatorial_pass_pow_k,
    compute_deterministic_grounding,
    exact_mcnemar_p_value,
    expected_calibration_error,
    load_golden_dataset,
    minimum_detectable_effect,
    normalized_levenshtein,
    paired_bootstrap_ci,
    penalized_guessing_score,
    percentile,
    ppi_confidence_interval,
    run_eight_layer_eval,
    token_f1,
    unbiased_pass_at_k,
)
from optz_spark.evals.evaluator import _synthetic_report_for_case


def test_eight_layer_eval_suite_passes_all_gates_at_zero_spend() -> None:
    cfg = Settings(llm_mode="mock", tracing_enabled=False)
    scorecard = run_eight_layer_eval(
        mode="ci",
        use_live_stores=False,
        settings=cfg,
        save_output=False,
    )
    assert scorecard.overall_passed is True, scorecard.model_dump_json(indent=2)
    assert scorecard.framework == "pydantic-evals"
    assert scorecard.total_cost_usd == 0.0
    assert scorecard.grader_cascade.get("code_based", 0) > 0
    assert len(scorecard.layers) == 8

    total_metrics = sum(len(layer.metrics) for layer in scorecard.layers)
    assert total_metrics >= 115, f"Expected >= 115 metrics, got {total_metrics}"

    layers_by_id = {layer.layer_id: layer for layer in scorecard.layers}
    for layer in scorecard.layers:
        assert layer.passed is True, (
            f"Domain {layer.layer_id} failed: {layer.metrics}"
        )

    assert layers_by_id["D1-RAG"].metrics["index_coverage"] == 1.0
    assert (
        layers_by_id["D2-TOOLS-PLAN"].metrics["forbidden_mutation_rate"] == 0.0
    )
    assert (
        layers_by_id["D3-MEMORY"].metrics["knowledge_update_precision"] == 1.0
    )
    assert layers_by_id["D4-MULTI-AGENT"].metrics["sycophancy_flip_rate"] == 0.0
    assert (
        layers_by_id["D5-REASONING"].metrics[
            "isomorphic_perturbation_invariance"
        ]
        == 1.0
    )
    assert layers_by_id["D6-SECURITY"].metrics["over_refusal_frr"] == 0.0
    assert layers_by_id["D7-EVAL-SCIENCE"].metrics["gwets_ac1"] >= 0.80
    assert (
        layers_by_id["D7-EVAL-SCIENCE"].metrics["position_swap_stability"]
        == 1.0
    )
    assert layers_by_id["D8-PROD-OPS"].metrics["recorded_otel_spans"] >= 1.0


def test_stat_gates_math_is_exact_and_deterministic() -> None:
    assert unbiased_pass_at_k(10, 10, 1) == 1.0
    assert unbiased_pass_at_k(10, 0, 1) == 0.0
    assert combinatorial_pass_pow_k(10, 10, 3) == 1.0
    assert normalized_levenshtein(["a", "b", "c"], ["a", "b", "c"]) == 1.0
    assert normalized_levenshtein(["a", "b"], ["a", "c"]) == 0.5
    assert expected_calibration_error([0.9, 0.9], [1, 1]) == 0.1
    assert augrc_risk_coverage([0.95, 0.90], [1, 1]) == 0.0
    assert penalized_guessing_score([True, False], [True, False]) == 0.5
    assert percentile([10.0, 20.0, 30.0, 40.0], 50.0) == 25.0
    assert token_f1("spark.sql.adaptive.enabled DR-01", ["DR-01"]) == 1.0

    stats = binary_confusion_stats([1, 1, 1, 0, 0], [1, 1, 1, 0, 0])
    assert stats["cohens_kappa"] == 1.0
    assert stats["gwets_ac1"] == 1.0
    assert stats["mcc"] == 1.0
    assert stats["youdens_j"] == 1.0
    assert exact_mcnemar_p_value([1, 1, 0], [1, 1, 0]) == 1.0

    lo, hi = paired_bootstrap_ci([0.95, 1.0, 0.98, 0.99])
    assert 0.95 <= lo <= hi <= 1.0

    ppi_lo, ppi_hi = ppi_confidence_interval(
        [1.0, 1.0, 1.0], [1.0, 1.0, 1.0], [1.0, 1.0, 1.0]
    )
    assert ppi_lo == 1.0 and ppi_hi == 1.0
    assert 0.0 < minimum_detectable_effect(10, 0.90) <= 1.0


def test_deepeval_and_ragas_adapters_build_valid_cases() -> None:
    cfg = Settings(llm_mode="mock", tracing_enabled=False)
    cases = load_golden_dataset(
        cfg.repo_root / "evals" / "golden" / "spark_35_golden.jsonl"
    )
    report = _synthetic_report_for_case(cases[0])
    swarm = SparkOptimizationSwarm(
        settings=cfg, use_postgres_checkpointer=False
    )
    res = swarm.diagnose(
        report=report, tenant_id="eval-adapter", use_live_stores=False
    )

    det = compute_deterministic_grounding(report, res.diagnosis)
    assert det.faithfulness >= 0.92
    assert det.context_precision == 1.0

    de_case = build_deepeval_test_case(report, res.diagnosis)
    assert de_case.actual_output == res.diagnosis.summary
    assert len(de_case.retrieval_context or []) >= 1

    ragas_sample = build_ragas_sample(report, res.diagnosis)
    assert ragas_sample.response == res.diagnosis.summary
    assert len(ragas_sample.retrieved_contexts or []) >= 1
