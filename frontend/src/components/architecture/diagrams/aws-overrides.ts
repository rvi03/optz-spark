import type {
  ArchitectureDeploymentMode,
  ArchitectureDiagramId,
  ArchitectureDiagramSpec,
} from './types';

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
export function applyAwsArchitectureOverride(
  diagrams: readonly ArchitectureDiagramSpec[],
  id: ArchitectureDiagramId,
  deployMode: ArchitectureDeploymentMode
): ArchitectureDiagramSpec | undefined {
  const base = diagrams.find((d) => d.id === id) ?? diagrams[0];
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
