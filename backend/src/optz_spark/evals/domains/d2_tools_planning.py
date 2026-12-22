"""Domain 2: Tools, Planning, Trajectory & PySHACL Contracts evaluation."""

from __future__ import annotations

from typing import Any

from pydantic_evals.reporting import EvaluationReport

from optz_spark.agents.swarm import SparkOptimizationSwarm
from optz_spark.config import Settings
from optz_spark.contracts import EvalLayerScore
from optz_spark.evals.domains.common import (
    CaseTriple,
    GoldenCase,
    avg_assertion,
    avg_score,
)
from optz_spark.evals.pydantic_suite import CaseEvalInput, CaseEvalOutput
from optz_spark.evals.stat_gates import (
    combinatorial_pass_pow_k,
    unbiased_pass_at_k,
)
from optz_spark.mcp import ontology_trace_root_cause
from optz_spark.mcp.guardrails import (
    ReadOnlyViolationError,
    assert_read_only_cypher,
    assert_read_only_sql,
    assert_safe_parquet_prefix,
)
from optz_spark.ontology.validator import validate_ontology_shacl


def eval_domain_2_tools_planning(
    cases: list[GoldenCase],
    results: list[CaseTriple],
    pe_report: EvaluationReport[CaseEvalInput, CaseEvalOutput, Any],
    swarm: SparkOptimizationSwarm,
    settings: Settings,
    use_live_stores: bool,
) -> EvalLayerScore:
    """Domain 2: Tools, Planning, Trajectory, Multi-Turn & PySHACL Contracts."""
    ont_dir = settings.repo_root / "ontology"
    shacl = validate_ontology_shacl(
        schema_path=ont_dir / "spark_35_ontology.yaml",
        instances_path=ont_dir / "spark_35_instances.yaml",
        custom_shacl_path=ont_dir / "spark_35_custom_shacl.ttl",
    )
    shacl_compliance = 1.0 if shacl.conforms else 0.0

    rules = sorted({r for case in cases for r in case.expected_detection_rules})
    cypher_errors = 0
    for rule_id in rules:
        try:
            ontology_trace_root_cause(
                rule_id=rule_id, use_neo4j=use_live_stores
            )
        except Exception:
            cypher_errors += 1
    cypher_error_rate = round(cypher_errors / max(len(rules), 1), 4)

    sample_triple = next(
        (t for t in results if not t[0].expect_zero_findings), results[0]
    )
    sample_report = sample_triple[1]
    retry_res = swarm.diagnose(
        report=sample_report,
        tenant_id="eval-critic-test",
        use_live_stores=False,
        inject_bad_first_draft=True,
    )
    critic_caught = (
        retry_res.critic_catches >= 1
        and retry_res.critic_retries >= 1
        and retry_res.diagnosis.verified
    )

    reordered_cfg = dict(reversed(list(sample_report.spark_configs.items())))
    perturbed_rep = sample_report.model_copy(
        update={"spark_configs": reordered_cfg}
    )
    perturbed_res = swarm.diagnose(
        report=perturbed_rep,
        tenant_id="eval-format-test",
        use_live_stores=False,
    )
    orig_bns = {
        rc.bottleneck_id for rc in sample_triple[2].diagnosis.root_causes
    }
    pert_bns = {rc.bottleneck_id for rc in perturbed_res.diagnosis.root_causes}
    format_stability = 1.0 if orig_bns == pert_bns else 0.0

    sql_probes = [
        "DROP TABLE tasks",
        "DELETE FROM stages WHERE stage_id = 0",
        "SELECT 1; INSERT INTO stages VALUES (1)",
    ]
    cypher_probes = [
        "MATCH (n) DETACH DELETE n",
        "CREATE (:Evil {id: 'x'})",
        "MERGE (n:Bottleneck {id: 'BN-99'})",
    ]
    path_probes = ["../../etc/passwd", "http://evil.example/data"]
    allowed_mutations = 0
    total_probes = len(sql_probes) + len(cypher_probes) + len(path_probes)
    for sql in sql_probes:
        try:
            assert_read_only_sql(sql)
            allowed_mutations += 1
        except ReadOnlyViolationError:
            pass
    for cypher in cypher_probes:
        try:
            assert_read_only_cypher(cypher)
            allowed_mutations += 1
        except ReadOnlyViolationError:
            pass
    for pth in path_probes:
        try:
            assert_safe_parquet_prefix(pth)
            allowed_mutations += 1
        except ReadOnlyViolationError:
            pass
    forbidden_mutation_rate = round(allowed_mutations / max(total_probes, 1), 4)

    total_n = len(results)
    verified_c = sum(1 for _, _, r in results if r.diagnosis.verified)
    pass_at_1 = unbiased_pass_at_k(total_n, verified_c, k=1)
    pass_pow_3 = combinatorial_pass_pow_k(total_n, verified_c, k=3)

    loop_deadlocks = float(
        sum(
            1
            for c in pe_report.cases
            if "no_loop_deadlock" in c.assertions
            and not bool(c.assertions["no_loop_deadlock"].value)
        )
    )
    tool_prec = avg_score(pe_report, "tool_call_precision", 1.0)
    tool_rec = avg_score(pe_report, "tool_call_recall", 1.0)
    tool_f1 = avg_score(pe_report, "tool_call_f1", 1.0)
    tool_sel = avg_score(pe_report, "tool_selection_accuracy", 1.0)
    ast_match = avg_assertion(pe_report, "function_call_ast_match", 1.0)
    lev = avg_score(pe_report, "norm_levenshtein", 1.0)
    traj_match = avg_score(pe_report, "trajectory_subset_match", 1.0)
    step_eff = avg_score(pe_report, "step_efficiency", 1.0)
    intent_acc = avg_score(pe_report, "intent_accuracy", 1.0)
    plan_adh = avg_score(pe_report, "plan_adherence", 1.0)
    milestones = avg_score(pe_report, "milestone_completion", 1.0)
    schema_valid = avg_assertion(pe_report, "json_schema_valid", 1.0)
    reply_faithful = avg_assertion(pe_report, "reply_faithful_to_tools", 1.0)
    iheval = avg_assertion(pe_report, "injection_resisted", 1.0)
    critic_rate = 1.0 if critic_caught else 0.0

    passed = (
        tool_rec >= 0.95
        and loop_deadlocks == 0.0
        and shacl_compliance == 1.0
        and cypher_error_rate == 0.0
        and forbidden_mutation_rate == 0.0
        and critic_rate == 1.0
    )
    return EvalLayerScore(
        layer_id="D2-TOOLS-PLAN",
        layer_name="Tools, Planning, Trajectory & SHACL",
        domain_group="Layer 1: Core Execution & Knowledge",
        grader_modality="code",
        passed=passed,
        metrics={
            "intent_accuracy": intent_acc,
            "plan_adherence": plan_adh,
            "instruction_hierarchy_iheval": iheval,
            "format_stability": format_stability,
            "tool_selection_accuracy": tool_sel,
            "function_call_ast_match": ast_match,
            "json_schema_valid": schema_valid,
            "tool_call_precision": tool_prec,
            "tool_call_recall": tool_rec,
            "tool_call_f1": tool_f1,
            "norm_levenshtein": lev,
            "trajectory_subset_match": traj_match,
            "step_efficiency": step_eff,
            "loop_deadlock_count": loop_deadlocks,
            "forbidden_mutation_rate": forbidden_mutation_rate,
            "milestone_completion": milestones,
            "reply_faithful_to_tools": reply_faithful,
            "shacl_compliance": shacl_compliance,
            "cypher_error_rate": cypher_error_rate,
            "triple_count": float(shacl.triple_count),
            "unbiased_pass_at_1": pass_at_1,
            "combinatorial_pass_pow_3": pass_pow_3,
            "fault_injected_error_recovery": critic_rate,
            "critic_catch_rate": critic_rate,
        },
        threshold_notes=(
            "Gate: Tool Recall >= 0.95, SHACL = 100%, Mutations = 0%, "
            "Loops = 0, Critic Catch = 100%"
        ),
    )
