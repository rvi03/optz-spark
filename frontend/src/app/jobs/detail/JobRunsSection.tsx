'use client';

import {
  ChevronLeft,
  ChevronRight,
  Code2,
  GitCompare,
  Play,
  Search,
} from 'lucide-react';
import type { ReactElement } from 'react';

import { ConfigDiffViewer } from '@/components/ConfigDiffViewer';
import { RunComparisonPanel } from '@/components/RunComparisonPanel';
import type { EnrichedRun } from '@/lib/analytics';
import type {
  ConfigChange,
  JobCatalogItem,
  RunComparisonResponse,
} from '@/lib/types';

import { JobRunTableRow } from './JobRunTableRow';

export type RunFilter =
  'latest_pair' | 'all' | 'baseline' | 'patched' | 'failed';
export type JobRunsViewTab = 'runs' | 'comparison';

const PAGE_SIZE_OPTIONS = [10, 25, 50] as const;

function buildPreviewDiff(job: JobCatalogItem): ConfigChange[] {
  const keys = new Set<string>([
    ...Object.keys(job.baseline_configs),
    ...Object.keys(job.patched_configs),
  ]);
  const changes: ConfigChange[] = [];
  for (const key of Array.from(keys).sort()) {
    const baseVal = job.baseline_configs[key] ?? null;
    const patchVal = job.patched_configs[key];
    if (patchVal !== undefined && patchVal !== baseVal) {
      changes.push({
        config_key: key,
        current_value: baseVal,
        recommended_value: patchVal,
        scope: 'RUNTIME',
        rationale: `Spark 3.5 optimization for ${job.title}`,
        doc_anchor: job.doc_anchors[0] ?? null,
      });
    }
  }
  return changes;
}

interface JobRunsSectionProps {
  job: JobCatalogItem | null;
  jobId: string;
  enrichedRuns: readonly EnrichedRun[];
  filteredRuns: readonly EnrichedRun[];
  pagedRuns: readonly EnrichedRun[];
  latestPairRuns: readonly EnrichedRun[];
  latestReady: EnrichedRun | null;
  runCounts: { all: number; baseline: number; patched: number; failed: number };
  runsViewTab: JobRunsViewTab;
  runFilter: RunFilter;
  runSearch: string;
  showConfigDiff: boolean;
  selectedRunIds: readonly string[];
  safePage: number;
  totalPages: number;
  pageSize: number;
  comparisonLoading: boolean;
  comparisonError: unknown;
  comparisonData: RunComparisonResponse | undefined;
  triggerBaselinePending: boolean;
  triggerPatchPending: boolean;
  onSelectRunsViewTab: (tab: JobRunsViewTab) => void;
  onSelectRunFilter: (filter: RunFilter) => void;
  onChangeRunSearch: (q: string) => void;
  onToggleConfigDiff: () => void;
  onToggleRunSelection: (runId: string) => void;
  onClearSelectedRuns: () => void;
  onCompareSelected: () => void;
  onChangeComparePair: (primaryId: string, secondaryId: string | null) => void;
  onRetryComparison: () => void;
  onNavigateRun: (href: string) => void;
  onTriggerBaseline: (targetJobId: string) => void;
  onTriggerPatch: (baselineRunId: string) => void;
  onChangePage: (nextPage: number) => void;
  onChangePageSize: (size: number) => void;
}

/**
 * Execution history workspace for a Spark job: tabs, filters, run comparison,
 * config diff preview, paginated runs table, and quick patch actions.
 */
export function JobRunsSection({
  job,
  jobId,
  enrichedRuns,
  filteredRuns,
  pagedRuns,
  latestPairRuns,
  latestReady,
  runCounts,
  runsViewTab,
  runFilter,
  runSearch,
  showConfigDiff,
  selectedRunIds,
  safePage,
  totalPages,
  pageSize,
  comparisonLoading,
  comparisonError,
  comparisonData,
  triggerBaselinePending,
  triggerPatchPending,
  onSelectRunsViewTab,
  onSelectRunFilter,
  onChangeRunSearch,
  onToggleConfigDiff,
  onToggleRunSelection,
  onClearSelectedRuns,
  onCompareSelected,
  onChangeComparePair,
  onRetryComparison,
  onNavigateRun,
  onTriggerBaseline,
  onTriggerPatch,
  onChangePage,
  onChangePageSize,
}: JobRunsSectionProps): ReactElement {
  const startRow =
    filteredRuns.length === 0 ? 0 : (safePage - 1) * pageSize + 1;
  const endRow = Math.min(filteredRuns.length, safePage * pageSize);

  return (
    <section
      className="optz-surface overflow-hidden"
      data-testid="job-runs-paginated-table"
    >
      <div className="p-4 sm:px-5 border-b border-[var(--border)] flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-3 flex-wrap">
          <div>
            <div className="optz-eyebrow mb-0.5">
              <span className="optz-eyebrow-sq" />
              <span>Execution History</span>
            </div>
            <h2 className="text-[16px] font-normal tracking-[-0.015em] text-[var(--ink)]">
              Job Runs ({filteredRuns.length})
            </h2>
          </div>

          <div
            className="inline-flex items-center p-0.5 rounded-[6px] border border-[var(--border)] bg-[var(--bg)]"
            role="tablist"
            aria-label="Job runs view"
          >
            <button
              type="button"
              role="tab"
              aria-selected={runsViewTab === 'runs'}
              onClick={() => onSelectRunsViewTab('runs')}
              data-testid="job-tab-all-runs"
              className={`mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1 rounded-[4px] transition-colors cursor-pointer ${
                runsViewTab === 'runs'
                  ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                  : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
              }`}
            >
              All Runs
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={runsViewTab === 'comparison'}
              disabled={!latestReady && selectedRunIds.length === 0}
              onClick={onCompareSelected}
              data-testid="job-tab-comparison"
              className={`mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1 rounded-[4px] inline-flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
                runsViewTab === 'comparison'
                  ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                  : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
              }`}
            >
              <GitCompare className="w-3 h-3" />
              <span>
                Comparison
                {selectedRunIds.length === 2 ? ' (2 selected)' : ''}
              </span>
            </button>
          </div>

          {runsViewTab === 'runs' && (
            <div
              className="inline-flex items-center p-0.5 rounded-[6px] border border-[var(--border)] bg-[var(--bg)]"
              role="group"
              aria-label="Filter runs by variant"
            >
              {(
                [
                  {
                    id: 'latest_pair',
                    label: `Latest Pair (${latestPairRuns.length})`,
                  },
                  { id: 'all', label: `All History (${runCounts.all})` },
                  { id: 'baseline', label: `Baseline (${runCounts.baseline})` },
                  { id: 'patched', label: `Optimized (${runCounts.patched})` },
                  { id: 'failed', label: `Failed (${runCounts.failed})` },
                ] as const
              ).map((tab) => {
                const active = runFilter === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => onSelectRunFilter(tab.id)}
                    className={`mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1 rounded-[4px] transition-colors cursor-pointer ${
                      active
                        ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                        : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
                    }`}
                  >
                    {tab.label}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {runsViewTab === 'runs' && (
          <div className="flex items-center gap-2.5 flex-wrap">
            <div className="relative w-[220px]">
              <Search className="w-3.5 h-3.5 text-[var(--muted)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                value={runSearch}
                onChange={(e) => onChangeRunSearch(e.target.value)}
                placeholder="Filter by run ID..."
                aria-label="Filter runs by ID"
                className="optz-input pl-9 h-[32px] text-[12px]"
              />
            </div>

            {selectedRunIds.length > 0 && (
              <button
                type="button"
                onClick={onClearSelectedRuns}
                className="mono text-[10px] uppercase tracking-[0.08em] text-[var(--muted)] hover:text-[var(--ink)] cursor-pointer"
              >
                Clear ({selectedRunIds.length})
              </button>
            )}

            <button
              type="button"
              disabled={!latestReady && selectedRunIds.length === 0}
              onClick={onCompareSelected}
              data-testid="compare-selected-runs-btn"
              className={
                selectedRunIds.length === 2
                  ? 'optz-cta !h-[32px]'
                  : 'optz-btn-ghost !h-[32px] border-[var(--accent-border)] text-[var(--accent)]'
              }
            >
              <GitCompare className="w-3.5 h-3.5" />
              <span>
                {selectedRunIds.length === 2
                  ? 'Compare Selected (2)'
                  : selectedRunIds.length === 1
                    ? 'Compare Selected (1)'
                    : 'Compare Runs'}
              </span>
            </button>

            <button
              type="button"
              onClick={onToggleConfigDiff}
              className="optz-btn-ghost !h-[32px]"
            >
              <Code2 className="w-3.5 h-3.5" />
              <span>{showConfigDiff ? 'Hide Config Diff' : 'Config Diff'}</span>
            </button>
          </div>
        )}
      </div>

      {runsViewTab === 'comparison' ? (
        <div className="p-4 sm:p-5 bg-[var(--bg)]">
          {comparisonLoading ? (
            <div className="optz-surface p-8 text-center mono text-[12px] text-[var(--muted)]">
              Loading before-vs-after run comparison...
            </div>
          ) : comparisonError ? (
            <div className="optz-surface p-8 text-center space-y-3">
              <p className="mono text-[12px] text-[var(--warn)]">
                {comparisonError instanceof Error
                  ? comparisonError.message
                  : 'Unable to load comparison data.'}
              </p>
              <button
                type="button"
                onClick={onRetryComparison}
                className="optz-btn-ghost"
              >
                Retry Comparison
              </button>
            </div>
          ) : comparisonData ? (
            <RunComparisonPanel
              data={comparisonData}
              availableRuns={[...enrichedRuns]}
              onChangePair={onChangeComparePair}
              onApplyPatch={
                comparisonData.baseline_run
                  ? () =>
                      onTriggerPatch(
                        comparisonData.baseline_run?.run_id as string
                      )
                  : undefined
              }
              applyingPatch={triggerPatchPending}
              canApplyPatch={Boolean(
                comparisonData.baseline_run &&
                comparisonData.pair_status === 'baseline_only'
              )}
            />
          ) : (
            <div className="optz-surface p-8 text-center mono text-[12px] text-[var(--muted)]">
              Select completed runs in All Runs to compare before and after
              metrics, configs, and code changes.
            </div>
          )}
        </div>
      ) : (
        <>
          {showConfigDiff && job && (
            <div className="p-4 sm:p-5 border-b border-[var(--border)] bg-[var(--bg)]">
              <ConfigDiffViewer
                title={`Target Spark 3.5 Optimization Config (${job.job_id})`}
                shaclValidated
                changes={buildPreviewDiff(job)}
              />
            </div>
          )}

          {pagedRuns.length === 0 ? (
            <div className="p-8 text-center space-y-2">
              <p className="text-[13.5px] text-[var(--body)]">
                No runs match the current filter.
              </p>
              {runCounts.all === 0 && job && (
                <button
                  type="button"
                  disabled={triggerBaselinePending}
                  onClick={() => onTriggerBaseline(job.job_id)}
                  className="optz-cta inline-flex"
                >
                  <Play className="w-3 h-3 fill-current" />
                  <span>Run First Baseline</span>
                </button>
              )}
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-[var(--border)] bg-[var(--surface-2)] mono text-[9.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
                      <th className="py-2.5 pl-4 pr-1 w-9 font-medium">
                        <span className="sr-only">Select</span>
                      </th>
                      <th className="py-2.5 px-3 font-medium">Run ID</th>
                      <th className="py-2.5 px-3 font-medium">
                        Variant / Status
                      </th>
                      <th className="py-2.5 px-3 font-medium">Duration</th>
                      <th className="py-2.5 px-3 font-medium">
                        Spill / Shuffle
                      </th>
                      <th className="py-2.5 px-2.5 2xl:px-3 font-medium hidden xl:table-cell">
                        CPU / GC
                      </th>
                      <th className="py-2.5 px-2.5 2xl:px-3 font-medium">
                        Diagnosis
                      </th>
                      <th className="py-2.5 px-2.5 2xl:px-3 font-medium hidden 2xl:table-cell">
                        AI Cost
                      </th>
                      <th className="py-2.5 px-4 font-medium text-right">
                        Actions
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--hairline)]">
                    {pagedRuns.map((run) => (
                      <JobRunTableRow
                        key={run.run_id}
                        run={run}
                        job={job}
                        jobId={jobId}
                        isSelected={selectedRunIds.includes(run.run_id)}
                        triggerPatchPending={triggerPatchPending}
                        onToggleSelect={onToggleRunSelection}
                        onNavigateRun={onNavigateRun}
                        onTriggerPatch={onTriggerPatch}
                      />
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="px-4 sm:px-5 py-3 border-t border-[var(--border)] flex items-center justify-between gap-3 flex-wrap mono text-[11px] text-[var(--muted)]">
                <div className="flex items-center gap-3">
                  <span>
                    Showing {startRow}&ndash;{endRow} of {filteredRuns.length}{' '}
                    runs
                  </span>
                  <label className="inline-flex items-center gap-1.5">
                    <span>Rows:</span>
                    <select
                      value={pageSize}
                      onChange={(e) => onChangePageSize(Number(e.target.value))}
                      className="bg-[var(--bg)] border border-[var(--border)] rounded px-1.5 py-0.5 text-[var(--ink)] cursor-pointer"
                    >
                      {PAGE_SIZE_OPTIONS.map((size) => (
                        <option key={size} value={size}>
                          {size}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={safePage <= 1}
                    onClick={() => onChangePage(Math.max(1, safePage - 1))}
                    className="optz-btn-ghost !h-[28px] !px-2.5 disabled:opacity-40"
                  >
                    <ChevronLeft className="w-3.5 h-3.5" />
                    <span>Prev</span>
                  </button>
                  <span className="px-1.5 text-[var(--ink)]">
                    Page {safePage} / {totalPages}
                  </span>
                  <button
                    type="button"
                    disabled={safePage >= totalPages}
                    onClick={() =>
                      onChangePage(Math.min(totalPages, safePage + 1))
                    }
                    className="optz-btn-ghost !h-[28px] !px-2.5 disabled:opacity-40"
                  >
                    <span>Next</span>
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
}
