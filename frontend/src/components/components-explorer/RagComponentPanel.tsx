'use client';

import {
  ArrowRight,
  BookOpen,
  Cpu,
  FileText,
  Layers,
  Search,
  Sparkles,
} from 'lucide-react';
import { type FormEvent, type ReactElement } from 'react';

import {
  getGlyphSwatches,
  type GlyphTone,
} from '@/components/architecture/ArchGlyphs';
import { useTheme } from '@/lib/theme';
import type { ArchitectureRagResponse, CitationSpan } from '@/lib/types';

interface RagComponentPanelProps {
  ragInput: string;
  activeQuery: string;
  onRagInputChange: (val: string) => void;
  onSearchSubmit: (event: FormEvent<HTMLFormElement>) => void;
  onQuickQuery: (query: string) => void;
  onInspectCitation: (citation: CitationSpan) => void;
  isLoading: boolean;
  data: ArchitectureRagResponse | undefined;
}

interface SparkReferenceDoc {
  file: string;
  title: string;
  lines: number;
  topic: string;
  tone: GlyphTone;
  sampleQuery: string;
}

const SPARK_35_REFERENCE_DOCS: readonly SparkReferenceDoc[] = [
  {
    file: 'sql-performance-tuning.md',
    title: 'SQL Performance Tuning',
    lines: 414,
    topic: 'AQE Skew Join · Coalesce · Broadcast',
    tone: 'sage',
    sampleQuery: 'spark.sql.adaptive.skewJoin.enabled',
  },
  {
    file: 'configuration.md',
    title: 'Spark Configuration',
    lines: 3901,
    topic: 'Memory · Shuffle · Kryo · Networking',
    tone: 'cobalt',
    sampleQuery: 'spark.memory.storageFraction memory.fraction',
  },
  {
    file: 'tuning.md',
    title: 'Tuning Spark',
    lines: 338,
    topic: 'Unified Memory · GC · Serialization',
    tone: 'terracotta',
    sampleQuery: 'MEMORY_AND_DISK_SER KryoSerializer GC tuning',
  },
  {
    file: 'sql-pyspark-pandas-with-arrow.md',
    title: 'PySpark Arrow & Pandas',
    lines: 22,
    topic: 'Arrow Python UDFs · Batching',
    tone: 'plum',
    sampleQuery: 'spark.sql.execution.pythonUDF.arrow.enabled',
  },
  {
    file: 'arrow_pandas.rst',
    title: 'Arrow PySpark Guide',
    lines: 429,
    topic: 'Arrow Fallback · maxRecordsPerBatch',
    tone: 'plum',
    sampleQuery: 'spark.sql.execution.arrow.maxRecordsPerBatch',
  },
  {
    file: 'sql-data-sources-parquet.md',
    title: 'Parquet Data Source',
    lines: 681,
    topic: 'Filter Pushdown · Vectorized Reader · MergeSchema',
    tone: 'teal',
    sampleQuery: 'spark.sql.parquet.mergeSchema filterPushdown',
  },
  {
    file: 'job-scheduling.md',
    title: 'Job Scheduling & DRA',
    lines: 319,
    topic: 'Dynamic Allocation · Shuffle Tracking',
    tone: 'sand',
    sampleQuery: 'spark.dynamicAllocation.shuffleTracking.enabled',
  },
  {
    file: 'monitoring.md',
    title: 'Monitoring & Event Logs',
    lines: 1494,
    topic: 'History Server · Rolling Event Logs',
    tone: 'cobalt',
    sampleQuery: 'spark.eventLog.rolling.enabled compression',
  },
  {
    file: 'rdd-programming-guide.md',
    title: 'RDD Programming Guide',
    lines: 1622,
    topic: 'Storage Levels · Persist · Unpersist',
    tone: 'teal',
    sampleQuery: 'StorageLevel MEMORY_AND_DISK_SER persist unpersist',
  },
  {
    file: 'running-on-kubernetes.md',
    title: 'Running on Kubernetes',
    lines: 1950,
    topic: 'Pod memoryOverheadFactor · PySpark RAM',
    tone: 'sand',
    sampleQuery: 'spark.kubernetes.memoryOverheadFactor pyspark',
  },
  {
    file: 'running-on-yarn.md',
    title: 'Running on YARN',
    lines: 1034,
    topic: 'Container memoryOverhead · External Shuffle',
    tone: 'sand',
    sampleQuery: 'spark.executor.memoryOverhead yarn shuffle service',
  },
];

const QUICK_TEST_PROMPTS: readonly { label: string; query: string }[] = [
  { label: 'AQE Skew Join', query: 'spark.sql.adaptive.skewJoin.enabled' },
  {
    label: 'Broadcast 8 GB Cap',
    query: 'autoBroadcastJoinThreshold 8GB SortMergeJoin',
  },
  {
    label: 'Memory & Spill',
    query: 'spark.memory.fraction storageFraction spill',
  },
  {
    label: 'Arrow Python UDF',
    query: 'spark.sql.execution.pythonUDF.arrow.enabled',
  },
  {
    label: 'Small Files Pack',
    query: 'spark.sql.files.maxPartitionBytes openCostInBytes',
  },
  {
    label: 'Kryo 2048m Limit',
    query: 'spark.kryoserializer.buffer.max KryoSerializer',
  },
];

/**
 * Fit-to-screen Hybrid RAG component explorer showing all 11 indexed Apache Spark 3.5
 * reference documents on the left and a live Qdrant Dense+BM25+RRF+Reranker tester on the right.
 */
export function RagComponentPanel({
  ragInput,
  activeQuery,
  onRagInputChange,
  onSearchSubmit,
  onQuickQuery,
  onInspectCitation,
  isLoading,
  data,
}: RagComponentPanelProps): ReactElement {
  const { mode } = useTheme();
  const swatches = getGlyphSwatches(mode === 'dark');

  const citations = data?.citations ?? [];
  const totalLines = SPARK_35_REFERENCE_DOCS.reduce(
    (acc, d) => acc + d.lines,
    0
  );

  return (
    <div
      className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 overflow-hidden"
      data-testid="inspector-rag"
    >
      {/* LEFT PANE (~42%): Indexed Apache Spark 3.5 Reference Corpus */}
      <div className="lg:col-span-5 min-h-0 flex flex-col border-b lg:border-b-0 lg:border-r border-[var(--border)] bg-[var(--surface)] overflow-hidden">
        <div className="px-4 py-2.5 border-b border-[var(--hairline)] bg-[var(--bg)] flex items-center justify-between gap-2 shrink-0">
          <div className="flex items-center gap-2">
            <BookOpen className="w-3.5 h-3.5 text-[var(--accent)]" />
            <span className="mono text-[10.5px] uppercase tracking-[0.09em] text-[var(--ink)] font-medium">
              Indexed Spark 3.5 Reference Docs (11)
            </span>
          </div>
          <span className="mono text-[9.5px] text-[var(--muted)]">
            {totalLines.toLocaleString()} lines
          </span>
        </div>

        <div className="px-4 py-2 border-b border-[var(--hairline)] bg-[var(--surface)] text-[11.5px] text-[var(--muted)] shrink-0">
          Click any indexed document below to run a live Hybrid RAG query and
          verify retrieval against that exact source file.
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-1.5">
          {SPARK_35_REFERENCE_DOCS.map((doc) => {
            const sw = swatches[doc.tone];
            const isMatched = citations.some((c) =>
              c.doc_file.endsWith(doc.file)
            );
            return (
              <button
                key={doc.file}
                type="button"
                onClick={() => onQuickQuery(doc.sampleQuery)}
                data-testid={`rag-doc-${doc.file}`}
                className="w-full p-2.5 rounded-[6px] border bg-[var(--bg)] hover:border-[var(--border-strong)] text-left flex items-center gap-2.5 cursor-pointer transition-colors"
                style={{
                  borderColor: isMatched ? sw.edge : 'var(--hairline)',
                }}
              >
                <span
                  className="w-7 h-7 rounded-[6px] inline-flex items-center justify-center shrink-0"
                  style={{
                    background: sw.halo,
                    border: `1px solid ${sw.edge}`,
                    color: sw.ink,
                  }}
                >
                  <FileText className="w-3.5 h-3.5" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="mono text-[11px] font-medium text-[var(--ink)] truncate">
                      docs/{doc.file}
                    </span>
                    {isMatched ? (
                      <span
                        className="mono text-[9px] px-1.5 py-0.5 rounded-[4px] shrink-0"
                        style={{ background: sw.halo, color: sw.ink }}
                      >
                        HIT
                      </span>
                    ) : (
                      <span className="mono text-[9.5px] text-[var(--subtle)] shrink-0">
                        {doc.lines}L
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] text-[var(--muted)] truncate">
                    {doc.topic}
                  </div>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* RIGHT PANE (~58%): Live Hybrid Retrieval Pipeline & Ranked Citations */}
      <div className="lg:col-span-7 min-h-0 flex flex-col bg-[var(--bg)] overflow-hidden">
        {/* Compact 4-Stage Hybrid Retrieval Pipeline Strip */}
        <div className="px-4 py-2.5 border-b border-[var(--hairline)] bg-[var(--surface)] flex items-center justify-between gap-2 flex-wrap shrink-0">
          <div className="flex items-center gap-1.5 flex-wrap mono text-[10px]">
            {[
              { label: 'BGE Dense 768d', icon: Cpu, tone: 'cobalt' as const },
              { label: 'Qdrant BM25', icon: Layers, tone: 'teal' as const },
              { label: 'RRF Fusion', icon: Sparkles, tone: 'plum' as const },
              {
                label: 'Cross-Encoder Rerank',
                icon: Search,
                tone: 'sage' as const,
              },
            ].map((stage, idx, arr) => {
              const Icon = stage.icon;
              const sw = swatches[stage.tone];
              return (
                <div
                  key={stage.label}
                  className="inline-flex items-center gap-1.5"
                >
                  <span
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-[5px] border"
                    style={{
                      background: sw.halo,
                      borderColor: sw.edge,
                      color: sw.ink,
                    }}
                  >
                    <Icon className="w-3 h-3" />
                    <span>{stage.label}</span>
                  </span>
                  {idx < arr.length - 1 && (
                    <ArrowRight className="w-3 h-3 text-[var(--subtle)]" />
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* Search Form + Quick Verification Prompts */}
        <div className="px-4 py-3 border-b border-[var(--hairline)] bg-[var(--bg)] space-y-2.5 shrink-0">
          <form
            onSubmit={onSearchSubmit}
            className="flex items-center gap-2 flex-wrap"
          >
            <input
              type="text"
              value={ragInput}
              onChange={(e) => onRagInputChange(e.target.value)}
              placeholder="Test Spark 3.5 Hybrid RAG (e.g. spark.sql.adaptive.skewJoin.enabled)..."
              aria-label="Search Spark 3.5 hybrid RAG"
              data-testid="rag-search-input"
              className="optz-input mono text-[12px] flex-1 min-w-[220px]"
            />
            <button
              type="submit"
              data-testid="rag-search-submit"
              className="optz-cta h-[36px]"
            >
              <Search className="w-3.5 h-3.5" />
              <span>Run RRF Search</span>
            </button>
          </form>

          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="mono text-[9.5px] uppercase tracking-[0.08em] text-[var(--muted)] mr-1">
              Verify:
            </span>
            {QUICK_TEST_PROMPTS.map((item) => {
              const active = activeQuery === item.query;
              return (
                <button
                  key={item.label}
                  type="button"
                  onClick={() => onQuickQuery(item.query)}
                  className={`px-2 py-1 rounded-[5px] border mono text-[10px] cursor-pointer transition-colors ${
                    active
                      ? 'border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)]'
                      : 'border-[var(--border)] bg-[var(--surface)] text-[var(--body)] hover:border-[var(--border-strong)]'
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* Ranked Citation Results */}
        <div className="flex-1 min-h-0 overflow-y-auto p-4 space-y-2.5">
          {isLoading ? (
            <div className="p-4 rounded-[6px] border border-[var(--hairline)] bg-[var(--surface)] mono text-[12px] text-[var(--muted)]">
              Running ONNX BGE Dense + BM25 RRF fusion and cross-encoder
              reranking against Qdrant...
            </div>
          ) : citations.length === 0 ? (
            <div className="p-5 rounded-[6px] border border-dashed border-[var(--border)] bg-[var(--surface)] space-y-1.5">
              <div className="text-[13px] font-medium text-[var(--ink)]">
                No matching Spark 3.5 doc spans returned
              </div>
              <p className="text-[12px] text-[var(--muted)]">
                Try clicking one of the indexed reference docs on the left or a
                verification prompt above.
              </p>
            </div>
          ) : (
            citations.map((cite, idx) => (
              <div
                key={`${cite.doc_file}-${cite.section_anchor}-${idx}`}
                className="p-3.5 rounded-[7px] border border-[var(--border)] bg-[var(--surface)] space-y-2 hover:border-[var(--border-strong)] transition-colors"
              >
                <div className="flex items-start justify-between gap-3 flex-wrap">
                  <div className="space-y-0.5 min-w-0 flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="mono text-[10px] px-1.5 py-0.5 rounded-[4px] bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]">
                        #{idx + 1}
                      </span>
                      <span className="mono text-[11.5px] font-medium text-[var(--ink)] truncate">
                        {cite.doc_file}
                        {cite.section_anchor}
                      </span>
                      <span className="optz-tag">
                        SCORE {cite.score.toFixed(3)}
                      </span>
                    </div>
                    {cite.section_breadcrumb && (
                      <div className="mono text-[10px] text-[var(--muted)] truncate">
                        {cite.section_breadcrumb}
                      </div>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={() => onInspectCitation(cite)}
                    className="optz-btn-ghost shrink-0"
                  >
                    <BookOpen className="w-3.5 h-3.5" />
                    <span>Inspect Span</span>
                  </button>
                </div>

                <p className="text-[12.5px] text-[var(--body)] leading-relaxed line-clamp-2">
                  {cite.snippet}
                </p>

                {cite.config_keys.length > 0 && (
                  <div className="flex items-center gap-1.5 flex-wrap">
                    {cite.config_keys.slice(0, 4).map((ck) => (
                      <span
                        key={ck}
                        className="px-2 py-0.5 rounded-[4px] border border-[var(--hairline)] bg-[var(--bg)] mono text-[9.5px] text-[var(--accent)]"
                      >
                        {ck}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
