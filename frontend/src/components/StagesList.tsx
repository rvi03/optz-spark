'use client';

import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Search,
  XCircle,
} from 'lucide-react';
import { useEffect, useMemo, useState, type ReactElement } from 'react';

import { fetchRunStagesPage } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { formatBytes, formatDurationMs } from '@/lib/format';
import type { StageSummary } from '@/lib/types';

type StageFilter = 'all' | 'bottlenecks' | 'spill' | 'skew' | 'failed';
type StageSort =
  | 'duration_desc'
  | 'skew_desc'
  | 'spill_desc'
  | 'stage_id_asc'
  | 'stage_id_desc';

const SORT_OPTIONS: readonly { id: StageSort; label: string }[] = [
  { id: 'duration_desc', label: 'Slowest first' },
  { id: 'skew_desc', label: 'Highest skew' },
  { id: 'spill_desc', label: 'Most disk spill' },
  { id: 'stage_id_asc', label: 'Stage ID (asc)' },
  { id: 'stage_id_desc', label: 'Stage ID (desc)' },
];

const PAGE_SIZES = [10, 25, 50] as const;

interface StagesListProps {
  runId: string;
  fallbackStages: readonly StageSummary[];
  hasTelemetry: boolean;
}

function buildPageNumbers(
  current: number,
  total: number
): (number | 'ellipsis')[] {
  if (total <= 7) {
    return Array.from({ length: total }, (_, idx) => idx + 1);
  }
  const pages: (number | 'ellipsis')[] = [1];
  const start = Math.max(2, current - 1);
  const end = Math.min(total - 1, current + 1);
  if (start > 2) {
    pages.push('ellipsis');
  }
  for (let p = start; p <= end; p += 1) {
    pages.push(p);
  }
  if (end < total - 1) {
    pages.push('ellipsis');
  }
  pages.push(total);
  return pages;
}

/**
 * GitHub Issues/Actions-style filterable, searchable, server-paginated Spark
 * stages list engineered to handle 1,000+ stages cleanly.
 */
export function StagesList({
  runId,
  fallbackStages,
  hasTelemetry,
}: StagesListProps): ReactElement {
  const { token } = useAuth();
  const [filter, setFilter] = useState<StageFilter>('all');
  const [searchInput, setSearchInput] = useState<string>('');
  const [debouncedQuery, setDebouncedQuery] = useState<string>('');
  const [sort, setSort] = useState<StageSort>('duration_desc');
  const [pageSize, setPageSize] = useState<number>(25);
  const [page, setPage] = useState<number>(1);
  const [expandedKey, setExpandedKey] = useState<string | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedQuery(searchInput.trim());
    }, 220);
    return () => clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    setPage(1);
  }, [filter, debouncedQuery, sort, pageSize, runId]);

  const stagesQuery = useQuery({
    queryKey: [
      'run-stages-page',
      runId,
      page,
      pageSize,
      filter,
      debouncedQuery,
      sort,
    ],
    queryFn: () =>
      fetchRunStagesPage(token as string, runId, {
        page,
        pageSize,
        filter,
        q: debouncedQuery,
        sort,
      }),
    enabled: Boolean(token && runId && hasTelemetry),
    placeholderData: (prev) => prev,
  });

  const data = stagesQuery.data;
  const stages = useMemo<readonly StageSummary[]>(() => {
    if (data) {
      return data.stages;
    }
    return fallbackStages;
  }, [data, fallbackStages]);

  const total = data?.total ?? fallbackStages.length;
  const counts = data?.counts ?? {
    all: fallbackStages.length,
    bottlenecks: fallbackStages.filter(
      (s) =>
        s.duration_skew_ratio >= 3 ||
        s.disk_bytes_spilled > 0 ||
        s.status.toUpperCase() === 'FAILED'
    ).length,
    spill: fallbackStages.filter((s) => s.disk_bytes_spilled > 0).length,
    skew: fallbackStages.filter((s) => s.duration_skew_ratio >= 3).length,
    failed: fallbackStages.filter((s) => s.status.toUpperCase() === 'FAILED')
      .length,
  };

  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const safePage = Math.min(page, totalPages);
  const pageNumbers = buildPageNumbers(safePage, totalPages);
  const startIdx = total === 0 ? 0 : (safePage - 1) * pageSize + 1;
  const endIdx = Math.min(total, safePage * pageSize);

  return (
    <div className="space-y-3" data-testid="github-stages-list">
      {/* GitHub-Style Top Search & Sort Bar */}
      <div className="flex items-center justify-between gap-2.5 flex-wrap">
        <div className="relative flex-1 min-w-[240px]">
          <Search className="w-3.5 h-3.5 text-[var(--muted)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Filter stages by ID or name (e.g. S4, SortMergeJoin, parquet)..."
            aria-label="Filter stages"
            className="optz-input pl-9 h-[34px] text-[12.5px]"
          />
        </div>

        <div className="flex items-center gap-2 flex-wrap mono text-[11px]">
          <label className="inline-flex items-center gap-1.5 text-[var(--muted)]">
            <span>Sort:</span>
            <select
              value={sort}
              onChange={(e) => setSort(e.target.value as StageSort)}
              className="h-[34px] px-2.5 rounded-[6px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] cursor-pointer"
            >
              {SORT_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>

          <label className="inline-flex items-center gap-1.5 text-[var(--muted)]">
            <span>Per page:</span>
            <select
              value={pageSize}
              onChange={(e) => setPageSize(Number(e.target.value))}
              className="h-[34px] px-2 rounded-[6px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] cursor-pointer"
            >
              {PAGE_SIZES.map((sz) => (
                <option key={sz} value={sz}>
                  {sz}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {/* GitHub-Style Bordered List Box */}
      <div className="rounded-[8px] border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
        {/* GitHub Header Bar with Status Filter Counts */}
        <div className="px-4 py-2.5 border-b border-[var(--border)] bg-[var(--surface-2)] flex items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-3.5 flex-wrap mono text-[11.5px]">
            {(
              [
                { id: 'all', label: 'All', count: counts.all },
                {
                  id: 'bottlenecks',
                  label: 'Bottlenecks',
                  count: counts.bottlenecks,
                },
                { id: 'spill', label: 'Disk Spill', count: counts.spill },
                { id: 'skew', label: 'High Skew', count: counts.skew },
                { id: 'failed', label: 'Failed', count: counts.failed },
              ] as const
            ).map((bucket) => {
              const active = filter === bucket.id;
              return (
                <button
                  key={bucket.id}
                  type="button"
                  onClick={() => setFilter(bucket.id)}
                  className={`inline-flex items-center gap-1.5 cursor-pointer transition-colors ${
                    active
                      ? 'text-[var(--ink)] font-medium'
                      : 'text-[var(--muted)] hover:text-[var(--ink)]'
                  }`}
                >
                  <span>{bucket.label}</span>
                  <span
                    className={`px-1.5 py-0.5 rounded-full text-[10px] ${
                      active
                        ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                        : 'bg-[var(--bg)] text-[var(--muted)] border border-[var(--hairline)]'
                    }`}
                  >
                    {bucket.count.toLocaleString()}
                  </span>
                </button>
              );
            })}
          </div>

          <span className="mono text-[10.5px] text-[var(--muted)]">
            {total === 0
              ? '0 stages'
              : `Showing ${startIdx.toLocaleString()}–${endIdx.toLocaleString()} of ${total.toLocaleString()}`}
          </span>
        </div>

        {/* Stage Rows */}
        {stages.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <p className="text-[13.5px] text-[var(--body)]">
              No stages match your filter.
            </p>
            {(filter !== 'all' || searchInput.length > 0) && (
              <button
                type="button"
                onClick={() => {
                  setFilter('all');
                  setSearchInput('');
                }}
                className="optz-btn-ghost"
              >
                <span>Clear Filters</span>
              </button>
            )}
          </div>
        ) : (
          <div className="divide-y divide-[var(--hairline)]">
            {stages.map((st) => {
              const rowKey = `${st.stage_id}-${st.stage_attempt_id}`;
              const isExpanded = expandedKey === rowKey;
              const isFailed = st.status.toUpperCase() === 'FAILED';
              const hasHighSkew = st.duration_skew_ratio >= 3;
              const hasSpill = st.disk_bytes_spilled > 0;

              return (
                <div key={rowKey}>
                  <button
                    type="button"
                    onClick={() => setExpandedKey(isExpanded ? null : rowKey)}
                    className="w-full text-left px-4 py-3 flex items-start justify-between gap-4 hover:bg-[rgba(128,128,128,0.04)] transition-colors cursor-pointer"
                  >
                    <div className="flex items-start gap-3 min-w-0">
                      <span className="mt-0.5 shrink-0">
                        {isFailed ? (
                          <XCircle className="w-4 h-4 text-[var(--warn)]" />
                        ) : hasHighSkew || hasSpill ? (
                          <AlertTriangle className="w-4 h-4 text-[var(--warn)]" />
                        ) : (
                          <CheckCircle2 className="w-4 h-4 text-[var(--accent)]" />
                        )}
                      </span>

                      <div className="min-w-0 space-y-1">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="mono text-[12px] font-medium text-[var(--accent)]">
                            #S{st.stage_id}
                          </span>
                          <span className="text-[13.5px] font-medium text-[var(--ink)] truncate max-w-[56ch]">
                            {st.stage_name}
                          </span>

                          {isFailed && (
                            <span className="optz-tag warn">FAILED</span>
                          )}
                          {hasHighSkew && (
                            <span className="optz-tag warn">
                              SKEW {st.duration_skew_ratio.toFixed(1)}x
                            </span>
                          )}
                          {hasSpill && (
                            <span className="optz-tag warn">
                              SPILL {formatBytes(st.disk_bytes_spilled)}
                            </span>
                          )}
                        </div>

                        <div className="mono text-[11px] text-[var(--muted)] flex items-center gap-2 flex-wrap">
                          <span>{st.num_tasks} tasks</span>
                          <span>&middot;</span>
                          <span>
                            P50 {formatDurationMs(st.p50_task_duration_ms)} /
                            Max {formatDurationMs(st.max_task_duration_ms)}
                          </span>
                          <span>&middot;</span>
                          <span>Skew {st.duration_skew_ratio.toFixed(2)}x</span>
                          <span>&middot;</span>
                          <span>
                            Shuffle {formatBytes(st.shuffle_write_bytes)}
                          </span>
                          <span>&middot;</span>
                          <span>GC {formatDurationMs(st.jvm_gc_time_ms)}</span>
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-3 shrink-0 mono text-[12px]">
                      <span className="font-medium text-[var(--ink)]">
                        {formatDurationMs(st.duration_ms)}
                      </span>
                      <ChevronDown
                        className={`w-4 h-4 text-[var(--muted)] transition-transform ${
                          isExpanded ? 'rotate-180' : ''
                        }`}
                      />
                    </div>
                  </button>

                  {isExpanded && (
                    <div className="px-11 pb-3.5 pt-1 bg-[var(--bg)] border-t border-[var(--hairline)] grid grid-cols-2 sm:grid-cols-4 gap-3 mono text-[11px]">
                      <div>
                        <div className="text-[9.5px] uppercase text-[var(--muted)]">
                          Task Quantiles
                        </div>
                        <div className="text-[var(--ink)]">
                          P50 {formatDurationMs(st.p50_task_duration_ms)} · P95{' '}
                          {formatDurationMs(st.p95_task_duration_ms)} · Max{' '}
                          {formatDurationMs(st.max_task_duration_ms)}
                        </div>
                      </div>
                      <div>
                        <div className="text-[9.5px] uppercase text-[var(--muted)]">
                          Input / Shuffle Read
                        </div>
                        <div className="text-[var(--ink)]">
                          {formatBytes(st.input_bytes)} /{' '}
                          {formatBytes(st.shuffle_read_bytes)}
                        </div>
                      </div>
                      <div>
                        <div className="text-[9.5px] uppercase text-[var(--muted)]">
                          Mem / Disk Spill
                        </div>
                        <div className="text-[var(--ink)]">
                          {formatBytes(st.memory_bytes_spilled)} /{' '}
                          {formatBytes(st.disk_bytes_spilled)}
                        </div>
                      </div>
                      <div>
                        <div className="text-[9.5px] uppercase text-[var(--muted)]">
                          Attempt / Status
                        </div>
                        <div className="text-[var(--ink)]">
                          Attempt #{st.stage_attempt_id} · {st.status}
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* GitHub-Style Numbered Pagination Bar */}
      {totalPages > 1 && (
        <nav
          aria-label="Stages pagination"
          className="flex items-center justify-center gap-1.5 pt-1 mono text-[11.5px]"
        >
          <button
            type="button"
            disabled={safePage <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="px-2.5 py-1.5 rounded-[6px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] hover:bg-[var(--surface-2)] disabled:opacity-40 inline-flex items-center gap-1 cursor-pointer"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
            <span>Previous</span>
          </button>

          {pageNumbers.map((item, idx) =>
            item === 'ellipsis' ? (
              <span
                key={`el-${idx}`}
                className="px-2 text-[var(--muted)] select-none"
              >
                &hellip;
              </span>
            ) : (
              <button
                key={item}
                type="button"
                onClick={() => setPage(item)}
                className={`min-w-[32px] px-2 py-1.5 rounded-[6px] border transition-colors cursor-pointer ${
                  item === safePage
                    ? 'border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)] font-medium'
                    : 'border-transparent hover:border-[var(--border)] text-[var(--body)] hover:bg-[var(--surface)]'
                }`}
              >
                {item}
              </button>
            )
          )}

          <button
            type="button"
            disabled={safePage >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            className="px-2.5 py-1.5 rounded-[6px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] hover:bg-[var(--surface-2)] disabled:opacity-40 inline-flex items-center gap-1 cursor-pointer"
          >
            <span>Next</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </nav>
      )}
    </div>
  );
}
