/**
 * Concept-matched, icon-first architecture blueprints for System Overview and each
 * core AI component (Agent Swarm, Ask AI, MCP Servers, Hybrid RAG, Bi-Temporal Memory,
 * Spark Ontology, and Pydantic Evals).
 */

import type { ArchGlyphName, GlyphTone } from './ArchGlyphs';

export type ArchitectureDiagramId =
  | 'overview'
  | 'swarm'
  | 'ask_ai'
  | 'mcp'
  | 'rag'
  | 'memory'
  | 'ontology'
  | 'evals';

export type ArchitectureDeploymentMode = 'oss' | 'aws';

export interface DiagramSheet {
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
  title: string;
  subtitle: string;
  tone: GlyphTone;
}

export interface DiagramNode {
  id: string;
  x: number;
  y: number;
  title: string;
  subtitle: string;
  glyph: ArchGlyphName;
  tone: GlyphTone;
  tools?: readonly string[];
}

export interface DiagramArrow {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  label?: string;
  tone: GlyphTone;
  dashed?: boolean;
  labelOffsetX?: number;
  labelOffsetY?: number;
}

export interface DiagramCurve {
  d: string;
  lx?: number;
  ly?: number;
  label?: string;
  tone: GlyphTone;
  dashed?: boolean;
}

export interface DiagramBridgeLabel {
  x: number;
  y: number;
  text: string;
  tone: GlyphTone;
}

export interface ArchitectureDiagramSpec {
  id: ArchitectureDiagramId;
  tabLabel: string;
  sheets: readonly DiagramSheet[];
  nodes: readonly DiagramNode[];
  arrows: readonly DiagramArrow[];
  curves: readonly DiagramCurve[];
  bridgeLabels: readonly DiagramBridgeLabel[];
}

export const ARCHITECTURE_DIAGRAMS: readonly ArchitectureDiagramSpec[] = [
  /* ============================================================
     1. SYSTEM OVERVIEW
     ============================================================ */
  {
    id: 'overview',
    tabLabel: 'System Overview',
    sheets: [
      {
        id: 'ov-s1',
        x: 24,
        y: 24,
        w: 304,
        h: 560,
        title: 'INTERFACE & CONTROL',
        subtitle: 'SaaS UI, AuthZ, Ask AI & async dispatch',
        tone: 'cobalt',
      },
      {
        id: 'ov-s2',
        x: 364,
        y: 24,
        w: 1212,
        h: 262,
        title: 'SPARK 3.5 EXECUTION & DETERMINISTIC TELEMETRY',
        subtitle:
          'Runs Spark workloads, scrubs PII/secrets, and computes DuckDB stage quantiles, worker metrics & 14 SQL rules',
        tone: 'terracotta',
      },
      {
        id: 'ov-s3',
        x: 364,
        y: 322,
        w: 1212,
        h: 262,
        title: 'BOUNDED 4-AGENT LANGGRAPH SWARM & CRITIC VERIFIER',
        subtitle:
          'Invoked only when DuckDB rules or PySHACL flag issues (clean runs skip swarm at $0); 4 bounded agents synthesize & verify patches',
        tone: 'sage',
      },
      {
        id: 'ov-s4',
        x: 24,
        y: 622,
        w: 1552,
        h: 202,
        title: 'GROUNDED KNOWLEDGE (READ-ONLY FASTMCP), STATE & EVALS',
        subtitle:
          'Sandboxed ontology, bi-temporal memory, hybrid docs RAG, durable playbooks, and 7-component Pydantic Evals',
        tone: 'teal',
      },
    ],
    nodes: [
      {
        id: 'console',
        x: 176,
        y: 136,
        title: 'SaaS Console',
        subtitle: 'Next.js · SSE · Ask AI',
        glyph: 'console',
        tone: 'cobalt',
      },
      {
        id: 'fastapi',
        x: 176,
        y: 312,
        title: 'FastAPI Control Plane',
        subtitle: 'AuthZ · Rate Limit · Ask AI',
        glyph: 'api',
        tone: 'sage',
      },
      {
        id: 'valkey',
        x: 176,
        y: 488,
        title: 'Valkey Broker',
        subtitle: 'Celery · SSE · LLM Cache',
        glyph: 'valkey',
        tone: 'terracotta',
      },
      {
        id: 'spark',
        x: 474,
        y: 156,
        title: 'Spark 3.5 Cluster',
        subtitle: 'Master + Workers · 6 Jobs',
        glyph: 'spark',
        tone: 'terracotta',
      },
      {
        id: 'scrubber',
        x: 718,
        y: 156,
        title: 'Presidio Scrubber',
        subtitle: 'PII & Secret Redaction',
        glyph: 'scrubber',
        tone: 'sage',
      },
      {
        id: 'parquet',
        x: 962,
        y: 156,
        title: 'Parquet Object Store',
        subtitle: 'SeaweedFS S3 · 10 Tables',
        glyph: 'parquet',
        tone: 'sand',
      },
      {
        id: 'duckdb',
        x: 1206,
        y: 156,
        title: 'DuckDB SQL Engine',
        subtitle: '152 Cols · Skew · Workers',
        glyph: 'duckdb',
        tone: 'teal',
      },
      {
        id: 'diagnostics',
        x: 1450,
        y: 156,
        title: 'Diagnostics Engine',
        subtitle: '14 SQL Diagnostic Rules',
        glyph: 'diagnostics',
        tone: 'cobalt',
      },
      {
        id: 'gate',
        x: 474,
        y: 432,
        title: 'Deterministic Gate',
        subtitle: '$0 · Inject Scan · SHACL',
        glyph: 'guard',
        tone: 'cobalt',
      },
      {
        id: 'investigator',
        x: 718,
        y: 432,
        title: 'Telemetry Investigator',
        subtitle: 'gpt-4.1-nano · MCP Tools',
        glyph: 'duckdb',
        tone: 'teal',
      },
      {
        id: 'researcher',
        x: 962,
        y: 432,
        title: 'Docs & Ontology Agent',
        subtitle: 'gpt-4.1-nano · Neo4j + RAG',
        glyph: 'ontology',
        tone: 'plum',
      },
      {
        id: 'architect',
        x: 1206,
        y: 432,
        title: 'Patch Architect',
        subtitle: 'gpt-4.1-mini · Config Diffs',
        glyph: 'patch',
        tone: 'sage',
      },
      {
        id: 'critic',
        x: 1450,
        y: 432,
        title: 'Critic Verifier',
        subtitle: 'PySHACL + gpt-4.1-mini',
        glyph: 'critic',
        tone: 'terracotta',
      },
      {
        id: 'postgres',
        x: 176,
        y: 726,
        title: 'PostgreSQL & Playbooks',
        subtitle: 'Runs · Checkpoints · Speedups',
        glyph: 'postgres',
        tone: 'cobalt',
      },
      {
        id: 'ontology',
        x: 488,
        y: 726,
        title: 'Spark Ontology',
        subtitle: '66 Configs · Neo4j · PySHACL',
        glyph: 'ontology',
        tone: 'sage',
      },
      {
        id: 'memory',
        x: 800,
        y: 726,
        title: 'Bi-Temporal Memory',
        subtitle: 'Graphiti · memory-mcp',
        glyph: 'memory',
        tone: 'plum',
      },
      {
        id: 'rag',
        x: 1112,
        y: 726,
        title: 'Hybrid Spark RAG',
        subtitle: 'Qdrant BGE+BM25 · 11 Docs',
        glyph: 'rag',
        tone: 'teal',
      },
      {
        id: 'evals',
        x: 1424,
        y: 726,
        title: 'Pydantic Evals + OTel',
        subtitle: '7 Components · 127 Checks',
        glyph: 'evals',
        tone: 'sand',
      },
    ],
    arrows: [
      {
        x1: 176,
        y1: 212,
        x2: 176,
        y2: 274,
        label: 'REST / SSE',
        tone: 'cobalt',
        labelOffsetX: 48,
      },
      {
        x1: 176,
        y1: 388,
        x2: 176,
        y2: 450,
        label: 'Queue + PubSub',
        tone: 'terracotta',
        labelOffsetX: 56,
      },
      { x1: 328, y1: 156, x2: 424, y2: 156, label: 'Dispatch', tone: 'sage' },
      {
        x1: 524,
        y1: 156,
        x2: 668,
        y2: 156,
        label: 'Event Logs',
        tone: 'terracotta',
      },
      { x1: 768, y1: 156, x2: 912, y2: 156, label: 'Redacted', tone: 'sage' },
      {
        x1: 1012,
        y1: 156,
        x2: 1156,
        y2: 156,
        label: 'httpfs Read',
        tone: 'sand',
      },
      {
        x1: 1256,
        y1: 156,
        x2: 1400,
        y2: 156,
        label: '14 Rules',
        tone: 'teal',
      },
      {
        x1: 962,
        y1: 286,
        x2: 962,
        y2: 322,
        label: 'Issues Found -> TelemetryReport (Clean Runs Skip)',
        tone: 'cobalt',
        labelOffsetX: 172,
      },
      {
        x1: 524,
        y1: 432,
        x2: 668,
        y2: 432,
        label: 'Sanitized',
        tone: 'cobalt',
      },
      {
        x1: 768,
        y1: 432,
        x2: 912,
        y2: 432,
        label: 'Evidence',
        tone: 'teal',
      },
      {
        x1: 1012,
        y1: 432,
        x2: 1156,
        y2: 432,
        label: 'Citations',
        tone: 'plum',
      },
      {
        x1: 1256,
        y1: 432,
        x2: 1400,
        y2: 432,
        label: 'Audit',
        tone: 'sage',
      },
      {
        x1: 364,
        y1: 432,
        x2: 328,
        y2: 432,
        label: 'SSE',
        tone: 'sage',
        dashed: true,
        labelOffsetY: -10,
      },
      {
        x1: 176,
        y1: 622,
        x2: 176,
        y2: 584,
        label: 'State & Playbooks',
        tone: 'cobalt',
        labelOffsetX: 66,
      },
      { x1: 488, y1: 622, x2: 488, y2: 584, tone: 'sage', dashed: true },
      { x1: 800, y1: 622, x2: 800, y2: 584, tone: 'plum', dashed: true },
      { x1: 1112, y1: 622, x2: 1112, y2: 584, tone: 'teal', dashed: true },
      {
        x1: 1424,
        y1: 584,
        x2: 1424,
        y2: 622,
        label: 'OTel Spans',
        tone: 'sand',
        dashed: true,
        labelOffsetX: 48,
      },
    ],
    curves: [
      {
        d: 'M 1450 508 L 1450 532 Q 1450 542 1440 542 L 1216 542 Q 1206 542 1206 532 L 1206 508',
        lx: 1328,
        ly: 560,
        label: 'SHACL / Audit Reject -> Retry <= 2',
        tone: 'terracotta',
        dashed: true,
      },
    ],
    bridgeLabels: [
      { x: 644, y: 607, text: 'READ-ONLY FASTMCP TOOLS', tone: 'sage' },
    ],
  },

  /* ============================================================
     2. AGENT SWARM (Bounded 4-Agent LangGraph + $0 Pre-Flight Gate)
     ============================================================ */
  {
    id: 'swarm',
    tabLabel: 'Agent Swarm',
    sheets: [
      {
        id: 'sw-pipeline',
        x: 24,
        y: 24,
        w: 1552,
        h: 536,
        title:
          'BOUNDED 4-AGENT LANGGRAPH SWARM ($0 PRE-FLIGHT GATE + CRITIC LOOP)',
        subtitle:
          'Invoked by Celery worker only when DuckDB or PySHACL flags issues (clean runs skip swarm at $0); chains 4 bounded agents with Critic retries (<= 2)',
        tone: 'sage',
      },
      {
        id: 'sw-infra',
        x: 24,
        y: 596,
        w: 1552,
        h: 228,
        title: 'BUDGET GUARDRAILS, READ-ONLY FASTMCP TOOLS & CHECKPOINT STATE',
        subtitle:
          'Every LLM call routes through LiteLLM + Valkey cache under a $0.05 / 20K-token cap; all data access stays strictly read-only via FastMCP',
        tone: 'cobalt',
      },
    ],
    nodes: [
      // Top Sheet: Clean 6-Node Horizontal Spine (268px spacing, zero overlap)
      {
        id: 'sw-gate',
        x: 138,
        y: 266,
        title: 'Deterministic Gate',
        subtitle: '$0 · Inject Scan · SHACL',
        glyph: 'guard',
        tone: 'terracotta',
      },
      {
        id: 'sw-investigator',
        x: 406,
        y: 266,
        title: 'Telemetry Investigator',
        subtitle: 'gpt-4.1-nano · 2 Turns',
        glyph: 'duckdb',
        tone: 'teal',
      },
      {
        id: 'sw-researcher',
        x: 674,
        y: 266,
        title: 'Docs & Ontology Agent',
        subtitle: 'gpt-4.1-nano · Neo4j + RAG',
        glyph: 'ontology',
        tone: 'plum',
      },
      {
        id: 'sw-architect',
        x: 942,
        y: 266,
        title: 'Patch Architect',
        subtitle: 'gpt-4.1-mini · Full Diff',
        glyph: 'patch',
        tone: 'sage',
      },
      {
        id: 'sw-critic',
        x: 1210,
        y: 266,
        title: 'Critic Verifier',
        subtitle: 'PySHACL + gpt-4.1-mini',
        glyph: 'critic',
        tone: 'terracotta',
      },
      {
        id: 'sw-out',
        x: 1478,
        y: 266,
        title: 'Checkpoint & SSE',
        subtitle: 'PostgresSaver · Live UI',
        glyph: 'console',
        tone: 'cobalt',
      },
      // Bottom Sheet: Backing Budget Gateway, Read-Only MCP, and Durable State
      {
        id: 'sw-litellm',
        x: 230,
        y: 714,
        title: 'LiteLLM Budget Gateway',
        subtitle: '$0.05 Cap · 20K Tok · Cache',
        glyph: 'router',
        tone: 'cobalt',
      },
      {
        id: 'sw-mcp-tel',
        x: 610,
        y: 714,
        title: 'telemetry + memory MCP',
        subtitle: 'Skew · Workers · Before/After',
        glyph: 'memory',
        tone: 'teal',
      },
      {
        id: 'sw-mcp-ont',
        x: 990,
        y: 714,
        title: 'ontology + docs MCP',
        subtitle: 'Neo4j Rules · Qdrant RRF',
        glyph: 'shacl',
        tone: 'plum',
      },
      {
        id: 'sw-pg-otel',
        x: 1370,
        y: 714,
        title: 'Postgres + OTel Spans',
        subtitle: 'Checkpoints · Playbooks · Trace',
        glyph: 'postgres',
        tone: 'sand',
      },
    ],
    arrows: [
      {
        x1: 192,
        y1: 266,
        x2: 352,
        y2: 266,
        label: 'Safe State',
        tone: 'terracotta',
      },
      {
        x1: 460,
        y1: 266,
        x2: 620,
        y2: 266,
        label: 'Evidence Brief',
        tone: 'teal',
      },
      {
        x1: 728,
        y1: 266,
        x2: 888,
        y2: 266,
        label: 'Graph + Cites',
        tone: 'plum',
      },
      {
        x1: 996,
        y1: 266,
        x2: 1156,
        y2: 266,
        label: 'PatchDiff',
        tone: 'sage',
      },
      {
        x1: 1264,
        y1: 266,
        x2: 1424,
        y2: 266,
        label: 'Approved',
        tone: 'cobalt',
      },
      // Bottom Sheet -> Top Sheet bridges
      {
        x1: 230,
        y1: 596,
        x2: 230,
        y2: 560,
        label: 'Tiered LLM Calls',
        tone: 'cobalt',
        dashed: true,
        labelOffsetX: 66,
      },
      {
        x1: 610,
        y1: 596,
        x2: 610,
        y2: 560,
        label: 'Read-Only MCP',
        tone: 'teal',
        dashed: true,
        labelOffsetX: 62,
      },
      {
        x1: 990,
        y1: 596,
        x2: 990,
        y2: 560,
        label: 'SHACL + Docs',
        tone: 'plum',
        dashed: true,
        labelOffsetX: 56,
      },
      {
        x1: 1370,
        y1: 560,
        x2: 1370,
        y2: 596,
        label: 'Save & Trace',
        tone: 'sand',
        dashed: true,
        labelOffsetX: 56,
      },
    ],
    curves: [
      // Self-Healing Critic Retry Loop (cleanly below Patch Architect & Critic)
      {
        d: 'M 1210 344 L 1210 434 Q 1210 444 1200 444 L 952 444 Q 942 444 942 434 L 942 344',
        lx: 1076,
        ly: 466,
        label: 'SHACL / Audit / Citation Violation -> Retry (<= 2)',
        tone: 'terracotta',
        dashed: true,
      },
    ],
    bridgeLabels: [],
  },

  /* ============================================================
     3. ASK AI & GUARDRAILS (5-Stage Guarded + Query Rewrite Pipeline)
     ============================================================ */
  {
    id: 'ask_ai',
    tabLabel: 'Ask AI',
    sheets: [
      {
        id: 'ask-pipeline',
        x: 24,
        y: 24,
        w: 1552,
        h: 536,
        title: 'ASK AI 5-STAGE GUARDED & CONTEXT-AWARE Q&A PIPELINE',
        subtitle:
          'Supports Current Run, Current Job, and Fleet scopes with 6 input shields, context-aware query rewrite, multi-query CRAG, and 4 output shields',
        tone: 'cobalt',
      },
      {
        id: 'ask-stores',
        x: 24,
        y: 596,
        w: 1552,
        h: 228,
        title: 'SCOPED CONTEXT, READ-ONLY MCP RETRIEVAL & ALLOWLIST BACKENDS',
        subtitle:
          'Grounds every response in live telemetry rollups, branch-3.5 Qdrant citations, tenant Graphiti history, and the strict Spark 3.5 ontology allowlist',
        tone: 'teal',
      },
    ],
    nodes: [
      // Top Sheet: 6-Node Horizontal Spine (268px spacing, zero overlap)
      {
        id: 'ask-query',
        x: 138,
        y: 224,
        title: 'Ask AI Request',
        subtitle: 'Run · Job · Fleet Scope',
        glyph: 'console',
        tone: 'cobalt',
      },
      {
        id: 'ask-in-guard',
        x: 406,
        y: 224,
        title: 'Input Guardrails',
        subtitle: '6 Checks · NFKC · PII · RO',
        glyph: 'guard',
        tone: 'terracotta',
      },
      {
        id: 'ask-rewriter',
        x: 674,
        y: 224,
        title: 'Query Rewriter',
        subtitle: 'Intent · Deictic · Synonyms',
        glyph: 'router',
        tone: 'plum',
      },
      {
        id: 'ask-ground',
        x: 942,
        y: 224,
        title: 'Multi-Query Ground',
        subtitle: 'CRAG (<=2) + Memory',
        glyph: 'rag',
        tone: 'teal',
      },
      {
        id: 'ask-synth',
        x: 1210,
        y: 224,
        title: 'LLM Synthesis',
        subtitle: 'gpt-4.1-nano · Sandboxed',
        glyph: 'analysts',
        tone: 'cobalt',
      },
      {
        id: 'ask-out-guard',
        x: 1478,
        y: 224,
        title: 'Output Guardrails',
        subtitle: '4 Checks · Allowlist · SHACL',
        glyph: 'critic',
        tone: 'sage',
      },
      // Secondary Outcomes inside Top Sheet (cleanly spaced below y=224)
      {
        id: 'ask-refusal',
        x: 406,
        y: 444,
        title: 'Zero-Cost Refusal',
        subtitle: '$0 LLM · Blocked Report',
        glyph: 'scrubber',
        tone: 'terracotta',
      },
      {
        id: 'ask-answer',
        x: 1478,
        y: 444,
        title: 'Verified Response',
        subtitle: 'Citations + Safe Configs',
        glyph: 'docs',
        tone: 'sage',
      },
      // Bottom Sheet: Context & Read-Only MCP Stores
      {
        id: 'ask-ctx',
        x: 230,
        y: 714,
        title: 'Run & Job Context',
        subtitle: 'Compact Telemetry & Rollups',
        glyph: 'duckdb',
        tone: 'cobalt',
      },
      {
        id: 'ask-docs-mcp',
        x: 610,
        y: 714,
        title: 'spark-docs-mcp',
        subtitle: 'Corrective RAG · 11 Docs',
        glyph: 'rrf',
        tone: 'teal',
      },
      {
        id: 'ask-mem-mcp',
        x: 990,
        y: 714,
        title: 'memory-mcp',
        subtitle: 'Tenant Graphiti History',
        glyph: 'memory',
        tone: 'plum',
      },
      {
        id: 'ask-ont-mcp',
        x: 1370,
        y: 714,
        title: 'ontology-mcp',
        subtitle: '66-Key Allowlist + SHACL',
        glyph: 'shacl',
        tone: 'sage',
      },
    ],
    arrows: [
      {
        x1: 192,
        y1: 224,
        x2: 352,
        y2: 224,
        label: 'Raw Prompt',
        tone: 'cobalt',
      },
      {
        x1: 460,
        y1: 224,
        x2: 620,
        y2: 224,
        label: 'Sanitized',
        tone: 'sage',
      },
      {
        x1: 728,
        y1: 224,
        x2: 888,
        y2: 224,
        label: 'Doc + Mem Q',
        tone: 'plum',
      },
      {
        x1: 996,
        y1: 224,
        x2: 1156,
        y2: 224,
        label: '<UNTRUSTED>',
        tone: 'teal',
      },
      {
        x1: 1264,
        y1: 224,
        x2: 1424,
        y2: 224,
        label: 'Candidate',
        tone: 'cobalt',
      },
      // Vertical early-block & verified-output arrows
      {
        x1: 406,
        y1: 300,
        x2: 406,
        y2: 386,
        label: 'Inject / Write / Off-Topic',
        tone: 'terracotta',
        dashed: true,
        labelOffsetX: 92,
      },
      {
        x1: 1478,
        y1: 300,
        x2: 1478,
        y2: 386,
        label: '0% PII · SHACL OK',
        tone: 'sage',
        labelOffsetX: -72,
      },
      // Bottom Sheet -> Top Sheet bridges
      {
        x1: 230,
        y1: 596,
        x2: 230,
        y2: 560,
        label: 'Scope Anchors',
        tone: 'cobalt',
        dashed: true,
        labelOffsetX: 58,
      },
      {
        x1: 610,
        y1: 596,
        x2: 610,
        y2: 560,
        label: 'Dedup Citations',
        tone: 'teal',
        dashed: true,
        labelOffsetX: 64,
      },
      {
        x1: 990,
        y1: 596,
        x2: 990,
        y2: 560,
        label: 'Trend / History',
        tone: 'plum',
        dashed: true,
        labelOffsetX: 60,
      },
      {
        x1: 1370,
        y1: 596,
        x2: 1370,
        y2: 560,
        label: 'Strict Allowlist',
        tone: 'sage',
        dashed: true,
        labelOffsetX: 64,
      },
    ],
    curves: [
      // Fallback path when mock/offline or budget exhausted
      {
        d: 'M 942 300 L 942 362 Q 942 372 952 372 L 1384 372 Q 1394 372 1394 362 L 1394 244 Q 1394 234 1404 234 L 1424 234',
        lx: 1168,
        ly: 390,
        label: 'Deterministic Metric-Backed Fallback (CI $0 Mode)',
        tone: 'sand',
        dashed: true,
      },
    ],
    bridgeLabels: [],
  },

  /* ============================================================
     4. READ-ONLY FASTMCP SERVERS & REGISTERED TOOLS
     ============================================================ */
  {
    id: 'mcp',
    tabLabel: 'MCP Servers',
    sheets: [
      {
        id: 'mcp-callers',
        x: 24,
        y: 24,
        w: 312,
        h: 800,
        title: 'AI CALLERS & GUARDRAILS',
        subtitle: 'Swarm & Ask AI invoke strictly read-only MCP tools',
        tone: 'cobalt',
      },
      {
        id: 'mcp-servers',
        x: 372,
        y: 24,
        w: 848,
        h: 800,
        title: '4 SANDBOXED FASTMCP SERVERS · 17 MCP + 2 DUCKDB TOOLS',
        subtitle:
          'Read-only SELECT / Cypher / Vector retrieval over typed Pydantic v2 contracts',
        tone: 'sage',
      },
      {
        id: 'mcp-stores',
        x: 1256,
        y: 24,
        w: 320,
        h: 800,
        title: 'BACKING DATA STORES',
        subtitle: 'Isolated read-only views & tenant-scoped indexes',
        tone: 'teal',
      },
    ],
    nodes: [
      // Left: Callers & Guardrail Layer
      {
        id: 'mcp-swarm',
        x: 180,
        y: 196,
        title: 'Bounded 4-Agent Swarm',
        subtitle: 'Investigator · Researcher · Critic',
        glyph: 'analysts',
        tone: 'cobalt',
      },
      {
        id: 'mcp-ask-ai',
        x: 180,
        y: 432,
        title: 'Ask AI Assistant',
        subtitle: 'Query Rewriter · Guardrails',
        glyph: 'console',
        tone: 'sage',
      },
      {
        id: 'mcp-guard',
        x: 180,
        y: 668,
        title: 'MCP Guardrail Layer',
        subtitle: 'Read-Only SQL · Cypher · group_id',
        glyph: 'guard',
        tone: 'terracotta',
      },
      // Center: 4 FastMCP Servers with their exact tools
      {
        id: 'srv-telemetry',
        x: 590,
        y: 180,
        title: 'telemetry-mcp',
        subtitle: '8 FastMCP + 2 Worker/Page Tools',
        glyph: 'duckdb',
        tone: 'terracotta',
        tools: [
          'get_report_summary · get_stage_skew',
          'get_spill_stages · get_sql_plans',
          'get_scan_tasks · get_storage_blocks',
          'get_failures · get_stage_timeline',
          'get_executor_metrics · get_stages_page',
        ],
      },
      {
        id: 'srv-ontology',
        x: 1004,
        y: 180,
        title: 'ontology-mcp',
        subtitle: '4 Tools · Neo4j + PySHACL',
        glyph: 'ontology',
        tone: 'plum',
        tools: [
          'trace_root_cause(rule_id)',
          'validate_configs(strict_allowlist)',
          'get_config_relationships(keys)',
          'get_graph_snapshot()',
        ],
      },
      {
        id: 'srv-memory',
        x: 590,
        y: 544,
        title: 'memory-mcp',
        subtitle: '3 Tools · Tenant group_id',
        glyph: 'memory',
        tone: 'sand',
        tools: [
          'search_job_history(group_id, q)',
          'get_before_after_runs(job_id)',
          'list_playbooks(group_id)',
        ],
      },
      {
        id: 'srv-docs',
        x: 1004,
        y: 544,
        title: 'spark-docs-mcp',
        subtitle: '2 Tools · Qdrant Hybrid RRF',
        glyph: 'rag',
        tone: 'teal',
        tools: ['hybrid_search(query, top_k)', 'corrective_retrieve(query)'],
      },
      // Right: Backing Stores
      {
        id: 'store-parquet',
        x: 1416,
        y: 170,
        title: 'DuckDB + SeaweedFS',
        subtitle: '10 Parquet Tables · 152 Cols',
        glyph: 'parquet',
        tone: 'terracotta',
      },
      {
        id: 'store-neo4j',
        x: 1416,
        y: 356,
        title: 'Neo4j :Ontology_*',
        subtitle: '66 Configs · 16 Dep · 15 Conf',
        glyph: 'shacl',
        tone: 'plum',
      },
      {
        id: 'store-graphiti',
        x: 1416,
        y: 542,
        title: 'Graphiti + Postgres',
        subtitle: 'Bi-Temporal Facts & Playbooks',
        glyph: 'postgres',
        tone: 'sand',
      },
      {
        id: 'store-qdrant',
        x: 1416,
        y: 724,
        title: 'Qdrant Spark 3.5',
        subtitle: '11 Docs · BGE + BM25 + Rerank',
        glyph: 'rrf',
        tone: 'teal',
      },
    ],
    arrows: [
      {
        x1: 234,
        y1: 180,
        x2: 534,
        y2: 180,
        label: 'MCP Invoke',
        tone: 'terracotta',
      },
      {
        x1: 180,
        y1: 266,
        x2: 180,
        y2: 376,
        label: 'Shared MCP',
        tone: 'sage',
        dashed: true,
        labelOffsetX: 52,
      },
      {
        x1: 180,
        y1: 502,
        x2: 180,
        y2: 612,
        label: 'Enforce',
        tone: 'terracotta',
        dashed: true,
        labelOffsetX: 44,
      },
    ],
    curves: [
      // Swarm -> memory-mcp
      {
        d: 'M 234 212 L 348 212 Q 358 212 358 222 L 358 534 Q 358 544 368 544 L 534 544',
        lx: 446,
        ly: 532,
        label: 'Tenant Scoped',
        tone: 'sand',
      },
      // Ask AI & Critic -> ontology-mcp
      {
        d: 'M 234 432 L 778 432 Q 788 432 788 422 L 788 190 Q 788 180 798 180 L 948 180',
        lx: 866,
        ly: 168,
        label: 'SHACL Check',
        tone: 'plum',
      },
      // Guardrail -> spark-docs-mcp (routed cleanly under memory-mcp tool box)
      {
        d: 'M 234 668 L 352 668 Q 362 668 362 678 L 362 714 Q 362 724 372 724 L 780 724 Q 790 724 790 714 L 790 554 Q 790 544 800 544 L 948 544',
        lx: 866,
        ly: 532,
        label: 'Doc Grounding',
        tone: 'teal',
      },
      // telemetry-mcp -> DuckDB + SeaweedFS (routed cleanly above ontology-mcp)
      {
        d: 'M 590 124 L 590 96 Q 590 86 600 86 L 1228 86 Q 1238 86 1238 96 L 1238 160 Q 1238 170 1248 170 L 1360 170',
        lx: 936,
        ly: 76,
        label: 'SELECT Parquet',
        tone: 'terracotta',
      },
      // ontology-mcp -> Neo4j (single continuous curve, no mid-air arrowhead)
      {
        d: 'M 1058 180 L 1226 180 Q 1236 180 1236 190 L 1236 346 Q 1236 356 1246 356 L 1360 356',
        lx: 1296,
        ly: 344,
        label: 'MATCH',
        tone: 'plum',
      },
      // memory-mcp -> Graphiti + Postgres (starts cleanly at tool box bottom)
      {
        d: 'M 590 688 L 590 778 Q 590 788 600 788 L 1228 788 Q 1238 788 1238 778 L 1238 552 Q 1238 542 1248 542 L 1360 542',
        lx: 936,
        ly: 778,
        label: 'Episodes + Playbooks',
        tone: 'sand',
      },
      // spark-docs-mcp -> Qdrant (single continuous curve, no mid-air arrowhead)
      {
        d: 'M 1058 544 L 1226 544 Q 1236 544 1236 554 L 1236 714 Q 1236 724 1246 724 L 1360 724',
        lx: 1296,
        ly: 712,
        label: 'RRF Search',
        tone: 'teal',
      },
    ],
    bridgeLabels: [],
  },

  /* ============================================================
     5. HYBRID RAG (Zero-Overlap Dual-Track Convergence + Corrective Loop)
     ============================================================ */
  {
    id: 'rag',
    tabLabel: 'Hybrid RAG',
    sheets: [
      {
        id: 'rag-online',
        x: 24,
        y: 24,
        w: 1552,
        h: 568,
        title: 'HYBRID RETRIEVAL, RRF FUSION & CORRECTIVE GROUNDING',
        subtitle:
          'Every query searches semantic meaning and exact Spark config keys in parallel, fuses ranks via RRF, reranks on local ONNX CPU, and verifies citation sufficiency',
        tone: 'teal',
      },
      {
        id: 'rag-index',
        x: 24,
        y: 626,
        w: 1552,
        h: 198,
        title: 'OFFLINE SPARK 3.5 DOCS INDEXING PIPELINE ($0 LOCAL ONNX)',
        subtitle:
          '11 official Apache Spark 3.5 reference docs (MD + RST) are chunked by heading anchor and embedded into dual named Qdrant vectors',
        tone: 'sand',
      },
    ],
    nodes: [
      {
        id: 'rag-query',
        x: 138,
        y: 294,
        title: 'Agent / Ask AI Query',
        subtitle: 'Query Rewriter · docs-mcp',
        glyph: 'console',
        tone: 'cobalt',
      },
      {
        id: 'rag-dense-track',
        x: 422,
        y: 174,
        title: 'BGE Dense Search',
        subtitle: 'bge-base-en-v1.5 · 768d',
        glyph: 'rag',
        tone: 'teal',
      },
      {
        id: 'rag-bm25-track',
        x: 422,
        y: 414,
        title: 'BM25 Sparse Search',
        subtitle: 'Qdrant/bm25 · Exact Key',
        glyph: 'parquet',
        tone: 'plum',
      },
      {
        id: 'rag-rrf',
        x: 718,
        y: 294,
        title: 'RRF Rank Fusion',
        subtitle: 'Prefetch 20 -> RRF Merge',
        glyph: 'rrf',
        tone: 'plum',
      },
      {
        id: 'rag-rerank',
        x: 982,
        y: 294,
        title: 'ONNX Cross-Encoder',
        subtitle: 'bge-reranker-base (CPU)',
        glyph: 'diagnostics',
        tone: 'sage',
      },
      {
        id: 'rag-gate',
        x: 1236,
        y: 294,
        title: 'Sufficiency Check',
        subtitle: 'CRAG Gate · Score >= -2.0',
        glyph: 'critic',
        tone: 'terracotta',
      },
      {
        id: 'rag-citations',
        x: 1474,
        y: 294,
        title: 'CitationSpan',
        subtitle: 'doc_file + #anchor · v3.5',
        glyph: 'docs',
        tone: 'sage',
      },
      {
        id: 'rag-src',
        x: 220,
        y: 736,
        title: 'Spark 3.5 Docs Corpus',
        subtitle: '11 Branch-3.5 Docs (MD+RST)',
        glyph: 'docs',
        tone: 'cobalt',
      },
      {
        id: 'rag-chunker',
        x: 606,
        y: 736,
        title: 'Heading Chunker',
        subtitle: 'Preserves #anchors & Keys',
        glyph: 'chunker',
        tone: 'sand',
      },
      {
        id: 'rag-onnx-enc',
        x: 994,
        y: 736,
        title: 'Dual ONNX Encoders',
        subtitle: 'BGE Dense + BM25 Sparse',
        glyph: 'rrf',
        tone: 'teal',
      },
      {
        id: 'rag-qdrant',
        x: 1380,
        y: 736,
        title: 'Qdrant Collection',
        subtitle: 'spark_35_docs · Batch 64',
        glyph: 'postgres',
        tone: 'sage',
      },
    ],
    arrows: [
      {
        x1: 772,
        y1: 294,
        x2: 928,
        y2: 294,
        label: 'Top-K Fused',
        tone: 'plum',
      },
      { x1: 1036, y1: 294, x2: 1182, y2: 294, label: 'Score', tone: 'sage' },
      { x1: 1290, y1: 294, x2: 1420, y2: 294, label: 'Grounded', tone: 'sage' },
      { x1: 274, y1: 736, x2: 552, y2: 736, label: 'Parse', tone: 'cobalt' },
      {
        x1: 660,
        y1: 736,
        x2: 940,
        y2: 736,
        label: 'Chunked Sections',
        tone: 'sand',
      },
      {
        x1: 1048,
        y1: 736,
        x2: 1326,
        y2: 736,
        label: 'Upsert Vectors (Batch 64)',
        tone: 'teal',
      },
      {
        x1: 800,
        y1: 626,
        x2: 800,
        y2: 592,
        label: 'Qdrant Hybrid Index (Dense + BM25)',
        tone: 'teal',
        dashed: true,
        labelOffsetX: 128,
      },
    ],
    curves: [
      // Symmetric non-overlapping fork traces (both bend at x = 268)
      {
        d: 'M 192 286 L 258 286 Q 268 286 268 276 L 268 184 Q 268 174 278 174 L 368 174',
        lx: 320,
        ly: 162,
        label: 'Semantic',
        tone: 'teal',
      },
      {
        d: 'M 192 302 L 258 302 Q 268 302 268 312 L 268 404 Q 268 414 278 414 L 368 414',
        lx: 320,
        ly: 402,
        label: 'Exact Key',
        tone: 'plum',
      },
      // Symmetric non-overlapping convergence traces (both bend at x = 582)
      {
        d: 'M 476 174 L 572 174 Q 582 174 582 184 L 582 276 Q 582 286 592 286 L 664 286',
        lx: 528,
        ly: 162,
        label: 'Dense Rank',
        tone: 'teal',
      },
      {
        d: 'M 476 414 L 572 414 Q 582 414 582 404 L 582 312 Q 582 302 592 302 L 664 302',
        lx: 528,
        ly: 402,
        label: 'BM25 Rank',
        tone: 'plum',
      },
      // Unbroken dashed Corrective RAG Retry Loop (label cleanly below line!)
      {
        d: 'M 1236 372 L 1236 530 Q 1236 540 1226 540 L 148 540 Q 138 540 138 530 L 138 372',
        lx: 687,
        ly: 558,
        label:
          'Weak evidence -> Reformulate query with canonical Spark 3.5 keys & retry',
        tone: 'terracotta',
        dashed: true,
      },
    ],
    bridgeLabels: [],
  },

  /* ============================================================
     6. BI-TEMPORAL MEMORY (Split Dual-Memory + Clean Supersession)
     ============================================================ */
  {
    id: 'memory',
    tabLabel: 'Memory',
    sheets: [
      {
        id: 'mem-ingest',
        x: 24,
        y: 24,
        w: 312,
        h: 800,
        title: 'TENANT-SCOPED CAPTURE',
        subtitle: 'Every run is isolated by group_id before writing memory',
        tone: 'cobalt',
      },
      {
        id: 'mem-episodic',
        x: 382,
        y: 24,
        w: 836,
        h: 410,
        title: 'EPISODIC BI-TEMPORAL GRAPH (GRAPHITI ON NEO4J)',
        subtitle:
          'Tracks what was true when: valid_at marks active bottlenecks and invalid_at supersedes fixed baseline symptoms',
        tone: 'plum',
      },
      {
        id: 'mem-procedural',
        x: 382,
        y: 468,
        w: 836,
        h: 356,
        title: 'PROCEDURAL PLAYBOOK MEMORY (POSTGRESQL)',
        subtitle:
          'Stores Critic-verified config patches paired with measured before/after speedup ratios for reuse',
        tone: 'sage',
      },
      {
        id: 'mem-recall',
        x: 1264,
        y: 24,
        w: 312,
        h: 800,
        title: 'READ-ONLY RECALL',
        subtitle: 'memory-mcp serves live history to Swarm & Ask AI',
        tone: 'teal',
      },
    ],
    nodes: [
      {
        id: 'mem-run',
        x: 180,
        y: 184,
        title: 'Baseline / Patched Run',
        subtitle: 'Duration · Spill · Rules',
        glyph: 'spark',
        tone: 'terracotta',
      },
      {
        id: 'mem-tenant',
        x: 180,
        y: 416,
        title: 'Tenant Isolation',
        subtitle: 'group_id = tenant_id',
        glyph: 'guard',
        tone: 'cobalt',
      },
      {
        id: 'mem-embed',
        x: 180,
        y: 644,
        title: 'ONNX BGE + Reranker',
        subtitle: 'Local CPU ($0 Spend)',
        glyph: 'rag',
        tone: 'teal',
      },
      {
        id: 'mem-episode',
        x: 500,
        y: 204,
        title: 'Deterministic Extractor',
        subtitle: '$0 Local · Entities & Edges',
        glyph: 'chunker',
        tone: 'sand',
      },
      {
        id: 'mem-active',
        x: 800,
        y: 204,
        title: 'Active Fact Edge',
        subtitle: 'valid_at = t1 (Baseline)',
        glyph: 'memory',
        tone: 'plum',
      },
      {
        id: 'mem-supersede',
        x: 1100,
        y: 204,
        title: 'Patched Supersession',
        subtitle: 'Sets invalid_at = t2',
        glyph: 'rerun',
        tone: 'terracotta',
      },
      {
        id: 'mem-verified',
        x: 500,
        y: 644,
        title: 'Verified Patch Diff',
        subtitle: 'Critic + Speedup Proof',
        glyph: 'patch',
        tone: 'sage',
      },
      {
        id: 'mem-playbook',
        x: 800,
        y: 644,
        title: 'Playbook Builder',
        subtitle: 'Job · Bottleneck · Ratio',
        glyph: 'playbook',
        tone: 'teal',
      },
      {
        id: 'mem-pg',
        x: 1100,
        y: 644,
        title: 'PostgreSQL Store',
        subtitle: 'ACID Tenant Playbooks',
        glyph: 'postgres',
        tone: 'cobalt',
      },
      {
        id: 'mem-search-tool',
        x: 1420,
        y: 204,
        title: 'search_job_history',
        subtitle: 'Active & Past Facts',
        glyph: 'memory',
        tone: 'plum',
      },
      {
        id: 'mem-delta-tool',
        x: 1420,
        y: 424,
        title: 'before_after_runs',
        subtitle: 'Measured Speedup Delta',
        glyph: 'rerun',
        tone: 'sage',
      },
      {
        id: 'mem-agent-out',
        x: 1420,
        y: 644,
        title: 'Swarm & Ask AI',
        subtitle: 'History-Aware Guidance',
        glyph: 'console',
        tone: 'teal',
      },
    ],
    arrows: [
      {
        x1: 180,
        y1: 262,
        x2: 180,
        y2: 374,
        label: 'Scope Tenant',
        tone: 'cobalt',
        labelOffsetX: 52,
      },
      {
        x1: 180,
        y1: 494,
        x2: 180,
        y2: 602,
        label: 'Embed Text',
        tone: 'teal',
        labelOffsetX: 48,
      },
      { x1: 554, y1: 204, x2: 746, y2: 204, label: 'Write Fact', tone: 'plum' },
      {
        x1: 854,
        y1: 204,
        x2: 1046,
        y2: 204,
        label: 'Patched Fix',
        tone: 'terracotta',
      },
      {
        x1: 1154,
        y1: 204,
        x2: 1366,
        y2: 204,
        label: 'memory-mcp',
        tone: 'plum',
        dashed: true,
      },
      { x1: 234, y1: 644, x2: 446, y2: 644, label: 'Speedup', tone: 'sage' },
      { x1: 554, y1: 644, x2: 746, y2: 644, label: 'Extract', tone: 'sage' },
      { x1: 854, y1: 644, x2: 1046, y2: 644, label: 'Persist', tone: 'cobalt' },
      {
        x1: 1420,
        y1: 282,
        x2: 1420,
        y2: 382,
        label: 'Timeline',
        tone: 'plum',
        labelOffsetX: 44,
      },
      {
        x1: 1420,
        y1: 502,
        x2: 1420,
        y2: 602,
        label: 'Context',
        tone: 'teal',
        labelOffsetX: 42,
      },
    ],
    curves: [
      {
        d: 'M 234 416 L 348 416 Q 358 416 358 406 L 358 214 Q 358 204 368 204 L 446 204',
        lx: 406,
        ly: 192,
        label: 'Episode',
        tone: 'plum',
      },
      // Unbroken dashed Supersession Loop (label cleanly underneath!)
      {
        d: 'M 1100 282 L 1100 364 Q 1100 374 1090 374 L 810 374 Q 800 374 800 364 L 800 282',
        lx: 950,
        ly: 392,
        label:
          'Invalidate old baseline edge -> Keep history without stale noise',
        tone: 'terracotta',
        dashed: true,
      },
      {
        d: 'M 1154 644 L 1230 644 Q 1240 644 1240 634 L 1240 434 Q 1240 424 1250 424 L 1366 424',
        lx: 1306,
        ly: 412,
        label: 'list_playbooks',
        tone: 'sage',
        dashed: true,
      },
    ],
    bridgeLabels: [],
  },

  /* ============================================================
     7. SPARK ONTOLOGY (Causal Graph + Zero-Overlap 3-Shield Funnel)
     ============================================================ */
  {
    id: 'ontology',
    tabLabel: 'Ontology',
    sheets: [
      {
        id: 'ont-causal',
        x: 24,
        y: 24,
        w: 1552,
        h: 316,
        title: 'CAUSAL KNOWLEDGE GRAPH (LINKML -> PYSHACL 100% -> NEO4J)',
        subtitle:
          'Deterministic graph traversal turns 14 Spark telemetry rules into explainable root causes, ranked actions, 66 config keys, and 26 official doc anchors',
        tone: 'cobalt',
      },
      {
        id: 'ont-guardrail',
        x: 24,
        y: 374,
        w: 1552,
        h: 450,
        title:
          'RUNTIME CONFIG VALIDATOR & 3-SHIELD GUARDRAIL FUNNEL (ONTOLOGY-MCP)',
        subtitle:
          'Every Swarm or Ask AI config patch must pass three parallel deterministic rule shields before reaching the user',
        tone: 'terracotta',
      },
    ],
    nodes: [
      {
        id: 'ont-linkml',
        x: 138,
        y: 190,
        title: 'LinkML + PySHACL',
        subtitle: '2,041 Triples · 100% Gate',
        glyph: 'shacl',
        tone: 'sage',
      },
      {
        id: 'ont-sym',
        x: 410,
        y: 190,
        title: 'Observed Symptom',
        subtitle: '14 Rules · Skew · Spill · UDF',
        glyph: 'diagnostics',
        tone: 'terracotta',
      },
      {
        id: 'ont-rc',
        x: 682,
        y: 190,
        title: 'Root Cause',
        subtitle: '10 Bottleneck Families',
        glyph: 'analysts',
        tone: 'plum',
      },
      {
        id: 'ont-act',
        x: 954,
        y: 190,
        title: 'Tuning Action',
        subtitle: '13 Actions · 10 Tradeoffs',
        glyph: 'patch',
        tone: 'sage',
      },
      {
        id: 'ont-cfg',
        x: 1226,
        y: 190,
        title: 'Spark Configs',
        subtitle: '66 Canonical Keys · Scope',
        glyph: 'api',
        tone: 'cobalt',
      },
      {
        id: 'ont-doc',
        x: 1476,
        y: 190,
        title: 'Doc Section',
        subtitle: '26 Branch-3.5 #anchors',
        glyph: 'docs',
        tone: 'teal',
      },
      {
        id: 'ont-proposed',
        x: 168,
        y: 616,
        title: 'Proposed LLM Patch',
        subtitle: 'Swarm & Ask AI Config Map',
        glyph: 'patch',
        tone: 'cobalt',
      },
      {
        id: 'ont-allowlist',
        x: 740,
        y: 486,
        title: 'Allowlist + RapidFuzz',
        subtitle: 'Blocks Hallucinated / Typoed Keys',
        glyph: 'guard',
        tone: 'sand',
      },
      {
        id: 'ont-depends',
        x: 740,
        y: 616,
        title: 'DEPENDS_ON & REPLACED_BY',
        subtitle: '16 Deps · Deprecated Traps',
        glyph: 'ontology',
        tone: 'sage',
      },
      {
        id: 'ont-conflicts',
        x: 740,
        y: 746,
        title: 'CONFLICTS_WITH & Bounds',
        subtitle: '15 Conflicts · OOM Limits',
        glyph: 'scrubber',
        tone: 'terracotta',
      },
      {
        id: 'ont-verdict',
        x: 1380,
        y: 616,
        title: 'Critic & Ask AI Gate',
        subtitle: 'Verified or Violation Fix',
        glyph: 'critic',
        tone: 'teal',
      },
    ],
    arrows: [
      { x1: 192, y1: 190, x2: 356, y2: 190, label: 'Load Neo4j', tone: 'sage' },
      {
        x1: 464,
        y1: 190,
        x2: 628,
        y2: 190,
        label: 'INDICATES',
        tone: 'terracotta',
      },
      {
        x1: 736,
        y1: 190,
        x2: 900,
        y2: 190,
        label: 'RESOLVED_BY',
        tone: 'plum',
      },
      { x1: 1008, y1: 190, x2: 1172, y2: 190, label: 'TUNES', tone: 'sage' },
      { x1: 1280, y1: 190, x2: 1422, y2: 190, label: 'CITES', tone: 'cobalt' },
      {
        x1: 222,
        y1: 616,
        x2: 686,
        y2: 616,
        label: 'Check Prerequisites',
        tone: 'sage',
        labelOffsetX: 68,
      },
      {
        x1: 794,
        y1: 616,
        x2: 1326,
        y2: 616,
        label: 'Dependency Verdict',
        tone: 'sage',
        labelOffsetX: -96,
      },
      {
        x1: 800,
        y1: 340,
        x2: 800,
        y2: 374,
        label: 'Canonical Spark 3.5 Rules',
        tone: 'cobalt',
        dashed: true,
        labelOffsetX: 94,
      },
    ],
    curves: [
      // Distinct non-overlapping Y launch/land traces (602, 616, 630)
      {
        d: 'M 222 602 L 358 602 Q 368 602 368 592 L 368 496 Q 368 486 378 486 L 686 486',
        lx: 528,
        ly: 474,
        label: 'Check Key Names',
        tone: 'sand',
      },
      {
        d: 'M 222 630 L 358 630 Q 368 630 368 640 L 368 736 Q 368 746 378 746 L 686 746',
        lx: 528,
        ly: 734,
        label: 'Check Invariants',
        tone: 'terracotta',
      },
      {
        d: 'M 794 486 L 1102 486 Q 1112 486 1112 496 L 1112 592 Q 1112 602 1122 602 L 1326 602',
        lx: 954,
        ly: 474,
        label: 'Allowlist Pass',
        tone: 'sand',
      },
      {
        d: 'M 794 746 L 1102 746 Q 1112 746 1112 736 L 1112 640 Q 1112 630 1122 630 L 1326 630',
        lx: 954,
        ly: 734,
        label: 'Zero Conflicts',
        tone: 'terracotta',
      },
    ],
    bridgeLabels: [],
  },

  /* ============================================================
     8. PYDANTIC EVALS (Component-Based 7-Component Scorecard)
     ============================================================ */
  {
    id: 'evals',
    tabLabel: 'Evals',
    sheets: [
      {
        id: 'ev-run',
        x: 24,
        y: 24,
        w: 360,
        h: 800,
        title: 'BENCHMARK HARNESS (CI $0 & LIVE)',
        subtitle: 'Replays 8 golden Spark 3.5 cases & OTel spans',
        tone: 'sand',
      },
      {
        id: 'ev-cascade',
        x: 436,
        y: 24,
        w: 380,
        h: 800,
        title: 'CASCADING GRADER STACK',
        subtitle: '122 code checks <1ms -> ML -> judge -> stat gates',
        tone: 'plum',
      },
      {
        id: 'ev-gate',
        x: 868,
        y: 24,
        w: 708,
        h: 800,
        title: 'COMPONENT-BASED EVALUATION SCORECARD (7 COMPONENTS)',
        subtitle:
          'Maps all 127 metrics across 8 domains to Optz-Spark components & PR ship gate',
        tone: 'sage',
      },
    ],
    nodes: [
      // Left Sheet: Benchmark Harness
      {
        id: 'ev-golden',
        x: 204,
        y: 184,
        title: 'Golden Incident Suite',
        subtitle: '8 Cases · G-01..G-08',
        glyph: 'golden',
        tone: 'sand',
      },
      {
        id: 'ev-sut',
        x: 204,
        y: 416,
        title: 'Pydantic Eval Runner',
        subtitle: '4-Agent Swarm · MCP · Ask AI',
        glyph: 'analysts',
        tone: 'cobalt',
      },
      {
        id: 'ev-otel',
        x: 204,
        y: 648,
        title: 'In-Memory OTel Spans',
        subtitle: '189 Spans · Zero Server',
        glyph: 'evals',
        tone: 'plum',
      },
      // Middle Sheet: Cascading Grader Stack
      {
        id: 'ev-t1',
        x: 626,
        y: 158,
        title: 'Code Graders (<1ms)',
        subtitle: '122 Deterministic Checks',
        glyph: 'diagnostics',
        tone: 'sage',
      },
      {
        id: 'ev-t2',
        x: 626,
        y: 332,
        title: 'Formal & Local ML',
        subtitle: 'PySHACL · Rerank · Scrub',
        glyph: 'shacl',
        tone: 'teal',
      },
      {
        id: 'ev-t3',
        x: 626,
        y: 506,
        title: 'Budget-Capped Judge',
        subtitle: '$0 CI · $0.25 Live Cap',
        glyph: 'router',
        tone: 'sand',
      },
      {
        id: 'ev-t4',
        x: 626,
        y: 680,
        title: 'Statistical Ship Gates',
        subtitle: 'Kappa · AC1 · CI95 · Swap',
        glyph: 'stats',
        tone: 'plum',
      },
      // Right Sheet: 7 Application Component Eval Gates + Scorecard Verdict
      {
        id: 'ev-mcp',
        x: 1046,
        y: 158,
        title: 'MCP Servers',
        subtitle: 'Tool Recall · AST · 0% Mutate',
        glyph: 'guard',
        tone: 'sage',
      },
      {
        id: 'ev-agents',
        x: 1398,
        y: 158,
        title: 'Agent Swarm',
        subtitle: '4-Agent F1 · Critic · pass^3',
        glyph: 'analysts',
        tone: 'cobalt',
      },
      {
        id: 'ev-rag',
        x: 1046,
        y: 332,
        title: 'Hybrid RAG',
        subtitle: 'Hit@5 · MRR · ALCE Citations',
        glyph: 'rag',
        tone: 'teal',
      },
      {
        id: 'ev-ontology',
        x: 1398,
        y: 332,
        title: 'Spark Ontology',
        subtitle: '100% PySHACL · 0% Bad Cfg',
        glyph: 'ontology',
        tone: 'plum',
      },
      {
        id: 'ev-memory',
        x: 1046,
        y: 506,
        title: 'Bi-Temporal Memory',
        subtitle: 'Temporal Acc · Tenant group_id',
        glyph: 'memory',
        tone: 'sand',
      },
      {
        id: 'ev-telemetry',
        x: 1398,
        y: 506,
        title: 'Event Telemetry',
        subtitle: 'DuckDB Parse · OTel · Cost SLA',
        glyph: 'duckdb',
        tone: 'terracotta',
      },
      {
        id: 'ev-guardrails',
        x: 1046,
        y: 680,
        title: 'Ask AI & Guardrails',
        subtitle: '6-In/4-Out · 0% ASR · 0% FRR',
        glyph: 'scrubber',
        tone: 'sage',
      },
      {
        id: 'ev-verdict',
        x: 1398,
        y: 680,
        title: 'Scorecard & PR Gate',
        subtitle: '7/7 Components + Stat Gates',
        glyph: 'critic',
        tone: 'cobalt',
      },
    ],
    arrows: [
      // Left Sheet vertical flow
      {
        x1: 204,
        y1: 262,
        x2: 204,
        y2: 374,
        label: 'CaseEvalInput',
        tone: 'sand',
        labelOffsetX: 56,
      },
      {
        x1: 204,
        y1: 494,
        x2: 204,
        y2: 606,
        label: 'Trace Tools',
        tone: 'plum',
        labelOffsetX: 50,
      },
      // Middle Sheet grader cascade
      {
        x1: 626,
        y1: 234,
        x2: 626,
        y2: 292,
        label: 'Fast Pass',
        tone: 'sage',
        labelOffsetX: 46,
      },
      {
        x1: 626,
        y1: 408,
        x2: 626,
        y2: 466,
        label: 'Formal OK',
        tone: 'teal',
        labelOffsetX: 48,
      },
      {
        x1: 626,
        y1: 582,
        x2: 626,
        y2: 640,
        label: 'Calibrate',
        tone: 'sand',
        labelOffsetX: 46,
      },
      // Middle Sheet -> Right Sheet component lanes
      {
        x1: 680,
        y1: 158,
        x2: 992,
        y2: 158,
        label: 'Tool & AST',
        tone: 'sage',
      },
      {
        x1: 680,
        y1: 332,
        x2: 992,
        y2: 332,
        label: 'IR & SHACL',
        tone: 'teal',
      },
      {
        x1: 680,
        y1: 506,
        x2: 992,
        y2: 506,
        label: 'Memory & Ops',
        tone: 'sand',
      },
      {
        x1: 680,
        y1: 680,
        x2: 992,
        y2: 680,
        label: 'Safety & CI',
        tone: 'plum',
      },
      // Right Sheet cross-column component checks
      {
        x1: 1100,
        y1: 158,
        x2: 1344,
        y2: 158,
        label: 'Tool Calls',
        tone: 'sage',
        dashed: true,
      },
      {
        x1: 1100,
        y1: 332,
        x2: 1344,
        y2: 332,
        label: 'Citations',
        tone: 'teal',
        dashed: true,
      },
      {
        x1: 1100,
        y1: 506,
        x2: 1344,
        y2: 506,
        label: 'History & OTel',
        tone: 'sand',
        dashed: true,
      },
      {
        x1: 1100,
        y1: 680,
        x2: 1344,
        y2: 680,
        label: 'Guardrail Gate',
        tone: 'cobalt',
      },
      // Right Sheet vertical rollup into PR Gate
      {
        x1: 1398,
        y1: 234,
        x2: 1398,
        y2: 292,
        tone: 'cobalt',
        dashed: true,
      },
      {
        x1: 1398,
        y1: 408,
        x2: 1398,
        y2: 466,
        tone: 'plum',
        dashed: true,
      },
      {
        x1: 1398,
        y1: 582,
        x2: 1398,
        y2: 640,
        label: '7/7 Rollup',
        tone: 'cobalt',
        labelOffsetX: 48,
      },
    ],
    curves: [
      // Distinct separated channels in Gap 1 (x = 402 vs x = 420 — 18px apart, zero overlap)
      {
        d: 'M 258 416 L 392 416 Q 402 416 402 406 L 402 168 Q 402 158 412 158 L 572 158',
        lx: 504,
        ly: 146,
        label: 'CaseEvalOutput',
        tone: 'cobalt',
      },
      {
        d: 'M 258 648 L 410 648 Q 420 648 420 638 L 420 342 Q 420 332 430 332 L 572 332',
        lx: 504,
        ly: 320,
        label: 'OTel Spans',
        tone: 'plum',
        dashed: true,
      },
    ],
    bridgeLabels: [],
  },
];

interface DiagramAwsOverride {
  sheets?: Record<string, { title?: string; subtitle?: string }>;
  nodes?: Record<string, { title?: string; subtitle?: string }>;
  arrowLabels?: Record<string, string>;
}

const AWS_ARCHITECTURE_OVERRIDES: Record<
  ArchitectureDiagramId,
  DiagramAwsOverride
> = {
  overview: {
    sheets: {
      'ov-s1': {
        title: 'AWS EDGE & CONTROL PLANE',
        subtitle: 'CloudFront + Cognito OIDC + ECS Fargate',
      },
      'ov-s2': {
        title: 'AMAZON EMR (SPARK 3.5) & S3 PARQUET TELEMETRY',
        subtitle:
          'Runs EMR Spark 3.5 workloads, scrubs PII/secrets on Fargate, and computes DuckDB stage quantiles, worker metrics & 14 SQL rules',
      },
      'ov-s3': {
        title: 'BOUNDED 4-AGENT LANGGRAPH SWARM (ECS + BEDROCK / LITELLM)',
        subtitle:
          'Invoked only when EMR DuckDB rules or PySHACL flag issues (clean runs skip swarm at $0); 4 bounded agents synthesize & verify patches',
      },
      'ov-s4': {
        title: 'MANAGED AWS KNOWLEDGE (IAM FASTMCP), AURORA & X-RAY EVALS',
        subtitle:
          'VPC-isolated ontology, bi-temporal memory, hybrid docs RAG, Aurora playbooks, and 7-component Pydantic Evals',
      },
    },
    nodes: {
      console: {
        title: 'CloudFront + S3 UI',
        subtitle: 'Next.js · Cognito · SSE',
      },
      fastapi: {
        title: 'ALB + ECS Fargate API',
        subtitle: 'Cognito OIDC · WAF · Ask AI',
      },
      valkey: {
        title: 'ElastiCache Valkey',
        subtitle: 'Celery · SSE · LLM Cache',
      },
      spark: {
        title: 'Amazon EMR (Spark 3.5)',
        subtitle: 'EMR on EKS / Serverless',
      },
      scrubber: {
        title: 'ECS Worker + Presidio',
        subtitle: 'PII & Secret Redaction',
      },
      parquet: {
        title: 'Amazon S3 Parquet',
        subtitle: 'SSE-KMS · 10 Tables',
      },
      duckdb: {
        title: 'DuckDB on Fargate',
        subtitle: 'S3 httpfs · 152 Cols',
      },
      investigator: {
        subtitle: 'Bedrock / LiteLLM Fast',
      },
      researcher: {
        subtitle: 'Bedrock Fast · Graph+RAG',
      },
      architect: {
        subtitle: 'Bedrock / LiteLLM Reason',
      },
      critic: {
        subtitle: 'PySHACL + Bedrock Audit',
      },
      postgres: {
        title: 'Aurora PostgreSQL',
        subtitle: 'Runs · Checkpoints · IAM',
      },
      ontology: {
        title: 'Neptune / Neo4j Aura',
        subtitle: '66 Configs · PySHACL',
      },
      memory: {
        title: 'Graphiti (Aura/Neptune)',
        subtitle: 'Tenant group_id · MCP',
      },
      rag: {
        title: 'OpenSearch / Qdrant AWS',
        subtitle: '11 Docs · Dense + BM25',
      },
      evals: {
        title: 'Evals + AWS X-Ray',
        subtitle: 'ADOT OTel · 127 Checks',
      },
    },
    arrowLabels: {
      'OTel Spans': 'X-Ray / ADOT',
      'httpfs Read': 'S3 httpfs',
    },
  },
  swarm: {
    sheets: {
      'sw-pipeline': {
        title:
          'BOUNDED 4-AGENT LANGGRAPH SWARM ON AWS ECS FARGATE ($0 PRE-FLIGHT GATE)',
        subtitle:
          'Invoked by ECS worker only when EMR DuckDB or PySHACL flags issues (clean runs skip swarm at $0); chains 4 agents via Bedrock / LiteLLM',
      },
      'sw-infra': {
        title: 'BEDROCK / LITELLM GATEWAY, IAM FASTMCP & AURORA STATE',
        subtitle:
          'Every LLM call routes through LiteLLM on ECS + ElastiCache under a $0.05 / 20K-token cap; all data access stays read-only via IAM FastMCP',
      },
    },
    nodes: {
      'sw-investigator': {
        subtitle: 'Bedrock / LiteLLM · 2 Turns',
      },
      'sw-researcher': {
        subtitle: 'Bedrock Fast · Graph + RAG',
      },
      'sw-architect': {
        subtitle: 'Bedrock / LiteLLM · Reason',
      },
      'sw-critic': {
        subtitle: 'PySHACL + Bedrock Audit',
      },
      'sw-out': {
        title: 'Aurora + ALB SSE',
        subtitle: 'PostgresSaver · Live UI',
      },
      'sw-litellm': {
        title: 'ECS LiteLLM + Bedrock',
        subtitle: '$0.05 Cap · ElastiCache',
      },
      'sw-mcp-tel': {
        title: 'ECS tel + mem MCP',
        subtitle: 'S3 Parquet · Aura/Neptune',
      },
      'sw-mcp-ont': {
        title: 'ECS ont + docs MCP',
        subtitle: 'Neptune/Aura · OpenSearch',
      },
      'sw-pg-otel': {
        title: 'Aurora PG + AWS X-Ray',
        subtitle: 'Checkpoints · Playbooks',
      },
    },
  },
  ask_ai: {
    sheets: {
      'ask-pipeline': {
        title: 'ASK AI 5-STAGE GUARDED PIPELINE ON AWS ECS + BEDROCK',
        subtitle:
          'Cognito-authenticated Run, Job & Fleet scopes with 6 input shields, context-aware query rewrite, multi-query CRAG, and 4 output shields',
      },
      'ask-stores': {
        title: 'AURORA / S3 CONTEXT, IAM FASTMCP & ALLOWLIST BACKENDS',
        subtitle:
          'Grounds every response in Aurora/S3 telemetry rollups, managed vector citations, tenant Graphiti history, and the Spark 3.5 allowlist',
      },
    },
    nodes: {
      'ask-query': {
        title: 'CloudFront -> ALB Ask',
        subtitle: 'Cognito · Run · Job · Fleet',
      },
      'ask-synth': {
        title: 'Bedrock / LiteLLM',
        subtitle: 'Fast Tier · Sandboxed',
      },
      'ask-ctx': {
        title: 'Aurora + S3 Context',
        subtitle: 'Tenant Telemetry Rollups',
      },
      'ask-docs-mcp': {
        title: 'ECS spark-docs-mcp',
        subtitle: 'OpenSearch / Qdrant AWS',
      },
      'ask-mem-mcp': {
        title: 'ECS memory-mcp',
        subtitle: 'Graphiti on Aura/Neptune',
      },
      'ask-ont-mcp': {
        title: 'ECS ontology-mcp',
        subtitle: '66-Key Allowlist + SHACL',
      },
    },
  },
  mcp: {
    sheets: {
      'mcp-callers': {
        title: 'ECS AI CALLERS & GUARDRAILS',
        subtitle: 'IAM-scoped Swarm & Ask AI call read-only MCP sidecars',
      },
      'mcp-servers': {
        title: '4 ECS FASTMCP SERVERS · 17 MCP + 2 DUCKDB TOOLS',
        subtitle:
          'VPC-private read-only SELECT / Cypher / Vector retrieval over typed Pydantic v2 contracts',
      },
      'mcp-stores': {
        title: 'MANAGED AWS DATA STORES',
        subtitle: 'IAM-isolated S3 buckets & VPC-private clusters',
      },
    },
    nodes: {
      'store-parquet': {
        title: 'DuckDB + Amazon S3',
        subtitle: 'SSE-KMS · 10 Parquet Tables',
      },
      'store-neo4j': {
        title: 'Neptune / Neo4j Aura',
        subtitle: '66 Configs · 16 Dep · 15 Conf',
      },
      'store-graphiti': {
        title: 'Graphiti + Aurora PG',
        subtitle: 'Bi-Temporal & Playbooks',
      },
      'store-qdrant': {
        title: 'OpenSearch / Qdrant AWS',
        subtitle: '11 Docs · Dense + BM25',
      },
    },
  },
  rag: {
    sheets: {
      'rag-online': {
        title: 'HYBRID RETRIEVAL, RRF FUSION & CRAG ON AWS',
        subtitle:
          'Searches semantic meaning and exact Spark 3.5 config keys in parallel, fuses via RRF, reranks in VPC, and verifies citation sufficiency',
      },
      'rag-index': {
        title: 'OFFLINE SPARK 3.5 DOCS INDEXING PIPELINE (S3 -> ECS BATCH)',
        subtitle:
          '11 official Apache Spark 3.5 docs in S3 are chunked by heading anchor and embedded into managed hybrid vector indices',
      },
    },
    nodes: {
      'rag-dense-track': {
        title: 'Titan / BGE Dense',
        subtitle: 'VPC Endpoint · 768d',
      },
      'rag-bm25-track': {
        title: 'OpenSearch / Qdrant BM25',
        subtitle: 'Exact Spark Key Match',
      },
      'rag-rerank': {
        title: 'SageMaker / ONNX Rerank',
        subtitle: 'Cross-Encoder Precision',
      },
      'rag-src': {
        title: 'Amazon S3 Docs Bucket',
        subtitle: '11 Branch-3.5 Docs (MD+RST)',
      },
      'rag-onnx-enc': {
        title: 'ECS Batch Encoders',
        subtitle: 'Dense + BM25 Sparse',
      },
      'rag-qdrant': {
        title: 'OpenSearch / Qdrant AWS',
        subtitle: 'spark_35_docs · Managed',
      },
    },
    arrowLabels: {
      'Qdrant Hybrid Index (Dense + BM25)':
        'Managed Hybrid Index (Dense + BM25)',
    },
  },
  memory: {
    sheets: {
      'mem-ingest': {
        title: 'COGNITO TENANT CAPTURE',
        subtitle: 'Every EMR run is isolated by Cognito tenant group_id',
      },
      'mem-episodic': {
        title: 'EPISODIC BI-TEMPORAL GRAPH (GRAPHITI ON NEO4J AURA / NEPTUNE)',
        subtitle:
          'Tracks what was true when: valid_at marks active bottlenecks and invalid_at supersedes fixed baseline symptoms',
      },
      'mem-procedural': {
        title: 'PROCEDURAL PLAYBOOK MEMORY (AURORA POSTGRESQL)',
        subtitle:
          'Stores Critic-verified config patches paired with measured before/after EMR speedup ratios for reuse',
      },
      'mem-recall': {
        title: 'IAM READ-ONLY RECALL',
        subtitle: 'ECS memory-mcp serves live history to Swarm & Ask AI',
      },
    },
    nodes: {
      'mem-run': {
        title: 'EMR Baseline / Patched',
        subtitle: 'Duration · Spill · Rules',
      },
      'mem-tenant': {
        title: 'Cognito Tenant Guard',
        subtitle: 'group_id = tenant_id',
      },
      'mem-embed': {
        title: 'Bedrock / ONNX Embed',
        subtitle: 'VPC Private Endpoint',
      },
      'mem-pg': {
        title: 'Aurora PostgreSQL',
        subtitle: 'Multi-AZ Tenant Playbooks',
      },
    },
  },
  ontology: {
    sheets: {
      'ont-causal': {
        title:
          'CAUSAL KNOWLEDGE GRAPH (LINKML -> PYSHACL 100% -> NEO4J AURA / NEPTUNE)',
        subtitle:
          'Deterministic graph traversal turns 14 EMR telemetry rules into explainable root causes, 13 actions, 66 config keys & 26 doc anchors',
      },
      'ont-guardrail': {
        title:
          'RUNTIME CONFIG VALIDATOR & 3-SHIELD GUARDRAIL FUNNEL (ECS ONTOLOGY-MCP)',
        subtitle:
          'Every Swarm or Ask AI config patch passes three parallel deterministic rule shields in VPC before reaching the user',
      },
    },
    arrowLabels: {
      'Load Neo4j': 'Load Graph',
    },
  },
  evals: {
    sheets: {
      'ev-run': {
        title: 'AWS CI BENCHMARK HARNESS',
        subtitle: 'Replays 8 S3 golden Spark 3.5 cases & X-Ray spans',
      },
      'ev-gate': {
        title: 'COMPONENT-BASED EVALUATION SCORECARD (7 COMPONENTS)',
        subtitle:
          'Maps all 127 metrics across 8 domains to CodeBuild / GitHub Actions PR ship gate',
      },
    },
    nodes: {
      'ev-golden': {
        title: 'S3 Golden Suite',
        subtitle: '8 Cases · G-01..G-08',
      },
      'ev-sut': {
        title: 'CodeBuild Eval Runner',
        subtitle: '4-Agent Swarm · MCP · Ask AI',
      },
      'ev-otel': {
        title: 'AWS X-Ray / ADOT Spans',
        subtitle: '189 Spans · CloudWatch',
      },
      'ev-t3': {
        title: 'Bedrock Judge Gate',
        subtitle: '$0 CI · $0.25 Live Cap',
      },
      'ev-telemetry': {
        title: 'EMR + S3 Telemetry',
        subtitle: 'DuckDB · X-Ray · Cost SLA',
      },
    },
    arrowLabels: {
      'OTel Spans': 'X-Ray Spans',
    },
  },
};

/**
 * Resolve an architecture diagram spec for either the local OSS stack or
 * its managed AWS Cloud deployment equivalent while preserving exact layout.
 */
export function resolveArchitectureDiagram(
  id: ArchitectureDiagramId,
  deployMode: ArchitectureDeploymentMode
): ArchitectureDiagramSpec | undefined {
  const base =
    ARCHITECTURE_DIAGRAMS.find((d) => d.id === id) ?? ARCHITECTURE_DIAGRAMS[0];
  if (!base || deployMode === 'oss') {
    return base;
  }
  const ov = AWS_ARCHITECTURE_OVERRIDES[base.id];
  if (!ov) {
    return base;
  }
  return {
    ...base,
    sheets: base.sheets.map((s) => {
      const sOv = ov.sheets?.[s.id];
      return sOv
        ? {
            ...s,
            title: sOv.title ?? s.title,
            subtitle: sOv.subtitle ?? s.subtitle,
          }
        : s;
    }),
    nodes: base.nodes.map((n) => {
      const nOv = ov.nodes?.[n.id];
      return nOv
        ? {
            ...n,
            title: nOv.title ?? n.title,
            subtitle: nOv.subtitle ?? n.subtitle,
          }
        : n;
    }),
    arrows: base.arrows.map((a) =>
      a.label && ov.arrowLabels?.[a.label]
        ? { ...a, label: ov.arrowLabels[a.label] }
        : a
    ),
  };
}
