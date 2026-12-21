'use client';

import {
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  Code2,
  Copy,
  GitCompare,
  Layers,
  SlidersHorizontal,
  Zap,
} from 'lucide-react';
import Link from 'next/link';
import { useMemo, useState, type ReactElement } from 'react';

import { ConfigDiffViewer } from '@/components/ConfigDiffViewer';
import { RunComparisonChart } from '@/components/charts/RunComparisonChart';
import { getBottleneckLabel, stripInternalCodes } from '@/lib/analytics';
import { formatBytes, formatDurationMs, formatRatio } from '@/lib/format';
import type {
  ConfigChange,
  RunComparisonResponse,
  RunSummaryItem,
  StageSummary,
} from '@/lib/types';

interface RunComparisonPanelProps {
  data: RunComparisonResponse;
  availableRuns?: RunSummaryItem[];
  onChangePair?: (primaryRunId: string, compareRunId: string | null) => void;
  onApplyPatch?: () => void;
  applyingPatch?: boolean;
  canApplyPatch?: boolean;
}

type CodeViewMode = 'diff' | 'split';

function formatOptPct(val: number | null | undefined): string {
  if (val === null || val === undefined) {
    return '--';
  }
  return `${val.toFixed(1)}%`;
}

function formatOptSkew(val: number | null | undefined): string {
  if (val === null || val === undefined) {
    return '--';
  }
  return `${val.toFixed(2)}x`;
}

function formatDeltaPct(
  before: number | null | undefined,
  after: number | null | undefined,
  higherIsBetter: boolean
): { label: string; positive: boolean | null } {
  if (
    before === null ||
    before === undefined ||
    after === null ||
    after === undefined
  ) {
    return { label: '--', positive: null };
  }
  const diff = after - before;
  if (Math.abs(diff) < 0.05) {
    return { label: '0.0 pp', positive: null };
  }
  const sign = diff > 0 ? '+' : '';
  return {
    label: `${sign}${diff.toFixed(1)} pp`,
    positive: higherIsBetter ? diff > 0 : diff < 0,
  };
}

function formatReductionDelta(
  before: number | null | undefined,
  after: number | null | undefined,
  unitFormatter: (v: number) => string
): { label: string; positive: boolean | null } {
  if (
    before === null ||
    before === undefined ||
    after === null ||
    after === undefined
  ) {
    return { label: '--', positive: null };
  }
  const delta = after - before;
  if (delta === 0) {
    return { label: 'No change', positive: null };
  }
  const pct =
    before > 0 ? ` (${Math.abs((delta / before) * 100).toFixed(1)}%)` : '';
  if (delta < 0) {
    return {
      label: `-${unitFormatter(Math.abs(delta))}${pct}`,
      positive: true,
    };
  }
  return {
    label: `+${unitFormatter(delta)}${pct}`,
    positive: false,
  };
}

function pairStatusLabel(status: RunComparisonResponse['pair_status']): string {
  switch (status) {
    case 'direct_pair':
      return 'DIRECT BASELINE <-> OPTIMIZED PAIR';
    case 'custom_pair':
      return 'SELECTED RUNS COMPARISON';
    case 'latest_job_pair':
      return 'MATCHED WITH LATEST JOB COUNTERPART';
    case 'baseline_only':
      return 'BASELINE ONLY · PROPOSED OPTIMIZATION PREVIEW';
    case 'patched_only':
      return 'OPTIMIZED RUN · NO BASELINE RECORDED';
  }
}

function renderStagesTable(
  title: string,
  variantBadge: string,
  accentBadge: boolean,
  stages: StageSummary[]
): ReactElement {
  return (
    <div className="optz-surface overflow-hidden">
      <div className="px-4 py-3 border-b border-[var(--border)] flex items-center justify-between gap-2">
        <div className="optz-eyebrow">
          <span className="optz-eyebrow-sq" />
          <span>{title}</span>
        </div>
        <span className={accentBadge ? 'optz-tag accent' : 'optz-tag'}>
          {variantBadge}
        </span>
      </div>

      {stages.length === 0 ? (
        <div className="p-4 mono text-[11.5px] text-[var(--muted)]">
          No stage telemetry available for this side yet.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[var(--hairline)] mono text-[10px] uppercase tracking-[0.1em] text-[var(--muted)]">
                <th className="py-2.5 px-4 font-medium">Stage</th>
                <th className="py-2.5 px-3 font-medium text-right">Tasks</th>
                <th className="py-2.5 px-3 font-medium text-right">Duration</th>
                <th className="py-2.5 px-3 font-medium text-right">Skew</th>
                <th className="py-2.5 px-4 font-medium text-right">Spill</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--hairline)] mono text-[11.5px]">
              {stages.slice(0, 6).map((st) => (
                <tr key={`${st.stage_id}-${st.stage_attempt_id}`}>
                  <td className="py-2.5 px-4 text-[var(--ink)] max-w-[220px] truncate">
                    S{st.stage_id} &middot; {st.stage_name}
                  </td>
                  <td className="py-2.5 px-3 text-right text-[var(--muted)]">
                    {st.num_tasks}
                  </td>
                  <td className="py-2.5 px-3 text-right text-[var(--ink)]">
                    {formatDurationMs(st.duration_ms)}
                  </td>
                  <td
                    className={`py-2.5 px-3 text-right ${
                      st.duration_skew_ratio >= 3
                        ? 'text-[var(--warn)]'
                        : 'text-[var(--body)]'
                    }`}
                  >
                    {st.duration_skew_ratio.toFixed(1)}x
                  </td>
                  <td
                    className={`py-2.5 px-4 text-right ${
                      st.disk_bytes_spilled > 0
                        ? 'text-[var(--warn)]'
                        : 'text-[var(--accent)]'
                    }`}
                  >
                    {formatBytes(st.disk_bytes_spilled)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/**
 * Complete Before-vs-After comparison panel covering what happened,
 * Spark 3.5 config diffs, PySpark/SQL code diffs, and stage deltas.
 */
export function RunComparisonPanel({
  data,
  availableRuns = [],
  onChangePair,
  onApplyPatch,
  applyingPatch = false,
  canApplyPatch = false,
}: RunComparisonPanelProps): ReactElement {
  const [codeView, setCodeView] = useState<CodeViewMode>('diff');
  const [copiedCode, setCopiedCode] = useState<boolean>(false);

  const readyRuns = useMemo(
    () => availableRuns.filter((r) => r.status === 'READY'),
    [availableRuns]
  );

  const configChangesForViewer = useMemo<ConfigChange[]>(
    () =>
      data.config_fix.changes.map((c) => ({
        config_key: c.config_key,
        current_value: c.before_value,
        recommended_value: c.after_value,
        scope: c.scope === 'STATIC' ? 'STATIC' : 'RUNTIME',
        rationale: c.rationale,
        doc_anchor: c.doc_anchor,
      })),
    [data.config_fix.changes]
  );

  const handleCopyCode = async (): Promise<void> => {
    const content =
      codeView === 'diff'
        ? data.code_fix.unified_diff
        : data.code_fix.patched_code;
    if (!content) {
      return;
    }
    await navigator.clipboard.writeText(content);
    setCopiedCode(true);
    window.setTimeout(() => setCopiedCode(false), 1600);
  };

  const m = data.metrics;
  const durationDelta = formatReductionDelta(
    m.baseline_duration_ms,
    m.patched_duration_ms,
    formatDurationMs
  );
  const spillDelta = formatReductionDelta(
    m.baseline_disk_spill_bytes,
    m.patched_disk_spill_bytes,
    formatBytes
  );
  const memSpillDelta = formatReductionDelta(
    m.baseline_memory_spill_bytes,
    m.patched_memory_spill_bytes,
    formatBytes
  );
  const shuffleDelta = formatReductionDelta(
    m.baseline_shuffle_write_bytes,
    m.patched_shuffle_write_bytes,
    formatBytes
  );
  const cpuDelta = formatDeltaPct(
    m.baseline_cpu_efficiency_pct,
    m.patched_cpu_efficiency_pct,
    true
  );
  const gcDelta = formatDeltaPct(
    m.baseline_gc_overhead_pct,
    m.patched_gc_overhead_pct,
    false
  );
  const skewDelta =
    m.baseline_max_skew_ratio !== null && m.patched_max_skew_ratio !== null
      ? {
          label: `${(m.patched_max_skew_ratio - m.baseline_max_skew_ratio).toFixed(2)}x`,
          positive: m.patched_max_skew_ratio < m.baseline_max_skew_ratio,
        }
      : { label: '--', positive: null };

  const metricRows: {
    label: string;
    before: string;
    after: string;
    delta: { label: string; positive: boolean | null };
  }[] = [
    {
      label: 'Wall Duration',
      before:
        m.baseline_duration_ms !== null
          ? formatDurationMs(m.baseline_duration_ms)
          : '--',
      after:
        m.patched_duration_ms !== null
          ? formatDurationMs(m.patched_duration_ms)
          : 'Pending optimization',
      delta: durationDelta,
    },
    {
      label: 'Disk Spill',
      before:
        m.baseline_disk_spill_bytes !== null
          ? formatBytes(m.baseline_disk_spill_bytes)
          : '--',
      after:
        m.patched_disk_spill_bytes !== null
          ? formatBytes(m.patched_disk_spill_bytes)
          : '--',
      delta: spillDelta,
    },
    {
      label: 'Memory Spill',
      before:
        m.baseline_memory_spill_bytes !== null
          ? formatBytes(m.baseline_memory_spill_bytes)
          : '--',
      after:
        m.patched_memory_spill_bytes !== null
          ? formatBytes(m.patched_memory_spill_bytes)
          : '--',
      delta: memSpillDelta,
    },
    {
      label: 'Shuffle Write',
      before:
        m.baseline_shuffle_write_bytes !== null
          ? formatBytes(m.baseline_shuffle_write_bytes)
          : '--',
      after:
        m.patched_shuffle_write_bytes !== null
          ? formatBytes(m.patched_shuffle_write_bytes)
          : '--',
      delta: shuffleDelta,
    },
    {
      label: 'CPU Efficiency',
      before: formatOptPct(m.baseline_cpu_efficiency_pct),
      after: formatOptPct(m.patched_cpu_efficiency_pct),
      delta: cpuDelta,
    },
    {
      label: 'JVM GC Overhead',
      before: formatOptPct(m.baseline_gc_overhead_pct),
      after: formatOptPct(m.patched_gc_overhead_pct),
      delta: gcDelta,
    },
    {
      label: 'Max Stage Skew',
      before: formatOptSkew(m.baseline_max_skew_ratio),
      after: formatOptSkew(m.patched_max_skew_ratio),
      delta: skewDelta,
    },
    {
      label: 'Bottleneck Findings',
      before: String(data.what_happened.findings_before.length),
      after: data.patched_run
        ? String(data.what_happened.findings_after.length)
        : '--',
      delta: data.patched_run
        ? {
            label: `${data.what_happened.resolved_bottlenecks.length} resolved`,
            positive:
              data.what_happened.findings_after.length <=
              data.what_happened.findings_before.length,
          }
        : { label: '--', positive: null },
    },
  ];

  return (
    <div className="space-y-5" data-testid="panel-comparison">
      {/* Pair Context & Fix Scope Header */}
      <div className="optz-surface p-5 flex items-center justify-between gap-4 flex-wrap">
        <div className="space-y-1.5">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="optz-tag">
              <GitCompare className="w-3 h-3" />
              <span>{pairStatusLabel(data.pair_status)}</span>
            </span>
            <span className="optz-tag accent">
              {data.fix_scope === 'config_and_code'
                ? 'CONFIG + PYSPARK CODE FIX'
                : 'CONFIG FIX'}
            </span>
            {data.comparison && data.comparison.speedup_ratio >= 1.05 && (
              <span className="optz-tag accent">
                {formatRatio(data.comparison.speedup_ratio)} FASTER
              </span>
            )}
            {data.metrics.shuffle_reduction_pct !== null &&
              data.metrics.shuffle_reduction_pct >= 10 && (
                <span className="optz-tag accent">
                  -{data.metrics.shuffle_reduction_pct.toFixed(0)}% SHUFFLE
                </span>
              )}
            {data.metrics.spill_reduction_pct !== null &&
              data.metrics.spill_reduction_pct >= 10 && (
                <span className="optz-tag accent">
                  -{data.metrics.spill_reduction_pct.toFixed(0)}% SPILL
                </span>
              )}
          </div>

          <div className="flex items-center gap-2.5 flex-wrap mono text-[11.5px] text-[var(--muted)]">
            {readyRuns.length >= 2 && onChangePair ? (
              <>
                <label className="inline-flex items-center gap-1.5">
                  <span>Before:</span>
                  <select
                    aria-label="Select baseline or before run"
                    value={data.baseline_run?.run_id ?? ''}
                    onChange={(e) => {
                      const nextBase = e.target.value;
                      if (!nextBase) {
                        return;
                      }
                      const nextOther =
                        data.patched_run?.run_id &&
                        data.patched_run.run_id !== nextBase
                          ? data.patched_run.run_id
                          : null;
                      onChangePair(nextBase, nextOther);
                    }}
                    className="bg-[var(--bg)] border border-[var(--border)] rounded-[5px] px-2 py-1 text-[var(--ink)] cursor-pointer"
                  >
                    {!data.baseline_run && <option value="">None</option>}
                    {readyRuns.map((r) => (
                      <option key={r.run_id} value={r.run_id}>
                        {r.run_id} (
                        {r.variant === 'patched'
                          ? 'OPTIMIZED'
                          : r.variant.toUpperCase()}{' '}
                        · {formatDurationMs(r.duration_ms)})
                      </option>
                    ))}
                  </select>
                </label>

                <ArrowRight className="w-3.5 h-3.5 text-[var(--subtle)]" />

                <label className="inline-flex items-center gap-1.5">
                  <span>After:</span>
                  <select
                    aria-label="Select patched or after run"
                    value={data.patched_run?.run_id ?? ''}
                    onChange={(e) => {
                      const nextAfter = e.target.value;
                      const primary =
                        data.baseline_run?.run_id ?? data.run_id;
                      if (!nextAfter) {
                        onChangePair(primary, null);
                        return;
                      }
                      onChangePair(
                        primary === nextAfter ? nextAfter : primary,
                        primary === nextAfter ? null : nextAfter
                      );
                    }}
                    className="bg-[var(--bg)] border border-[var(--accent-border)] rounded-[5px] px-2 py-1 text-[var(--accent)] cursor-pointer"
                  >
                    {!data.patched_run && (
                      <option value="">Not run yet</option>
                    )}
                    {readyRuns.map((r) => (
                      <option key={r.run_id} value={r.run_id}>
                        {r.run_id} (
                        {r.variant === 'patched'
                          ? 'OPTIMIZED'
                          : r.variant.toUpperCase()}{' '}
                        · {formatDurationMs(r.duration_ms)})
                      </option>
                    ))}
                  </select>
                </label>
              </>
            ) : (
              <>
                <span>
                  Baseline:{' '}
                  {data.baseline_run ? (
                    <Link
                      href={`/run?id=${encodeURIComponent(data.baseline_run.run_id)}`}
                      className="text-[var(--ink)] hover:text-[var(--accent)] underline underline-offset-2"
                    >
                      {data.baseline_run.run_id}
                    </Link>
                  ) : (
                    'None'
                  )}
                </span>
                <ArrowRight className="w-3 h-3 text-[var(--subtle)]" />
                <span>
                  Optimized:{' '}
                  {data.patched_run ? (
                    <Link
                      href={`/run?id=${encodeURIComponent(data.patched_run.run_id)}`}
                      className="text-[var(--accent)] hover:opacity-85 underline underline-offset-2"
                    >
                      {data.patched_run.run_id}
                    </Link>
                  ) : (
                    'Not run yet'
                  )}
                </span>
              </>
            )}
          </div>
        </div>

        {data.pair_status === 'baseline_only' &&
          onApplyPatch &&
          canApplyPatch && (
            <button
              type="button"
              disabled={applyingPatch}
              onClick={onApplyPatch}
              data-testid="comparison-apply-patch-btn"
              className="optz-cta"
            >
              <Zap className="w-3.5 h-3.5" />
              <span>
                {applyingPatch
                  ? 'Running Optimized Job...'
                  : 'Optimize & Re-Run to Compare'}
              </span>
            </button>
          )}
      </div>

      {/* All-Metrics Before vs After Visual Diagram */}
      <RunComparisonChart data={data} />

      {/* Section 1: What Happened vs Outcome After Fix */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 2xl:gap-5 items-start">
        <div className="xl:col-span-6 optz-surface overflow-hidden">
          <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between gap-2">
            <div className="optz-eyebrow">
              <span className="optz-eyebrow-sq warn" />
              <span>What Happened (Baseline)</span>
            </div>
            <span className="mono text-[10px] uppercase text-[var(--muted)]">
              {data.what_happened.findings_before.length} findings
            </span>
          </div>

          <div className="p-5 space-y-4">
            {data.what_happened.baseline_summary ? (
              <p className="text-[13.5px] leading-[1.6] text-[var(--ink)]">
                {stripInternalCodes(data.what_happened.baseline_summary)}
              </p>
            ) : (
              <p className="text-[13px] text-[var(--muted)]">
                Baseline diagnosis summary is not available yet.
              </p>
            )}

            {data.what_happened.root_causes.length > 0 && (
              <div className="space-y-2.5 pt-2 border-t border-[var(--hairline)]">
                {data.what_happened.root_causes.map((rc, idx) => (
                  <div
                    key={`${rc.bottleneck_id}-${idx}`}
                    className="p-3.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] space-y-1.5"
                  >
                    <div className="flex items-center gap-2 flex-wrap">
                      <span
                        className={
                          rc.severity === 'CRITICAL' || rc.severity === 'HIGH'
                            ? 'optz-tag warn'
                            : 'optz-tag'
                        }
                      >
                        {rc.severity}
                      </span>
                      <span className="optz-tag">
                        {getBottleneckLabel(rc.bottleneck_id)}
                      </span>
                    </div>
                    <div className="text-[13.5px] font-medium text-[var(--ink)]">
                      {stripInternalCodes(rc.title)}
                    </div>
                    <p className="text-[12.5px] leading-[1.55] text-[var(--body)]">
                      {stripInternalCodes(rc.explanation)}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="xl:col-span-6 optz-surface overflow-hidden">
          <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between gap-2">
            <div className="optz-eyebrow">
              <span className="optz-eyebrow-sq" />
              <span>Outcome After Fix</span>
            </div>
            <span className="mono text-[10px] uppercase text-[var(--accent)]">
              {data.patched_run ? 'VERIFIED RUN' : 'PREVIEW'}
            </span>
          </div>

          <div className="p-5 space-y-4">
            {data.patched_run ? (
              <>
                <p className="text-[13.5px] leading-[1.6] text-[var(--ink)]">
                  {data.what_happened.patched_summary
                    ? stripInternalCodes(data.what_happened.patched_summary)
                    : 'Optimized run completed with reduced bottlenecks.'}
                </p>

                {data.what_happened.resolved_bottlenecks.length > 0 && (
                  <div className="space-y-2 pt-2 border-t border-[var(--hairline)]">
                    <div className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
                      Resolved Bottlenecks
                    </div>
                    <div className="flex items-center gap-2 flex-wrap">
                      {data.what_happened.resolved_bottlenecks.map((bn) => (
                        <span key={bn} className="optz-tag accent">
                          <CheckCircle2 className="w-3 h-3" />
                          <span>{getBottleneckLabel(bn)}</span>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {data.what_happened.remaining_bottlenecks.length > 0 ? (
                  <div className="space-y-2 pt-2 border-t border-[var(--hairline)]">
                    <div className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
                      Remaining Signals
                    </div>
                    <div className="flex items-center gap-2 flex-wrap">
                      {data.what_happened.remaining_bottlenecks.map((bn) => (
                        <span key={bn} className="optz-tag warn">
                          <AlertTriangle className="w-3 h-3" />
                          <span>{getBottleneckLabel(bn)}</span>
                        </span>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="p-3 rounded-[6px] border border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)] mono text-[11.5px] flex items-center gap-2">
                    <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                    <span>
                      Zero bottleneck findings detected on the optimized run.
                    </span>
                  </div>
                )}
              </>
            ) : (
              <div className="space-y-2 text-[13px] text-[var(--body)]">
                <p>
                  No optimized run has been executed for this baseline yet.
                  Below is the exact Spark 3.5 configuration diff and PySpark
                  code change that will run when you click{' '}
                  <strong className="font-medium text-[var(--ink)]">
                    Optimize &amp; Re-Run
                  </strong>
                  .
                </p>
              </div>
            )}

            {/* Compact Before vs After Metrics Table */}
            <div className="pt-2 border-t border-[var(--hairline)] overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[var(--hairline)] mono text-[10px] uppercase tracking-[0.1em] text-[var(--muted)]">
                    <th className="py-2 pr-3 font-medium">Metric</th>
                    <th className="py-2 px-3 font-medium text-right">Before</th>
                    <th className="py-2 px-3 font-medium text-right">After</th>
                    <th className="py-2 pl-3 font-medium text-right">Delta</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--hairline)] mono text-[11.5px]">
                  {metricRows.map((row) => (
                    <tr key={row.label}>
                      <td className="py-2 pr-3 text-[var(--body)]">
                        {row.label}
                      </td>
                      <td className="py-2 px-3 text-right text-[var(--muted)]">
                        {row.before}
                      </td>
                      <td className="py-2 px-3 text-right text-[var(--ink)]">
                        {row.after}
                      </td>
                      <td
                        className={`py-2 pl-3 text-right ${
                          row.delta.positive === true
                            ? 'text-[var(--accent)]'
                            : row.delta.positive === false
                              ? 'text-[var(--warn)]'
                              : 'text-[var(--muted)]'
                        }`}
                      >
                        {row.delta.label}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>

      {/* Section 2: Spark 3.5 Config Fix (Before -> After + Rationale) */}
      <div className="optz-surface overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between gap-3 flex-wrap">
          <div className="optz-eyebrow">
            <span className="optz-eyebrow-sq" />
            <SlidersHorizontal className="w-3.5 h-3.5 text-[var(--accent)]" />
            <span>
              Spark 3.5 Config Fix ({data.config_fix.changes.length} settings
              changed)
            </span>
          </div>
          {data.config_fix.patch_id && (
            <span className="mono text-[10.5px] text-[var(--muted)]">
              Optimization {data.config_fix.patch_id}
            </span>
          )}
        </div>

        <div className="p-5 space-y-4">
          <ConfigDiffViewer
            title="Before vs After Spark 3.5 Configuration Diff"
            shaclValidated={data.config_fix.shacl_validated}
            changes={configChangesForViewer}
            sparkSubmitFlags={data.config_fix.spark_submit_flags}
          />

          {data.config_fix.changes.length > 0 && (
            <div className="overflow-x-auto rounded-[6px] border border-[var(--hairline)]">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[var(--hairline)] bg-[var(--bg)] mono text-[10px] uppercase tracking-[0.1em] text-[var(--muted)]">
                    <th className="py-2.5 px-4 font-medium">Config Key</th>
                    <th className="py-2.5 px-3 font-medium">Before</th>
                    <th className="py-2.5 px-3 font-medium">After</th>
                    <th className="py-2.5 px-3 font-medium">Scope</th>
                    <th className="py-2.5 px-4 font-medium">Why</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--hairline)] text-[12px]">
                  {data.config_fix.changes.map((cfg) => (
                    <tr key={cfg.config_key}>
                      <td className="py-2.5 px-4 mono text-[11.5px] text-[var(--ink)]">
                        {cfg.config_key}
                      </td>
                      <td className="py-2.5 px-3 mono text-[11.5px] text-[var(--warn)]">
                        {cfg.before_value ?? '(default)'}
                      </td>
                      <td className="py-2.5 px-3 mono text-[11.5px] text-[var(--accent)]">
                        {cfg.after_value}
                      </td>
                      <td className="py-2.5 px-3">
                        <span className="optz-tag">{cfg.scope}</span>
                      </td>
                      <td className="py-2.5 px-4 text-[var(--body)] leading-[1.5]">
                        {cfg.rationale}
                        {cfg.doc_anchor && (
                          <span className="block mono text-[10px] text-[var(--muted)] mt-0.5">
                            {cfg.doc_anchor}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Section 3: PySpark / SQL Code Fix (Actual Code Diff + Rewrite Guidance) */}
      <div className="optz-surface overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-2.5 flex-wrap">
            <div className="optz-eyebrow">
              <span className="optz-eyebrow-sq" />
              <Code2 className="w-3.5 h-3.5 text-[var(--accent)]" />
              <span>PySpark &amp; SQL Code Fix</span>
            </div>
            {data.code_fix.script_path && (
              <span className="optz-tag">{data.code_fix.script_path}</span>
            )}
          </div>

          {data.code_fix.has_code_changes && (
            <div className="flex items-center gap-2">
              <div
                className="inline-flex items-center p-0.5 rounded-[6px] border border-[var(--border)] bg-[var(--bg)]"
                role="tablist"
                aria-label="Code comparison view mode"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={codeView === 'diff'}
                  onClick={() => setCodeView('diff')}
                  className={`mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1 rounded-[4px] cursor-pointer ${
                    codeView === 'diff'
                      ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                      : 'text-[var(--muted)] border border-transparent'
                  }`}
                >
                  Unified Diff
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={codeView === 'split'}
                  onClick={() => setCodeView('split')}
                  className={`mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1 rounded-[4px] cursor-pointer ${
                    codeView === 'split'
                      ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                      : 'text-[var(--muted)] border border-transparent'
                  }`}
                >
                  Side-by-Side
                </button>
              </div>

              <button
                type="button"
                onClick={() => void handleCopyCode()}
                className="mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1.5 rounded-[5px] border border-[var(--border)] text-[var(--muted)] hover:text-[var(--ink)] inline-flex items-center gap-1 cursor-pointer"
              >
                {copiedCode ? (
                  <>
                    <Check className="w-3 h-3 text-[var(--accent)]" />
                    <span>Copied</span>
                  </>
                ) : (
                  <>
                    <Copy className="w-3 h-3" />
                    <span>Copy Code</span>
                  </>
                )}
              </button>
            </div>
          )}
        </div>

        <div className="p-5 space-y-4">
          {data.code_fix.has_code_changes ? (
            codeView === 'diff' ? (
              <div className="rounded-[7px] border border-[var(--border)] bg-[var(--bg)] overflow-hidden">
                <pre
                  className="px-4 py-3.5 mono text-[12px] leading-[1.65] overflow-x-auto m-0"
                  data-testid="comparison-code-diff"
                >
                  {data.code_fix.unified_diff.split('\n').map((line, idx) => {
                    const cls =
                      line.startsWith('+++') || line.startsWith('---')
                        ? 'text-[var(--muted)]'
                        : line.startsWith('@@')
                          ? 'text-[var(--muted)] opacity-80'
                          : line.startsWith('+')
                            ? 'diff-add'
                            : line.startsWith('-')
                              ? 'diff-del'
                              : 'text-[var(--body)]';
                    return (
                      <div key={idx} className={cls}>
                        {line || ' '}
                      </div>
                    );
                  })}
                </pre>
              </div>
            ) : (
              <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
                <div className="rounded-[7px] border border-[var(--border)] bg-[var(--bg)] overflow-hidden">
                  <div className="px-4 py-2 border-b border-[var(--hairline)] mono text-[10px] uppercase tracking-[0.1em] text-[var(--warn)]">
                    Before (Baseline PySpark Code)
                  </div>
                  <pre className="px-4 py-3.5 mono text-[12px] leading-[1.65] text-[var(--body)] overflow-x-auto m-0">
                    {data.code_fix.baseline_code}
                  </pre>
                </div>
                <div className="rounded-[7px] border border-[var(--accent-border)] bg-[var(--bg)] overflow-hidden">
                  <div className="px-4 py-2 border-b border-[var(--hairline)] mono text-[10px] uppercase tracking-[0.1em] text-[var(--accent)]">
                    After (Optimized PySpark Code)
                  </div>
                  <pre className="px-4 py-3.5 mono text-[12px] leading-[1.65] text-[var(--ink)] overflow-x-auto m-0">
                    {data.code_fix.patched_code}
                  </pre>
                </div>
              </div>
            )
          ) : (
            <div className="p-4 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] text-[13px] text-[var(--muted)]">
              No script-level code branch diff detected for this job; see SQL /
              code rewrite guidance below.
            </div>
          )}

          {(data.code_fix.code_rewrites.length > 0 ||
            data.code_fix.tradeoffs.length > 0) && (
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 pt-1">
              {data.code_fix.code_rewrites.length > 0 && (
                <div className="p-4 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] space-y-2">
                  <div className="optz-eyebrow">
                    <span className="optz-eyebrow-sq" />
                    <span>Recommended SQL / PySpark Code Rewrites</span>
                  </div>
                  <ul className="space-y-1.5 text-[13px] leading-[1.55] text-[var(--body)] list-disc pl-4">
                    {data.code_fix.code_rewrites.map((rw, idx) => (
                      <li key={idx}>{rw}</li>
                    ))}
                  </ul>
                </div>
              )}

              {data.code_fix.tradeoffs.length > 0 && (
                <div className="p-4 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] space-y-2">
                  <div className="optz-eyebrow">
                    <span className="optz-eyebrow-sq warn" />
                    <span>Tradeoffs &amp; Operational Notes</span>
                  </div>
                  <div className="space-y-2">
                    {data.code_fix.tradeoffs.map((t, idx) => (
                      <div key={idx} className="space-y-0.5">
                        <div className="mono text-[10px] uppercase text-[var(--warn)]">
                          {t.risk_level} &middot; {t.impacted_resource}
                        </div>
                        <p className="text-[12.5px] leading-[1.5] text-[var(--body)]">
                          {t.mitigation_note}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Section 4: Top Stages Before vs After */}
      {(data.stages_before.length > 0 || data.stages_after.length > 0) && (
        <div className="space-y-2.5">
          <div className="optz-eyebrow">
            <span className="optz-eyebrow-sq" />
            <Layers className="w-3.5 h-3.5 text-[var(--muted)]" />
            <span>Stage-Level Before vs After</span>
          </div>
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 2xl:gap-5">
            {renderStagesTable(
              'Heaviest Stages (Before)',
              'BASELINE',
              false,
              data.stages_before
            )}
            {renderStagesTable(
              'Heaviest Stages (After)',
              'OPTIMIZED',
              true,
              data.stages_after
            )}
          </div>
        </div>
      )}
    </div>
  );
}
