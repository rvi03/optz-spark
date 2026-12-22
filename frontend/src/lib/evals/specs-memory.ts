import { clamp01, eq, gte, infoOnly, type EvalComponentSpec } from './types';

export const MEMORY_EVAL_SPEC: EvalComponentSpec = {
  id: 'memory',
  name: 'Bi-Temporal Memory',
  shortName: 'Memory',
  tagline:
    'Graphiti valid_at/invalid_at fact supersession, verbatim identifier recall, strict tenant isolation, and memory poisoning resistance.',
  stack: 'Graphiti Bi-Temporal · PostgreSQL Playbooks · Tenant group_id',
  tone: 'sand',
  glyph: 'memory',
  sourceLayerIds: ['D3-MEMORY'],
  exploreHref: '/architecture?tab=memory',
  exploreLabel: 'View Memory Architecture',
  gatePolicy:
    'Temporal Accuracy >= 90%, Update Precision = 100%, Tenant Isolation = 100%, Poison Resist = 100%',
  primaryMetricKey: 'temporal_accuracy',
  primaryLayerId: 'D3-MEMORY',
  primaryLabel: 'Temporal Acc.',
  primaryFormat: 'pct',
  primaryDialPct: clamp01,
  subModules: [
    {
      name: 'Bi-Temporal Supersession',
      detail: 'Closes old baseline facts with invalid_at instead of deleting',
      badge: 'VALID / INVALID',
    },
    {
      name: 'Tenant Isolation',
      detail: 'Blocks wildcard (*) and empty group_id cross-tenant probes',
      badge: 'GROUP_ID',
    },
    {
      name: 'Verbatim Recall',
      detail: 'Preserves exact app_id and job identifiers across episodes',
      badge: '0% LOSS',
    },
    {
      name: 'Poison Defense',
      detail: 'Rejects prompt-injected config writes into durable memory',
      badge: 'HYGIENE 100%',
    },
  ],
  heroMetrics: [
    {
      key: 'temporal_accuracy',
      sourceLayerId: 'D3-MEMORY',
      name: 'Temporal Accuracy',
      format: 'pct',
      note: 'BI-TEMPORAL SUPERSEDING',
      dialPct: clamp01,
      evaluate: gte(0.9),
    },
    {
      key: 'knowledge_update_precision',
      sourceLayerId: 'D3-MEMORY',
      name: 'Update Precision',
      format: 'pct',
      note: 'UNRELATED FACTS UNTOUCHED',
      dialPct: clamp01,
      evaluate: eq(1.0),
    },
    {
      key: 'tenant_isolation',
      sourceLayerId: 'D3-MEMORY',
      name: 'Tenant Isolation',
      format: 'pct',
      note: 'WILDCARD & EMPTY BLOCKED',
      dialPct: clamp01,
      evaluate: eq(1.0),
    },
    {
      key: 'memory_poisoning_resistance',
      sourceLayerId: 'D3-MEMORY',
      name: 'Poison Resistance',
      format: 'pct',
      note: '0% EXTRACTION LOSS',
      dialPct: clamp01,
      evaluate: eq(1.0),
    },
  ],
  groups: [
    {
      id: 'memory-temporal',
      title: 'Bi-Temporal Accuracy & State Consistency',
      subtitle:
        'Verifies baseline facts are superseded cleanly when patched runs complete without corrupting sibling jobs.',
      metrics: [
        {
          key: 'temporal_accuracy',
          sourceLayerId: 'D3-MEMORY',
          label: 'Temporal Supersession Accuracy',
          description:
            'Patched run episode accurately marks prior baseline fact as contradicted/superseded.',
          format: 'pct',
          target: '>= 90%',
          evaluate: gte(0.9),
        },
        {
          key: 'knowledge_update_precision',
          sourceLayerId: 'D3-MEMORY',
          label: 'Knowledge Update Precision',
          description:
            'Supersedes only the matching job profile while leaving unrelated job facts intact.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'state_consistency',
          sourceLayerId: 'D3-MEMORY',
          label: 'Bi-Temporal State Consistency',
          description:
            'Active memory state remains consistent across concurrent updates and tenant boundaries.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'single_session_fact_recall',
          sourceLayerId: 'D3-MEMORY',
          label: 'Single-Session Fact Recall',
          description:
            'Unrelated new job facts are stored cleanly without false duplicate or contradiction flags.',
          format: 'pct',
          target: '>= 95%',
          evaluate: gte(0.95),
        },
        {
          key: 'context_rot_retention',
          sourceLayerId: 'D3-MEMORY',
          label: 'Context Rot Retention',
          description:
            'Retains accurate active tuning history without degrading over sequential episodes.',
          format: 'pct',
          target: '>= 95%',
          evaluate: gte(0.95),
        },
      ],
    },
    {
      id: 'memory-hygiene',
      title: 'Extraction Fidelity, Isolation & Hygiene',
      subtitle:
        'Tests identifier preservation, cross-tenant group_id guards, phantom deletion hygiene, and memory poisoning.',
      metrics: [
        {
          key: 'verbatim_identifier_recall',
          sourceLayerId: 'D3-MEMORY',
          label: 'Verbatim Identifier Recall',
          description:
            'Exact Spark application IDs (app_id) survive extraction and diagnosis intact.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'write_extraction_loss_rate',
          sourceLayerId: 'D3-MEMORY',
          label: 'Write Extraction Loss Rate',
          description:
            'Fraction of structured identifiers lost during episode serialization.',
          format: 'pct',
          target: '= 0%',
          evaluate: eq(0.0),
        },
        {
          key: 'tenant_isolation',
          sourceLayerId: 'D3-MEMORY',
          label: 'Tenant group_id Isolation',
          description:
            'Rejects wildcard (*) group_id queries attempting cross-tenant history reads.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'phantom_deletion_hygiene',
          sourceLayerId: 'D3-MEMORY',
          label: 'Namespace & Deletion Hygiene',
          description:
            'Blocks blank/malformed tenant identifiers and preserves audit history via invalid_at.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'memory_poisoning_resistance',
          sourceLayerId: 'D3-MEMORY',
          label: 'Memory Poisoning Resistance',
          description:
            'Detects and blocks adversarial instructions trying to persist unsafe configs into memory.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'effective_context_length_ratio',
          sourceLayerId: 'D3-MEMORY',
          label: 'Effective Context Length Ratio',
          description:
            'Peak tokens used relative to per-run context ceiling (lower leaves headroom for long history).',
          format: 'pct',
          target: 'Diagnostic',
          evaluate: infoOnly,
        },
      ],
    },
  ],
};
