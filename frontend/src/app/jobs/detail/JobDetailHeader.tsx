'use client';

import { ArrowLeft, Play, RefreshCw, Zap } from 'lucide-react';
import Link from 'next/link';
import type { ReactElement } from 'react';

import { AskAITriggerButton } from '@/components/AppShell';
import {
  getBottleneckLabel,
  type EnrichedRun,
  type JobRollup,
} from '@/lib/analytics';
import { formatBytes, formatDurationMs, formatRatio } from '@/lib/format';
import type { JobCatalogItem } from '@/lib/types';

interface JobDetailHeaderProps {
  job: JobCatalogItem | null;
  jobId: string;
  rollup: JobRollup | null;
  latestReady: EnrichedRun | null;
  activeRunId: string | null;
  runCounts: { all: number; baseline: number; patched: number; failed: number };
  triggerBaselinePending: boolean;
  triggerPatchPending: boolean;
  onRefresh: () => void;
  onTriggerBaseline: (jobId: string) => void;
  onTriggerPatch: (baselineRunId: string) => void;
}

/**
 * Job detail page header, primary actions, and 4-KPI summary strip.
 */
export function JobDetailHeader({
  job,
  jobId,
  rollup,
  latestReady,
  activeRunId,
  runCounts,
  triggerBaselinePending,
  triggerPatchPending,
  onRefresh,
  onTriggerBaseline,
  onTriggerPatch,
}: JobDetailHeaderProps): ReactElement {
  return (
    <>
      <section className="space-y-2.5">
        <Link
          href="/jobs"
          className="inline-flex items-center gap-1.5 mono text-[10.5px] uppercase tracking-[0.1em] text-[var(--muted)] hover:text-[var(--ink)] transition-colors"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Back to All Jobs</span>
        </Link>

        <div className="flex items-end justify-between gap-4 flex-wrap">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2.5 flex-wrap">
              <h1 className="optz-title">{job?.title ?? jobId}</h1>
              {rollup?.state === 'optimized' && (
                <span className="optz-tag accent">
                  OPTIMIZED &middot; {formatRatio(rollup.speedupRatio)}
                </span>
              )}
              {rollup?.state === 'needs_patch' && (
                <span className="optz-tag warn">NEEDS OPTIMIZATION</span>
              )}
              {rollup?.state === 'running' && (
                <span className="optz-tag">RUNNING</span>
              )}
            </div>

            <div className="flex items-center gap-2 flex-wrap mono text-[11px] text-[var(--muted)]">
              <span>{job?.job_id}</span>
              {job?.expected_bottlenecks.map((bn) => (
                <span
                  key={bn}
                  className="px-2 py-0.5 rounded bg-[var(--surface-2)] border border-[var(--hairline)] text-[var(--body)]"
                >
                  {getBottleneckLabel(bn)}
                </span>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <AskAITriggerButton
              scope="current_job"
              jobId={job?.job_id ?? jobId}
              jobTitle={job?.title ?? jobId}
              runId={activeRunId}
              label="Ask AI · Job"
              variant="accent"
              testId="ask-ai-job-header"
            />
            <button
              type="button"
              onClick={onRefresh}
              className="optz-btn-ghost"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Refresh</span>
            </button>
            {rollup?.latestBaseline && rollup.state !== 'optimized' && (
              <button
                type="button"
                disabled={triggerPatchPending}
                onClick={() =>
                  onTriggerPatch(rollup.latestBaseline?.run_id as string)
                }
                className="optz-btn-ghost border-[var(--accent-border)] text-[var(--accent)]"
              >
                <Zap className="w-3.5 h-3.5" />
                <span>Optimize</span>
              </button>
            )}
            {job && (
              <button
                type="button"
                disabled={triggerBaselinePending}
                onClick={() => onTriggerBaseline(job.job_id)}
                className="optz-cta"
              >
                <Play className="w-3 h-3 fill-current" />
                <span>
                  {triggerBaselinePending ? 'Starting...' : 'Run Baseline'}
                </span>
              </button>
            )}
          </div>
        </div>
      </section>

      <section className="optz-kpi-strip" data-testid="job-detail-kpi-strip">
        <div className="optz-kpi-cell">
          <span className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
            Total Job Runs
          </span>
          <span className="mono text-[20px] xl:text-[22px] 2xl:text-[25px] font-medium text-[var(--ink)]">
            {runCounts.all}
          </span>
          <span className="mono text-[10px] 2xl:text-[10.5px] text-[var(--muted)]">
            {runCounts.baseline} baseline &middot; {runCounts.patched} optimized
          </span>
        </div>

        <div className="optz-kpi-cell">
          <span className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
            Verified Speedup
          </span>
          <span className="mono text-[20px] xl:text-[22px] 2xl:text-[25px] font-medium text-[var(--accent)]">
            {rollup?.speedupRatio ? formatRatio(rollup.speedupRatio) : '--'}
          </span>
          <span className="mono text-[10px] 2xl:text-[10.5px] text-[var(--muted)] truncate">
            {rollup?.latestBaseline && rollup?.latestPatched
              ? `${formatDurationMs(rollup.latestBaseline.duration_ms)} -> ${formatDurationMs(rollup.latestPatched.duration_ms)}`
              : 'Optimize to verify speedup'}
          </span>
        </div>

        <div className="optz-kpi-cell">
          <span className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
            Latest CPU / GC
          </span>
          <span className="mono text-[20px] xl:text-[22px] 2xl:text-[25px] font-medium text-[var(--ink)]">
            {latestReady?.cpu_efficiency_pct !== null &&
            latestReady?.cpu_efficiency_pct !== undefined
              ? `${latestReady.cpu_efficiency_pct.toFixed(0)}%`
              : '--'}
          </span>
          <span className="mono text-[10px] 2xl:text-[10.5px] text-[var(--muted)] truncate">
            {latestReady?.gc_overhead_pct !== null &&
            latestReady?.gc_overhead_pct !== undefined
              ? `JVM GC Overhead ${latestReady.gc_overhead_pct.toFixed(1)}%`
              : 'Awaiting completed run'}
          </span>
        </div>

        <div className="optz-kpi-cell">
          <span className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
            Latest Spill / Shuffle
          </span>
          <span className="mono text-[20px] xl:text-[22px] 2xl:text-[25px] font-medium text-[var(--ink)]">
            {latestReady ? formatBytes(latestReady.disk_spill_bytes) : '--'}
          </span>
          <span className="mono text-[10px] 2xl:text-[10.5px] text-[var(--muted)] truncate">
            {latestReady?.shuffle_write_bytes
              ? `Shuffle Write ${formatBytes(latestReady.shuffle_write_bytes)}`
              : 'Disk spill on latest run'}
          </span>
        </div>
      </section>
    </>
  );
}
