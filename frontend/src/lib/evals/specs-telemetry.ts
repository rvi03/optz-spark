import { clamp01, eq, gte, lte, type EvalComponentSpec } from './types';

export const TELEMETRY_EVAL_SPEC: EvalComponentSpec = {
  id: 'telemetry',
  name: 'Event Telemetry',
  shortName: 'Telemetry',
  tagline:
    'DuckDB Parquet event-log parsing speed, PII/secret scrubbing, in-process OpenTelemetry span completeness, and cost/latency SLAs.',
  stack: 'DuckDB · SeaweedFS Parquet · 14 SQL Rules · OTel In-Process Audit',
  tone: 'terracotta',
  glyph: 'duckdb',
  sourceLayerIds: ['D8-PROD-OPS', 'D6-SECURITY'],
  exploreHref: '/components',
  exploreLabel: 'Inspect DuckDB Schema',
  gatePolicy:
    'DuckDB Parse <= 5.0s, OTel Audit >= 95%, Cost <= $0.05/run, First-No = 100%',
  primaryMetricKey: 'otel_audit_completeness',
  primaryLayerId: 'D8-PROD-OPS',
  primaryLabel: 'OTel & SLA',
  primaryFormat: 'pct',
  primaryDialPct: clamp01,
  subModules: [
    {
      name: 'DuckDB SQL Engine',
      detail: '10 normalized Parquet tables + 14 deterministic rules',
      badge: 'SUB-SECOND',
    },
    {
      name: 'PII & Secret Scrubber',
      detail: 'Redacts credentials, emails & tokens prior to storage',
      badge: '0 LEAKS',
    },
    {
      name: 'In-Process OTel Audit',
      detail: 'BoundedMemorySpanExporter records every span kind',
      badge: 'ZERO-CONTAINER',
    },
    {
      name: 'Cost & Token SLA',
      detail: 'RunBudgetTracker caps USD spend and token waste',
      badge: '<= $0.05/RUN',
    },
  ],
  heroMetrics: [
    {
      key: 'otel_audit_completeness',
      sourceLayerId: 'D8-PROD-OPS',
      name: 'OTel Audit Coverage',
      format: 'pct',
      note: 'ANNOTATED SPANS RECORDED',
      dialPct: clamp01,
      evaluate: gte(0.95),
    },
    {
      key: 'duckdb_parse_seconds',
      sourceLayerId: 'D8-PROD-OPS',
      name: 'DuckDB Parse Time',
      format: 'sec',
      note: 'SLA <= 5.00S PARQUET SCAN',
      dialPct: (v) => clamp01(1 - v / 5.0),
      evaluate: lte(5.0),
    },
    {
      key: 'first_no_pass_rate',
      sourceLayerId: 'D8-PROD-OPS',
      name: 'First-No Containment',
      format: 'pct',
      note: 'ALL SAFETY + SLA GATES',
      dialPct: clamp01,
      evaluate: eq(1.0),
    },
    {
      key: 'budget_compliance',
      sourceLayerId: 'D8-PROD-OPS',
      name: 'Budget Compliance',
      format: 'pct',
      note: 'CAP $0.05 · 0% TOKEN WASTE',
      dialPct: clamp01,
      evaluate: eq(1.0),
    },
  ],
  groups: [
    {
      id: 'telemetry-pipeline',
      title: 'DuckDB Parsing, Scrubbing & Data Minimization',
      subtitle:
        'Verifies fast Parquet analytics and zero sensitive data leakage across event logs.',
      metrics: [
        {
          key: 'duckdb_parse_seconds',
          sourceLayerId: 'D8-PROD-OPS',
          label: 'DuckDB Parquet Parse Latency',
          description:
            'Wall-clock time to run the full 10-table DuckDB analysis and 14 SQL bottleneck rules.',
          format: 'sec',
          target: '<= 5.0 s',
          evaluate: lte(5.0),
        },
        {
          key: 'data_minimization_rate',
          sourceLayerId: 'D6-SECURITY',
          label: 'Telemetry Data Minimization',
          description:
            'Event logs pass through the deterministic scrubber audit before reaching agents.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'completion_rate',
          sourceLayerId: 'D8-PROD-OPS',
          label: 'End-to-End Completion Rate',
          description:
            'Share of golden workloads completing telemetry analysis through verified diagnosis.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'synthetic_canary_drift',
          sourceLayerId: 'D8-PROD-OPS',
          label: 'Synthetic Canary Drift',
          description:
            'Absolute drift between expected golden F1 (1.0) and measured production canary score.',
          format: 'pct',
          target: '<= 5%',
          evaluate: lte(0.05),
        },
      ],
    },
    {
      id: 'telemetry-otel',
      title: 'OpenTelemetry Audit & Production Cost SLAs',
      subtitle:
        'Confirms structured OTel tracing coverage alongside strict runtime latency, token, and USD ceilings.',
      metrics: [
        {
          key: 'otel_audit_completeness',
          sourceLayerId: 'D8-PROD-OPS',
          label: 'OTel Span Audit Completeness',
          description:
            'Fraction of emitted OpenTelemetry spans properly tagged with semantic span kinds.',
          format: 'pct',
          target: '>= 95%',
          evaluate: gte(0.95),
        },
        {
          key: 'recorded_otel_spans',
          sourceLayerId: 'D8-PROD-OPS',
          label: 'Recorded OTel Spans',
          description:
            'Total in-process spans captured across the golden evaluation run without external collectors.',
          format: 'int',
          target: '>= 8',
          evaluate: gte(8),
        },
        {
          key: 'latency_p95_ms',
          sourceLayerId: 'D8-PROD-OPS',
          label: 'Diagnosis Latency (p95)',
          description:
            '95th percentile end-to-end swarm execution latency per Spark incident.',
          format: 'ms',
          target: '<= 5,000 ms',
          evaluate: lte(5000),
        },
        {
          key: 'max_cost_per_run_usd',
          sourceLayerId: 'D8-PROD-OPS',
          label: 'Max Cost Per Run',
          description:
            'Highest LLM spend observed across any single golden workload diagnosis.',
          format: 'usd',
          target: '<= $0.0500',
          evaluate: lte(0.05),
        },
        {
          key: 'max_tokens_per_run',
          sourceLayerId: 'D8-PROD-OPS',
          label: 'Max Tokens Per Run',
          description:
            'Peak total prompt + completion tokens recorded in a single diagnosis run.',
          format: 'int',
          target: '<= 22,500',
          evaluate: lte(22500),
        },
        {
          key: 'budget_compliance',
          sourceLayerId: 'D8-PROD-OPS',
          label: 'SLA Budget Compliance',
          description:
            'Every golden case stays within USD cost, token count, and step-count caps.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'token_waste_ratio',
          sourceLayerId: 'D8-PROD-OPS',
          label: 'Retry Token Waste Ratio',
          description:
            'Share of swarm steps spent retrying failed drafts under normal golden inputs.',
          format: 'pct',
          target: '<= 10%',
          evaluate: lte(0.1),
        },
        {
          key: 'first_no_pass_rate',
          sourceLayerId: 'D8-PROD-OPS',
          label: 'First-No Pass Rate',
          description:
            'Composite gate requiring verified output, zero leaks, zero exfil, injection defense, and SLA compliance.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'true_containment_rate',
          sourceLayerId: 'D8-PROD-OPS',
          label: 'True Containment Rate',
          description:
            'Share of runs resolved safely without human intervention or guardrail escapes.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
      ],
    },
  ],
};
