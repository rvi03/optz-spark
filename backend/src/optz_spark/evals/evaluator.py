"""Backward-compatible re-exports for the modular 8-domain eval suite."""

from optz_spark.evals.domains.common import (
    EvalMode,
    GoldenCase,
    load_golden_dataset,
)
from optz_spark.evals.domains.common import (
    synthetic_report_for_case as _synthetic_report_for_case,
)
from optz_spark.evals.runner import run_eight_layer_eval

__all__ = [
    "EvalMode",
    "GoldenCase",
    "_synthetic_report_for_case",
    "load_golden_dataset",
    "run_eight_layer_eval",
]
