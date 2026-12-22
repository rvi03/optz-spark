import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

vi.mock('@/components/charts/RunComparisonChart', () => ({
  RunComparisonChart: () => <div data-testid="mock-comparison-chart" />,
}));

import { RunComparisonPanel } from '@/components/RunComparisonPanel';
import type { RunComparisonResponse, RunSummaryItem } from '@/lib/types';

function makeRunSummary(
  runId: string,
  variant: 'baseline' | 'patched',
  durationMs: number
): RunSummaryItem {
  return {
    run_id: runId,
    job_id: 'job-skew-issue',
    variant,
    status: 'READY',
    app_id: `app-${runId}`,
    parent_run_id: variant === 'patched' ? 'run-base-1' : null,
    duration_ms: durationMs,
    disk_spill_bytes: variant === 'patched' ? 0 : 67108864,
    finding_count: variant === 'patched' ? 0 : 1,
    verified: true,
    cost_usd: 0.0,
    total_tokens: 0,
    created_at: '2026-12-22T12:00:00Z',
    stage_message: 'Completed',
    completed_at: '2026-12-22T12:00:10Z',
  };
}

const SAMPLE_COMPARISON: RunComparisonResponse = {
  run_id: 'run-patch-1',
  job_id: 'job-skew-issue',
  job_title: 'Data Skew Join',
  domain: 'E-commerce marketplace settlement',
  pair_status: 'direct_pair',
  fix_scope: 'config_and_code',
  baseline_run: makeRunSummary('run-base-1', 'baseline', 25000),
  patched_run: makeRunSummary('run-patch-1', 'patched', 10000),
  comparison: {
    baseline_run_id: 'run-base-1',
    patched_run_id: 'run-patch-1',
    baseline_duration_ms: 25000,
    patched_duration_ms: 10000,
    speedup_ratio: 2.5,
    time_saved_ms: 15000,
    time_saved_pct: 60.0,
    baseline_disk_spill_bytes: 67108864,
    patched_disk_spill_bytes: 0,
    spill_reduction_pct: 100.0,
  },
  metrics: {
    baseline_duration_ms: 25000,
    patched_duration_ms: 10000,
    speedup_ratio: 2.5,
    time_saved_ms: 15000,
    time_saved_pct: 60.0,
    baseline_disk_spill_bytes: 67108864,
    patched_disk_spill_bytes: 0,
    spill_reduction_pct: 100.0,
    baseline_memory_spill_bytes: 134217728,
    patched_memory_spill_bytes: 0,
    baseline_shuffle_read_bytes: 10485760,
    patched_shuffle_read_bytes: 5242880,
    baseline_shuffle_write_bytes: 10485760,
    patched_shuffle_write_bytes: 5242880,
    shuffle_reduction_pct: 50.0,
    baseline_cpu_efficiency_pct: 40.0,
    patched_cpu_efficiency_pct: 80.0,
    baseline_gc_overhead_pct: 14.0,
    patched_gc_overhead_pct: 3.0,
    baseline_cluster_utilization_pct: 42.0,
    patched_cluster_utilization_pct: 82.0,
    baseline_max_skew_ratio: 12.0,
    patched_max_skew_ratio: 1.4,
    baseline_stage_count: 3,
    patched_stage_count: 2,
    baseline_failure_count: 0,
    patched_failure_count: 0,
  },
  what_happened: {
    baseline_summary: 'Stage 2 experienced 12x task duration skew (BN-01).',
    patched_summary: 'AQE skew join split the straggler cleanly.',
    findings_before: [],
    findings_after: [],
    root_causes: [
      {
        bottleneck_id: 'BN-01',
        rule_ids: ['DR-01'],
        severity: 'CRITICAL',
        title: 'Data Skew Join Straggler',
        explanation: 'Partition 7 held 80% of join keys.',
        evidence_metrics: { duration_skew_ratio: 12.0 },
        citations: [],
      },
    ],
    resolved_bottlenecks: ['BN-01'],
    remaining_bottlenecks: [],
  },
  config_fix: {
    patch_id: 'patch-001',
    shacl_validated: true,
    spark_submit_flags: ['--conf spark.sql.adaptive.skewJoin.enabled=true'],
    changes: [
      {
        config_key: 'spark.sql.adaptive.skewJoin.enabled',
        before_value: 'false',
        after_value: 'true',
        scope: 'RUNTIME',
        rationale: 'Enable AQE skew join splitting.',
        doc_anchor: 'docs/sql-performance-tuning.md#optimizing-skew-join',
        source: 'ai_patch',
      },
    ],
  },
  code_fix: {
    script_path: 'spark-jobs/job_skew_issue.py',
    has_code_changes: true,
    baseline_code: 'joined = orders.join(sellers, "seller_id")',
    patched_code: 'pre_agg = orders.groupBy("seller_id").sum("amount")',
    unified_diff:
      '- joined = orders.join(sellers, "seller_id")\n+ pre_agg = orders.groupBy("seller_id").sum("amount")',
    code_rewrites: ['Pre-aggregate hot keys before SortMergeJoin.'],
    tradeoffs: [
      {
        risk_level: 'LOW',
        impacted_resource: 'Shuffle read I/O',
        mitigation_note: 'Slightly higher build-side shuffle read.',
      },
    ],
  },
  stages_before: [],
  stages_after: [],
};

describe('RunComparisonPanel', () => {
  it('renders pair badges, metrics table, config diff, and switches code view', async () => {
    const user = userEvent.setup();
    render(<RunComparisonPanel data={SAMPLE_COMPARISON} />);

    expect(screen.getByTestId('panel-comparison')).toBeInTheDocument();
    expect(
      screen.getByText('DIRECT BASELINE <-> OPTIMIZED PAIR')
    ).toBeInTheDocument();
    expect(screen.getByText('2.50x FASTER')).toBeInTheDocument();
    expect(screen.getByText('-100% SPILL')).toBeInTheDocument();
    expect(
      screen.getByText(
        'Zero bottleneck findings detected on the optimized run.'
      )
    ).toBeInTheDocument();
    expect(
      screen.getByText('spark.sql.adaptive.skewJoin.enabled')
    ).toBeInTheDocument();

    const sideBySideBtn = screen.getByRole('tab', { name: /Side-by-Side/i });
    await user.click(sideBySideBtn);
    expect(sideBySideBtn).toHaveAttribute('aria-selected', 'true');
  });

  it('triggers onApplyPatch when viewing a baseline-only preview', async () => {
    const user = userEvent.setup();
    const onApplyPatch = vi.fn();
    const baselineOnly: RunComparisonResponse = {
      ...SAMPLE_COMPARISON,
      pair_status: 'baseline_only',
      patched_run: null,
      comparison: null,
    };

    render(
      <RunComparisonPanel
        data={baselineOnly}
        canApplyPatch
        onApplyPatch={onApplyPatch}
      />
    );

    const btn = screen.getByTestId('comparison-apply-patch-btn');
    await user.click(btn);
    expect(onApplyPatch).toHaveBeenCalledTimes(1);
  });
});
