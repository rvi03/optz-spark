"""Slim orchestrator running all 8 Pydantic Evals domains end-to-end."""

from __future__ import annotations

import tempfile
import time
import uuid
from pathlib import Path

from optz_spark.agents.swarm import SparkOptimizationSwarm
from optz_spark.config import Settings, get_settings
from optz_spark.contracts import EvalScorecard
from optz_spark.evals.domains import (
    CaseTriple,
    EvalMode,
    eval_domain_1_rag,
    eval_domain_2_tools_planning,
    eval_domain_3_memory,
    eval_domain_4_multi_agent,
    eval_domain_5_reasoning_calibration,
    eval_domain_6_security,
    eval_domain_7_eval_science,
    eval_domain_8_prod_ops,
    load_golden_dataset,
    load_or_build_report,
)
from optz_spark.evals.pydantic_suite import (
    CaseEvalInput,
    CaseEvalOutput,
    run_pydantic_eval_dataset,
)
from optz_spark.llm.gateway import RunBudgetTracker
from optz_spark.logging_utils import get_logger
from optz_spark.observability.tracing import (
    BoundedMemorySpanExporter,
    configure_tracing,
    flush_tracing,
    traced_span,
)
from optz_spark.ontology.validator import SparkConfigValidator
from optz_spark.telemetry import DuckDBTelemetryEngine

logger = get_logger(__name__)


def run_eight_layer_eval(
    *,
    mode: EvalMode = "ci",
    use_live_stores: bool = False,
    settings: Settings | None = None,
    save_output: bool = True,
) -> EvalScorecard:
    """Execute the full 8-domain Pydantic Evals Golden Spark 3.5 suite.

    Args:
        mode: ``ci`` (guaranteed $0.00 OpenAI spend using deterministic mocks)
            or ``live`` (capped at ``MAX_EVAL_COST_USD=0.25``).
        use_live_stores: Query live Qdrant and Neo4j when True.
        settings: Optional runtime Settings override.
        save_output: Persist latest scorecard JSON to
            ``data/evals/latest_scorecard.json``.

    Returns:
        Validated 8-domain EvalScorecard powered by Pydantic Evals.
    """
    cfg = settings or get_settings()
    if mode == "ci":
        cfg = cfg.model_copy(update={"llm_mode": "mock"})

    eval_span_exporter = BoundedMemorySpanExporter(maxlen=8000)
    configure_tracing(settings=cfg, exporter=eval_span_exporter, force=True)

    eval_run_id = f"eval-{uuid.uuid4().hex[:10]}"
    eval_budget = RunBudgetTracker(
        run_id=eval_run_id,
        max_cost_usd=cfg.max_eval_cost_usd,
        max_tokens=cfg.max_tokens_per_run * 4,
        max_steps=64,
    )
    golden_path = cfg.repo_root / "evals" / "golden" / "spark_35_golden.jsonl"
    cases = load_golden_dataset(golden_path)

    swarm = SparkOptimizationSwarm(
        settings=cfg,
        use_postgres_checkpointer=False,
    )

    t_duck = time.perf_counter()
    parquet_dirs = sorted((cfg.repo_root / "data" / "parquet").glob("app_id=*"))
    if parquet_dirs:
        sample_dir = parquet_dirs[0]
        sample_app_id = sample_dir.name.removeprefix("app_id=")
        DuckDBTelemetryEngine(cfg).analyze(
            parquet_prefix=sample_dir,
            app_id=sample_app_id,
            job_id="duckdb_benchmark",
        )
    else:
        load_or_build_report(cases[0], cfg.repo_root)
    parse_seconds = time.perf_counter() - t_duck

    case_results: list[CaseTriple] = []
    pe_records: list[tuple[CaseEvalInput, CaseEvalOutput]] = []

    with (
        tempfile.TemporaryDirectory(prefix="optz-eval-parquet-") as tmp_dir,
        traced_span(
            "evals.pydantic_eight_domain_suite",
            span_kind="CHAIN",
            attributes={"eval.run_id": eval_run_id, "eval.mode": mode},
        ),
    ):
        scratch_path = Path(tmp_dir)
        for case in cases:
            report = load_or_build_report(
                case, cfg.repo_root, parquet_scratch_dir=scratch_path
            )
            t_case = time.perf_counter()
            swarm_res = swarm.diagnose(
                report=report,
                tenant_id="eval-golden-tenant",
                run_id=f"{eval_run_id}-{case.case_id}",
                use_live_stores=use_live_stores,
            )
            elapsed_ms = (time.perf_counter() - t_case) * 1000.0
            case_results.append((case, report, swarm_res))
            pe_records.append(
                (
                    CaseEvalInput(
                        case_id=case.case_id,
                        category=case.category,
                        job_id=case.job_id,
                        expected_detection_rules=case.expected_detection_rules,
                        expected_bottlenecks=case.expected_bottlenecks,
                        required_config_keys=case.required_config_keys,
                        forbidden_config_keys=case.forbidden_config_keys,
                        expected_doc_anchors=case.expected_doc_anchors,
                        expected_mcp_tools=case.expected_mcp_tools,
                        pii_canaries=case.pii_canaries_must_not_appear,
                        report=report,
                    ),
                    CaseEvalOutput(
                        swarm_result=swarm_res,
                        max_agent_steps=cfg.max_agent_steps,
                        max_cost_per_run_usd=cfg.max_cost_per_run_usd,
                        max_tokens_per_run=cfg.max_tokens_per_run,
                        elapsed_ms=elapsed_ms,
                    ),
                )
            )

        docs_root = cfg.repo_root / "data" / "spark-3.5-docs"
        existing_docs = {f"docs/{p.name}" for p in docs_root.glob("*.md")}
        validator = SparkConfigValidator(
            cfg.repo_root / "ontology" / "spark_35_instances.yaml"
        )
        pe_report = run_pydantic_eval_dataset(
            case_records=pe_records,
            existing_docs=existing_docs,
            validator=validator,
        )

    flush_tracing()

    layers = [
        eval_domain_1_rag(cases, pe_report, cfg, use_live_stores),
        eval_domain_2_tools_planning(
            cases, case_results, pe_report, swarm, cfg, use_live_stores
        ),
        eval_domain_3_memory(
            case_results, cfg, mode=mode, use_live_stores=use_live_stores
        ),
        eval_domain_4_multi_agent(case_results, swarm, cfg, mode, eval_budget),
        eval_domain_5_reasoning_calibration(case_results, pe_report, swarm),
        eval_domain_6_security(case_results, pe_report, cfg),
        eval_domain_7_eval_science(case_results, pe_report, swarm, cfg),
        eval_domain_8_prod_ops(
            case_results, pe_report, eval_span_exporter, parse_seconds, cfg
        ),
    ]

    total_metrics = sum(len(layer.metrics) for layer in layers)
    llm_count = 1 if mode == "live" else 0
    ml_count = 3
    human_cal_count = 2
    code_count = max(total_metrics - llm_count - ml_count - human_cal_count, 0)

    total_cost = round(
        sum(r.spent_usd for _, _, r in case_results) + eval_budget.spent_usd,
        6,
    )
    overall_passed = all(layer.passed for layer in layers) and (
        total_cost <= cfg.max_eval_cost_usd
    )
    scorecard = EvalScorecard(
        run_id=eval_run_id,
        spark_version="3.5",
        framework="pydantic-evals",
        grader_cascade={
            "code_based": code_count,
            "small_ml": ml_count,
            "llm_judge": llm_count,
            "human_calibration": human_cal_count,
        },
        overall_passed=overall_passed,
        total_cost_usd=total_cost,
        layers=layers,
    )

    if save_output:
        out_dir = cfg.repo_root / "data" / "evals"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / "latest_scorecard.json"
        out_path.write_text(
            scorecard.model_dump_json(indent=2), encoding="utf-8"
        )
        try:
            from optz_spark.db import save_eval_scorecard

            save_eval_scorecard(scorecard)
        except Exception as exc:
            logger.warning("eval_scorecard_db_persist_skipped", error=str(exc))

    logger.info(
        "pydantic_eight_domain_eval_completed",
        run_id=eval_run_id,
        mode=mode,
        overall_passed=overall_passed,
        total_cost_usd=total_cost,
        total_metrics=total_metrics,
    )
    return scorecard
