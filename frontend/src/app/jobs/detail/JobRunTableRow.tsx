'use client';

import {
  Activity,
  CheckCircle2,
  Clock,
  Cpu,
  HardDrive,
  Sparkles,
  Zap,
} from 'lucide-react';
import Link from 'next/link';
import type { ReactElement } from 'react';

import { AskAITriggerButton } from '@/components/AppShell';
import { getBottleneckLabel, type EnrichedRun } from '@/lib/analytics';
import {
  formatBytes,
  formatDateTime,
  formatDurationMs,
  formatRatio,
  formatUsd,
} from '@/lib/format';
import type { JobCatalogItem } from '@/lib/types';

function statusPillClass(status: string): string {
  if (status === 'READY') return 'optz-tag accent';
  if (status === 'FAILED') return 'optz-tag warn';
  return 'optz-tag';
}

interface JobRunTableRowProps {
  run: EnrichedRun;
  job: JobCatalogItem | null;
  jobId: string;
  isSelected: boolean;
  triggerPatchPending: boolean;
  onToggleSelect: (runId: string) => void;
  onNavigateRun: (href: string) => void;
  onTriggerPatch: (baselineRunId: string) => void;
}

/**
 * Single execution history row inside the Job Details runs table.
 */
export function JobRunTableRow({
  run,
  job,
  jobId,
  isSelected,
  triggerPatchPending,
  onToggleSelect,
  onNavigateRun,
  onTriggerPatch,
}: JobRunTableRowProps): ReactElement {
  const diagHref = `/run?id=${encodeURIComponent(run.run_id)}&tab=diagnosis`;
  const telemetryHref = `/run?id=${encodeURIComponent(run.run_id)}&tab=telemetry`;
  const traceHref = `/run?id=${encodeURIComponent(run.run_id)}&tab=trace`;
  const canSelect = run.status === 'READY';

  return (
    <tr
      data-testid={`job-detail-run-row-${run.run_id}`}
      onClick={() => onNavigateRun(diagHref)}
      className={`hover:bg-[rgba(128,128,128,0.05)] transition-colors cursor-pointer group ${
        isSelected ? 'bg-[var(--accent-soft)]' : ''
      }`}
    >
      <td className="py-3 pl-4 pr-1 w-9" onClick={(e) => e.stopPropagation()}>
        <input
          type="checkbox"
          checked={isSelected}
          disabled={!canSelect}
          onChange={() => onToggleSelect(run.run_id)}
          aria-label={`Select run ${run.run_id} to compare`}
          data-testid={`select-run-${run.run_id}`}
          className="w-3.5 h-3.5 rounded border-[var(--border-strong)] accent-[var(--accent)] cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed"
        />
      </td>

      <td className="py-3 px-3">
        <div className="space-y-0.5">
          <div className="mono text-[12px] text-[var(--ink)] group-hover:text-[var(--accent)] transition-colors">
            {run.run_id}
          </div>
          <div className="mono text-[10px] text-[var(--muted)]">
            {formatDateTime(run.created_at)}
          </div>
        </div>
      </td>

      <td className="py-3 px-3">
        <div className="flex items-center gap-1.5 flex-wrap">
          <span
            className={
              run.variant === 'patched' ? 'optz-tag accent' : 'optz-tag'
            }
          >
            {run.variant === 'patched'
              ? 'OPTIMIZED'
              : run.variant.toUpperCase()}
          </span>
          <span className={statusPillClass(run.status)}>{run.status}</span>
        </div>
      </td>

      <td className="py-3 px-3">
        <Link
          href={telemetryHref}
          onClick={(e) => e.stopPropagation()}
          className="inline-flex flex-col px-2 py-1 -mx-2 rounded-[5px] hover:bg-[var(--accent-soft)] transition-colors"
        >
          <span className="mono text-[12.5px] font-medium text-[var(--ink)] inline-flex items-center gap-1.5">
            <Clock className="w-3 h-3 text-[var(--muted)]" />
            <span>{formatDurationMs(run.duration_ms)}</span>
            {run.computedSpeedupRatio !== null &&
              run.computedSpeedupRatio > 1 && (
                <span className="text-[10.5px] text-[var(--accent)]">
                  {formatRatio(run.computedSpeedupRatio)}
                </span>
              )}
          </span>
          <span className="mono text-[9.5px] text-[var(--muted)]">
            {run.computedTimeSavedMs > 0
              ? `-${formatDurationMs(run.computedTimeSavedMs)} saved`
              : 'Stages'}
          </span>
        </Link>
      </td>

      <td className="py-3 px-3">
        <Link
          href={telemetryHref}
          onClick={(e) => e.stopPropagation()}
          className="inline-flex flex-col px-2 py-1 -mx-2 rounded-[5px] hover:bg-[var(--accent-soft)] transition-colors"
        >
          <span
            className={`mono text-[12.5px] inline-flex items-center gap-1.5 ${
              run.disk_spill_bytes > 0
                ? 'text-[var(--warn)]'
                : 'text-[var(--accent)]'
            }`}
          >
            <HardDrive className="w-3 h-3" />
            <span>{formatBytes(run.disk_spill_bytes)}</span>
          </span>
          <span className="mono text-[9.5px] text-[var(--muted)]">
            {run.shuffle_write_bytes
              ? `Shuffle ${formatBytes(run.shuffle_write_bytes)}`
              : 'Spill'}
          </span>
        </Link>
      </td>

      <td className="py-3 px-2.5 2xl:px-3 hidden xl:table-cell">
        <Link
          href={telemetryHref}
          onClick={(e) => e.stopPropagation()}
          className="inline-flex flex-col px-2 py-1 -mx-2 rounded-[5px] hover:bg-[var(--accent-soft)] transition-colors"
        >
          <span className="mono text-[12px] text-[var(--ink)] inline-flex items-center gap-1.5">
            <Cpu className="w-3 h-3 text-[var(--muted)]" />
            <span>
              {run.cpu_efficiency_pct !== null &&
              run.cpu_efficiency_pct !== undefined
                ? `${run.cpu_efficiency_pct.toFixed(0)}% CPU`
                : '--'}
            </span>
          </span>
          <span className="mono text-[9.5px] text-[var(--muted)]">
            {run.gc_overhead_pct !== null && run.gc_overhead_pct !== undefined
              ? `GC ${run.gc_overhead_pct.toFixed(1)}%`
              : 'Stage stats'}
          </span>
        </Link>
      </td>

      <td className="py-3 px-3">
        <div className="inline-flex flex-col">
          <span className="mono text-[11.5px] inline-flex items-center gap-1">
            {run.verified ? (
              <>
                <CheckCircle2 className="w-3 h-3 text-[var(--accent)]" />
                <span className="text-[var(--accent)]">VERIFIED</span>
              </>
            ) : (
              <>
                <Sparkles className="w-3 h-3 text-[var(--muted)]" />
                <span className="text-[var(--muted)]">PENDING</span>
              </>
            )}
          </span>
          <span className="mono text-[9.5px] text-[var(--muted)]">
            {run.top_bottleneck
              ? `${getBottleneckLabel(run.top_bottleneck)} · ${run.finding_count ?? 1}`
              : 'Diagnosis'}
          </span>
        </div>
      </td>

      <td className="py-3 px-2.5 2xl:px-3 hidden 2xl:table-cell">
        <Link
          href={traceHref}
          onClick={(e) => e.stopPropagation()}
          className="inline-flex flex-col px-2 py-1 -mx-2 rounded-[5px] hover:bg-[var(--accent-soft)] transition-colors"
        >
          <span className="mono text-[12px] text-[var(--ink)] inline-flex items-center gap-1">
            <Activity className="w-3 h-3 text-[var(--muted)]" />
            <span>{formatUsd(run.cost_usd)}</span>
          </span>
          <span className="mono text-[9.5px] text-[var(--muted)]">
            {run.total_tokens.toLocaleString()} tok
          </span>
        </Link>
      </td>

      <td
        className="py-3 px-4 text-right whitespace-nowrap"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="inline-flex items-center justify-end gap-2">
          {run.variant === 'baseline' && run.status === 'READY' && (
            <button
              type="button"
              disabled={triggerPatchPending}
              onClick={() => onTriggerPatch(run.run_id)}
              className="mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1.5 rounded-[5px] border border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)] hover:opacity-90 inline-flex items-center gap-1 cursor-pointer disabled:opacity-45"
            >
              <Zap className="w-3 h-3" />
              <span>Optimize</span>
            </button>
          )}
          <AskAITriggerButton
            scope="current_run"
            runId={run.run_id}
            jobId={job?.job_id ?? jobId}
            jobTitle={job?.title ?? jobId}
            label="Ask AI"
            compact
            variant="ghost"
            testId={`ask-ai-run-${run.run_id}`}
          />
        </div>
      </td>
    </tr>
  );
}
