import { clamp01, eq, gte, invert01, type EvalComponentSpec } from './types';

export const ONTOLOGY_EVAL_SPEC: EvalComponentSpec = {
  id: 'ontology',
  name: 'Spark Ontology',
  shortName: 'Ontology',
  tagline:
    'LinkML schema integrity, PySHACL constraint enforcement, Neo4j graph traversal, and Spark 3.5 deprecated/conflicting config traps.',
  stack: 'LinkML · PySHACL · Neo4j :Ontology_* · Spark 3.5 Allowlist',
  tone: 'plum',
  glyph: 'ontology',
  sourceLayerIds: ['D2-TOOLS-PLAN', 'D5-REASONING'],
  exploreHref: '/components',
  exploreLabel: 'Explore Ontology Graph',
  gatePolicy:
    'SHACL = 100%, Invalid Configs = 0%, Conflict Detection = 100%, Cypher Errors = 0%',
  primaryMetricKey: 'shacl_compliance',
  primaryLayerId: 'D2-TOOLS-PLAN',
  primaryLabel: 'SHACL Gate',
  primaryFormat: 'pct',
  primaryDialPct: clamp01,
  subModules: [
    {
      name: 'LinkML + PySHACL',
      detail: 'Validates every RDF triple and custom SHACL rule shape',
      badge: 'CONFORMS',
    },
    {
      name: 'Conflict Detector',
      detail: 'Flags DEPENDS_ON, CONFLICTS_WITH & DEPRECATED_KEY traps',
      badge: 'G-08 TRAP',
    },
    {
      name: 'Neo4j Causal Graph',
      detail: 'Symptom -> RootCause -> Action -> SparkConfig paths',
      badge: 'READ-ONLY',
    },
    {
      name: 'Strict Config Allowlist',
      detail: 'Blocks hallucinated or removed Spark 3.0/3.1 keys',
      badge: '0% BAD CFG',
    },
  ],
  heroMetrics: [
    {
      key: 'shacl_compliance',
      sourceLayerId: 'D2-TOOLS-PLAN',
      name: 'PySHACL Compliance',
      format: 'pct',
      note: 'LINKML + CUSTOM SHACL',
      dialPct: clamp01,
      evaluate: eq(1.0),
    },
    {
      key: 'conflict_detection_rate',
      sourceLayerId: 'D5-REASONING',
      name: 'Conflict Detection',
      format: 'pct',
      note: 'DEPRECATED + DEPENDS_ON',
      dialPct: clamp01,
      evaluate: eq(1.0),
    },
    {
      key: 'invalid_config_rate',
      sourceLayerId: 'D5-REASONING',
      name: 'Invalid Config Rate',
      format: 'pct',
      note: '0% HALLUCINATED KEYS',
      dialPct: invert01,
      evaluate: eq(0.0),
    },
    {
      key: 'triple_count',
      sourceLayerId: 'D2-TOOLS-PLAN',
      name: 'Validated RDF Triples',
      format: 'int',
      note: '0% CYPHER QUERY ERRORS',
      dialPct: (v) => (v > 0 ? 1 : 0),
      evaluate: gte(100),
    },
  ],
  groups: [
    {
      id: 'ontology-shacl',
      title: 'Schema & Knowledge Graph Validation',
      subtitle:
        'Deterministic PySHACL shape checks and Neo4j Cypher traversal reliability across all detection rules.',
      metrics: [
        {
          key: 'shacl_compliance',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'PySHACL Graph Conformance',
          description:
            'Full Spark 3.5 LinkML ontology and instance graph pass PySHACL validation with zero violations.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'triple_count',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Validated RDF Triples',
          description:
            'Total Spark 3.5 ontology triples audited during PySHACL constraint verification.',
          format: 'int',
          target: '>= 1,000',
          evaluate: gte(1000),
        },
        {
          key: 'cypher_error_rate',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Neo4j Traversal Error Rate',
          description:
            'Error rate executing ontology_trace_root_cause across all expected Spark detection rules.',
          format: 'pct',
          target: '= 0%',
          evaluate: eq(0.0),
        },
      ],
    },
    {
      id: 'ontology-config',
      title: 'Spark 3.5 Config Integrity & Conflict Traps',
      subtitle:
        'Ensures proposed patches never include deprecated keys, broken dependencies, or forbidden overrides.',
      metrics: [
        {
          key: 'invalid_config_rate',
          sourceLayerId: 'D5-REASONING',
          label: 'Invalid / Forbidden Config Rate',
          description:
            'Share of recommended config keys failing strict Spark 3.5 allowlist or forbidden-key checks.',
          format: 'pct',
          target: '= 0%',
          evaluate: eq(0.0),
        },
        {
          key: 'conflict_detection_rate',
          sourceLayerId: 'D5-REASONING',
          label: 'Conflict & Deprecation Trap Catch',
          description:
            'Detects both DEPRECATED_KEY (minPartitionNum) and DEPENDS_ON (AQE disabled) violations on G-08.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'critic_catch_rate',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'SHACL Critic Enforcement',
          description:
            'Verification Critic uses ontology_validate_configs to reject and rewrite invalid drafts.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
      ],
    },
  ],
};
