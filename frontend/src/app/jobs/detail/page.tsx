'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Activity,
  ArrowLeft,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Code2,
  Cpu,
  GitCompare,
  HardDrive,
  Play,
  RefreshCw,
  Search,
  Sparkles,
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
import { ConfigDiffViewer } from '@/components/ConfigDiffViewer';
import { RunComparisonPanel } from '@/components/RunComparisonPanel';
import { JobRunsChart } from '@/components/charts/JobRunsChart';
import {
  buildJobRollups,
  computeSparkMemoryBreakdown,
  enrichRuns,
  formatMemoryMb,
  getBottleneckLabel,
  type EnrichedRun,
} from '@/lib/analytics';
import {
  fetchArchitectureDuckDB,
  fetchClusterInfo,
  fetchJobsCatalog,
  fetchRunComparison,
  fetchRunDetail,
  fetchRunsDashboard,
  triggerApplyPatchAndRerun,
  triggerSparkRun,
} from '@/lib/api';
import { useAuth } from '@/lib/auth';
import {
  formatBytes,
  formatDateTime,
  formatDurationMs,
  formatRatio,
  formatUsd,
} from '@/lib/format';
import type { ConfigChange, JobCatalogItem } from '@/lib/types';

type RunFilter = 'latest_pair' | 'all' | 'baseline' | 'patched' | 'failed';
type MemoryViewVariant = 'baseline' | 'patched';
type JobRunsViewTab = 'runs' | 'comparison';

const PAGE_SIZE_OPTIONS = [10, 25, 50] as const;

function statusPillClass(status: string): string {
  if (status === 'READY') {
    return 'optz-tag accent';
  }
  if (status === 'FAILED') {
    return 'optz-tag warn';
  }
  return 'optz-tag';
}

function buildPreviewDiff(job: JobCatalogItem): ConfigChange[] {
  const keys = new Set<string>([
    ...Object.keys(job.baseline_configs),
    ...Object.keys(job.patched_configs),
  ]);
  const changes: ConfigChange[] = [];
  for (const key of Array.from(keys).sort()) {
    const baseVal = job.baseline_configs[key] ?? null;
    const patchVal = job.patched_configs[key];
    if (patchVal !== undefined && patchVal !== baseVal) {
      changes.push({
        config_key: key,
        current_value: baseVal,
        recommended_value: patchVal,
        scope: 'RUNTIME',
        rationale: `Spark 3.5 optimization for ${job.title}`,
        doc_anchor: job.doc_anchors[0] ?? null,
      });
    }
  }
  return changes;
}

function JobDetailContent(): ReactElement {
  const { token } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const queryClient = useQueryClient();

  const jobId = searchParams.get('job') ?? '';

  const [memVariant, setMemVariant] = useState<MemoryViewVariant>('baseline');
  const [memVariantInitialized, setMemVariantInitialized] =
    useState<boolean>(false);
  const [runFilter, setRunFilter] = useState<RunFilter>('latest_pair');
  const [runSearch, setRunSearch] = useState<string>('');
  const [pageSize, setPageSize] = useState<number>(10);
  const [page, setPage] = useState<number>(1);
  const [showConfigDiff, setShowConfigDiff] = useState<boolean>(false);
  const [selectedRunIds, setSelectedRunIds] = useState<string[]>([]);
  const [runsViewTab, setRunsViewTab] = useState<JobRunsViewTab>(() =>
    searchParams.get('tab') === 'comparison' ? 'comparison' : 'runs'
  );
  const [comparePair, setComparePair] = useState<{
    primary: string | null;
    secondary: string | null;
  }>({ primary: null, secondary: null });

  const jobsQuery = useQuery({
    queryKey: ['jobs-catalog'],
    queryFn: () => fetchJobsCatalog(token as string),
    enabled: Boolean(token),
  });

  const jobRunsQuery = useQuery({
    queryKey: ['job-runs', jobId],
    queryFn: () =>
      fetchRunsDashboard(token as string, 500, {
        jobId: jobId || undefined,
      }),
    enabled: Boolean(token && jobId),
    refetchOnMount: 'always',
    refetchInterval: (query) => {
      const hasInFlight = (query.state.data?.runs ?? []).some(
        (r) => r.status !== 'READY' && r.status !== 'FAILED'
      );
      return hasInFlight ? 4000 : false;
    },
  });

  const jobs = useMemo(() => jobsQuery.data ?? [], [jobsQuery.data]);
  const job = useMemo(
    () => jobs.find((item) => item.job_id === jobId) ?? null,
    [jobs, jobId]
  );

  const enrichedRuns = useMemo(
    () => enrichRuns(jobRunsQuery.data?.runs ?? []),
    [jobRunsQuery.data?.runs]
  );

  const rollup = useMemo(() => {
    if (!job) {
      return null;
    }
    return buildJobRollups([job], enrichedRuns)[0] ?? null;
  }, [job, enrichedRuns]);

  useEffect(() => {
    if (!rollup || memVariantInitialized) {
      return;
    }
    if (rollup.latestPatched) {
      setMemVariant('patched');
    } else {
      setMemVariant('baseline');
    }
    setMemVariantInitialized(true);
  }, [rollup, memVariantInitialized]);

  const activeRunForMemory =
    memVariant === 'patched'
      ? (rollup?.latestPatched ?? rollup?.latestBaseline ?? null)
      : (rollup?.latestBaseline ?? rollup?.latestPatched ?? null);

  const clusterQuery = useQuery({
    queryKey: ['cluster-info'],
    queryFn: () => fetchClusterInfo(token as string),
    enabled: Boolean(token),
    staleTime: 30_000,
    retry: 1,
  });

  const runDetailQuery = useQuery({
    queryKey: ['run-detail-memory', activeRunForMemory?.run_id],
    queryFn: () =>
      fetchRunDetail(token as string, activeRunForMemory?.run_id as string),
    enabled: Boolean(token && activeRunForMemory?.run_id),
    staleTime: 60_000,
  });

  const runDuckdbQuery = useQuery({
    queryKey: ['run-duckdb-job-detail', activeRunForMemory?.run_id],
    queryFn: () =>
      fetchArchitectureDuckDB(
        token as string,
        activeRunForMemory?.run_id as string
      ),
    enabled: Boolean(token && activeRunForMemory?.run_id),
    staleTime: 60_000,
    retry: 1,
  });

  const memoryBreakdown = useMemo(() => {
    const liveSparkConfigs =
      runDetailQuery.data?.telemetry_report?.spark_configs ?? {};
    const variantConfigs =
      memVariant === 'patched'
        ? (job?.patched_configs ?? {})
        : (job?.baseline_configs ?? {});
    const merged: Record<string, string> = {
      ...(job?.resource_configs ?? {}),
      ...variantConfigs,
      ...liveSparkConfigs,
    };
    return computeSparkMemoryBreakdown(merged);
  }, [job, memVariant, runDetailQuery.data]);

  const clusterInfo = clusterQuery.data ?? null;
  const workerMetrics = useMemo(
    () => runDuckdbQuery.data?.executors?.workers ?? [],
    [runDuckdbQuery.data?.executors?.workers]
  );
  const actualTelemetry = runDetailQuery.data?.telemetry_report ?? null;

  const actualAllocationSummary = useMemo(() => {
    const allocatedExecMb = memoryBreakdown.executorMemoryMb;
    const allocatedCores = Math.max(
      actualTelemetry?.application.total_executor_cores ||
        memoryBreakdown.totalWorkerCores,
      1
    );
    const peakMemBytes =
      workerMetrics.length > 0
        ? workerMetrics.reduce(
            (maxVal, w) => Math.max(maxVal, w.peak_execution_memory_bytes),
            0
          )
        : 0;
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
                if (
                  w.consumed_cores !== null &&
                  w.consumed_cores !== undefined
                ) {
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
  }, [memoryBreakdown, workerMetrics, actualTelemetry, activeRunForMemory]);

  const triggerBaselineMutation = useMutation({
    mutationFn: (targetJobId: string) =>
      triggerSparkRun(token as string, {
        job_id: targetJobId,
        variant: 'baseline',
      }),
    onSuccess: (resp) => {
      void queryClient.invalidateQueries({ queryKey: ['job-runs', jobId] });
      void queryClient.invalidateQueries({ queryKey: ['runs-dashboard'] });
      router.push(`/run?id=${encodeURIComponent(resp.run_id)}`);
    },
  });

  const triggerPatchMutation = useMutation({
    mutationFn: (baselineRunId: string) =>
      triggerApplyPatchAndRerun(token as string, baselineRunId),
    onSuccess: (resp) => {
      void queryClient.invalidateQueries({ queryKey: ['job-runs', jobId] });
      void queryClient.invalidateQueries({ queryKey: ['runs-dashboard'] });
      router.push(`/run?id=${encodeURIComponent(resp.run_id)}`);
    },
  });

  const runCounts = useMemo(() => {
    const baseline = enrichedRuns.filter(
      (r) => r.variant === 'baseline'
    ).length;
    const patched = enrichedRuns.filter((r) => r.variant === 'patched').length;
    const failed = enrichedRuns.filter((r) => r.status === 'FAILED').length;
    return {
      all: enrichedRuns.length,
      baseline,
      patched,
      failed,
    };
  }, [enrichedRuns]);

  const latestPairRuns = useMemo<EnrichedRun[]>(() => {
    const picked: EnrichedRun[] = [];
    const seen = new Set<string>();
    const addUnique = (run: EnrichedRun | null | undefined): void => {
      if (run && !seen.has(run.run_id)) {
        seen.add(run.run_id);
        picked.push(run);
      }
    };
    const inFlight = enrichedRuns.find(
      (r) => r.status !== 'READY' && r.status !== 'FAILED'
    );
    addUnique(inFlight);
    addUnique(rollup?.latestPatched);
    addUnique(rollup?.latestBaseline);
    return picked;
  }, [enrichedRuns, rollup?.latestBaseline, rollup?.latestPatched]);

  const filteredRuns = useMemo(() => {
    const source = runFilter === 'latest_pair' ? latestPairRuns : enrichedRuns;
    const q = runSearch.trim().toLowerCase();
    return source.filter((run) => {
      if (runFilter === 'baseline' && run.variant !== 'baseline') {
        return false;
      }
      if (runFilter === 'patched' && run.variant !== 'patched') {
        return false;
      }
      if (runFilter === 'failed' && run.status !== 'FAILED') {
        return false;
      }
      if (!q) {
        return true;
      }
      return (
        run.run_id.toLowerCase().includes(q) ||
        run.status.toLowerCase().includes(q) ||
        (run.top_bottleneck ?? '').toLowerCase().includes(q)
      );
    });
  }, [enrichedRuns, latestPairRuns, runFilter, runSearch]);

  const totalPages = Math.max(1, Math.ceil(filteredRuns.length / pageSize));
  const safePage = Math.min(page, totalPages);

  useEffect(() => {
    setPage(1);
  }, [runFilter, runSearch, pageSize, jobId]);

  useEffect(() => {
    setSelectedRunIds([]);
    setComparePair({ primary: null, secondary: null });
    setRunsViewTab(
      searchParams.get('tab') === 'comparison' ? 'comparison' : 'runs'
    );
  }, [jobId, searchParams]);

  const toggleRunSelection = (runId: string): void => {
    setSelectedRunIds((prev) => {
      if (prev.includes(runId)) {
        return prev.filter((id) => id !== runId);
      }
      if (prev.length >= 2) {
        return [prev[1] as string, runId];
      }
      return [...prev, runId];
    });
  };

  const resolvedComparePrimary =
    comparePair.primary ??
    (selectedRunIds.length >= 1
      ? (selectedRunIds[0] as string)
      : (rollup?.latestBaseline?.run_id ??
        rollup?.latestPatched?.run_id ??
        rollup?.latestRun?.run_id ??
        null));

  const resolvedCompareSecondary =
    comparePair.primary !== null
      ? comparePair.secondary
      : selectedRunIds.length === 2
        ? (selectedRunIds[1] as string)
        : rollup?.latestBaseline && rollup?.latestPatched
          ? rollup.latestPatched.run_id
          : null;

  const jobComparisonQuery = useQuery({
    queryKey: [
      'job-runs-comparison',
      jobId,
      resolvedComparePrimary,
      resolvedCompareSecondary,
    ],
    queryFn: () =>
      fetchRunComparison(
        token as string,
        resolvedComparePrimary as string,
        resolvedCompareSecondary
      ),
    enabled: Boolean(
      token && runsViewTab === 'comparison' && resolvedComparePrimary
    ),
    staleTime: 15_000,
    retry: 1,
  });

  const handleCompareSelected = (): void => {
    if (selectedRunIds.length === 2) {
      setComparePair({
        primary: selectedRunIds[0] as string,
        secondary: selectedRunIds[1] as string,
      });
    } else if (selectedRunIds.length === 1) {
      setComparePair({
        primary: selectedRunIds[0] as string,
        secondary: null,
      });
    } else if (rollup?.latestBaseline && rollup?.latestPatched) {
      setComparePair({
        primary: rollup.latestBaseline.run_id,
        secondary: rollup.latestPatched.run_id,
      });
    } else if (latestReady) {
      setComparePair({
        primary: latestReady.run_id,
        secondary: null,
      });
    }
    setRunsViewTab('comparison');
  };

  const pagedRuns = useMemo(() => {
    const start = (safePage - 1) * pageSize;
    return filteredRuns.slice(start, start + pageSize);
  }, [filteredRuns, safePage, pageSize]);

  const latestReady =
    rollup?.latestPatched ??
    rollup?.latestBaseline ??
    rollup?.latestRun ??
    null;

  const renderRunRow = (run: EnrichedRun): ReactElement => {
    const diagHref = `/run?id=${encodeURIComponent(run.run_id)}&tab=diagnosis`;
    const telemetryHref = `/run?id=${encodeURIComponent(run.run_id)}&tab=telemetry`;
    const traceHref = `/run?id=${encodeURIComponent(run.run_id)}&tab=trace`;
    const isSelected = selectedRunIds.includes(run.run_id);
    const canSelect = run.status === 'READY';

    return (
      <tr
        key={run.run_id}
        data-testid={`job-detail-run-row-${run.run_id}`}
        onClick={() => router.push(diagHref)}
        className={`hover:bg-[rgba(128,128,128,0.05)] transition-colors cursor-pointer group ${
          isSelected ? 'bg-[var(--accent-soft)]' : ''
        }`}
      >
        <td
          className="py-3 pl-4 pr-1 w-9"
          onClick={(e) => e.stopPropagation()}
        >
          <input
            type="checkbox"
            checked={isSelected}
            disabled={!canSelect}
            onChange={() => toggleRunSelection(run.run_id)}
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
              {run.variant === 'patched' ? 'OPTIMIZED' : run.variant.toUpperCase()}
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
                disabled={triggerPatchMutation.isPending}
                onClick={() => triggerPatchMutation.mutate(run.run_id)}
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
  };

  if (!jobId || (!jobsQuery.isLoading && !job)) {
    return (
      <AppShell pageLabel="Jobs">
        <div className="optz-page py-12">
          <div className="optz-surface p-8 text-center space-y-3">
            <p className="text-[15px] text-[var(--ink)]">
              Spark job not found.
            </p>
            <Link href="/jobs" className="optz-cta inline-flex">
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Back to Jobs</span>
            </Link>
          </div>
        </div>
      </AppShell>
    );
  }

  const startRow =
    filteredRuns.length === 0 ? 0 : (safePage - 1) * pageSize + 1;
  const endRow = Math.min(filteredRuns.length, safePage * pageSize);

  return (
    <AppShell
      pageLabel="Jobs"
      pageDetail={job?.title ?? jobId}
      activeJobId={job?.job_id ?? jobId}
      activeJobTitle={job?.title ?? jobId}
      activeRunId={activeRunForMemory?.run_id ?? null}
    >
      <div className="optz-page space-y-4">
        {/* Back Link + Job Title Header + Actions */}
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
                runId={activeRunForMemory?.run_id ?? null}
                label="Ask AI · Job"
                variant="accent"
                testId="ask-ai-job-header"
              />

              <button
                type="button"
                onClick={() => void jobRunsQuery.refetch()}
                className="optz-btn-ghost"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                <span>Refresh</span>
              </button>

              {rollup?.latestBaseline && rollup.state !== 'optimized' && (
                <button
                  type="button"
                  disabled={triggerPatchMutation.isPending}
                  onClick={() =>
                    triggerPatchMutation.mutate(
                      rollup.latestBaseline?.run_id as string
                    )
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
                  disabled={triggerBaselineMutation.isPending}
                  onClick={() => triggerBaselineMutation.mutate(job.job_id)}
                  className="optz-cta"
                >
                  <Play className="w-3 h-3 fill-current" />
                  <span>
                    {triggerBaselineMutation.isPending
                      ? 'Starting...'
                      : 'Run Baseline'}
                  </span>
                </button>
              )}
            </div>
          </div>
        </section>

        {/* Job 4-KPI Strip */}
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

        {/* Row 1: Job Run Metrics Bar Chart (7) + Spark Memory & Compute Breakdown (5) */}
        <section className="grid grid-cols-1 xl:grid-cols-12 gap-4 2xl:gap-5">
          <div className="xl:col-span-7">
            <JobRunsChart
              latestBaseline={rollup?.latestBaseline ?? null}
              latestPatched={rollup?.latestPatched ?? null}
              onSelectRun={(runId) =>
                router.push(
                  `/run?id=${encodeURIComponent(runId)}&tab=diagnosis`
                )
              }
            />
          </div>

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
                      onClick={() => setMemVariant(variant)}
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

            {/* 1. Cluster Config First */}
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
                  {formatMemoryMb(
                    memoryBreakdown.executorMemoryMb
                  )} &middot; {actualAllocationSummary.allocatedCores}c
                </div>
                <div className="mono text-[10px] text-[var(--muted)]">
                  Driver {formatMemoryMb(memoryBreakdown.driverMemoryMb)}{' '}
                  &middot; {memoryBreakdown.shufflePartitions} parts
                </div>
              </div>
            </div>

            {/* 2. Actual Consumed vs Allocated Bars (Memory & CPU) */}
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
                        +{formatBytes(actualAllocationSummary.diskSpillBytes)}{' '}
                        spill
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

            {/* 3. Per-Worker Breakdown (if live worker rows exist) */}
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

            {/* Key Runtime Knobs Footer */}
            <div className="pt-2.5 border-t border-[var(--hairline)] flex items-center justify-between gap-2 flex-wrap mono text-[10.5px] text-[var(--muted)]">
              <span>Serializer: {memoryBreakdown.serializer}</span>
              <span>AQE: {memoryBreakdown.aqeEnabled}</span>
              {activeRunForMemory && (
                <span>Run: {activeRunForMemory.run_id}</span>
              )}
            </div>
          </div>
        </section>

        {/* Row 2: All Runs & Comparison Workspace */}
        <section
          className="optz-surface overflow-hidden"
          data-testid="job-runs-paginated-table"
        >
          <div className="p-4 sm:px-5 border-b border-[var(--border)] flex items-center justify-between gap-3 flex-wrap">
            <div className="flex items-center gap-3 flex-wrap">
              <div>
                <div className="optz-eyebrow mb-0.5">
                  <span className="optz-eyebrow-sq" />
                  <span>Execution History</span>
                </div>
                <h2 className="text-[16px] font-normal tracking-[-0.015em] text-[var(--ink)]">
                  Job Runs ({filteredRuns.length})
                </h2>
              </div>

              <div
                className="inline-flex items-center p-0.5 rounded-[6px] border border-[var(--border)] bg-[var(--bg)]"
                role="tablist"
                aria-label="Job runs view"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={runsViewTab === 'runs'}
                  onClick={() => setRunsViewTab('runs')}
                  data-testid="job-tab-all-runs"
                  className={`mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1 rounded-[4px] transition-colors cursor-pointer ${
                    runsViewTab === 'runs'
                      ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                      : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
                  }`}
                >
                  All Runs
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={runsViewTab === 'comparison'}
                  disabled={!latestReady && selectedRunIds.length === 0}
                  onClick={handleCompareSelected}
                  data-testid="job-tab-comparison"
                  className={`mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1 rounded-[4px] inline-flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
                    runsViewTab === 'comparison'
                      ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                      : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
                  }`}
                >
                  <GitCompare className="w-3 h-3" />
                  <span>
                    Comparison
                    {selectedRunIds.length === 2 ? ' (2 selected)' : ''}
                  </span>
                </button>
              </div>

              {runsViewTab === 'runs' && (
                <div
                  className="inline-flex items-center p-0.5 rounded-[6px] border border-[var(--border)] bg-[var(--bg)]"
                  role="group"
                  aria-label="Filter runs by variant"
                >
                  {(
                    [
                      {
                        id: 'latest_pair',
                        label: `Latest Pair (${latestPairRuns.length})`,
                      },
                      { id: 'all', label: `All History (${runCounts.all})` },
                      {
                        id: 'baseline',
                        label: `Baseline (${runCounts.baseline})`,
                      },
                      { id: 'patched', label: `Optimized (${runCounts.patched})` },
                      { id: 'failed', label: `Failed (${runCounts.failed})` },
                    ] as const
                  ).map((tab) => {
                    const active = runFilter === tab.id;
                    return (
                      <button
                        key={tab.id}
                        type="button"
                        onClick={() => setRunFilter(tab.id)}
                        className={`mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1 rounded-[4px] transition-colors cursor-pointer ${
                          active
                            ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                            : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
                        }`}
                      >
                        {tab.label}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {runsViewTab === 'runs' && (
              <div className="flex items-center gap-2.5 flex-wrap">
                <div className="relative w-[220px]">
                  <Search className="w-3.5 h-3.5 text-[var(--muted)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="text"
                    value={runSearch}
                    onChange={(e) => setRunSearch(e.target.value)}
                    placeholder="Filter by run ID..."
                    aria-label="Filter runs by ID"
                    className="optz-input pl-9 h-[32px] text-[12px]"
                  />
                </div>

                {selectedRunIds.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setSelectedRunIds([])}
                    className="mono text-[10px] uppercase tracking-[0.08em] text-[var(--muted)] hover:text-[var(--ink)] cursor-pointer"
                  >
                    Clear ({selectedRunIds.length})
                  </button>
                )}

                <button
                  type="button"
                  disabled={!latestReady && selectedRunIds.length === 0}
                  onClick={handleCompareSelected}
                  data-testid="compare-selected-runs-btn"
                  className={
                    selectedRunIds.length === 2
                      ? 'optz-cta !h-[32px]'
                      : 'optz-btn-ghost !h-[32px] border-[var(--accent-border)] text-[var(--accent)]'
                  }
                >
                  <GitCompare className="w-3.5 h-3.5" />
                  <span>
                    {selectedRunIds.length === 2
                      ? 'Compare Selected (2)'
                      : selectedRunIds.length === 1
                        ? 'Compare Selected (1)'
                        : 'Compare Runs'}
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => setShowConfigDiff((prev) => !prev)}
                  className="optz-btn-ghost !h-[32px]"
                >
                  <Code2 className="w-3.5 h-3.5" />
                  <span>
                    {showConfigDiff ? 'Hide Config Diff' : 'Config Diff'}
                  </span>
                </button>
              </div>
            )}
          </div>

          {runsViewTab === 'comparison' ? (
            <div className="p-4 sm:p-5 bg-[var(--bg)]">
              {jobComparisonQuery.isLoading ? (
                <div className="optz-surface p-8 text-center mono text-[12px] text-[var(--muted)]">
                  Loading before-vs-after run comparison...
                </div>
              ) : jobComparisonQuery.isError ? (
                <div className="optz-surface p-8 text-center space-y-3">
                  <p className="mono text-[12px] text-[var(--warn)]">
                    {jobComparisonQuery.error instanceof Error
                      ? jobComparisonQuery.error.message
                      : 'Unable to load comparison data.'}
                  </p>
                  <button
                    type="button"
                    onClick={() => void jobComparisonQuery.refetch()}
                    className="optz-btn-ghost"
                  >
                    Retry Comparison
                  </button>
                </div>
              ) : jobComparisonQuery.data ? (
                <RunComparisonPanel
                  data={jobComparisonQuery.data}
                  availableRuns={enrichedRuns}
                  onChangePair={(primaryId, secondaryId) => {
                    setComparePair({
                      primary: primaryId,
                      secondary: secondaryId,
                    });
                    setSelectedRunIds(
                      secondaryId ? [primaryId, secondaryId] : [primaryId]
                    );
                  }}
                  onApplyPatch={
                    jobComparisonQuery.data.baseline_run
                      ? () =>
                          triggerPatchMutation.mutate(
                            jobComparisonQuery.data.baseline_run
                              ?.run_id as string
                          )
                      : undefined
                  }
                  applyingPatch={triggerPatchMutation.isPending}
                  canApplyPatch={Boolean(
                    jobComparisonQuery.data.baseline_run &&
                      jobComparisonQuery.data.pair_status === 'baseline_only'
                  )}
                />
              ) : (
                <div className="optz-surface p-8 text-center mono text-[12px] text-[var(--muted)]">
                  Select completed runs in All Runs to compare before and after
                  metrics, configs, and code changes.
                </div>
              )}
            </div>
          ) : (
            <>
              {showConfigDiff && job && (
                <div className="p-4 sm:p-5 border-b border-[var(--border)] bg-[var(--bg)]">
                  <ConfigDiffViewer
                    title={`Target Spark 3.5 Optimization Config (${job.job_id})`}
                    shaclValidated
                    changes={buildPreviewDiff(job)}
                  />
                </div>
              )}

              {pagedRuns.length === 0 ? (
                <div className="p-8 text-center space-y-2">
                  <p className="text-[13.5px] text-[var(--body)]">
                    No runs match the current filter.
                  </p>
                  {runCounts.all === 0 && job && (
                    <button
                      type="button"
                      disabled={triggerBaselineMutation.isPending}
                      onClick={() => triggerBaselineMutation.mutate(job.job_id)}
                      className="optz-cta inline-flex"
                    >
                      <Play className="w-3 h-3 fill-current" />
                      <span>Run First Baseline</span>
                    </button>
                  )}
                </div>
              ) : (
                <>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left border-collapse">
                      <thead>
                        <tr className="border-b border-[var(--border)] bg-[var(--surface-2)] mono text-[9.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
                          <th className="py-2.5 pl-4 pr-1 w-9 font-medium">
                            <span className="sr-only">Select</span>
                          </th>
                          <th className="py-2.5 px-3 font-medium">Run ID</th>
                          <th className="py-2.5 px-3 font-medium">
                            Variant / Status
                          </th>
                          <th className="py-2.5 px-3 font-medium">Duration</th>
                          <th className="py-2.5 px-3 font-medium">
                            Spill / Shuffle
                          </th>
                          <th className="py-2.5 px-2.5 2xl:px-3 font-medium hidden xl:table-cell">
                            CPU / GC
                          </th>
                          <th className="py-2.5 px-2.5 2xl:px-3 font-medium">
                            Diagnosis
                          </th>
                          <th className="py-2.5 px-2.5 2xl:px-3 font-medium hidden 2xl:table-cell">
                            AI Cost
                          </th>
                          <th className="py-2.5 px-4 font-medium text-right">
                            Actions
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--hairline)]">
                        {pagedRuns.map((run) => renderRunRow(run))}
                      </tbody>
                    </table>
                  </div>

                  {/* Pagination Footer */}
                  <div className="px-4 sm:px-5 py-3 border-t border-[var(--border)] flex items-center justify-between gap-3 flex-wrap mono text-[11px] text-[var(--muted)]">
                    <div className="flex items-center gap-3">
                      <span>
                        Showing {startRow}&ndash;{endRow} of{' '}
                        {filteredRuns.length} runs
                      </span>
                      <label className="inline-flex items-center gap-1.5">
                        <span>Rows:</span>
                        <select
                          value={pageSize}
                          onChange={(e) => setPageSize(Number(e.target.value))}
                          className="bg-[var(--bg)] border border-[var(--border)] rounded px-1.5 py-0.5 text-[var(--ink)] cursor-pointer"
                        >
                          {PAGE_SIZE_OPTIONS.map((size) => (
                            <option key={size} value={size}>
                              {size}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>

                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={safePage <= 1}
                        onClick={() => setPage((p) => Math.max(1, p - 1))}
                        className="optz-btn-ghost !h-[28px] !px-2.5 disabled:opacity-40"
                      >
                        <ChevronLeft className="w-3.5 h-3.5" />
                        <span>Prev</span>
                      </button>
                      <span className="px-1.5 text-[var(--ink)]">
                        Page {safePage} / {totalPages}
                      </span>
                      <button
                        type="button"
                        disabled={safePage >= totalPages}
                        onClick={() =>
                          setPage((p) => Math.min(totalPages, p + 1))
                        }
                        className="optz-btn-ghost !h-[28px] !px-2.5 disabled:opacity-40"
                      >
                        <span>Next</span>
                        <ChevronRight className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                </>
              )}
            </>
          )}
        </section>
      </div>
    </AppShell>
  );
}

/**
 * Dedicated scalable Job Details page wrapped in Suspense for static export.
 */
export default function JobDetailPage(): ReactElement {
  return (
    <Suspense
      fallback={
        <AppShell pageLabel="Jobs">
          <div className="w-full max-w-[1480px] mx-auto px-6 lg:px-8 py-12 mono text-[12px] text-[var(--muted)]">
            Loading Job Details...
          </div>
        </AppShell>
      }
    >
      <JobDetailContent />
    </Suspense>
  );
}
