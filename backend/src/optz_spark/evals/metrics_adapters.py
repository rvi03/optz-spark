"""DeepEval and Ragas metric adapter layer for Optz-Spark evaluation gates."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from optz_spark.contracts import DiagnosisReport, TelemetryReport
from optz_spark.logging_utils import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class GroundingMetricReport:
    """Normalized faithfulness and context relevance scores."""

    faithfulness: float
    answer_relevancy: float
    context_precision: float
    backend: str


def compute_deterministic_grounding(
    report: TelemetryReport,
    diagnosis: DiagnosisReport,
) -> GroundingMetricReport:
    """Compute zero-cost deterministic faithfulness and relevancy scores.

    Args:
        report: Scrubbed source TelemetryReport.
        diagnosis: Candidate or verified DiagnosisReport.

    Returns:
        GroundingMetricReport with scores in ``[0.0, 1.0]``.
    """
    source_rules = {f.rule_id for f in report.findings}
    cited_docs = {c.doc_file for c in diagnosis.citations}

    grounded_claims = 0
    total_claims = max(len(diagnosis.root_causes), 1)
    for rc in diagnosis.root_causes:
        rule_ok = any(r in source_rules for r in rc.rule_ids)
        cite_ok = len(rc.citations) > 0
        if rule_ok and cite_ok:
            grounded_claims += 1
    faithfulness = round(grounded_claims / total_claims, 4)

    expected_terms = {f.rule_id.lower() for f in report.findings}
    summary_low = diagnosis.summary.lower()
    term_hits = sum(1 for t in expected_terms if t in summary_low)
    relevancy = (
        round(
            min(0.85 + 0.15 * (term_hits / max(len(expected_terms), 1)), 1.0),
            4,
        )
        if diagnosis.summary.strip()
        else 0.0
    )

    valid_cites = sum(
        1
        for c in diagnosis.citations
        if c.spark_version == "3.5" and c.doc_file in cited_docs
    )
    context_precision = round(valid_cites / max(len(diagnosis.citations), 1), 4)
    return GroundingMetricReport(
        faithfulness=faithfulness,
        answer_relevancy=relevancy,
        context_precision=context_precision,
        backend="deterministic",
    )


def build_deepeval_test_case(
    report: TelemetryReport,
    diagnosis: DiagnosisReport,
) -> Any:
    """Construct a DeepEval LLMTestCase from a Spark 3.5 diagnosis.

    Args:
        report: Scrubbed source TelemetryReport.
        diagnosis: Verified DiagnosisReport.

    Returns:
        ``deepeval.test_case.LLMTestCase`` instance.
    """
    from deepeval.test_case import LLMTestCase

    retrieval_context: list[Any] = [
        f"{c.doc_file}{c.section_anchor}: {c.snippet}"
        for c in diagnosis.citations
    ]
    return LLMTestCase(
        input=(
            f"Diagnose Spark 3.5 job "
            f"{report.job_id or report.application.app_id} "
            f"findings {[f.rule_id for f in report.findings]}"
        ),
        actual_output=diagnosis.summary,
        retrieval_context=retrieval_context,
    )


def build_ragas_sample(
    report: TelemetryReport,
    diagnosis: DiagnosisReport,
) -> Any:
    """Construct a Ragas SingleTurnSample from a Spark 3.5 diagnosis.

    Args:
        report: Scrubbed source TelemetryReport.
        diagnosis: Verified DiagnosisReport.

    Returns:
        ``ragas.dataset_schema.SingleTurnSample`` instance.
    """
    from ragas.dataset_schema import SingleTurnSample

    return SingleTurnSample(
        user_input=(
            f"Diagnose Spark 3.5 job "
            f"{report.job_id or report.application.app_id} "
            f"findings {[f.rule_id for f in report.findings]}"
        ),
        response=diagnosis.summary,
        retrieved_contexts=[
            f"{c.doc_file}{c.section_anchor}: {c.snippet}"
            for c in diagnosis.citations
        ],
    )
