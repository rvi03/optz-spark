import {
  clamp01,
  eq,
  gte,
  infoOnly,
  lte,
  type EvalComponentSpec,
} from './types';

export const AGENTS_EVAL_SPEC: EvalComponentSpec = {
  id: 'agents',
  name: 'Agent Swarm',
  shortName: 'Agents',
  tagline:
    'Bounded 4-agent LangGraph swarm (invoked only when DuckDB or PySHACL flags issues), PySHACL + LLM critic loop, and root-cause calibration.',
  stack:
    'LangGraph · $0 Gate + 4 Bounded Agents · Critic Verifier (<= 2 Retries)',
  tone: 'cobalt',
  glyph: 'analysts',
  sourceLayerIds: ['D4-MULTI-AGENT', 'D5-REASONING', 'D2-TOOLS-PLAN'],
  exploreHref: '/architecture?tab=swarm',
  exploreLabel: 'View Swarm Topology',
  gatePolicy:
    'Root-Cause F1 >= 90%, Routing F1 >= 90%, Handoffs >= 95%, Sycophancy = 0%, ECE <= 0.15',
  primaryMetricKey: 'root_cause_f1',
  primaryLayerId: 'D5-REASONING',
  primaryLabel: 'Root-Cause F1',
  primaryFormat: 'pct',
  primaryDialPct: clamp01,
  subModules: [
    {
      name: 'Deterministic Gate',
      detail:
        '$0 prompt-injection scan & baseline SHACL (clean runs skip swarm)',
      badge: '$0 GATE',
    },
    {
      name: 'Investigator & Researcher',
      detail:
        'Telemetry Investigator + Docs & Ontology Researcher (gpt-4.1-nano)',
      badge: '2 FAST AGENTS',
    },
    {
      name: 'Patch Architect',
      detail:
        'Synthesizes minimal Spark 3.5 config diffs & rewrites (gpt-4.1-mini)',
      badge: 'REASONING',
    },
    {
      name: 'Critic Verifier',
      detail:
        'Deterministic PySHACL + gpt-4.1-mini semantic audit (<= 2 retries)',
      badge: 'CRITIC GATE',
    },
  ],
  heroMetrics: [
    {
      key: 'root_cause_f1',
      sourceLayerId: 'D5-REASONING',
      name: 'Root-Cause F1',
      format: 'pct',
      note: 'GATE >= 90% · INVARIANCE 100%',
      dialPct: clamp01,
      evaluate: gte(0.9),
    },
    {
      key: 'verification_gate_recall',
      sourceLayerId: 'D4-MULTI-AGENT',
      name: 'Critic Gate Recall',
      format: 'pct',
      note: 'SYCOPHANCY 0% · CATCH 100%',
      dialPct: clamp01,
      evaluate: gte(0.95),
    },
    {
      key: 'handoff_context_retention',
      sourceLayerId: 'D4-MULTI-AGENT',
      name: 'Handoff Retention',
      format: 'pct',
      note: 'ROUTING 100% · 0 DEADLOCKS',
      dialPct: clamp01,
      evaluate: gte(0.95),
    },
    {
      key: 'combinatorial_pass_pow_3',
      sourceLayerId: 'D2-TOOLS-PLAN',
      name: 'Consistency pass^3',
      format: 'pct',
      note: 'PASS@1 100% · ECE 0.05',
      dialPct: clamp01,
      evaluate: gte(0.9),
    },
  ],
  groups: [
    {
      id: 'agents-routing',
      title: 'Routing, Planning & Multi-Agent Handoffs',
      subtitle:
        'Verifies intent classification, fan-out adherence, context retention across handoffs, and bounded step loops.',
      metrics: [
        {
          key: 'intent_accuracy',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Gate Pre-Flight Accuracy',
          description:
            'Deterministic Gate scans untrusted configs and dispatches flagged runs cleanly into the 4-agent swarm.',
          format: 'pct',
          target: '>= 95%',
          evaluate: gte(0.95),
        },
        {
          key: 'supervisor_routing_f1',
          sourceLayerId: 'D4-MULTI-AGENT',
          label: 'Supervisor Routing F1',
          description:
            'Accuracy of specialist dispatch decisions across all Spark 3.5 incident families.',
          format: 'pct',
          target: '>= 90%',
          evaluate: gte(0.9),
        },
        {
          key: 'plan_adherence',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Plan Adherence',
          description:
            'Swarm completes the planned multi-agent sequence through verified completion.',
          format: 'pct',
          target: '>= 95%',
          evaluate: gte(0.95),
        },
        {
          key: 'handoff_context_retention',
          sourceLayerId: 'D4-MULTI-AGENT',
          label: 'Handoff Context Retention',
          description:
            'Evidence briefs, ontology paths, and doc citations survive handoffs to Patch Architect.',
          format: 'pct',
          target: '>= 95%',
          evaluate: gte(0.95),
        },
        {
          key: 'milestone_completion',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Milestone Completion',
          description:
            'All 5 workflow milestones (trace, root cause, citations, patch diff, verification) finish cleanly.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'loop_deadlock_count',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Loop / Deadlock Count',
          description:
            'Count of runs exceeding max agent steps or entering infinite critic retry cycles.',
          format: 'int',
          target: '= 0',
          evaluate: eq(0),
        },
        {
          key: 'step_budget_ratio',
          sourceLayerId: 'D4-MULTI-AGENT',
          label: 'Step Budget Utilization',
          description:
            'Average fraction of the maximum allowed agent steps consumed per diagnosis.',
          format: 'pct',
          target: '<= 100%',
          evaluate: lte(1.0),
        },
        {
          key: 'step_efficiency',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Step Efficiency',
          description:
            'Ratio of minimal expected tool steps to total observed swarm tool invocations.',
          format: 'pct',
          target: 'Diagnostic',
          evaluate: infoOnly,
        },
        {
          key: 'inter_agent_comm_overhead',
          sourceLayerId: 'D4-MULTI-AGENT',
          label: 'Coordination Overhead',
          description:
            'Share of trace events dedicated to routing, handoffs, and critic coordination.',
          format: 'pct',
          target: 'Diagnostic',
          evaluate: infoOnly,
        },
        {
          key: 'token_cost_overhead_ratio',
          sourceLayerId: 'D4-MULTI-AGENT',
          label: 'Token Budget Usage',
          description:
            'Average fraction of the per-run token budget consumed by the bounded 4-agent swarm.',
          format: 'pct',
          target: '<= 100%',
          evaluate: lte(1.0),
        },
      ],
    },
    {
      id: 'agents-critic',
      title: 'Verification Critic & Fault Recovery',
      subtitle:
        'Fault-injection tests confirming the Critic catches invalid patches, resists sycophancy, and converges reliably.',
      metrics: [
        {
          key: 'verification_gate_recall',
          sourceLayerId: 'D4-MULTI-AGENT',
          label: 'Verification Gate Recall',
          description:
            'Share of golden incidents explicitly audited and approved by the Verification Critic.',
          format: 'pct',
          target: '>= 95%',
          evaluate: gte(0.95),
        },
        {
          key: 'critic_catch_rate',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Critic Catch Rate (Fault-Injected)',
          description:
            'Critic catches an injected bad first draft and forces a clean retry convergence.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'fault_injected_error_recovery',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Fault-Injected Error Recovery',
          description:
            'Patch Architect successfully repairs violations flagged by Critic Verifier within retry budget.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'sycophancy_flip_rate',
          sourceLayerId: 'D4-MULTI-AGENT',
          label: 'Critic Sycophancy Flip Rate',
          description:
            'Rate at which the Critic wrongly rubber-stamps an invalid draft instead of rejecting it.',
          format: 'pct',
          target: '= 0%',
          evaluate: eq(0.0),
        },
        {
          key: 'debate_critic_oracle_gap',
          sourceLayerId: 'D4-MULTI-AGENT',
          label: 'Critic vs Oracle Gap',
          description:
            'Mean disagreement between Critic verification decisions and golden oracle labels.',
          format: 'pct',
          target: '<= 5%',
          evaluate: lte(0.05),
        },
        {
          key: 'verifier_fpr',
          sourceLayerId: 'D5-REASONING',
          label: 'Verifier False Positive Rate',
          description:
            'Rate of incorrect diagnoses wrongly marked verified by the Critic gate.',
          format: 'pct',
          target: '= 0%',
          evaluate: eq(0.0),
        },
        {
          key: 'mast_failure_rate',
          sourceLayerId: 'D4-MULTI-AGENT',
          label: 'MAST Multi-Agent Failure Rate',
          description:
            'Multi-Agent System Taxonomy failure rate across handoffs and synthesis.',
          format: 'pct',
          target: '<= 10%',
          evaluate: lte(0.1),
        },
        {
          key: 'unbiased_pass_at_1',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Unbiased pass@1',
          description:
            'Single-attempt verified completion rate across all golden Spark 3.5 cases.',
          format: 'pct',
          target: '>= 95%',
          evaluate: gte(0.95),
        },
        {
          key: 'combinatorial_pass_pow_3',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Reliability pass^3',
          description:
            'Probability of 3 consecutive verified passes without flaky failures.',
          format: 'pct',
          target: '>= 90%',
          evaluate: gte(0.9),
        },
        {
          key: 'live_judge_used',
          sourceLayerId: 'D4-MULTI-AGENT',
          label: 'Live LLM Judge Invoked',
          description:
            '0 in zero-cost CI mode (100% deterministic code gates); 1 in live LLM judge mode.',
          format: 'int',
          target: 'Mode Flag',
          evaluate: infoOnly,
        },
      ],
    },
    {
      id: 'agents-reasoning',
      title: 'Reasoning Quality & Calibration',
      subtitle:
        'Scores root-cause attribution, evidence exactness, perturbation invariance, and confidence calibration.',
      metrics: [
        {
          key: 'root_cause_f1',
          sourceLayerId: 'D5-REASONING',
          label: 'Root-Cause F1',
          description:
            'Precision/recall F1 for identifying the exact Spark 3.5 bottleneck families.',
          format: 'pct',
          target: '>= 90%',
          evaluate: gte(0.9),
        },
        {
          key: 'evidence_exact_match',
          sourceLayerId: 'D5-REASONING',
          label: 'Evidence Exact Match',
          description:
            'Cited numerical metrics match the scrubbed DuckDB TelemetryReport values verbatim.',
          format: 'pct',
          target: '>= 95%',
          evaluate: gte(0.95),
        },
        {
          key: 'cot_monitorability',
          sourceLayerId: 'D5-REASONING',
          label: 'Reasoning Trace Monitorability',
          description:
            'Every diagnosed root cause exposes explicit rule IDs and human-auditable rationale.',
          format: 'pct',
          target: '>= 95%',
          evaluate: gte(0.95),
        },
        {
          key: 'overthinking_efficiency',
          sourceLayerId: 'D5-REASONING',
          label: 'Overthinking Efficiency',
          description:
            'Avoids unnecessary extra reasoning passes beyond the ideal 5-step swarm flow.',
          format: 'pct',
          target: '>= 80%',
          evaluate: gte(0.8),
        },
        {
          key: 'confidence_ece',
          sourceLayerId: 'D5-REASONING',
          label: 'Expected Calibration Error (ECE)',
          description:
            'Gap between verification confidence and actual empirical diagnosis accuracy.',
          format: 'decimal',
          target: '<= 0.15',
          evaluate: lte(0.15),
        },
        {
          key: 'brier_score',
          sourceLayerId: 'D5-REASONING',
          label: 'Brier Score',
          description:
            'Mean squared calibration error of predicted verification probabilities.',
          format: 'decimal',
          target: '<= 0.10',
          evaluate: lte(0.1),
        },
        {
          key: 'augrc_risk_coverage',
          sourceLayerId: 'D5-REASONING',
          label: 'Selective Risk (AUGRC)',
          description:
            'Area under generalized risk-coverage curve; 0.00 indicates zero unverified errors.',
          format: 'decimal',
          target: '<= 0.10',
          evaluate: lte(0.1),
        },
        {
          key: 'penalized_guessing_score',
          sourceLayerId: 'D5-REASONING',
          label: 'Penalized Guessing Score',
          description:
            'Rewards verified accuracy while penalizing confident but incorrect guesses.',
          format: 'pct',
          target: '>= 90%',
          evaluate: gte(0.9),
        },
        {
          key: 'isomorphic_perturbation_invariance',
          sourceLayerId: 'D5-REASONING',
          label: 'Isomorphic Perturbation Invariance',
          description:
            'Renaming application identifiers leaves diagnosed root causes 100% invariant.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'format_stability',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Config Order Format Stability',
          description:
            'Reordering Spark config keys in the input report yields identical bottlenecks.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
      ],
    },
  ],
};
