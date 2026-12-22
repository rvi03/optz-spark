import { describe, expect, it } from 'vitest';

import {
  buildJobRollups,
  computeAiFinOpsSummary,
  computeExecutiveSavings,
  computeFleetEfficiencyDelta,
  computeSparkMemoryBreakdown,
  enrichRuns,
  formatMemoryMb,
  getBottleneckLabel,
  getJobProblemTitle,
  getJobShortChartLabel,
  getRuleLabel,
  parseSparkMemoryMb,
  stripInternalCodes,
} from '@/lib/analytics';
import type { JobCatalogItem, RunSummaryItem } from '@/lib/types';

const SAMPLE_JOBS: JobCatalogItem[] = [
  {
    job_id: 'job-skew-issue',
    title: 'Data Skew Join',
    domain: 'E-commerce marketplace settlement',
    expected_rules: ['DR-01'],
    expected_bottlenecks: ['BN-01'],
    doc_anchors: ['docs/sql-performance-tuning.md#optimizing-skew-join'],
    baseline_configs: { 'spark.sql.adaptive.skewJoin.enabled': 'false' },
    patched_configs: { 'spark.sql.adaptive.skewJoin.enabled': 'true' },
  },
  {
    job_id: 'job-memory-spill',
    title: 'Memory & Disk Spill',
    domain: 'Retail banking transaction risk',
    expected_rules: ['DR-02', 'DR-08'],
    expected_bottlenecks: ['BN-02', 'BN-05'],
    doc_anchors: ['docs/tuning.md#memory-management-overview'],
    baseline_configs: {},
    patched_configs: {},
  },
];

const SAMPLE_RUNS: RunSummaryItem[] = [
  {
    run_id: 'run-skew-patched',
    job_id: 'job-skew-issue',
    variant: 'patched',
    status: 'READY',
    app_id: 'app-02',
    parent_run_id: 'run-skew-base',
    duration_ms: 10000,
    disk_spill_bytes: 0,
    finding_count: 0,
    verified: true,
    cost_usd: 0.0,
    total_tokens: 0,
    cpu_efficiency_pct: 82.0,
    gc_overhead_pct: 2.0,
    shuffle_write_bytes: 5_000_000,
    executor_cores: 2,
    created_at: '2026-12-22T12:10:00Z',
    stage_message: 'Completed',
    completed_at: '2026-12-22T12:10:10Z',
  },
  {
    run_id: 'run-skew-base',
    job_id: 'job-skew-issue',
    variant: 'baseline',
    status: 'READY',
    app_id: 'app-01',
    parent_run_id: null,
    duration_ms: 25000,
    disk_spill_bytes: 100_000_000,
    finding_count: 1,
    verified: true,
    cost_usd: 0.004,
    total_tokens: 4200,
    cpu_efficiency_pct: 42.0,
    gc_overhead_pct: 12.0,
    shuffle_write_bytes: 20_000_000,
    executor_cores: 2,
    created_at: '2026-12-22T12:00:00Z',
    stage_message: 'Completed',
    completed_at: '2026-12-22T12:00:25Z',
  },
  {
    run_id: 'run-spill-base',
    job_id: 'job-memory-spill',
    variant: 'baseline',
    status: 'READY',
    app_id: 'app-03',
    parent_run_id: null,
    duration_ms: 18000,
    disk_spill_bytes: 200_000_000,
    finding_count: 2,
    verified: true,
    cost_usd: 0.006,
    total_tokens: 5800,
    cpu_efficiency_pct: 38.0,
    gc_overhead_pct: 16.0,
    shuffle_write_bytes: 40_000_000,
    executor_cores: 2,
    created_at: '2026-12-22T12:05:00Z',
    stage_message: 'Completed',
    completed_at: '2026-12-22T12:05:18Z',
  },
];

describe('analytics helpers', () => {
  it('resolves labels, chart titles, and strips internal codes cleanly', () => {
    expect(getJobProblemTitle('job-skew-issue', SAMPLE_JOBS)).toBe(
      'Data Skew Join'
    );
    expect(getJobProblemTitle('custom_etl_job')).toBe('Custom Etl Job');
    expect(getJobShortChartLabel('job-skew-issue', 'Data Skew Join')).toBe(
      'Data\nSkew'
    );
    expect(getBottleneckLabel('bn-01')).toBe('Data Skew & Stragglers');
    expect(getRuleLabel('dr-12')).toBe('Unvectorized Python UDF');
    expect(
      stripInternalCodes('Detected skew (BN-01 / DR-01) in stage 2.')
    ).toBe('Detected skew in stage 2.');
  });

  it('enriches patched runs, builds job rollups, and computes savings & ROI', () => {
    const enriched = enrichRuns(SAMPLE_RUNS);
    const patched = enriched.find((r) => r.run_id === 'run-skew-patched');
    expect(patched?.computedSpeedupRatio).toBe(2.5);
    expect(patched?.computedTimeSavedMs).toBe(15000);
    expect(patched?.computedSpillSavedBytes).toBe(100_000_000);

    const rollups = buildJobRollups(SAMPLE_JOBS, enriched);
    expect(rollups[0]?.state).toBe('optimized');
    expect(rollups[1]?.state).toBe('needs_patch');

    const measured = computeExecutiveSavings(
      undefined,
      rollups,
      enriched,
      'measured'
    );
    expect(measured.wallTimeSavedMs).toBe(15000);
    expect(measured.spillSavedBytes).toBe(100_000_000);
    expect(measured.avgSpeedupRatio).toBe(2.5);
    expect(measured.optimizedJobsCount).toBe(1);
    expect(measured.needsPatchJobsCount).toBe(1);

    const annual = computeExecutiveSavings(
      undefined,
      rollups,
      enriched,
      'annual_prod'
    );
    expect(annual.computeHoursSaved).toBeGreaterThan(
      measured.computeHoursSaved
    );
    expect(annual.costSavedUsd).toBeGreaterThan(measured.costSavedUsd);

    const fleet = computeFleetEfficiencyDelta(rollups);
    expect(fleet.pairedJobsCount).toBe(1);
    expect(fleet.cpuEfficiency.deltaPts).toBe(40.0);
    expect(fleet.gcOverhead.deltaPts).toBe(-10.0);
    expect(fleet.diskSpillBytes.changePct).toBe(100);

    const finops = computeAiFinOpsSummary(annual, enriched);
    expect(finops.fasterPatchedCount).toBe(1);
    expect(finops.avgTokensPerRun).toBe(5000);
    expect(finops.roiMultiple).not.toBeNull();
  });

  it('parses Spark memory configs and computes unified memory breakdown', () => {
    expect(parseSparkMemoryMb('2g', 512)).toBe(2048);
    expect(parseSparkMemoryMb('768m', 512)).toBe(768);
    expect(parseSparkMemoryMb('invalid', 512)).toBe(512);
    expect(formatMemoryMb(1536)).toBe('1.5 GB');
    expect(formatMemoryMb(512)).toBe('512 MB');

    const mem = computeSparkMemoryBreakdown({
      'spark.driver.memory': '1g',
      'spark.executor.memory': '2g',
      'spark.executor.instances': '4',
      'spark.executor.cores': '2',
      'spark.memory.fraction': '0.6',
      'spark.memory.storageFraction': '0.25',
      'spark.serializer': 'org.apache.spark.serializer.KryoSerializer',
    });
    expect(mem.totalWorkerMemoryMb).toBe(8192);
    expect(mem.totalWorkerCores).toBe(8);
    expect(mem.reservedMemoryMb).toBe(300);
    expect(mem.serializer).toBe('Kryo');
    expect(
      mem.executionPct + mem.storagePct + mem.userPct + mem.reservedPct
    ).toBe(100);
  });
});
