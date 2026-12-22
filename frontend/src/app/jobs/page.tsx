'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowRight,
  ArrowUpDown,
  Play,
  RefreshCw,
  Search,
  Zap,
} from 'lucide-react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import {
  Suspense,
  useEffect,
  useMemo,
  useState,
  type ReactElement,
} from 'react';

import { AppShell, AskAITriggerButton } from '@/components/AppShell';
import {
  buildJobRollups,
  computeSparkMemoryBreakdown,
  enrichRuns,
  formatMemoryMb,
  getBottleneckLabel,
  getRuleLabel,
  type JobOptimizationState,
  type JobRollup,
} from '@/lib/analytics';
import {
  fetchJobsCatalog,
  fetchRunsDashboard,
  triggerApplyPatchAndRerun,
  triggerSparkRun,
} from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { formatBytes, formatDurationMs, formatRatio } from '@/lib/format';

type JobFilter = 'all' | JobOptimizationState;
type SortKey = 'title' | 'runs' | 'baseline' | 'patched' | 'speedup' | 'spill';
type SortDir = 'asc' | 'desc';

const FILTER_OPTIONS: readonly { id: JobFilter; label: string }[] = [
  { id: 'all', label: 'All Jobs' },
  { id: 'optimized', label: 'Optimized' },
  { id: 'needs_patch', label: 'Needs Optimization' },
  { id: 'idle', label: 'Not Run' },
];

function stateBadge(rollup: JobRollup): ReactElement {
  if (rollup.state === 'optimized') {
    return (
      <span className="optz-tag accent">
        OPTIMIZED &middot; {formatRatio(rollup.speedupRatio)}
      </span>
    );
  }
  if (rollup.state === 'needs_patch') {
    return <span className="optz-tag warn">NEEDS OPTIMIZATION</span>;
  }
  if (rollup.state === 'running') {
    return <span className="optz-tag">RUNNING</span>;
  }
  return <span className="optz-tag">NOT RUN</span>;
}

function JobsPageContent(): ReactElement {
  const { token } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const queryClient = useQueryClient();

  const legacyJobParam = searchParams.get('job');
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<JobFilter>('all');
  const [sortKey, setSortKey] = useState<SortKey>('runs');
  const [sortDir, setSortDir] = useState<SortDir>('desc');

  useEffect(() => {
    if (legacyJobParam) {
      router.replace(`/jobs/detail?job=${encodeURIComponent(legacyJobParam)}`);
    }
  }, [legacyJobParam, router]);

  const jobsQuery = useQuery({
    queryKey: ['jobs-catalog'],
    queryFn: () => fetchJobsCatalog(token as string),
    enabled: Boolean(token),
  });

  const runsQuery = useQuery({
    queryKey: ['runs-dashboard'],
    queryFn: () => fetchRunsDashboard(token as string, 200),
    enabled: Boolean(token),
    refetchOnMount: 'always',
    refetchInterval: (query) => {
      const hasInFlight = (query.state.data?.runs ?? []).some(
        (r) => r.status !== 'READY' && r.status !== 'FAILED'
      );
      return hasInFlight ? 4000 : false;
    },
  });

  const triggerBaselineMutation = useMutation({
    mutationFn: (jobId: string) =>
      triggerSparkRun(token as string, {
        job_id: jobId,
        variant: 'baseline',
      }),
    onSuccess: (resp) => {
      void queryClient.invalidateQueries({ queryKey: ['runs-dashboard'] });
      router.push(`/run?id=${encodeURIComponent(resp.run_id)}`);
    },
  });

  const triggerPatchMutation = useMutation({
    mutationFn: (baselineRunId: string) =>
      triggerApplyPatchAndRerun(token as string, baselineRunId),
    onSuccess: (resp) => {
      void queryClient.invalidateQueries({ queryKey: ['runs-dashboard'] });
      router.push(`/run?id=${encodeURIComponent(resp.run_id)}`);
    },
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

  const handleSort = (key: SortKey): void => {
    if (sortKey === key) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'));
      return;
    }
    setSortKey(key);
    setSortDir(key === 'title' ? 'asc' : 'desc');
  };

  const filteredRollups = useMemo(() => {
    const query = searchTerm.trim().toLowerCase();
    const filtered = rollups.filter((item) => {
      if (statusFilter !== 'all' && item.state !== statusFilter) {
        return false;
      }
      if (!query) {
        return true;
      }
      const haystack = [
        item.job.title,
        item.job.job_id,
        item.job.domain,
        ...item.job.expected_rules.map(getRuleLabel),
        ...item.job.expected_bottlenecks.map(getBottleneckLabel),
      ]
        .join(' ')
        .toLowerCase();
      return haystack.includes(query);
    });

    const dir = sortDir === 'asc' ? 1 : -1;
    return [...filtered].sort((a, b) => {
      switch (sortKey) {
        case 'title':
          return a.job.title.localeCompare(b.job.title) * dir;
        case 'runs':
          return (a.runs.length - b.runs.length) * dir;
        case 'baseline':
          return (
            ((a.latestBaseline?.duration_ms ?? 0) -
              (b.latestBaseline?.duration_ms ?? 0)) *
            dir
          );
        case 'patched':
          return (
            ((a.latestPatched?.duration_ms ?? 0) -
              (b.latestPatched?.duration_ms ?? 0)) *
            dir
          );
        case 'speedup':
          return ((a.speedupRatio ?? 0) - (b.speedupRatio ?? 0)) * dir;
        case 'spill':
          return (a.latestDiskSpillBytes - b.latestDiskSpillBytes) * dir;
        default:
          return 0;
      }
    });
  }, [rollups, searchTerm, statusFilter, sortKey, sortDir]);

  const optimizedCount = rollups.filter((r) => r.state === 'optimized').length;
  const needsPatchCount = rollups.filter(
    (r) => r.state === 'needs_patch'
  ).length;

  return (
    <AppShell pageLabel="Jobs">
      <div className="optz-page space-y-4">
        {/* Header */}
        <section className="flex items-end justify-between gap-4 flex-wrap">
          <div className="space-y-1">
            <h1 className="optz-title">Jobs</h1>
            <p className="optz-subtitle max-w-[68ch]">
              Scalable overview of every Spark workload and its key metrics.
              Select any job to inspect memory allocation, run trend charts, and
              paginated run history.
            </p>
          </div>

          <button
            type="button"
            onClick={() => void runsQuery.refetch()}
            className="optz-btn-ghost"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>
        </section>

        {/* Compact Jobs Summary KPI Strip */}
        <section className="optz-kpi-strip" data-testid="jobs-kpi-strip">
          <div className="optz-kpi-cell">
            <span className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
              Spark Workloads
            </span>
            <span className="mono text-[20px] xl:text-[22px] 2xl:text-[24px] font-medium text-[var(--ink)]">
              {rollups.length} Jobs
            </span>
          </div>
          <div className="optz-kpi-cell">
            <span className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
              Optimized / Pending
            </span>
            <span className="mono text-[20px] xl:text-[22px] 2xl:text-[24px] font-medium text-[var(--accent)]">
              {optimizedCount} / {needsPatchCount}
            </span>
          </div>
          <div className="optz-kpi-cell">
            <span className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
              Total Recorded Runs
            </span>
            <span className="mono text-[20px] xl:text-[22px] 2xl:text-[24px] font-medium text-[var(--ink)]">
              {dashboard?.total_runs ?? enrichedRuns.length}
            </span>
          </div>
          <div className="optz-kpi-cell">
            <span className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
              Measured Avg Speedup
            </span>
            <span className="mono text-[20px] xl:text-[22px] 2xl:text-[24px] font-medium text-[var(--accent)]">
              {formatRatio(dashboard?.avg_speedup_ratio ?? 1.0)}
            </span>
          </div>
        </section>

        {/* Search & Filter Toolbar */}
        <section className="flex items-center justify-between gap-3 flex-wrap">
          <div className="relative flex-1 min-w-[240px] max-w-[440px]">
            <Search className="w-3.5 h-3.5 text-[var(--muted)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Search jobs, issues, or domains (e.g. skew, spill, broadcast)..."
              aria-label="Search jobs"
              className="optz-input pl-9 h-[36px]"
            />
          </div>

          <div
            className="inline-flex items-center p-0.5 rounded-[6px] border border-[var(--border)] bg-[var(--surface)] flex-wrap"
            role="group"
            aria-label="Filter jobs by status"
          >
            {FILTER_OPTIONS.map((opt) => {
              const active = statusFilter === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setStatusFilter(opt.id)}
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
        </section>

        {(triggerBaselineMutation.isError || triggerPatchMutation.isError) && (
          <div className="px-4 py-3 rounded-[6px] border border-[var(--warn-border)] bg-[var(--warn-soft)] text-[var(--warn)] mono text-[11.5px]">
            {triggerBaselineMutation.error instanceof Error
              ? triggerBaselineMutation.error.message
              : triggerPatchMutation.error instanceof Error
                ? triggerPatchMutation.error.message
                : 'Failed to launch Spark run.'}
          </div>
        )}

        {/* Scalable Jobs Metrics Table */}
        {jobsQuery.isLoading ? (
          <div className="optz-surface p-8 text-center mono text-[12px] text-[var(--muted)]">
            Loading Spark 3.5 jobs...
          </div>
        ) : filteredRollups.length === 0 ? (
          <div className="optz-surface p-8 text-center space-y-2">
            <p className="text-[14px] text-[var(--body)]">
              No Spark jobs match your current filter.
            </p>
            <button
              type="button"
              onClick={() => {
                setSearchTerm('');
                setStatusFilter('all');
              }}
              className="optz-btn-ghost"
            >
              <span>Reset Filters</span>
            </button>
          </div>
        ) : (
          <section
            className="optz-surface overflow-hidden"
            data-testid="jobs-table-section"
          >
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[var(--border)] bg-[var(--surface-2)] mono text-[10px] uppercase tracking-[0.1em] text-[var(--muted)]">
                    <th className="py-2.5 px-3.5 2xl:px-5 font-medium">
                      <button
                        type="button"
                        onClick={() => handleSort('title')}
                        className="inline-flex items-center gap-1.5 hover:text-[var(--ink)] cursor-pointer"
                      >
                        <span>Job / Problem</span>
                        <ArrowUpDown className="w-3 h-3 opacity-60" />
                      </button>
                    </th>
                    <th className="py-2.5 px-2.5 2xl:px-3 font-medium">
                      Status
                    </th>
                    <th className="py-2.5 px-2.5 2xl:px-3 font-medium">
                      <button
                        type="button"
                        onClick={() => handleSort('runs')}
                        className="inline-flex items-center gap-1.5 hover:text-[var(--ink)] cursor-pointer"
                      >
                        <span>Runs</span>
                        <ArrowUpDown className="w-3 h-3 opacity-60" />
                      </button>
                    </th>
                    <th className="py-2.5 px-2.5 2xl:px-3 font-medium">
                      <button
                        type="button"
                        onClick={() => handleSort('baseline')}
                        className="inline-flex items-center gap-1.5 hover:text-[var(--ink)] cursor-pointer"
                      >
                        <span>Baseline</span>
                        <ArrowUpDown className="w-3 h-3 opacity-60" />
                      </button>
                    </th>
                    <th className="py-2.5 px-2.5 2xl:px-3 font-medium">
                      <button
                        type="button"
                        onClick={() => handleSort('patched')}
                        className="inline-flex items-center gap-1.5 hover:text-[var(--ink)] cursor-pointer"
                      >
                        <span>Optimized</span>
                        <ArrowUpDown className="w-3 h-3 opacity-60" />
                      </button>
                    </th>
                    <th className="py-2.5 px-2.5 2xl:px-3 font-medium hidden xl:table-cell">
                      CPU / GC
                    </th>
                    <th className="py-2.5 px-2.5 2xl:px-3 font-medium">
                      <button
                        type="button"
                        onClick={() => handleSort('spill')}
                        className="inline-flex items-center gap-1.5 hover:text-[var(--ink)] cursor-pointer"
                      >
                        <span>Spill / Shuffle</span>
                        <ArrowUpDown className="w-3 h-3 opacity-60" />
                      </button>
                    </th>
                    <th className="py-2.5 px-2.5 2xl:px-3 font-medium hidden 2xl:table-cell">
                      Driver / Worker Mem
                    </th>
                    <th className="py-2.5 px-3.5 2xl:px-5 font-medium text-right">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--hairline)]">
                  {filteredRollups.map((rollup) => {
                    const { job } = rollup;
                    const detailHref = `/jobs/detail?job=${encodeURIComponent(job.job_id)}`;
                    const latestReady =
                      rollup.latestPatched ??
                      rollup.latestBaseline ??
                      rollup.latestRun;
                    const mergedConfigs: Record<string, string> = {
                      ...(job.resource_configs ?? {}),
                      ...(rollup.state === 'optimized'
                        ? job.patched_configs
                        : job.baseline_configs),
                    };
                    const mem = computeSparkMemoryBreakdown(mergedConfigs);

                    return (
                      <tr
                        key={job.job_id}
                        data-testid={`job-row-${job.job_id}`}
                        onClick={() => router.push(detailHref)}
                        className="hover:bg-[rgba(128,128,128,0.04)] transition-colors cursor-pointer group"
                      >
                        {/* Job Title + Bottlenecks */}
                        <td className="py-3 px-3.5 2xl:px-5">
                          <div className="space-y-1">
                            <div className="text-[13.5px] 2xl:text-[14px] font-medium text-[var(--ink)] group-hover:text-[var(--accent)] transition-colors">
                              {job.title}
                            </div>
                            <div className="mono text-[10px] text-[var(--muted)] flex items-center gap-1.5 flex-wrap">
                              <span>{job.job_id}</span>
                              {job.expected_bottlenecks.map((bn) => (
                                <span
                                  key={bn}
                                  className="px-1.5 py-0.5 rounded bg-[var(--surface-2)] border border-[var(--hairline)] text-[var(--body)]"
                                >
                                  {getBottleneckLabel(bn)}
                                </span>
                              ))}
                            </div>
                          </div>
                        </td>

                        {/* Status */}
                        <td className="py-3 px-2.5 2xl:px-3 whitespace-nowrap">
                          {stateBadge(rollup)}
                        </td>

                        {/* Runs Count */}
                        <td className="py-3 px-2.5 2xl:px-3 mono whitespace-nowrap">
                          <div className="text-[12.5px] 2xl:text-[13px] font-medium text-[var(--ink)]">
                            {rollup.runs.length}
                          </div>
                          <div className="text-[10px] text-[var(--muted)]">
                            {rollup.runs.length === 1 ? 'run' : 'runs'}
                          </div>
                        </td>

                        {/* Latest Baseline */}
                        <td className="py-3 px-2.5 2xl:px-3 mono whitespace-nowrap">
                          <div className="text-[12.5px] 2xl:text-[13px] text-[var(--ink)]">
                            {rollup.latestBaseline
                              ? formatDurationMs(
                                  rollup.latestBaseline.duration_ms
                                )
                              : '--'}
                          </div>
                          <div className="text-[10px] text-[var(--muted)]">
                            baseline
                          </div>
                        </td>

                        {/* Latest Patched */}
                        <td className="py-3 px-2.5 2xl:px-3 mono whitespace-nowrap">
                          <div
                            className={`text-[12.5px] 2xl:text-[13px] font-medium ${
                              rollup.latestPatched
                                ? 'text-[var(--accent)]'
                                : 'text-[var(--subtle)]'
                            }`}
                          >
                            {rollup.latestPatched
                              ? formatDurationMs(
                                  rollup.latestPatched.duration_ms
                                )
                              : '--'}
                          </div>
                          <div className="text-[10px] text-[var(--muted)]">
                            {rollup.speedupRatio && rollup.speedupRatio > 1
                              ? `${formatRatio(rollup.speedupRatio)} faster`
                              : 'not optimized'}
                          </div>
                        </td>

                        {/* CPU / GC */}
                        <td className="py-3 px-2.5 2xl:px-3 mono whitespace-nowrap hidden xl:table-cell">
                          <div className="text-[12px] 2xl:text-[12.5px] text-[var(--ink)]">
                            {latestReady?.cpu_efficiency_pct !== null &&
                            latestReady?.cpu_efficiency_pct !== undefined
                              ? `${latestReady.cpu_efficiency_pct.toFixed(0)}% CPU`
                              : '--'}
                          </div>
                          <div className="text-[10px] text-[var(--muted)]">
                            {latestReady?.gc_overhead_pct !== null &&
                            latestReady?.gc_overhead_pct !== undefined
                              ? `GC ${latestReady.gc_overhead_pct.toFixed(1)}%`
                              : 'awaiting run'}
                          </div>
                        </td>

                        {/* Spill / Shuffle */}
                        <td className="py-3 px-2.5 2xl:px-3 mono whitespace-nowrap">
                          <div
                            className={`text-[12px] 2xl:text-[12.5px] ${
                              latestReady && latestReady.disk_spill_bytes > 0
                                ? 'text-[var(--warn)]'
                                : 'text-[var(--ink)]'
                            }`}
                          >
                            {latestReady
                              ? formatBytes(latestReady.disk_spill_bytes)
                              : '--'}
                          </div>
                          <div className="text-[10px] text-[var(--muted)]">
                            {latestReady?.shuffle_write_bytes
                              ? `Shuf ${formatBytes(latestReady.shuffle_write_bytes)}`
                              : 'spill'}
                          </div>
                        </td>

                        {/* Driver / Worker Memory */}
                        <td className="py-3 px-2.5 2xl:px-3 mono whitespace-nowrap hidden 2xl:table-cell">
                          <div className="text-[12px] text-[var(--ink)]">
                            {formatMemoryMb(mem.driverMemoryMb)} drv &middot;{' '}
                            {mem.executorInstances}&times;
                            {formatMemoryMb(mem.executorMemoryMb)}
                          </div>
                          <div className="text-[10px] text-[var(--muted)]">
                            {mem.totalWorkerCores} cores &middot;{' '}
                            {formatMemoryMb(mem.totalWorkerMemoryMb)} pool
                          </div>
                        </td>

                        {/* Row Actions */}
                        <td
                          className="py-3 px-3.5 2xl:px-5 text-right whitespace-nowrap"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <div className="inline-flex items-center gap-2">
                            {rollup.latestBaseline &&
                              rollup.state !== 'optimized' && (
                                <button
                                  type="button"
                                  disabled={triggerPatchMutation.isPending}
                                  onClick={() =>
                                    triggerPatchMutation.mutate(
                                      rollup.latestBaseline?.run_id as string
                                    )
                                  }
                                  data-testid={`apply-patch-job-${job.job_id}`}
                                  className="mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1.5 rounded-[5px] border border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)] hover:opacity-90 inline-flex items-center gap-1 cursor-pointer disabled:opacity-45"
                                >
                                  <Zap className="w-3 h-3" />
                                  <span>Optimize</span>
                                </button>
                              )}

                            <AskAITriggerButton
                              scope="current_job"
                              jobId={job.job_id}
                              jobTitle={job.title}
                              runId={
                                rollup.latestPatched?.run_id ??
                                rollup.latestBaseline?.run_id ??
                                null
                              }
                              label="Ask AI"
                              variant="ghost"
                              testId={`ask-ai-job-${job.job_id}`}
                            />

                            <button
                              type="button"
                              disabled={triggerBaselineMutation.isPending}
                              onClick={() =>
                                triggerBaselineMutation.mutate(job.job_id)
                              }
                              data-testid={`run-job-${job.job_id}`}
                              className="optz-btn-ghost !h-[30px] !px-2.5"
                            >
                              <Play className="w-3 h-3 fill-current" />
                              <span>Run</span>
                            </button>

                            <Link
                              href={detailHref}
                              data-testid={`open-job-detail-${job.job_id}`}
                              className="mono text-[10.5px] uppercase tracking-[0.09em] text-[var(--ink)] hover:text-[var(--accent)] inline-flex items-center gap-1 pl-1"
                            >
                              <span>Details</span>
                              <ArrowRight className="w-3 h-3" />
                            </Link>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </div>
    </AppShell>
  );
}

/**
 * Scalable Jobs Metrics Table workspace wrapped in Suspense for static export.
 */
export default function JobsPage(): ReactElement {
  return (
    <Suspense
      fallback={
        <AppShell pageLabel="Jobs">
          <div className="w-full max-w-[1480px] mx-auto px-6 lg:px-8 py-12 mono text-[12px] text-[var(--muted)]">
            Loading Jobs workspace...
          </div>
        </AppShell>
      }
    >
      <JobsPageContent />
    </Suspense>
  );
}
