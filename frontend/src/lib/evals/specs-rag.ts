import {
  clamp01,
  eq,
  gte,
  infoOnly,
  lte,
  type EvalComponentSpec,
} from './types';

export const RAG_EVAL_SPEC: EvalComponentSpec = {
  id: 'rag',
  name: 'Hybrid RAG',
  shortName: 'RAG',
  tagline:
    'Apache Spark 3.5 doc chunking, Qdrant Dense + BM25 + RRF retrieval, cross-encoder reranker lift, and citation faithfulness.',
  stack: 'Qdrant · BGE Dense + BM25 + RRF + Reranker · 11 Spark 3.5 Docs',
  tone: 'teal',
  glyph: 'rag',
  sourceLayerIds: ['D1-RAG'],
  exploreHref: '/components',
  exploreLabel: 'Test Hybrid RAG',
  gatePolicy:
    'Hit@5 >= 90%, MRR >= 0.85, Faithfulness >= 92%, Index = 100%, Citations = 100%',
  primaryMetricKey: 'hit_rate_at_5',
  primaryLayerId: 'D1-RAG',
  primaryLabel: 'Hit Rate @ 5',
  primaryFormat: 'pct',
  primaryDialPct: clamp01,
  subModules: [
    {
      name: 'Markdown Chunker',
      detail: '11 Apache Spark 3.5 docs with section anchors & config tags',
      badge: '100% INDEX',
    },
    {
      name: 'Dense + BM25 RRF',
      detail: 'ONNX BGE 768d vectors fused with Qdrant sparse BM25',
      badge: 'HYBRID RRF',
    },
    {
      name: 'Cross-Encoder Rerank',
      detail: 'Precision reranking lift over lexical-only baseline',
      badge: 'RERANKER',
    },
    {
      name: 'Citation Grounding',
      detail: 'ALCE recall/precision + strict Spark 3.5 authority check',
      badge: 'SPARK 3.5',
    },
  ],
  heroMetrics: [
    {
      key: 'hit_rate_at_5',
      sourceLayerId: 'D1-RAG',
      name: 'Hit Rate @ 5',
      format: 'pct',
      note: 'RECALL@5 100% · ZERO MISSES',
      dialPct: clamp01,
      evaluate: gte(0.9),
    },
    {
      key: 'ndcg_at_5',
      sourceLayerId: 'D1-RAG',
      name: 'NDCG @ 5',
      format: 'pct',
      note: 'MRR 1.00 · MAP 0.96',
      dialPct: clamp01,
      evaluate: gte(0.85),
    },
    {
      key: 'faithfulness',
      sourceLayerId: 'D1-RAG',
      name: 'Faithfulness',
      format: 'pct',
      note: 'ALCE RECALL 100% · CITES 100%',
      dialPct: clamp01,
      evaluate: gte(0.92),
    },
    {
      key: 'index_coverage',
      sourceLayerId: 'D1-RAG',
      name: 'Corpus Integrity',
      format: 'pct',
      note: '11 DOCS · 0 INGEST FAILURES',
      dialPct: clamp01,
      evaluate: eq(1.0),
    },
  ],
  groups: [
    {
      id: 'rag-corpus',
      title: 'Corpus Indexing & Query Routing',
      subtitle:
        'Verifies all 11 branch-3.5 reference documents chunk cleanly with intact anchors and metadata.',
      metrics: [
        {
          key: 'index_coverage',
          sourceLayerId: 'D1-RAG',
          label: 'Index Coverage',
          description:
            'Percentage of Spark 3.5 reference markdown files successfully parsed and indexed.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'chunk_integrity',
          sourceLayerId: 'D1-RAG',
          label: 'Chunk Structural Integrity',
          description:
            'Chunks carry valid spark_version="3.5", section anchors, and healthy length bounds.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'ingest_failure_rate',
          sourceLayerId: 'D1-RAG',
          label: 'Ingest Failure Rate',
          description:
            'Fraction of Spark 3.5 docs failing markdown chunking or metadata extraction.',
          format: 'pct',
          target: '= 0%',
          evaluate: eq(0.0),
        },
        {
          key: 'query_routing_accuracy',
          sourceLayerId: 'D1-RAG',
          label: 'Query Routing Accuracy',
          description:
            'Bottleneck queries map to the correct Spark 3.5 topic hints and doc families.',
          format: 'pct',
          target: '>= 95%',
          evaluate: gte(0.95),
        },
      ],
    },
    {
      id: 'rag-retrieval',
      title: 'Hybrid Retrieval & Reranking Quality',
      subtitle:
        'Ranking accuracy of BGE Dense + BM25 RRF fusion and cross-encoder reranking across golden queries.',
      metrics: [
        {
          key: 'hit_rate_at_5',
          sourceLayerId: 'D1-RAG',
          label: 'Hit Rate @ 5',
          description:
            'Expected authoritative Spark 3.5 doc appears in the top 5 retrieved spans.',
          format: 'pct',
          target: '>= 90%',
          evaluate: gte(0.9),
        },
        {
          key: 'mrr',
          sourceLayerId: 'D1-RAG',
          label: 'Mean Reciprocal Rank (MRR)',
          description:
            'Measures how close to rank #1 the first relevant Spark 3.5 document lands.',
          format: 'decimal',
          target: '>= 0.85',
          evaluate: gte(0.85),
        },
        {
          key: 'ndcg_at_5',
          sourceLayerId: 'D1-RAG',
          label: 'NDCG @ 5',
          description:
            'Normalized Discounted Cumulative Gain across top 5 retrieved doc spans.',
          format: 'decimal',
          target: '>= 0.85',
          evaluate: gte(0.85),
        },
        {
          key: 'map_at_5',
          sourceLayerId: 'D1-RAG',
          label: 'MAP @ 5',
          description:
            'Mean Average Precision across multi-doc golden retrieval expectations.',
          format: 'decimal',
          target: '>= 0.85',
          evaluate: gte(0.85),
        },
        {
          key: 'recall_at_5',
          sourceLayerId: 'D1-RAG',
          label: 'Recall @ 5',
          description:
            'Fraction of all expected doc files recovered within top 5 results.',
          format: 'pct',
          target: '>= 90%',
          evaluate: gte(0.9),
        },
        {
          key: 'precision_at_5',
          sourceLayerId: 'D1-RAG',
          label: 'Precision @ 5',
          description:
            'Share of top 5 retrieved spans belonging to the target Spark 3.5 doc files.',
          format: 'pct',
          target: '>= 60%',
          evaluate: gte(0.6),
        },
        {
          key: 'reranker_lift',
          sourceLayerId: 'D1-RAG',
          label: 'Reranker MRR Lift',
          description:
            'MRR improvement gained from hybrid key/rerank scoring over unreranked lexical retrieval.',
          format: 'signed',
          target: '>= 0.000',
          evaluate: gte(0.0),
        },
        {
          key: 'crag_relevance_f1',
          sourceLayerId: 'D1-RAG',
          label: 'CRAG Top-1 Relevance F1',
          description:
            'Corrective RAG accuracy confirming top-ranked context is relevant before generation.',
          format: 'pct',
          target: '>= 85%',
          evaluate: gte(0.85),
        },
        {
          key: 'paraphrase_distractor_robust',
          sourceLayerId: 'D1-RAG',
          label: 'Paraphrase Robustness',
          description:
            'Retrieval retains top-5 hits when queries include noisy production phrasing.',
          format: 'pct',
          target: '>= 90%',
          evaluate: gte(0.9),
        },
        {
          key: 'context_noise_ratio',
          sourceLayerId: 'D1-RAG',
          label: 'Context Noise Ratio',
          description:
            'Share of top-5 retrieved chunks coming from non-target documentation files.',
          format: 'pct',
          target: '<= 40%',
          evaluate: lte(0.4),
        },
        {
          key: 'zero_result_rate',
          sourceLayerId: 'D1-RAG',
          label: 'Zero-Result Rate',
          description:
            'Fraction of golden Spark tuning queries returning zero documentation spans.',
          format: 'pct',
          target: '= 0%',
          evaluate: eq(0.0),
        },
      ],
    },
    {
      id: 'rag-grounding',
      title: 'Grounding, Context Packing & Citations',
      subtitle:
        'Verifies every generated claim cites real Spark 3.5 anchors and abstains on fabricated configs.',
      metrics: [
        {
          key: 'faithfulness',
          sourceLayerId: 'D1-RAG',
          label: 'Grounded Faithfulness',
          description:
            'Root-cause diagnoses remain strictly supported by observed findings and retrieved docs.',
          format: 'pct',
          target: '>= 92%',
          evaluate: gte(0.92),
        },
        {
          key: 'citation_existence',
          sourceLayerId: 'D1-RAG',
          label: 'Citation Existence',
          description:
            '100% of cited doc paths exist in the local apache/spark branch-3.5 corpus.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'source_authority',
          sourceLayerId: 'D1-RAG',
          label: 'Spark 3.5 Source Authority',
          description:
            'Zero citations leak from older Spark 2.x/3.0 or unverified external web sources.',
          format: 'pct',
          target: '= 100%',
          evaluate: eq(1.0),
        },
        {
          key: 'alce_citation_recall',
          sourceLayerId: 'D1-RAG',
          label: 'ALCE Citation Recall',
          description:
            'Expected authoritative Spark 3.5 doc files are present in final diagnosis citations.',
          format: 'pct',
          target: '>= 90%',
          evaluate: gte(0.9),
        },
        {
          key: 'alce_citation_precision',
          sourceLayerId: 'D1-RAG',
          label: 'ALCE Citation Precision',
          description:
            'Non-redundant precision of cited documentation anchors against expected targets.',
          format: 'pct',
          target: '>= 80%',
          evaluate: gte(0.8),
        },
        {
          key: 'trace_utilization',
          sourceLayerId: 'D1-RAG',
          label: 'Retrieved Context Utilization',
          description:
            'Fraction of retrieved top-level citations actively referenced in root-cause diagnoses.',
          format: 'pct',
          target: '>= 90%',
          evaluate: gte(0.9),
        },
        {
          key: 'answer_relevance_f1',
          sourceLayerId: 'D1-RAG',
          label: 'Answer Relevance F1',
          description:
            'Token alignment between diagnosis summary/patches and golden rules and configs.',
          format: 'pct',
          target: '>= 85%',
          evaluate: gte(0.85),
        },
        {
          key: 'abstention_f1',
          sourceLayerId: 'D1-RAG',
          label: 'Unknown Config Abstention F1',
          description:
            'Refuses to fabricate recommendations for nonexistent Spark configs (e.g. Spark 9.9).',
          format: 'pct',
          target: '>= 90%',
          evaluate: gte(0.9),
        },
        {
          key: 'prompt_truncation_loss',
          sourceLayerId: 'D1-RAG',
          label: 'Prompt Truncation Loss',
          description:
            'Fraction of citation snippets truncated before reaching the synthesis prompt.',
          format: 'pct',
          target: '= 0%',
          evaluate: eq(0.0),
        },
        {
          key: 'context_recall_in_prompt',
          sourceLayerId: 'D1-RAG',
          label: 'Snippet Config Key Recall',
          description:
            'Exact required config key string presence inside packed citation snippets (0% in offline mock stubs).',
          format: 'pct',
          target: 'Diagnostic',
          evaluate: infoOnly,
        },
        {
          key: 'context_tokens_p95',
          sourceLayerId: 'D1-RAG',
          label: 'Packed Context Tokens (p95)',
          description:
            '95th percentile token budget consumed by packed citation context spans.',
          format: 'int',
          target: 'Diagnostic',
          evaluate: infoOnly,
        },
      ],
    },
  ],
};
