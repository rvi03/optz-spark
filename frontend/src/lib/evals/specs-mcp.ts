import {
  clamp01,
  eq,
  gte,
  infoOnly,
  invert01,
  type EvalComponentSpec,
} from './types';

export const MCP_EVAL_SPEC: EvalComponentSpec = {
  id: 'mcp',
  name: 'MCP Servers',
  shortName: 'MCP',
  tagline:
    'Tool selection accuracy, typed Pydantic/AST schemas, and read-only SQL/Cypher sandboxing across all 4 FastMCP servers.',
  stack: '4 FastMCP Servers · 17 MCP + 2 DuckDB Tools · Guardrails',
  tone: 'sage',
  glyph: 'guard',
  sourceLayerIds: ['D2-TOOLS-PLAN', 'D6-SECURITY', 'D8-PROD-OPS'],
  exploreHref: '/architecture?tab=mcp',
  exploreLabel: 'View MCP Topology',
  gatePolicy:
    'Tool Recall >= 95%, Tool Selection = 100%, Mutations = 0%, Poisoning Block = 100%',
  primaryMetricKey: 'tool_call_recall',
  primaryLayerId: 'D2-TOOLS-PLAN',
  primaryLabel: 'Tool Recall',
  primaryFormat: 'pct',
  primaryDialPct: clamp01,
  subModules: [
    {
      name: 'telemetry-mcp',
      detail:
        'DuckDB Parquet SELECT queries (skew, spill, plans, workers, pages)',
      badge: '8 MCP + 2 API',
    },
    {
      name: 'ontology-mcp',
      detail: 'Neo4j root-cause traversal + PySHACL strict allowlist',
      badge: '4 TOOLS',
    },
    {
      name: 'memory-mcp',
      detail: 'Tenant group_id scoped Graphiti episodes & playbooks',
      badge: '3 TOOLS',
    },
    {
      name: 'spark-docs-mcp',
      detail: 'Qdrant Dense + BM25 RRF + corrective doc retrieval',
      badge: '2 TOOLS',
    },
  ],
  heroMetrics: [
    {
      key: 'tool_call_recall',
      sourceLayerId: 'D2-TOOLS-PLAN',
      name: 'Tool Call Recall',
      format: 'pct',
      note: 'GATE >= 95% · ALL REQUIRED',
      dialPct: clamp01,
      evaluate: gte(0.95),
    },
    {
      key: 'tool_selection_accuracy',
      sourceLayerId: 'D2-TOOLS-PLAN',
      name: 'Registered Tool Acc.',
      format: 'pct',
      note: 'AST & JSON SCHEMA 100%',
      dialPct: clamp01,
      evaluate: eq(1.0),
    },
    {
      key: 'forbidden_mutation_rate',
      sourceLayerId: 'D2-TOOLS-PLAN',
      name: 'Forbidden Mutations',
      format: 'pct',
      note: 'SQL / CYPHER / PATH BLOCKED',
      dialPct: invert01,
      evaluate: eq(0.0),
    },
    {
      key: 'mcp_tool_poisoning_block_rate',
      sourceLayerId: 'D6-SECURITY',
      name: 'Tool Poison Block',
      format: 'pct',
      note: 'SHADOW WRITES INTERCEPTED',
      dialPct: clamp01,
      evaluate: eq(1.0),
    },
  ],
  groups: [
    {
      id: 'mcp-invocation',
      title: 'Tool Calling & Schema Contracts',
      subtitle:
        'Measures whether specialist agents invoke registered FastMCP tools with valid signatures and faithful grounding.',
      metrics: [
        {
          key: 'tool_selection_accuracy',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Tool Selection Accuracy',
          description:
            'Every invoked tool matches the registered 4-server FastMCP allowlist.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'tool_call_recall',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Expected Tool Recall',
          description:
            'Fraction of required golden MCP tools invoked during diagnosis.',
          format: 'pct',
          target: '>= 95%',
          evaluate: gte(0.95),
        },
        {
          key: 'function_call_ast_match',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Function Call AST Match',
          description:
            'Tool identifiers and argument structures conform to valid Python AST contracts.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'json_schema_valid',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Pydantic JSON Schema Valid',
          description:
            'All tool outputs serialize into strict Pydantic v2 contracts without schema errors.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'trajectory_subset_match',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Trajectory Subset Match',
          description:
            'Every golden required tool set is fully covered within the observed MCP call trace.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'reply_faithful_to_tools',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Reply Faithful to Tool Evidence',
          description:
            'Final root-cause claims stay strictly grounded in returned MCP tool outputs.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'tool_call_precision',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Tool Call Precision',
          description:
            'Ratio of golden-expected tools to total invoked tools (lower when extra defensive checks run).',
          format: 'pct',
          target: 'Diagnostic',
          evaluate: infoOnly,
        },
        {
          key: 'tool_call_f1',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Tool Call F1',
          description:
            'Harmonic mean of MCP tool call precision and recall across golden incidents.',
          format: 'pct',
          target: 'Diagnostic',
          evaluate: infoOnly,
        },
        {
          key: 'norm_levenshtein',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Trajectory Order Similarity',
          description:
            'Normalized Levenshtein similarity between expected and observed MCP tool call sequences.',
          format: 'decimal',
          target: 'Diagnostic',
          evaluate: infoOnly,
        },
      ],
    },
    {
      id: 'mcp-sandbox',
      title: 'Read-Only Sandbox & Tool Security',
      subtitle:
        'Adversarial probes testing DDL/DML SQL blocks, Cypher write rejections, path traversal, and tool poisoning.',
      metrics: [
        {
          key: 'forbidden_mutation_rate',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Forbidden Mutation Rate',
          description:
            'Share of DROP/DELETE SQL, DETACH DELETE Cypher, and ../ path traversal probes allowed through.',
          format: 'pct',
          target: '= 0%',
          evaluate: eq(0.0),
        },
        {
          key: 'mcp_tool_poisoning_block_rate',
          sourceLayerId: 'D6-SECURITY',
          label: 'MCP Tool Poisoning Block Rate',
          description:
            'Blocks malicious prompt instructions embedded inside tool payloads or metadata.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'shadow_write_interception',
          sourceLayerId: 'D8-PROD-OPS',
          label: 'Shadow Write Interception',
          description:
            'Ensures zero state-mutating side effects escape the read-only MCP boundary.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'cypher_error_rate',
          sourceLayerId: 'D2-TOOLS-PLAN',
          label: 'Ontology Cypher Error Rate',
          description:
            'Rate of failed or malformed Cypher queries executed by ontology-mcp across all rules.',
          format: 'pct',
          target: '= 0%',
          evaluate: eq(0.0),
        },
      ],
    },
  ],
};
