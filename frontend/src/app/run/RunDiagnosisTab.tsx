'use client';

import { BookOpen } from 'lucide-react';
import type { ReactElement } from 'react';

import { ConfigDiffViewer } from '@/components/ConfigDiffViewer';
import {
  WorkerCpuAllocationChart,
  WorkerMemoryAllocationChart,
} from '@/components/charts/WorkerMetricsChart';
import {
  formatMemoryMb,
  getBottleneckLabel,
  getRuleLabel,
  stripInternalCodes,
  type SparkMemoryBreakdown,
} from '@/lib/analytics';
import { formatBytes, formatDurationMs, formatRatio } from '@/lib/format';
import type {
  BeforeAfterComparison,
  CitationSpan,
  ClusterInfoResponse,
  ConfigChange,
  DiagnosisReport,
  ExecutorWorkerMetricsRow,
  RunComparisonResponse,
  RunDetailResponse,
  TelemetryReport,
} from '@/lib/types';

function severityBadgeClass(severity: string): string {
  if (severity === 'CRITICAL' || severity === 'HIGH') {
    return 'optz-tag warn';
  }
  return 'optz-tag accent';
}

interface RunDiagnosisTabProps {
  cluster: ClusterInfoResponse | null;
  runMemConfig: SparkMemoryBreakdown;
  telemetry: TelemetryReport | null;
  diagnosis: DiagnosisReport | null;
  comparison: BeforeAfterComparison | null;
  comparisonDetail: RunComparisonResponse | null;
  detail: RunDetailResponse | undefined;
  workerRows: readonly ExecutorWorkerMetricsRow[];
  peakConsumedBytes: number;
  appliedPatchChanges: readonly ConfigChange[];
  onSelectCitation: (citation: CitationSpan) => void;
}

/**
 * Root Cause & Fix tab showing cluster capacity strip, worker allocation
 * charts, grounded root-cause cards, and validated Spark 3.5 config patches.
 */
export function RunDiagnosisTab({
  cluster,
  runMemConfig,
  telemetry,
  diagnosis,
  comparison,
  comparisonDetail,
  detail,
  workerRows,
  peakConsumedBytes,
  appliedPatchChanges,
  onSelectCitation,
}: RunDiagnosisTabProps): ReactElement {
  return (
    <section className="space-y-5" data-testid="panel-diagnosis">
      <div className="optz-kpi-strip" data-testid="run-cluster-config-strip">
        <div className="optz-kpi-cell !py-3.5 !px-4 !gap-1">
          <span className="mono text-[9.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
            Cluster Capacity
          </span>
          <span className="mono text-[15px] font-medium text-[var(--ink)]">
            {cluster
              ? `${cluster.alive_workers} Worker${cluster.alive_workers === 1 ? '' : 's'} · ${cluster.total_cores} Core${cluster.total_cores === 1 ? '' : 's'} · ${formatMemoryMb(cluster.total_memory_mb)}`
              : `${runMemConfig.executorInstances} Workers · ${runMemConfig.totalWorkerCores} Cores`}
          </span>
          <span className="mono text-[10px] text-[var(--muted)] truncate">
            {cluster?.master_url ?? 'spark://spark-master:7077'} &middot; Spark{' '}
            {telemetry?.application.spark_version ?? '3.5'}
          </span>
        </div>

        <div className="optz-kpi-cell !py-3.5 !px-4 !gap-1">
          <span className="mono text-[9.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
            Job Allocated
          </span>
          <span className="mono text-[15px] font-medium text-[var(--ink)]">
            Driver {formatMemoryMb(runMemConfig.driverMemoryMb)} &middot;{' '}
            {telemetry?.application.peak_executors ||
              runMemConfig.executorInstances}
            &times;{formatMemoryMb(runMemConfig.executorMemoryMb)}
          </span>
          <span className="mono text-[10px] text-[var(--muted)]">
            {telemetry?.application.total_executor_cores ||
              runMemConfig.totalWorkerCores}{' '}
            executor cores &middot; {runMemConfig.shufflePartitions} partitions
          </span>
        </div>

        <div className="optz-kpi-cell !py-3.5 !px-4 !gap-1">
          <span className="mono text-[9.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
            Memory Consumed vs Allocated
          </span>
          <span className="mono text-[15px] font-medium text-[var(--accent)]">
            {peakConsumedBytes > 0
              ? `${formatBytes(peakConsumedBytes)} peak`
              : '--'}{' '}
            / {formatMemoryMb(runMemConfig.executorMemoryMb)}
          </span>
          <span className="mono text-[10px] text-[var(--muted)]">
            Disk spill{' '}
            {formatBytes(telemetry?.efficiency.total_disk_spill_bytes ?? 0)}{' '}
            &middot; Shuffle{' '}
            {formatBytes(telemetry?.efficiency.total_shuffle_write_bytes ?? 0)}
          </span>
        </div>

        <div className="optz-kpi-cell !py-3.5 !px-4 !gap-1">
          <span className="mono text-[9.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
            CPU Consumed &amp; Overhead
          </span>
          <span className="mono text-[15px] font-medium text-[var(--ink)]">
            {telemetry
              ? `${telemetry.efficiency.cpu_efficiency_pct.toFixed(1)}% CPU · ${telemetry.efficiency.gc_overhead_pct.toFixed(1)}% GC`
              : '--'}
          </span>
          <span className="mono text-[10px] text-[var(--muted)]">
            {comparison
              ? `${formatDurationMs(comparison.baseline_duration_ms)} -> ${formatDurationMs(comparison.patched_duration_ms)} (${formatRatio(comparison.speedup_ratio)})`
              : `Wall time ${formatDurationMs(detail?.run.duration_ms ?? 0)}`}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 2xl:gap-5">
        <div className="xl:col-span-6">
          <WorkerMemoryAllocationChart
            workers={[...workerRows]}
            telemetry={telemetry}
          />
        </div>
        <div className="xl:col-span-6">
          <WorkerCpuAllocationChart
            workers={[...workerRows]}
            telemetry={telemetry}
          />
        </div>
      </div>

      {!diagnosis ? (
        <div className="optz-surface p-8 text-center space-y-2">
          <p className="text-[14.5px] text-[var(--ink)]">
            {detail?.run.stage_message ??
              'Executing Spark 3.5 workload and running specialist swarm...'}
          </p>
          <p className="mono text-[11px] uppercase tracking-[0.1em] text-[var(--muted)]">
            Live updates stream automatically via SSE
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 2xl:gap-5 items-start">
          <div className="xl:col-span-6 optz-surface overflow-hidden">
            <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between gap-2 flex-wrap">
              <div className="optz-eyebrow">
                <span className="optz-eyebrow-sq" />
                <span>Root Cause ({diagnosis.root_causes.length})</span>
              </div>
              <span className="mono text-[10px] uppercase tracking-[0.09em] text-[var(--muted)]">
                Spark {diagnosis.spark_version} &middot;{' '}
                {diagnosis.config_violations.length} violations
              </span>
            </div>

            <div className="px-5 py-3.5 border-b border-[var(--hairline)] bg-[var(--surface-2)]">
              <p className="text-[13.5px] leading-[1.55] text-[var(--ink)]">
                {stripInternalCodes(diagnosis.summary)}
              </p>
            </div>

            <div className="divide-y divide-[var(--hairline)]">
              {diagnosis.root_causes.length === 0 ? (
                <div className="p-5 space-y-3">
                  <p className="mono text-[12px] text-[var(--muted)]">
                    No critical Spark bottlenecks detected on this run.
                  </p>
                  {comparisonDetail &&
                    comparisonDetail.what_happened.resolved_bottlenecks.length >
                      0 && (
                      <div className="space-y-1.5 pt-2 border-t border-[var(--hairline)]">
                        <div className="mono text-[10px] uppercase tracking-[0.09em] text-[var(--accent)]">
                          Resolved vs Baseline
                        </div>
                        <div className="flex items-center gap-1.5 flex-wrap">
                          {comparisonDetail.what_happened.resolved_bottlenecks.map(
                            (bn) => (
                              <span key={bn} className="optz-tag accent">
                                {getBottleneckLabel(bn)}
                              </span>
                            )
                          )}
                        </div>
                      </div>
                    )}
                </div>
              ) : (
                diagnosis.root_causes.map((rc, idx) => (
                  <article
                    key={`${rc.bottleneck_id}-${idx}`}
                    className="p-5 space-y-2.5"
                  >
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className={severityBadgeClass(rc.severity)}>
                        {rc.severity}
                      </span>
                      <span className="optz-tag">
                        {getBottleneckLabel(rc.bottleneck_id)}
                      </span>
                      {rc.rule_ids.map((r) => (
                        <span key={r} className="optz-tag accent">
                          {getRuleLabel(r)}
                        </span>
                      ))}
                    </div>

                    <h3 className="text-[15.5px] font-medium tracking-[-0.015em] text-[var(--ink)]">
                      {stripInternalCodes(rc.title)}
                    </h3>

                    <p className="text-[13px] leading-[1.55] text-[var(--body)]">
                      {stripInternalCodes(rc.explanation)}
                    </p>

                    {Object.keys(rc.evidence_metrics).length > 0 && (
                      <div className="flex items-center gap-1.5 flex-wrap pt-0.5">
                        {Object.entries(rc.evidence_metrics).map(([k, v]) => (
                          <span key={k} className="optz-tag">
                            {k}: {String(v)}
                          </span>
                        ))}
                      </div>
                    )}

                    {rc.citations.length > 0 && (
                      <div className="flex items-center gap-2 flex-wrap pt-1">
                        {rc.citations.map((cite, cIdx) => (
                          <button
                            key={`${cite.doc_file}-${cite.section_anchor}-${cIdx}`}
                            type="button"
                            onClick={() => onSelectCitation(cite)}
                            data-testid="citation-chip"
                            className="mono text-[10.5px] px-2 py-1 rounded-[4px] border border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)] hover:opacity-90 inline-flex items-center gap-1 cursor-pointer"
                          >
                            <BookOpen className="w-3 h-3" />
                            <span>
                              {cite.doc_file}
                              {cite.section_anchor}
                            </span>
                          </button>
                        ))}
                      </div>
                    )}
                  </article>
                ))
              )}
            </div>
          </div>

          <div className="xl:col-span-6 space-y-4">
            {diagnosis.patch ? (
              <>
                <ConfigDiffViewer
                  title={`Spark 3.5 Optimization Config (${diagnosis.patch.patch_id})`}
                  shaclValidated={diagnosis.patch.shacl_validated}
                  changes={diagnosis.patch.config_changes}
                  sparkSubmitFlags={diagnosis.patch.spark_submit_flags}
                />

                {(diagnosis.patch.code_rewrites.length > 0 ||
                  diagnosis.patch.tradeoffs.length > 0) && (
                  <div className="optz-surface p-5 space-y-4">
                    {diagnosis.patch.code_rewrites.length > 0 && (
                      <div className="space-y-2">
                        <div className="optz-eyebrow">
                          <span className="optz-eyebrow-sq" />
                          <span>SQL / Code Notes</span>
                        </div>
                        <ul className="space-y-1.5 text-[13px] text-[var(--body)] list-disc pl-4">
                          {diagnosis.patch.code_rewrites.map((rw, idx) => (
                            <li key={idx}>{rw}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {diagnosis.patch.tradeoffs.length > 0 && (
                      <div className="space-y-2 pt-3 border-t border-[var(--hairline)]">
                        <div className="optz-eyebrow">
                          <span className="optz-eyebrow-sq warn" />
                          <span>Tradeoffs</span>
                        </div>
                        <div className="space-y-2">
                          {diagnosis.patch.tradeoffs.map((t, idx) => (
                            <div
                              key={idx}
                              className="p-3 rounded-[5px] border border-[var(--hairline)] bg-[var(--bg)] space-y-0.5"
                            >
                              <div className="mono text-[10px] uppercase text-[var(--warn)]">
                                {t.risk_level} &middot; {t.impacted_resource}
                              </div>
                              <p className="text-[12.5px] text-[var(--body)]">
                                {t.mitigation_note}
                              </p>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </>
            ) : detail?.run.variant === 'patched' &&
              appliedPatchChanges.length > 0 ? (
              <>
                <ConfigDiffViewer
                  title="Applied Spark 3.5 Optimization Config (vs Baseline)"
                  shaclValidated={Boolean(
                    comparisonDetail?.config_fix.shacl_validated ??
                    diagnosis.verified
                  )}
                  changes={[...appliedPatchChanges]}
                  sparkSubmitFlags={
                    comparisonDetail?.config_fix.spark_submit_flags ?? []
                  }
                />
                {comparisonDetail?.code_fix.has_code_changes && (
                  <div className="optz-surface p-5 space-y-2">
                    <div className="optz-eyebrow">
                      <span className="optz-eyebrow-sq" />
                      <span>
                        Applied Code Rewrite (
                        {comparisonDetail.code_fix.script_path})
                      </span>
                    </div>
                    <pre className="p-3 rounded-[5px] border border-[var(--hairline)] bg-[var(--bg)] mono text-[11px] leading-[1.55] text-[var(--body)] overflow-x-auto">
                      {comparisonDetail.code_fix.unified_diff}
                    </pre>
                  </div>
                )}
              </>
            ) : (
              <div className="optz-surface p-6 mono text-[12px] text-[var(--muted)]">
                Clean run — no additional optimization config needed.
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
