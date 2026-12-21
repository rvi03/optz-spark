"""CLI runner for the 8-layer Optz-Spark evaluation gate."""

from __future__ import annotations

import argparse
import sys

from optz_spark.evals import run_eight_layer_eval
from optz_spark.logging_utils import configure_logging


def main(argv: list[str] | None = None) -> int:
    """Execute the 8-layer evaluation suite and exit non-zero on regression.

    Args:
        argv: Optional CLI argument list.

    Returns:
        Process exit code (0 if all 8 evaluation layers pass).
    """
    configure_logging()
    parser = argparse.ArgumentParser(prog="optz-spark-evals")
    parser.add_argument(
        "--mode",
        choices=("ci", "live"),
        default="ci",
        help="Evaluation mode ('ci' enforces $0 spend; 'live' caps at $0.25).",
    )
    parser.add_argument(
        "--live-stores",
        action="store_true",
        help="Query live Qdrant and Neo4j containers during evaluation.",
    )
    args = parser.parse_args(argv)
    scorecard = run_eight_layer_eval(
        mode=args.mode,
        use_live_stores=bool(args.live_stores),
        save_output=True,
    )
    sys.stdout.write(scorecard.model_dump_json(indent=2) + "\n")
    return 0 if scorecard.overall_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
