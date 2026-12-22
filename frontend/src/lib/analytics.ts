/**
 * Shared client-side aggregation and savings projection helpers for Home and Jobs.
 */

import type {
  JobCatalogItem,
  RunSummaryItem,
  RunsDashboardResponse,
} from './types';

export type SavingsBasis = 'measured' | 'monthly_prod' | 'annual_prod';

/** Standard cloud Spark compute rate (USD per vCPU-hour, EMR/Databricks baseline). */
export const CLOUD_VCPU_HOUR_USD = 0.085;

/** Reference production cluster executor cores for schedule projections. */
export const PROD_CLUSTER_CORES = 16;

const BOTTLENECK_LABELS: Record<string, string> = {
  'BN-01': 'Data Skew & Stragglers',
  'BN-02': 'Memory & Disk Spill',
  'BN-03': 'Shuffle Partition Bloat',
  'BN-04': 'Missed Broadcast Join',
  'BN-05': 'JVM GC Overhead',
  'BN-06': 'Small Files Scan',
  'BN-07': 'Serialization Bottleneck',
  'BN-08': 'Dynamic Allocation Lag',
  'BN-09': 'Unvectorized Python UDF',
  'BN-10': 'Cache Storage Pressure',
};

const RULE_LABELS: Record<string, string> = {
  'DR-01': 'Task Duration Skew',
  'DR-02': 'Execution Disk Spill',
  'DR-03': 'Excessive Shuffle Partitions',
  'DR-04': 'Shuffle Write Bloat',
  'DR-05': 'Stage Task Failure',
  'DR-06': 'Missed Broadcast Join',
  'DR-07': 'Sort-Merge Join Overhead',
  'DR-08': 'High JVM GC Overhead',
  'DR-09': 'Memory Eviction Pressure',
  'DR-10': 'Small Input Files Scan',
  'DR-11': 'Post-Shuffle Partition Bloat',
  'DR-12': 'Unvectorized Python UDF',
  'DR-13': 'Excessive Cache Storage',
  'DR-14': 'Java Serialization Overhead',
};

const SHORT_JOB_CHART_LABELS: Record<string, string> = {
  'job-skew-issue': 'Data\nSkew',
  'job-memory-spill': 'Disk\nSpill',
  'job-missed-broadcast': 'Broadcast\nJoin',
  'job-small-files': 'Small\nFiles',
  'job-python-udf': 'Python\nUDF',
  'job-cache-pressure': 'Cache\nPressure',
};

const PROBLEM_TITLE_FALLBACKS: Record<string, string> = {
  'job-skew-issue': 'Data Skew Join',
  'job-memory-spill': 'Memory & Disk Spill',
  'job-missed-broadcast': 'Missed Broadcast Join',
  'job-small-files': 'Small Files & Partition Bloat',
  'job-python-udf': 'Slow Python UDF',
  'job-cache-pressure': 'Cache Pressure & Shuffle',
};

/**
 * Resolve the problem-focused display title matching Home for any Spark job ID.
 */
export function getJobProblemTitle(
  jobId: string,
  catalog?: readonly JobCatalogItem[]
): string {
  const fromCatalog = catalog?.find((item) => item.job_id === jobId)?.title;
  if (fromCatalog) {
    return fromCatalog;
  }
  const fallback = PROBLEM_TITLE_FALLBACKS[jobId];
  if (fallback) {
    return fallback;
  }
  return jobId
    .split('_')
    .filter((part) => part.length > 0)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

/**
 * Resolve a compact two-line chart axis label for a Spark job.
 */
export function getJobShortChartLabel(jobId: string, title: string): string {
  const mapped = SHORT_JOB_CHART_LABELS[jobId];
  if (mapped) {
    return mapped;
  }
  const words = title
    .replace(/&/g, '')
    .split(/\s+/)
    .filter((w) => w.length > 0);
  if (words.length <= 1) {
    return (words[0] ?? jobId).slice(0, 12);
  }
  const first = (words[0] ?? '').slice(0, 11);
  const second = (words[1] ?? '').slice(0, 11);
  return `${first}\n${second}`;
}

/**
 * Resolve a human-readable label for a Spark bottleneck code.
 */
export function getBottleneckLabel(bottleneckId: string): string {
  return BOTTLENECK_LABELS[bottleneckId.toUpperCase()] ?? bottleneckId;
}

/**
 * Resolve a human-readable label for a Spark detection rule code.
 */
export function getRuleLabel(ruleId: string): string {
  return RULE_LABELS[ruleId.toUpperCase()] ?? ruleId;
}

/**
 * Strip internal bottleneck/rule codes (BN-xx, DR-xx, RN-xx) from UI text.
 */
export function stripInternalCodes(text: string): string {
  return text
    .replace(
      /\s*[\[(]\s*(?:(?:BN|DR|RN)[-_]?\d{1,3}(?:\s*[/,;]\s*)?)+\s*[\])]/gi,
      ''
    )
    .replace(/\b(?:BN|DR|RN)[-_]?\d{1,3}\b/gi, '')
    .replace(/[ \t]{2,}/g, ' ')
    .replace(/ +([,.;:!?])/g, '$1')
    .trim();
}

export interface EnrichedRun extends RunSummaryItem {
  computedSpeedupRatio: number | null;
  computedTimeSavedMs: number;
  computedSpillSavedBytes: number;
  pairedBaselineId: string | null;
}

export type JobOptimizationState =
  'optimized' | 'needs_patch' | 'running' | 'idle';

export interface JobRollup {
  job: JobCatalogItem;
  runs: EnrichedRun[];
  latestRun: EnrichedRun | null;
  latestBaseline: EnrichedRun | null;
  latestPatched: EnrichedRun | null;
  state: JobOptimizationState;
  speedupRatio: number | null;
  timeSavedMs: number;
  spillSavedBytes: number;
  latestDurationMs: number;
  latestDiskSpillBytes: number;
  totalLlmCostUsd: number;
}

export interface ExecutiveSavingsSummary {
  basis: SavingsBasis;
  basisDescription: string;
  computeHoursSaved: number;
  costSavedUsd: number;
  wallTimeSavedMs: number;
  spillSavedBytes: number;
  avgSpeedupRatio: number;
  optimizedJobsCount: number;
  needsPatchJobsCount: number;
  totalJobsCount: number;
  totalRuns: number;
  readyRuns: number;
  verifiedRatePct: number;
  llmSpendUsd: number;
  verifiedPairsCount: number;
  bottleneckCounts: { id: string; label: string; count: number }[];
}

/**
 * Enrich raw run rows with baseline-to-patched speedup and time/spill deltas.
 */
export function enrichRuns(runs: readonly RunSummaryItem[]): EnrichedRun[] {
  const byId = new Map<string, RunSummaryItem>();
  const latestBaselineByJob = new Map<string, RunSummaryItem>();

  for (const run of runs) {
    byId.set(run.run_id, run);
    if (
      run.variant === 'baseline' &&
      run.status === 'READY' &&
      !latestBaselineByJob.has(run.job_id)
    ) {
      latestBaselineByJob.set(run.job_id, run);
    }
  }

  return runs.map((run) => {
    if (run.variant !== 'patched' || run.status !== 'READY') {
      return {
        ...run,
        computedSpeedupRatio: run.speedup_ratio ?? null,
        computedTimeSavedMs: run.time_saved_ms ?? 0,
        computedSpillSavedBytes: 0,
        pairedBaselineId: run.parent_run_id,
      };
    }

    const parent =
      (run.parent_run_id ? byId.get(run.parent_run_id) : undefined) ??
      latestBaselineByJob.get(run.job_id) ??
      null;

    if (!parent || parent.duration_ms <= 0 || run.duration_ms <= 0) {
      return {
        ...run,
        computedSpeedupRatio: run.speedup_ratio ?? null,
        computedTimeSavedMs: run.time_saved_ms ?? 0,
        computedSpillSavedBytes: 0,
        pairedBaselineId: parent?.run_id ?? run.parent_run_id,
      };
    }

    const speedup =
      run.speedup_ratio ??
      Number((parent.duration_ms / run.duration_ms).toFixed(2));
    const timeSaved =
      run.time_saved_ms !== undefined && run.time_saved_ms !== 0
        ? run.time_saved_ms
        : Math.max(0, parent.duration_ms - run.duration_ms);
    const spillSaved = Math.max(
      0,
      parent.disk_spill_bytes - run.disk_spill_bytes
    );

    return {
      ...run,
      computedSpeedupRatio: speedup,
      computedTimeSavedMs: timeSaved,
      computedSpillSavedBytes: spillSaved,
      pairedBaselineId: parent.run_id,
    };
  });
}

/**
 * Group enriched runs underneath each Spark 3.5 job catalog entry.
 */
export function buildJobRollups(
  jobs: readonly JobCatalogItem[],
  runs: readonly EnrichedRun[]
): JobRollup[] {
  const runsByJob = new Map<string, EnrichedRun[]>();
  for (const run of runs) {
    const existing = runsByJob.get(run.job_id);
    if (existing) {
      existing.push(run);
    } else {
      runsByJob.set(run.job_id, [run]);
    }
  }

  return jobs.map((job) => {
    const jobRuns = runsByJob.get(job.job_id) ?? [];
    const latestRun = jobRuns[0] ?? null;
    const latestBaseline =
      jobRuns.find((r) => r.variant === 'baseline' && r.status === 'READY') ??
      null;
    const latestPatched =
      jobRuns.find((r) => r.variant === 'patched' && r.status === 'READY') ??
      null;
    const hasInFlight = jobRuns.some(
      (r) =>
        r.status === 'QUEUED' ||
        r.status === 'SPARK_RUNNING' ||
        r.status === 'LOGS_PARSED' ||
        r.status === 'AGENTS_DIAGNOSING'
    );

    let state: JobOptimizationState = 'idle';
    if (hasInFlight) {
      state = 'running';
    } else if (latestPatched) {
      state = 'optimized';
    } else if (latestBaseline) {
      state = 'needs_patch';
    }

    let speedupRatio = latestPatched?.computedSpeedupRatio ?? null;
    let timeSavedMs = latestPatched?.computedTimeSavedMs ?? 0;
    let spillSavedBytes = latestPatched?.computedSpillSavedBytes ?? 0;

    if (
      latestPatched &&
      latestBaseline &&
      latestBaseline.duration_ms > 0 &&
      latestPatched.duration_ms > 0
    ) {
      speedupRatio =
        speedupRatio ??
        Number(
          (latestBaseline.duration_ms / latestPatched.duration_ms).toFixed(2)
        );
      if (timeSavedMs <= 0) {
        timeSavedMs = Math.max(
          0,
          latestBaseline.duration_ms - latestPatched.duration_ms
        );
      }
      if (spillSavedBytes <= 0) {
        spillSavedBytes = Math.max(
          0,
          latestBaseline.disk_spill_bytes - latestPatched.disk_spill_bytes
        );
      }
    }

    const totalLlmCostUsd = jobRuns.reduce((sum, r) => sum + r.cost_usd, 0);

    return {
      job,
      runs: jobRuns,
      latestRun,
      latestBaseline,
      latestPatched,
      state,
      speedupRatio,
      timeSavedMs,
      spillSavedBytes,
      latestDurationMs: latestRun?.duration_ms ?? 0,
      latestDiskSpillBytes: latestRun?.disk_spill_bytes ?? 0,
      totalLlmCostUsd,
    };
  });
}

/**
 * Compute executive savings KPIs from live runs across the selected projection window.
 */
export function computeExecutiveSavings(
  dashboard: RunsDashboardResponse | undefined,
  rollups: readonly JobRollup[],
  runs: readonly EnrichedRun[],
  basis: SavingsBasis
): ExecutiveSavingsSummary {
  const verifiedPatchedRuns = runs.filter(
    (r) =>
      r.variant === 'patched' &&
      r.status === 'READY' &&
      r.computedTimeSavedMs > 0
  );

  // Per-job verified delta avoids inflating projections when the same job is re-run repeatedly.
  const optimizedRollups = rollups.filter((r) => r.state === 'optimized');
  const needsPatchRollups = rollups.filter((r) => r.state === 'needs_patch');

  const measuredWallMs =
    dashboard?.total_time_saved_ms !== undefined &&
    dashboard.total_time_saved_ms > 0
      ? dashboard.total_time_saved_ms
      : verifiedPatchedRuns.reduce((acc, r) => acc + r.computedTimeSavedMs, 0);

  const measuredSpillBytes =
    dashboard?.total_spill_saved_bytes !== undefined &&
    dashboard.total_spill_saved_bytes > 0
      ? dashboard.total_spill_saved_bytes
      : verifiedPatchedRuns.reduce(
          (acc, r) => acc + r.computedSpillSavedBytes,
          0
        );

  const measuredCoreHours =
    dashboard?.total_core_hours_saved !== undefined &&
    dashboard.total_core_hours_saved > 0
      ? dashboard.total_core_hours_saved
      : verifiedPatchedRuns.reduce((acc, r) => {
          const cores = Math.max(r.executor_cores ?? 2, 2);
          return acc + (r.computedTimeSavedMs / 3_600_000) * cores;
        }, 0);

  // Sum latest measured runtime saved per unique optimized job for fleet schedules.
  const perCycleWallMs = optimizedRollups.reduce(
    (acc, r) => acc + Math.max(0, r.timeSavedMs),
    0
  );
  const perCycleSpillBytes = optimizedRollups.reduce(
    (acc, r) => acc + Math.max(0, r.spillSavedBytes),
    0
  );

  let computeHoursSaved = measuredCoreHours;
  let wallTimeSavedMs = measuredWallMs;
  let spillSavedBytes = measuredSpillBytes;
  let basisDescription = `Measured across ${verifiedPatchedRuns.length} verified patched run${verifiedPatchedRuns.length === 1 ? '' : 's'}`;

  if (basis === 'monthly_prod') {
    const runsPerMonth = 30;
    // Scale local demo workload wall-time delta to a 16-vCPU hourly-scale daily ETL job (60x data factor).
    const prodTimeScale = 60;
    wallTimeSavedMs = perCycleWallMs * runsPerMonth * prodTimeScale;
    computeHoursSaved = (wallTimeSavedMs / 3_600_000) * PROD_CLUSTER_CORES;
    spillSavedBytes = perCycleSpillBytes * runsPerMonth;
    basisDescription = `30-day prod projection (${PROD_CLUSTER_CORES} vCPU daily ETL @ $${CLOUD_VCPU_HOUR_USD}/vCPU-hr)`;
  } else if (basis === 'annual_prod') {
    const runsPerYear = 365;
    const prodTimeScale = 60;
    wallTimeSavedMs = perCycleWallMs * runsPerYear * prodTimeScale;
    computeHoursSaved = (wallTimeSavedMs / 3_600_000) * PROD_CLUSTER_CORES;
    spillSavedBytes = perCycleSpillBytes * runsPerYear;
    basisDescription = `365-day prod projection (${PROD_CLUSTER_CORES} vCPU daily ETL @ $${CLOUD_VCPU_HOUR_USD}/vCPU-hr)`;
  }

  const costSavedUsd =
    basis === 'measured' &&
    dashboard?.estimated_compute_cost_saved_usd !== undefined &&
    dashboard.estimated_compute_cost_saved_usd > 0
      ? dashboard.estimated_compute_cost_saved_usd
      : computeHoursSaved * CLOUD_VCPU_HOUR_USD;

  const bottleneckMap = new Map<string, number>();
  if (
    dashboard?.active_bottleneck_counts &&
    Object.keys(dashboard.active_bottleneck_counts).length > 0
  ) {
    for (const [bnId, count] of Object.entries(
      dashboard.active_bottleneck_counts
    )) {
      bottleneckMap.set(bnId, count);
    }
  } else {
    for (const rollup of rollups) {
      if (rollup.latestBaseline && rollup.state !== 'optimized') {
        for (const bnId of rollup.job.expected_bottlenecks) {
          bottleneckMap.set(bnId, (bottleneckMap.get(bnId) ?? 0) + 1);
        }
      }
    }
  }

  const bottleneckCounts = Array.from(bottleneckMap.entries())
    .map(([id, count]) => ({ id, label: getBottleneckLabel(id), count }))
    .sort((a, b) => b.count - a.count);

  const speedups = optimizedRollups
    .map((r) => r.speedupRatio)
    .filter((v): v is number => v !== null && v > 0);
  const avgSpeedupRatio =
    dashboard && dashboard.avg_speedup_ratio > 1
      ? dashboard.avg_speedup_ratio
      : speedups.length > 0
        ? Number(
            (speedups.reduce((a, b) => a + b, 0) / speedups.length).toFixed(2)
          )
        : 1.0;

  return {
    basis,
    basisDescription,
    computeHoursSaved,
    costSavedUsd,
    wallTimeSavedMs,
    spillSavedBytes,
    avgSpeedupRatio,
    optimizedJobsCount: optimizedRollups.length,
    needsPatchJobsCount: needsPatchRollups.length,
    totalJobsCount: rollups.length,
    totalRuns: dashboard?.total_runs ?? runs.length,
    readyRuns:
      dashboard?.ready_runs ?? runs.filter((r) => r.status === 'READY').length,
    verifiedRatePct: dashboard?.verified_rate_pct ?? 100,
    llmSpendUsd:
      dashboard?.total_cost_usd ?? runs.reduce((a, r) => a + r.cost_usd, 0),
    verifiedPairsCount: verifiedPatchedRuns.length,
    bottleneckCounts,
  };
}

export interface FleetMetricDelta {
  baseline: number | null;
  patched: number | null;
  changePct: number | null;
  deltaPts: number | null;
}

export interface FleetEfficiencyDelta {
  pairedJobsCount: number;
  baselineJobsCount: number;
  cpuEfficiency: FleetMetricDelta;
  gcOverhead: FleetMetricDelta;
  shuffleWriteBytes: FleetMetricDelta;
  diskSpillBytes: FleetMetricDelta;
}

export interface AiFinOpsSummary {
  roiMultiple: number | null;
  costSavedUsd: number;
  llmSpendUsd: number;
  avgCostPerDiagnosisUsd: number;
  avgTokensPerRun: number;
  verifiedRunsCount: number;
  readyRunsCount: number;
  verifiedRatePct: number;
  fasterPatchedCount: number;
  totalPatchedCount: number;
}

function averageDefined(
  values: readonly (number | null | undefined)[]
): number | null {
  const valid = values.filter(
    (v): v is number => typeof v === 'number' && !Number.isNaN(v)
  );
  if (valid.length === 0) {
    return null;
  }
  return Number(
    (valid.reduce((acc, v) => acc + v, 0) / valid.length).toFixed(1)
  );
}

function computeReductionPct(
  baseline: number | null,
  patched: number | null
): number | null {
  if (baseline === null || patched === null || baseline <= 0) {
    return null;
  }
  return Math.round(((baseline - patched) / baseline) * 100);
}

/**
 * Compute fleet-wide Baseline vs Patched cluster resource efficiency metrics.
 */
export function computeFleetEfficiencyDelta(
  rollups: readonly JobRollup[]
): FleetEfficiencyDelta {
  const paired = rollups.filter(
    (
      r
    ): r is JobRollup & {
      latestBaseline: EnrichedRun;
      latestPatched: EnrichedRun;
    } => r.latestBaseline !== null && r.latestPatched !== null
  );
  const withBaseline = rollups.filter(
    (r): r is JobRollup & { latestBaseline: EnrichedRun } =>
      r.latestBaseline !== null
  );

  const sample = paired.length > 0 ? paired : withBaseline;
  const baselineRuns = sample.map((r) => r.latestBaseline);
  const patchedRuns = paired.map((r) => r.latestPatched);

  const baseCpu = averageDefined(baselineRuns.map((r) => r.cpu_efficiency_pct));
  const patchCpu =
    patchedRuns.length > 0
      ? averageDefined(patchedRuns.map((r) => r.cpu_efficiency_pct))
      : null;

  const baseGc = averageDefined(baselineRuns.map((r) => r.gc_overhead_pct));
  const patchGc =
    patchedRuns.length > 0
      ? averageDefined(patchedRuns.map((r) => r.gc_overhead_pct))
      : null;

  const baseShuffle =
    baselineRuns.length > 0
      ? baselineRuns.reduce((sum, r) => sum + (r.shuffle_write_bytes ?? 0), 0)
      : null;
  const patchShuffle =
    patchedRuns.length > 0
      ? patchedRuns.reduce((sum, r) => sum + (r.shuffle_write_bytes ?? 0), 0)
      : null;

  const baseSpill =
    baselineRuns.length > 0
      ? baselineRuns.reduce((sum, r) => sum + r.disk_spill_bytes, 0)
      : null;
  const patchSpill =
    patchedRuns.length > 0
      ? patchedRuns.reduce((sum, r) => sum + r.disk_spill_bytes, 0)
      : null;

  return {
    pairedJobsCount: paired.length,
    baselineJobsCount: withBaseline.length,
    cpuEfficiency: {
      baseline: baseCpu,
      patched: patchCpu,
      changePct: null,
      deltaPts:
        baseCpu !== null && patchCpu !== null
          ? Number((patchCpu - baseCpu).toFixed(1))
          : null,
    },
    gcOverhead: {
      baseline: baseGc,
      patched: patchGc,
      changePct: computeReductionPct(baseGc, patchGc),
      deltaPts:
        baseGc !== null && patchGc !== null
          ? Number((patchGc - baseGc).toFixed(1))
          : null,
    },
    shuffleWriteBytes: {
      baseline: baseShuffle,
      patched: patchShuffle,
      changePct: computeReductionPct(baseShuffle, patchShuffle),
      deltaPts: null,
    },
    diskSpillBytes: {
      baseline: baseSpill,
      patched: patchSpill,
      changePct: computeReductionPct(baseSpill, patchSpill),
      deltaPts: null,
    },
  };
}

/**
 * Compute AI optimization ROI, token spend, and SHACL safety metrics.
 */
export function computeAiFinOpsSummary(
  summary: ExecutiveSavingsSummary,
  runs: readonly EnrichedRun[]
): AiFinOpsSummary {
  const readyRuns = runs.filter((r) => r.status === 'READY');
  const verifiedRunsCount = readyRuns.filter((r) => r.verified).length;
  const diagnosedRuns = readyRuns.filter(
    (r) => r.cost_usd > 0 || r.total_tokens > 0
  );
  const spendBase = diagnosedRuns.length > 0 ? diagnosedRuns : readyRuns;

  const totalCost = spendBase.reduce((sum, r) => sum + r.cost_usd, 0);
  const totalTokens = spendBase.reduce((sum, r) => sum + r.total_tokens, 0);
  const avgCostPerDiagnosisUsd =
    spendBase.length > 0 ? totalCost / spendBase.length : 0;
  const avgTokensPerRun =
    spendBase.length > 0 ? Math.round(totalTokens / spendBase.length) : 0;

  const patchedReady = readyRuns.filter((r) => r.variant === 'patched');
  const fasterPatchedCount = patchedReady.filter(
    (r) => r.computedSpeedupRatio !== null && r.computedSpeedupRatio > 1
  ).length;

  const roiMultiple =
    summary.llmSpendUsd > 0 && summary.costSavedUsd > 0
      ? Number((summary.costSavedUsd / summary.llmSpendUsd).toFixed(1))
      : null;

  return {
    roiMultiple,
    costSavedUsd: summary.costSavedUsd,
    llmSpendUsd: summary.llmSpendUsd,
    avgCostPerDiagnosisUsd,
    avgTokensPerRun,
    verifiedRunsCount,
    readyRunsCount: readyRuns.length,
    verifiedRatePct: summary.verifiedRatePct,
    fasterPatchedCount,
    totalPatchedCount: patchedReady.length,
  };
}

export interface SparkMemoryBreakdown {
  driverMemoryMb: number;
  executorMemoryMb: number;
  executorInstances: number;
  executorCores: number;
  totalWorkerMemoryMb: number;
  totalWorkerCores: number;
  memoryFraction: number;
  storageFraction: number;
  reservedMemoryMb: number;
  usableMemoryMb: number;
  executionMemoryMb: number;
  storageMemoryMb: number;
  userMemoryMb: number;
  executionPct: number;
  storagePct: number;
  userPct: number;
  reservedPct: number;
  shufflePartitions: string;
  serializer: string;
  aqeEnabled: string;
}

/**
 * Parse a Spark JVM memory string (e.g. "768m", "2g", "512MB") into megabytes.
 */
export function parseSparkMemoryMb(
  raw: string | undefined,
  fallbackMb: number
): number {
  if (!raw) {
    return fallbackMb;
  }
  const match = raw
    .trim()
    .toLowerCase()
    .match(/^(\d+(?:\.\d+)?)\s*([kmgt]?b?)?$/);
  if (!match) {
    return fallbackMb;
  }
  const num = Number(match[1]);
  if (Number.isNaN(num) || num <= 0) {
    return fallbackMb;
  }
  const unit = (match[2] ?? 'm').replace(/b$/, '');
  if (unit === 'g') {
    return Math.round(num * 1024);
  }
  if (unit === 't') {
    return Math.round(num * 1024 * 1024);
  }
  if (unit === 'k') {
    return Math.max(1, Math.round(num / 1024));
  }
  return Math.round(num);
}

/**
 * Format megabytes into a crisp Spark memory label (e.g. "512 MB", "1.5 GB").
 */
export function formatMemoryMb(mb: number): string {
  if (mb >= 1024) {
    const gb = mb / 1024;
    return `${gb % 1 === 0 ? gb.toFixed(0) : gb.toFixed(1)} GB`;
  }
  return `${Math.round(mb)} MB`;
}

/**
 * Compute Spark 3.5 Unified Memory breakdown (Driver, Worker, Execution,
 * Storage, User, and Reserved memory) from merged Spark config key-values.
 */
export function computeSparkMemoryBreakdown(
  configs: Record<string, string>
): SparkMemoryBreakdown {
  const driverMemoryMb = parseSparkMemoryMb(
    configs['spark.driver.memory'],
    512
  );
  const executorMemoryMb = parseSparkMemoryMb(
    configs['spark.executor.memory'],
    768
  );
  const rawInstances = Number(configs['spark.executor.instances']);
  const executorInstances =
    Number.isFinite(rawInstances) && rawInstances > 0
      ? Math.round(rawInstances)
      : 2;
  const rawCores = Number(configs['spark.executor.cores']);
  const executorCores =
    Number.isFinite(rawCores) && rawCores > 0 ? Math.round(rawCores) : 1;

  const rawMemFrac = Number(configs['spark.memory.fraction']);
  const memoryFraction =
    Number.isFinite(rawMemFrac) && rawMemFrac > 0 && rawMemFrac < 1
      ? rawMemFrac
      : 0.6;
  const rawStorFrac = Number(configs['spark.memory.storageFraction']);
  const storageFraction =
    Number.isFinite(rawStorFrac) && rawStorFrac >= 0 && rawStorFrac <= 1
      ? rawStorFrac
      : 0.5;

  // Spark reserves 300 MB of heap overhead on executors >= 450 MB.
  const reservedMemoryMb =
    executorMemoryMb >= 450 ? 300 : Math.round(executorMemoryMb * 0.25);
  const usableMemoryMb = Math.max(0, executorMemoryMb - reservedMemoryMb);
  const unifiedPoolMb = Math.round(usableMemoryMb * memoryFraction);
  const storageMemoryMb = Math.round(unifiedPoolMb * storageFraction);
  const executionMemoryMb = Math.max(0, unifiedPoolMb - storageMemoryMb);
  const userMemoryMb = Math.max(0, usableMemoryMb - unifiedPoolMb);

  const denom = Math.max(1, executorMemoryMb);
  const executionPct = Math.round((executionMemoryMb / denom) * 100);
  const storagePct = Math.round((storageMemoryMb / denom) * 100);
  const userPct = Math.round((userMemoryMb / denom) * 100);
  const reservedPct = Math.max(0, 100 - executionPct - storagePct - userPct);

  const rawSerializer = configs['spark.serializer'] ?? '';
  const serializer = rawSerializer.includes('Kryo')
    ? 'Kryo'
    : rawSerializer.includes('Java')
      ? 'Java'
      : 'Java (default)';

  return {
    driverMemoryMb,
    executorMemoryMb,
    executorInstances,
    executorCores,
    totalWorkerMemoryMb: executorInstances * executorMemoryMb,
    totalWorkerCores: executorInstances * executorCores,
    memoryFraction,
    storageFraction,
    reservedMemoryMb,
    usableMemoryMb,
    executionMemoryMb,
    storageMemoryMb,
    userMemoryMb,
    executionPct,
    storagePct,
    userPct,
    reservedPct,
    shufflePartitions: configs['spark.sql.shuffle.partitions'] ?? '200',
    serializer,
    aqeEnabled: configs['spark.sql.adaptive.enabled'] ?? 'true',
  };
}
