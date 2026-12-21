'use client';

import { useQuery } from '@tanstack/react-query';
import {
  ArrowRight,
  Clock,
  DollarSign,
  HardDrive,
  RefreshCw,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useMemo, useState, type ReactElement } from 'react';

import { AppShell } from '@/components/AppShell';
import { HomeRuntimeChart } from '@/components/charts/HomeRuntimeChart';
import {
  CLOUD_VCPU_HOUR_USD,
  buildJobRollups,
  computeAiFinOpsSummary,
  computeExecutiveSavings,
  computeFleetEfficiencyDelta,
  enrichRuns,
  type SavingsBasis,
} from '@/lib/analytics';
import {
  fetchEvalsLatest,
  fetchJobsCatalog,
  fetchPlatformHealth,
  fetchRunsDashboard,
} from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { EVAL_COMPONENTS, resolveComponentEval } from '@/lib/eval-components';
import {
  formatBytes,
  formatComputeHours,
  formatDurationMs,
  formatRatio,
  formatSavingsUsd,
  formatUsd,
} from '@/lib/format';

const BASIS_OPTIONS: readonly { id: SavingsBasis; label: string }[] = [
  { id: 'measured', label: 'Measured' },
  { id: 'monthly_prod', label: 'Monthly Prod' },
  { id: 'annual_prod', label: 'Annual Prod' },
];

const SERVICE_LABELS: Record<string, string> = {
  spark_cluster: 'Spark 3.5',
  postgres: 'PostgreSQL',
  valkey: 'Valkey',
  neo4j: 'Neo4j',
  qdrant: 'Qdrant',
  seaweedfs_s3: 'SeaweedFS',
  litellm: 'LiteLLM',
};

function formatServiceName(rawName: string): string {
  return SERVICE_LABELS[rawName] ?? rawName;
}

function formatPct(val: number | null): string {
  if (val === null || Number.isNaN(val)) {
    return '--';
  }
  return `${val.toFixed(1)}%`;
}

function formatRoiMultiple(val: number | null): string {
  if (val === null || Number.isNaN(val) || val <= 0) {
    return '--';
  }
  if (val >= 100) {
    return `${Math.round(val).toLocaleString()}x`;
  }
  return `${val.toFixed(1)}x`;
}

/**
 * Executive Home dashboard showing compute savings, vertical Baseline vs Patched
 * duration impact, AI FinOps ROI, fleet resource efficiency delta, and live stack health.
 */
export default function HomePage(): ReactElement {
  const { token } = useAuth();
  const router = useRouter();
  const [basis, setBasis] = useState<SavingsBasis>('monthly_prod');

  const jobsQuery = useQuery({
    queryKey: ['jobs-catalog'],
    queryFn: () => fetchJobsCatalog(token as string),
    enabled: Boolean(token),
  });

  const runsQuery = useQuery({
    queryKey: ['runs-dashboard'],
    queryFn: () => fetchRunsDashboard(token as string, 50),
    enabled: Boolean(token),
    refetchOnMount: 'always',
    refetchInterval: (query) => {
      const hasInFlight = (query.state.data?.runs ?? []).some(
        (r) => r.status !== 'READY' && r.status !== 'FAILED'
      );
      return hasInFlight ? 4000 : false;
    },
  });

  const healthQuery = useQuery({
    queryKey: ['platform-health'],
    queryFn: () => fetchPlatformHealth(),
    enabled: Boolean(token),
    staleTime: 30_000,
    retry: 1,
  });

  const evalsQuery = useQuery({
    queryKey: ['evals-latest'],
    queryFn: () => fetchEvalsLatest(token as string),
    enabled: Boolean(token),
    staleTime: 60_000,
    retry: 1,
  });

  const jobs = useMemo(() => jobsQuery.data ?? [], [jobsQuery.data]);
  const dashboard = runsQuery.data;

  const enrichedRuns = useMemo(
    () => enrichRuns(dashboard?.runs ?? []),
    [dashboard?.runs]
  );

  const rollups = useMemo(
    () => buildJobRollups(jobs, enrichedRuns),
    [jobs, enrichedRuns]
  );

  const summary = useMemo(
    () => computeExecutiveSavings(dashboard, rollups, enrichedRuns, basis),
    [dashboard, rollups, enrichedRuns, basis]
  );

  const fleetDelta = useMemo(
    () => computeFleetEfficiencyDelta(rollups),
    [rollups]
  );

  const finOps = useMemo(
    () => computeAiFinOpsSummary(summary, enrichedRuns),
    [summary, enrichedRuns]
  );

  const healthServices = healthQuery.data?.services ?? [];
  const evalScorecard = evalsQuery.data?.scorecard ?? null;
  const evalComponentResults = useMemo(
    () =>
      evalScorecard
        ? EVAL_COMPONENTS.map((spec) =>
            resolveComponentEval(spec, evalScorecard)
          )
        : [],
    [evalScorecard]
  );
  const evalPassedComponents = evalComponentResults.filter(
    (c) => c.passed
  ).length;
  const evalTotalComponents = evalComponentResults.length;

  const handleRefresh = (): void => {
    void runsQuery.refetch();
    void healthQuery.refetch();
    void evalsQuery.refetch();
  };

  return (
    <AppShell pageLabel="Home">
      <div className="optz-page space-y-4">
        {/* Page Header + Projection Window Switcher */}
        <section className="flex items-end justify-between gap-4 flex-wrap">
          <div className="space-y-1">
            <h1 className="optz-title">Home</h1>
            <p className="mono text-[11px] text-[var(--muted)]">
              {summary.basisDescription}
            </p>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <div
              className="inline-flex items-center p-0.5 rounded-[6px] border border-[var(--border)] bg-[var(--surface)]"
              role="group"
              aria-label="Savings calculation window"
            >
              {BASIS_OPTIONS.map((opt) => {
                const active = basis === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setBasis(opt.id)}
                    data-testid={`basis-${opt.id}`}
                    className={`mono text-[10.5px] uppercase tracking-[0.09em] px-2.5 py-1.5 rounded-[5px] transition-colors cursor-pointer ${
                      active
                        ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                        : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>

            <button
              type="button"
              onClick={handleRefresh}
              className="optz-btn-ghost"
              aria-label="Refresh summary metrics"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Refresh</span>
            </button>
          </div>
        </section>

        {/* Primary 4-KPI Savings & Coverage Strip */}
        <section className="optz-kpi-strip" data-testid="home-kpi-strip">
          <Link
            href="/jobs"
            className="optz-kpi-cell hover:bg-[rgba(128,128,128,0.04)] transition-colors"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
                Compute Hours Saved
              </span>
              <Clock className="w-3.5 h-3.5 text-[var(--accent)] shrink-0" />
            </div>
            <div className="mono text-[20px] xl:text-[22px] 2xl:text-[25px] font-medium tracking-[-0.02em] text-[var(--ink)] leading-tight">
              {formatComputeHours(summary.computeHoursSaved)}
            </div>
            <div className="mono text-[10px] 2xl:text-[10.5px] text-[var(--muted)] truncate">
              {summary.verifiedPairsCount > 0
                ? `${formatRatio(summary.avgSpeedupRatio)} avg speedup · ${formatDurationMs(summary.wallTimeSavedMs)} wall saved`
                : 'Optimize a job on Jobs to verify savings'}
            </div>
          </Link>

          <Link
            href="/jobs"
            className="optz-kpi-cell hover:bg-[rgba(128,128,128,0.04)] transition-colors"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
                Estimated Cost Saved
              </span>
              <DollarSign className="w-3.5 h-3.5 text-[var(--accent)] shrink-0" />
            </div>
            <div className="mono text-[20px] xl:text-[22px] 2xl:text-[25px] font-medium tracking-[-0.02em] text-[var(--accent)] leading-tight">
              {formatSavingsUsd(summary.costSavedUsd)}
            </div>
            <div className="mono text-[10px] 2xl:text-[10.5px] text-[var(--muted)] truncate">
              AI spend {formatUsd(summary.llmSpendUsd)} &middot; $
              {CLOUD_VCPU_HOUR_USD}/vCPU-hr
            </div>
          </Link>

          <Link
            href="/jobs"
            className="optz-kpi-cell hover:bg-[rgba(128,128,128,0.04)] transition-colors"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
                Disk Spill Eliminated
              </span>
              <HardDrive className="w-3.5 h-3.5 text-[var(--muted)] shrink-0" />
            </div>
            <div className="mono text-[20px] xl:text-[22px] 2xl:text-[25px] font-medium tracking-[-0.02em] text-[var(--ink)] leading-tight">
              {formatBytes(summary.spillSavedBytes)}
            </div>
            <div className="mono text-[10px] 2xl:text-[10.5px] text-[var(--muted)] truncate">
              Across {summary.verifiedPairsCount} verified optimized run
              {summary.verifiedPairsCount === 1 ? '' : 's'}
            </div>
          </Link>

          <Link
            href="/jobs"
            className="optz-kpi-cell hover:bg-[rgba(128,128,128,0.04)] transition-colors"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
                Optimization Coverage
              </span>
              <TrendingUp className="w-3.5 h-3.5 text-[var(--accent)] shrink-0" />
            </div>
            <div className="mono text-[20px] xl:text-[22px] 2xl:text-[25px] font-medium tracking-[-0.02em] text-[var(--ink)] leading-tight">
              {summary.optimizedJobsCount} / {summary.totalJobsCount} Issues
            </div>
            <div className="mono text-[10px] 2xl:text-[10.5px] text-[var(--muted)] truncate">
              {summary.verifiedRatePct.toFixed(1)}% SHACL verified &middot;{' '}
              {summary.totalRuns} runs
            </div>
          </Link>
        </section>

        {/* Main Row: Vertical Runtime Bar Chart + Top-Right AI FinOps & ROI */}
        <section className="grid grid-cols-1 xl:grid-cols-12 gap-4 2xl:gap-5">
          <div className="xl:col-span-7">
            <HomeRuntimeChart
              rollups={rollups}
              onSelectJob={(jobId) =>
                router.push(`/jobs/detail?job=${encodeURIComponent(jobId)}`)
              }
            />
          </div>

          <div
            className="xl:col-span-5 optz-surface p-4 2xl:p-5 flex flex-col justify-between gap-3.5"
            data-testid="home-finops-card"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="optz-eyebrow mb-1">
                  <span className="optz-eyebrow-sq" />
                  <span>AI FinOps &amp; ROI</span>
                </div>
                <h2 className="text-[17px] font-normal tracking-[-0.018em] text-[var(--ink)]">
                  Optimization Payback &amp; Safety
                </h2>
              </div>
              <span className="optz-tag accent shrink-0 inline-flex items-center gap-1">
                <ShieldCheck className="w-3 h-3" />
                <span>SHACL SAFE</span>
              </span>
            </div>

            <div className="rounded-[6px] border border-[var(--accent-border)] bg-[var(--accent-soft)] px-4 py-3.5 flex items-baseline justify-between gap-3">
              <div>
                <div className="mono text-[10px] uppercase tracking-[0.12em] text-[var(--muted)] mb-1">
                  Net Compute ROI
                </div>
                <div className="mono text-[28px] font-medium tracking-[-0.02em] text-[var(--accent)] leading-none">
                  {formatRoiMultiple(finOps.roiMultiple)}
                </div>
              </div>
              <div className="mono text-[11px] text-[var(--body)] text-right leading-relaxed">
                <div>{formatSavingsUsd(finOps.costSavedUsd)} saved</div>
                <div className="text-[var(--muted)]">
                  vs {formatUsd(finOps.llmSpendUsd)} AI spend
                </div>
              </div>
            </div>

            <div className="divide-y divide-[var(--hairline)] mono text-[12px]">
              <div className="py-2.5 flex items-center justify-between gap-2">
                <span className="text-[var(--muted)]">
                  Avg Cost per Diagnosis
                </span>
                <span className="text-[var(--ink)] font-medium">
                  {formatUsd(finOps.avgCostPerDiagnosisUsd)}
                </span>
              </div>
              <div className="py-2.5 flex items-center justify-between gap-2">
                <span className="text-[var(--muted)]">Avg Tokens per Run</span>
                <span className="text-[var(--ink)] font-medium">
                  {finOps.avgTokensPerRun.toLocaleString()} tok
                </span>
              </div>
              <div className="py-2.5 flex items-center justify-between gap-2">
                <span className="text-[var(--muted)]">
                  SHACL + Critic Pass Rate
                </span>
                <span className="text-[var(--accent)] font-medium">
                  {finOps.verifiedRatePct.toFixed(0)}% (
                  {finOps.verifiedRunsCount} / {finOps.readyRunsCount})
                </span>
              </div>
              <div className="pt-2.5 flex items-center justify-between gap-2">
                <span className="text-[var(--muted)]">
                  Verified Faster Optimizations
                </span>
                <span className="text-[var(--ink)] font-medium">
                  {finOps.fasterPatchedCount} / {finOps.totalPatchedCount}
                </span>
              </div>
            </div>
          </div>
        </section>

        {/* Fleet Efficiency Delta: 4-Column Resource Health Strip */}
        <section
          className="optz-surface p-5 space-y-3.5"
          data-testid="home-fleet-efficiency"
        >
          <div className="flex items-start justify-between gap-3 flex-wrap">
            <div>
              <div className="optz-eyebrow mb-1">
                <span className="optz-eyebrow-sq" />
                <span>Fleet Efficiency Delta</span>
              </div>
              <h2 className="text-[17px] font-normal tracking-[-0.018em] text-[var(--ink)]">
                Cluster Resource Health: Baseline vs Optimized
              </h2>
            </div>
            <span className="optz-tag">
              {fleetDelta.pairedJobsCount > 0
                ? `${fleetDelta.pairedJobsCount} PAIRED WORKLOAD${fleetDelta.pairedJobsCount === 1 ? '' : 'S'}`
                : fleetDelta.baselineJobsCount > 0
                  ? `${fleetDelta.baselineJobsCount} BASELINE ONLY`
                  : 'AWAITING RUNS'}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
            {/* CPU Efficiency */}
            <div className="rounded-[6px] border border-[var(--hairline)] bg-[var(--surface-2)] p-3.5 flex flex-col justify-between gap-2">
              <div className="mono text-[10px] uppercase tracking-[0.1em] text-[var(--muted)]">
                CPU Efficiency
              </div>
              <div className="space-y-1">
                <div className="mono flex items-baseline gap-2 flex-wrap">
                  {fleetDelta.cpuEfficiency.patched !== null ? (
                    <>
                      <span className="text-[12px] text-[var(--warn)] line-through opacity-85">
                        {formatPct(fleetDelta.cpuEfficiency.baseline)}
                      </span>
                      <span className="text-[20px] font-medium text-[var(--ink)]">
                        {formatPct(fleetDelta.cpuEfficiency.patched)}
                      </span>
                    </>
                  ) : (
                    <span className="text-[20px] font-medium text-[var(--ink)]">
                      {formatPct(fleetDelta.cpuEfficiency.baseline)}
                    </span>
                  )}
                </div>
                <div className="mono text-[10.5px] text-[var(--accent)]">
                  {fleetDelta.cpuEfficiency.deltaPts !== null
                    ? `${fleetDelta.cpuEfficiency.deltaPts >= 0 ? '+' : ''}${fleetDelta.cpuEfficiency.deltaPts.toFixed(1)} pts core utilization`
                    : 'Run patch to compare'}
                </div>
              </div>
            </div>

            {/* JVM GC Overhead */}
            <div className="rounded-[6px] border border-[var(--hairline)] bg-[var(--surface-2)] p-3.5 flex flex-col justify-between gap-2">
              <div className="mono text-[10px] uppercase tracking-[0.1em] text-[var(--muted)]">
                JVM GC Overhead
              </div>
              <div className="space-y-1">
                <div className="mono flex items-baseline gap-2 flex-wrap">
                  {fleetDelta.gcOverhead.patched !== null ? (
                    <>
                      <span className="text-[12px] text-[var(--warn)] line-through opacity-85">
                        {formatPct(fleetDelta.gcOverhead.baseline)}
                      </span>
                      <span className="text-[20px] font-medium text-[var(--ink)]">
                        {formatPct(fleetDelta.gcOverhead.patched)}
                      </span>
                    </>
                  ) : (
                    <span className="text-[20px] font-medium text-[var(--ink)]">
                      {formatPct(fleetDelta.gcOverhead.baseline)}
                    </span>
                  )}
                </div>
                <div className="mono text-[10.5px] text-[var(--accent)]">
                  {fleetDelta.gcOverhead.changePct !== null
                    ? `${fleetDelta.gcOverhead.changePct >= 0 ? '-' : '+'}${Math.abs(fleetDelta.gcOverhead.changePct)}% GC pause time`
                    : 'Run patch to compare'}
                </div>
              </div>
            </div>

            {/* Shuffle Write Volume */}
            <div className="rounded-[6px] border border-[var(--hairline)] bg-[var(--surface-2)] p-3.5 flex flex-col justify-between gap-2">
              <div className="mono text-[10px] uppercase tracking-[0.1em] text-[var(--muted)]">
                Shuffle Write Volume
              </div>
              <div className="space-y-1">
                <div className="mono flex items-baseline gap-2 flex-wrap">
                  {fleetDelta.shuffleWriteBytes.patched !== null ? (
                    <>
                      <span className="text-[12px] text-[var(--warn)] line-through opacity-85">
                        {formatBytes(fleetDelta.shuffleWriteBytes.baseline)}
                      </span>
                      <span className="text-[20px] font-medium text-[var(--ink)]">
                        {formatBytes(fleetDelta.shuffleWriteBytes.patched)}
                      </span>
                    </>
                  ) : (
                    <span className="text-[20px] font-medium text-[var(--ink)]">
                      {fleetDelta.shuffleWriteBytes.baseline !== null
                        ? formatBytes(fleetDelta.shuffleWriteBytes.baseline)
                        : '--'}
                    </span>
                  )}
                </div>
                <div className="mono text-[10.5px] text-[var(--accent)]">
                  {fleetDelta.shuffleWriteBytes.changePct !== null
                    ? `${fleetDelta.shuffleWriteBytes.changePct >= 0 ? '-' : '+'}${Math.abs(fleetDelta.shuffleWriteBytes.changePct)}% network I/O`
                    : 'Run patch to compare'}
                </div>
              </div>
            </div>

            {/* Total Disk Spill */}
            <div className="rounded-[6px] border border-[var(--hairline)] bg-[var(--surface-2)] p-3.5 flex flex-col justify-between gap-2">
              <div className="mono text-[10px] uppercase tracking-[0.1em] text-[var(--muted)]">
                Total Disk Spill
              </div>
              <div className="space-y-1">
                <div className="mono flex items-baseline gap-2 flex-wrap">
                  {fleetDelta.diskSpillBytes.patched !== null ? (
                    <>
                      <span className="text-[12px] text-[var(--warn)] line-through opacity-85">
                        {formatBytes(fleetDelta.diskSpillBytes.baseline)}
                      </span>
                      <span className="text-[20px] font-medium text-[var(--ink)]">
                        {formatBytes(fleetDelta.diskSpillBytes.patched)}
                      </span>
                    </>
                  ) : (
                    <span className="text-[20px] font-medium text-[var(--ink)]">
                      {fleetDelta.diskSpillBytes.baseline !== null
                        ? formatBytes(fleetDelta.diskSpillBytes.baseline)
                        : '--'}
                    </span>
                  )}
                </div>
                <div className="mono text-[10.5px] text-[var(--accent)]">
                  {fleetDelta.diskSpillBytes.changePct !== null
                    ? `${fleetDelta.diskSpillBytes.changePct >= 0 ? '-' : '+'}${Math.abs(fleetDelta.diskSpillBytes.changePct)}% disk spill`
                    : 'Run patch to compare'}
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Bottom Strip: Live Platform Health + Eval Gate */}
        <section
          className="optz-surface px-5 py-3 flex items-center justify-between gap-4 flex-wrap mono"
          data-testid="home-platform-strip"
        >
          <div className="flex items-center gap-3.5 flex-wrap">
            <span className="text-[10px] uppercase tracking-[0.12em] text-[var(--muted)]">
              Live Stack:
            </span>
            {healthServices.length > 0 ? (
              healthServices.map((svc) => (
                <span
                  key={svc.name}
                  title={svc.detail}
                  className="inline-flex items-center gap-1.5 text-[11.5px] text-[var(--body)]"
                >
                  <span
                    className={`w-[7px] h-[7px] rounded-full ${
                      svc.healthy
                        ? 'bg-[var(--accent)]'
                        : 'bg-[var(--warn)]'
                    }`}
                    aria-hidden="true"
                  />
                  <span>{formatServiceName(svc.name)}</span>
                </span>
              ))
            ) : (
              <span className="text-[11.5px] text-[var(--muted)]">
                {healthQuery.isLoading
                  ? 'Checking services...'
                  : healthQuery.data?.status === 'ok'
                    ? `Spark ${healthQuery.data.spark_version} ready`
                    : 'Health endpoint unavailable'}
              </span>
            )}
          </div>

          <Link
            href="/evals"
            className="inline-flex items-center gap-2 text-[11px] hover:opacity-85 transition-opacity"
          >
            <span className="text-[var(--muted)] uppercase tracking-[0.1em]">
              Eval Gate:
            </span>
            {evalScorecard ? (
              <span
                className={
                  evalScorecard.overall_passed
                    ? 'optz-tag accent'
                    : 'optz-tag warn'
                }
              >
                {evalPassedComponents} / {evalTotalComponents} COMPONENTS PASSED
              </span>
            ) : (
              <span className="optz-tag">VIEW EVALS</span>
            )}
            <ArrowRight className="w-3 h-3 text-[var(--muted)]" />
          </Link>
        </section>
      </div>
    </AppShell>
  );
}
