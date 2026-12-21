"""Command-line entry points for Optz-Spark verification and data pipelines."""

from __future__ import annotations

import argparse
import json
import sys

from optz_spark.config import get_settings
from optz_spark.evals import EvalMode, run_eight_layer_eval
from optz_spark.health import check_all_services
from optz_spark.logging_utils import configure_logging
from optz_spark.ontology import (
    OntologyGraphStore,
    validate_ontology_shacl,
)
from optz_spark.rag import SparkDocsHybridRAG
from optz_spark.spark_runner import SparkJobRunner


def _cmd_health() -> int:
    results = check_all_services()
    payload = [
        {"service": r.name, "healthy": r.healthy, "detail": r.detail}
        for r in results
    ]
    sys.stdout.write(json.dumps(payload, indent=2) + "\n")
    return 0 if all(r.healthy for r in results) else 1


def _cmd_ontology_validate() -> int:
    settings = get_settings()
    ont_dir = settings.repo_root / "ontology"
    res = validate_ontology_shacl(
        schema_path=ont_dir / "spark_35_ontology.yaml",
        instances_path=ont_dir / "spark_35_instances.yaml",
        custom_shacl_path=ont_dir / "spark_35_custom_shacl.ttl",
        generated_dir=ont_dir / "generated",
    )
    sys.stdout.write(
        json.dumps(
            {
                "conforms": res.conforms,
                "violation_count": res.violation_count,
                "triple_count": res.triple_count,
            },
            indent=2,
        )
        + "\n"
    )
    if not res.conforms:
        sys.stderr.write(res.report_text + "\n")
        return 1
    return 0


def _cmd_ontology_load() -> int:
    settings = get_settings()
    ont_dir = settings.repo_root / "ontology"
    with OntologyGraphStore(settings) as store:
        stats = store.load_verified_ontology(
            schema_path=ont_dir / "spark_35_ontology.yaml",
            instances_path=ont_dir / "spark_35_instances.yaml",
            custom_shacl_path=ont_dir / "spark_35_custom_shacl.ttl",
            generated_dir=ont_dir / "generated",
        )
    sys.stdout.write(json.dumps(stats, indent=2) + "\n")
    return 0


def _cmd_rag_ingest(recreate: bool) -> int:
    settings = get_settings()
    rag = SparkDocsHybridRAG(settings)
    docs_dir = settings.repo_root / "data" / "spark-3.5-docs"
    stats = rag.ingest_docs_dir(
        docs_dir=docs_dir, fetch_if_missing=True, recreate=recreate
    )
    sys.stdout.write(json.dumps(stats, indent=2) + "\n")
    return 0


def _cmd_spark_run(job_id: str, variant: str) -> int:
    runner = SparkJobRunner()
    report = runner.run_and_analyze(job_id=job_id, variant=variant)
    summary = {
        "job_id": report.job_id,
        "variant": report.run_variant,
        "app_id": report.application.app_id,
        "duration_ms": report.application.duration_ms,
        "findings": [f.rule_id for f in report.findings],
        "plan_heuristics": [h.heuristic_id for h in report.plan_heuristics],
        "redactions": report.scrub_audit.total_redactions,
    }
    sys.stdout.write(json.dumps(summary, indent=2) + "\n")
    return 0


def _cmd_spark_run_all(variant: str) -> int:
    runner = SparkJobRunner()
    summaries = []
    for job_id in runner.job_ids:
        report = runner.run_and_analyze(job_id=job_id, variant=variant)
        summaries.append(
            {
                "job_id": report.job_id,
                "variant": report.run_variant,
                "app_id": report.application.app_id,
                "duration_ms": report.application.duration_ms,
                "findings": [f.rule_id for f in report.findings],
                "plan_heuristics": [
                    h.heuristic_id for h in report.plan_heuristics
                ],
                "redactions": report.scrub_audit.total_redactions,
            }
        )
    sys.stdout.write(json.dumps(summaries, indent=2) + "\n")
    return 0


def _cmd_eval(mode: str, live_stores: bool) -> int:
    eval_mode: EvalMode = "live" if mode == "live" else "ci"
    scorecard = run_eight_layer_eval(
        mode=eval_mode,
        use_live_stores=live_stores,
        save_output=True,
    )
    sys.stdout.write(scorecard.model_dump_json(indent=2) + "\n")
    return 0 if scorecard.overall_passed else 1


def main(argv: list[str] | None = None) -> int:
    """Parse CLI arguments and dispatch the requested subcommand.

    Args:
        argv: Optional argument list; defaults to ``sys.argv[1:]``.

    Returns:
        Process exit code (0 on success).
    """
    configure_logging()
    parser = argparse.ArgumentParser(prog="optz-spark")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("health", help="Verify all local stack services.")
    sub.add_parser(
        "ontology-validate", help="Compile LinkML and run PySHACL validation."
    )
    sub.add_parser(
        "ontology-load", help="Validate and load :Ontology_* graph into Neo4j."
    )

    rag_p = sub.add_parser(
        "rag-ingest", help="Fetch and index Spark 3.5 docs into Qdrant."
    )
    rag_p.add_argument(
        "--recreate",
        action="store_true",
        help="Drop and recreate the Qdrant collection before indexing.",
    )

    run_p = sub.add_parser(
        "spark-run", help="Run one curated Spark 3.5 workload and analyze it."
    )
    run_p.add_argument("job_id")
    run_p.add_argument(
        "--variant", choices=("baseline", "patched"), default="baseline"
    )

    all_p = sub.add_parser(
        "spark-run-all", help="Run all 6 curated Spark 3.5 workloads."
    )
    all_p.add_argument(
        "--variant", choices=("baseline", "patched"), default="baseline"
    )

    eval_p = sub.add_parser(
        "eval", help="Run the 8-layer Golden Spark 3.5 evaluation suite."
    )
    eval_p.add_argument("--mode", choices=("ci", "live"), default="ci")
    eval_p.add_argument("--live-stores", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "health":
        return _cmd_health()
    if args.command == "ontology-validate":
        return _cmd_ontology_validate()
    if args.command == "ontology-load":
        return _cmd_ontology_load()
    if args.command == "rag-ingest":
        return _cmd_rag_ingest(recreate=bool(args.recreate))
    if args.command == "spark-run":
        return _cmd_spark_run(
            job_id=str(args.job_id), variant=str(args.variant)
        )
    if args.command == "spark-run-all":
        return _cmd_spark_run_all(variant=str(args.variant))
    if args.command == "eval":
        return _cmd_eval(
            mode=str(args.mode), live_stores=bool(args.live_stores)
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
