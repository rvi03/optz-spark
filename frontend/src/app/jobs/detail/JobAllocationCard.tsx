'use client';

import type { ReactElement } from 'react';

import {
  formatMemoryMb,
  type EnrichedRun,
  type SparkMemoryBreakdown,
} from '@/lib/analytics';
import { formatBytes } from '@/lib/format';
import type {
  ClusterInfoResponse,
  ExecutorWorkerMetricsRow,
  TelemetryReport,
} from '@/lib/types';

export type MemoryViewVariant = 'baseline' | 'patched';

export interface ActualAllocationSummary {
  allocatedExecMb: number;
  allocatedCores: number;
  peakMemBytes: number;
  memPct: number;
  consumedCores: number;
  cpuPct: number;
  diskSpillBytes: number;
  gcOverheadPct: number;
}

export function computeActualAllocationSummary(
  memoryBreakdown: SparkMemoryBreakdown,
  workerMetrics: readonly ExecutorWorkerMetricsRow[],
  actualTelemetry: TelemetryReport | null,
  activeRunForMemory: EnrichedRun | null
): ActualAllocationSummary {
  const allocatedExecMb = memoryBreakdown.executorMemoryMb;
  const allocatedCores = Math.max(
    actualTelemetry?.application.total_executor_cores ||
      memoryBreakdown.totalWorkerCores,
    1
  );
  const peakMemBytes = workerMetrics.reduce(
    (maxVal, w) => Math.max(maxVal, w.peak_execution_memory_bytes),
    0
  );
  const memPct =
    allocatedExecMb > 0
      ? Math.min(
          100,
          Math.round((peakMemBytes / (allocatedExecMb * 1024 * 1024)) * 100)
        )
      : 0;
  const consumedCores =
    workerMetrics.length > 0
      ? Number(
          workerMetrics
            .reduce((sum, w) => {
              if (w.consumed_cores !== null && w.consumed_cores !== undefined) {
                return sum + w.consumed_cores;
              }
              const denom = Math.max(w.active_duration_ms, 1);
              return sum + Math.min(w.total_cores, w.cpu_time_ms / denom);
            }, 0)
            .toFixed(2)
        )
      : actualTelemetry
        ? Number(
            Math.min(
              allocatedCores,
              (actualTelemetry.efficiency.busy_core_ms *
                (actualTelemetry.efficiency.cpu_efficiency_pct / 100)) /
                Math.max(actualTelemetry.application.duration_ms, 1)
            ).toFixed(2)
          )
        : 0;
  const cpuPct = Math.min(
    100,
    Math.round((consumedCores / allocatedCores) * 100)
  );
  return {
    allocatedExecMb,
    allocatedCores,
    peakMemBytes,
    memPct,
    consumedCores,
    cpuPct,
    diskSpillBytes:
      actualTelemetry?.efficiency.total_disk_spill_bytes ??
      activeRunForMemory?.disk_spill_bytes ??
      0,
    gcOverheadPct:
      actualTelemetry?.efficiency.gc_overhead_pct ??
      activeRunForMemory?.gc_overhead_pct ??
      0,
  };
}

interface JobAllocationCardProps {
  memVariant: MemoryViewVariant;
  onSelectVariant: (variant: MemoryViewVariant) => void;
  clusterInfo: ClusterInfoResponse | null;
  memoryBreakdown: SparkMemoryBreakdown;
  actualAllocationSummary: ActualAllocationSummary;
  workerMetrics: readonly ExecutorWorkerMetricsRow[];
  activeRunForMemory: EnrichedRun | null;
}

/**
 * Cluster capacity and actual vs allocated memory/CPU breakdown card for a job.
 */
export function JobAllocationCard({
  memVariant,
  onSelectVariant,
  clusterInfo,
  memoryBreakdown,
  actualAllocationSummary,
  workerMetrics,
  activeRunForMemory,
}: JobAllocationCardProps): ReactElement {
  return (
    <div
      className="xl:col-span-5 optz-surface p-4 2xl:p-5 flex flex-col justify-between gap-3.5"
      data-testid="job-memory-breakdown"
    >
      <div className="flex items-start justify-between gap-2 flex-wrap">
        <div>
          <div className="optz-eyebrow mb-1">
            <span className="optz-eyebrow-sq" />
            <span>Cluster Config &amp; Actual Usage</span>
          </div>
          <h2 className="text-[17px] font-normal tracking-[-0.018em] text-[var(--ink)]">
            Allocated vs Actual Consumption
          </h2>
        </div>

        <div
          className="inline-flex items-center p-0.5 rounded-[6px] border border-[var(--border)] bg-[var(--bg)]"
          role="group"
          aria-label="Run variant for consumption view"
        >
          {(['baseline', 'patched'] as const).map((variant) => {
            const active = memVariant === variant;
            return (
              <button
                key={variant}
                type="button"
                onClick={() => onSelectVariant(variant)}
                className={`mono text-[10px] uppercase tracking-[0.08em] px-2 py-1 rounded-[4px] transition-colors cursor-pointer ${
                  active
                    ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                    : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
                }`}
              >
                {variant === 'patched' ? 'optimized' : variant}
              </button>
            );
          })}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div className="rounded-[6px] border border-[var(--hairline)] bg-[var(--surface-2)] px-3.5 py-2.5">
          <div className="mono text-[9.5px] uppercase tracking-[0.11em] text-[var(--muted)]">
            Live Spark Cluster
          </div>
          <div className="mono text-[15px] font-medium text-[var(--ink)] mt-0.5">
            {clusterInfo
              ? `${clusterInfo.alive_workers} Worker${clusterInfo.alive_workers === 1 ? '' : 's'} · ${clusterInfo.total_cores} Cores`
              : `${memoryBreakdown.executorInstances} Workers · ${memoryBreakdown.totalWorkerCores} Cores`}
          </div>
          <div className="mono text-[10px] text-[var(--muted)] truncate">
            {clusterInfo
              ? `${formatMemoryMb(clusterInfo.total_memory_mb)} RAM · ${clusterInfo.status}`
              : 'spark://spark-master:7077'}
          </div>
        </div>

        <div className="rounded-[6px] border border-[var(--hairline)] bg-[var(--surface-2)] px-3.5 py-2.5">
          <div className="mono text-[9.5px] uppercase tracking-[0.11em] text-[var(--muted)]">
            Job Allocation
          </div>
          <div className="mono text-[15px] font-medium text-[var(--accent)] mt-0.5">
            {memoryBreakdown.executorInstances}&times;
            {formatMemoryMb(memoryBreakdown.executorMemoryMb)} &middot;{' '}
            {actualAllocationSummary.allocatedCores}c
          </div>
          <div className="mono text-[10px] text-[var(--muted)]">
            Driver {formatMemoryMb(memoryBreakdown.driverMemoryMb)} &middot;{' '}
            {memoryBreakdown.shufflePartitions} parts
          </div>
        </div>
      </div>

      <div className="space-y-3">
        <div className="space-y-1.5">
          <div className="flex items-center justify-between mono text-[10.5px]">
            <span className="text-[var(--muted)] uppercase tracking-[0.08em]">
              Memory (Peak vs Allocated)
            </span>
            <span className="text-[var(--ink)]">
              {actualAllocationSummary.peakMemBytes > 0
                ? formatBytes(actualAllocationSummary.peakMemBytes)
                : '--'}{' '}
              / {formatMemoryMb(actualAllocationSummary.allocatedExecMb)}
              {actualAllocationSummary.diskSpillBytes > 0 && (
                <span className="text-[var(--warn)] ml-1.5">
                  +{formatBytes(actualAllocationSummary.diskSpillBytes)} spill
                </span>
              )}
            </span>
          </div>
          <div className="h-[8px] w-full rounded-full bg-[var(--track)] overflow-hidden">
            <div
              className={`h-full rounded-full ${
                actualAllocationSummary.diskSpillBytes > 0
                  ? 'bg-[var(--warn)]'
                  : 'bg-[var(--accent)]'
              }`}
              style={{ width: `${actualAllocationSummary.memPct}%` }}
            />
          </div>
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center justify-between mono text-[10.5px]">
            <span className="text-[var(--muted)] uppercase tracking-[0.08em]">
              CPU (Consumed vs Allocated)
            </span>
            <span className="text-[var(--ink)]">
              {activeRunForMemory
                ? `${actualAllocationSummary.consumedCores.toFixed(2)}c / ${actualAllocationSummary.allocatedCores}c (${actualAllocationSummary.cpuPct}%)`
                : '--'}
              {actualAllocationSummary.gcOverheadPct > 0 && (
                <span className="text-[var(--muted)] ml-1.5">
                  GC {actualAllocationSummary.gcOverheadPct.toFixed(1)}%
                </span>
              )}
            </span>
          </div>
          <div className="h-[8px] w-full rounded-full bg-[var(--track)] overflow-hidden">
            <div
              className="h-full rounded-full bg-[var(--accent)]"
              style={{ width: `${actualAllocationSummary.cpuPct}%` }}
            />
          </div>
        </div>
      </div>

      {workerMetrics.length > 0 && (
        <div className="pt-2.5 border-t border-[var(--hairline)] space-y-1.5 mono text-[11px]">
          {workerMetrics.map((w) => (
            <div
              key={w.executor_id}
              className="flex items-center justify-between gap-2 text-[var(--body)]"
            >
              <span className="text-[var(--muted)]">
                Worker {w.executor_id} ({w.total_cores}c)
              </span>
              <span>
                Mem {formatBytes(w.peak_execution_memory_bytes)} /{' '}
                {formatMemoryMb(actualAllocationSummary.allocatedExecMb)}{' '}
                &middot; CPU {(w.consumed_cores ?? 0).toFixed(2)}c
              </span>
            </div>
          ))}
        </div>
      )}

      <div className="pt-2.5 border-t border-[var(--hairline)] flex items-center justify-between gap-2 flex-wrap mono text-[10.5px] text-[var(--muted)]">
        <span>Serializer: {memoryBreakdown.serializer}</span>
        <span>AQE: {memoryBreakdown.aqeEnabled}</span>
        {activeRunForMemory && <span>Run: {activeRunForMemory.run_id}</span>}
      </div>
    </div>
  );
}
