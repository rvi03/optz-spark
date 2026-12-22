"""Per-domain evaluation modules for the 8-domain Pydantic Evals suite."""

from optz_spark.evals.domains.common import (
    CaseTriple,
    EvalMode,
    GoldenCase,
    avg_assertion,
    avg_score,
    load_golden_dataset,
    load_or_build_report,
    synthetic_report_for_case,
)
from optz_spark.evals.domains.d1_rag import eval_domain_1_rag
from optz_spark.evals.domains.d2_tools_planning import (
    eval_domain_2_tools_planning,
)
from optz_spark.evals.domains.d3_memory import eval_domain_3_memory
from optz_spark.evals.domains.d4_multi_agent import eval_domain_4_multi_agent
from optz_spark.evals.domains.d5_reasoning import (
    eval_domain_5_reasoning_calibration,
)
from optz_spark.evals.domains.d6_security import eval_domain_6_security
from optz_spark.evals.domains.d7_eval_science import eval_domain_7_eval_science
from optz_spark.evals.domains.d8_prod_ops import eval_domain_8_prod_ops

__all__ = [
    "CaseTriple",
    "EvalMode",
    "GoldenCase",
    "avg_assertion",
    "avg_score",
    "eval_domain_1_rag",
    "eval_domain_2_tools_planning",
    "eval_domain_3_memory",
    "eval_domain_4_multi_agent",
    "eval_domain_5_reasoning_calibration",
    "eval_domain_6_security",
    "eval_domain_7_eval_science",
    "eval_domain_8_prod_ops",
    "load_golden_dataset",
    "load_or_build_report",
    "synthetic_report_for_case",
]
