'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft } from 'lucide-react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import {
  Suspense,
  useEffect,
  useMemo,
  useState,
  type ReactElement,
} from 'react';

import { AppShell } from '@/components/AppShell';
import { JobRunsChart } from '@/components/charts/JobRunsChart';
import {
  buildJobRollups,
  computeSparkMemoryBreakdown,
  enrichRuns,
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
  JobAllocationCard,
  computeActualAllocationSummary,
  type MemoryViewVariant,
} from './JobAllocationCard';
import { JobDetailHeader } from './JobDetailHeader';
import {
  JobRunsSection,
  type JobRunsViewTab,
  type RunFilter,
} from './JobRunsSection';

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
    if (!job) return null;
    return buildJobRollups([job], enrichedRuns)[0] ?? null;
  }, [job, enrichedRuns]);

  useEffect(() => {
    if (!rollup || memVariantInitialized) return;
    setMemVariant(rollup.latestPatched ? 'patched' : 'baseline');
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
    return computeSparkMemoryBreakdown({
      ...(job?.resource_configs ?? {}),
      ...variantConfigs,
      ...liveSparkConfigs,
    });
  }, [job, memVariant, runDetailQuery.data]);

  const clusterInfo = clusterQuery.data ?? null;
  const workerMetrics = useMemo(
    () => runDuckdbQuery.data?.executors?.workers ?? [],
    [runDuckdbQuery.data?.executors?.workers]
  );
  const actualTelemetry = runDetailQuery.data?.telemetry_report ?? null;

  const actualAllocationSummary = useMemo(
    () =>
      computeActualAllocationSummary(
        memoryBreakdown,
        workerMetrics,
        actualTelemetry,
        activeRunForMemory
      ),
    [memoryBreakdown, workerMetrics, actualTelemetry, activeRunForMemory]
  );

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

  const runCounts = useMemo(
    () => ({
      all: enrichedRuns.length,
      baseline: enrichedRuns.filter((r) => r.variant === 'baseline').length,
      patched: enrichedRuns.filter((r) => r.variant === 'patched').length,
      failed: enrichedRuns.filter((r) => r.status === 'FAILED').length,
    }),
    [enrichedRuns]
  );

  const latestPairRuns = useMemo<EnrichedRun[]>(() => {
    const picked: EnrichedRun[] = [];
    const seen = new Set<string>();
    const addUnique = (run: EnrichedRun | null | undefined): void => {
      if (run && !seen.has(run.run_id)) {
        seen.add(run.run_id);
        picked.push(run);
      }
    };
    addUnique(
      enrichedRuns.find((r) => r.status !== 'READY' && r.status !== 'FAILED')
    );
    addUnique(rollup?.latestPatched);
    addUnique(rollup?.latestBaseline);
    return picked;
  }, [enrichedRuns, rollup?.latestBaseline, rollup?.latestPatched]);

  const filteredRuns = useMemo(() => {
    const source = runFilter === 'latest_pair' ? latestPairRuns : enrichedRuns;
    const q = runSearch.trim().toLowerCase();
    return source.filter((run) => {
      if (runFilter === 'baseline' && run.variant !== 'baseline') return false;
      if (runFilter === 'patched' && run.variant !== 'patched') return false;
      if (runFilter === 'failed' && run.status !== 'FAILED') return false;
      if (!q) return true;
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
      if (prev.includes(runId)) return prev.filter((id) => id !== runId);
      if (prev.length >= 2) return [prev[1] as string, runId];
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

  const latestReady =
    rollup?.latestPatched ??
    rollup?.latestBaseline ??
    rollup?.latestRun ??
    null;

  const handleCompareSelected = (): void => {
    if (selectedRunIds.length === 2) {
      setComparePair({
        primary: selectedRunIds[0] as string,
        secondary: selectedRunIds[1] as string,
      });
    } else if (selectedRunIds.length === 1) {
      setComparePair({ primary: selectedRunIds[0] as string, secondary: null });
    } else if (rollup?.latestBaseline && rollup?.latestPatched) {
      setComparePair({
        primary: rollup.latestBaseline.run_id,
        secondary: rollup.latestPatched.run_id,
      });
    } else if (latestReady) {
      setComparePair({ primary: latestReady.run_id, secondary: null });
    }
    setRunsViewTab('comparison');
  };

  const pagedRuns = useMemo(() => {
    const start = (safePage - 1) * pageSize;
    return filteredRuns.slice(start, start + pageSize);
  }, [filteredRuns, safePage, pageSize]);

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

  return (
    <AppShell
      pageLabel="Jobs"
      pageDetail={job?.title ?? jobId}
      activeJobId={job?.job_id ?? jobId}
      activeJobTitle={job?.title ?? jobId}
      activeRunId={activeRunForMemory?.run_id ?? null}
    >
      <div className="optz-page space-y-4">
        <JobDetailHeader
          job={job}
          jobId={jobId}
          rollup={rollup}
          latestReady={latestReady}
          activeRunId={activeRunForMemory?.run_id ?? null}
          runCounts={runCounts}
          triggerBaselinePending={triggerBaselineMutation.isPending}
          triggerPatchPending={triggerPatchMutation.isPending}
          onRefresh={() => void jobRunsQuery.refetch()}
          onTriggerBaseline={(targetJobId) =>
            triggerBaselineMutation.mutate(targetJobId)
          }
          onTriggerPatch={(baselineRunId) =>
            triggerPatchMutation.mutate(baselineRunId)
          }
        />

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

          <JobAllocationCard
            memVariant={memVariant}
            onSelectVariant={setMemVariant}
            clusterInfo={clusterInfo}
            memoryBreakdown={memoryBreakdown}
            actualAllocationSummary={actualAllocationSummary}
            workerMetrics={workerMetrics}
            activeRunForMemory={activeRunForMemory}
          />
        </section>

        <JobRunsSection
          job={job}
          jobId={jobId}
          enrichedRuns={enrichedRuns}
          filteredRuns={filteredRuns}
          pagedRuns={pagedRuns}
          latestPairRuns={latestPairRuns}
          latestReady={latestReady}
          runCounts={runCounts}
          runsViewTab={runsViewTab}
          runFilter={runFilter}
          runSearch={runSearch}
          showConfigDiff={showConfigDiff}
          selectedRunIds={selectedRunIds}
          safePage={safePage}
          totalPages={totalPages}
          pageSize={pageSize}
          comparisonLoading={jobComparisonQuery.isLoading}
          comparisonError={
            jobComparisonQuery.isError ? jobComparisonQuery.error : null
          }
          comparisonData={jobComparisonQuery.data}
          triggerBaselinePending={triggerBaselineMutation.isPending}
          triggerPatchPending={triggerPatchMutation.isPending}
          onSelectRunsViewTab={setRunsViewTab}
          onSelectRunFilter={setRunFilter}
          onChangeRunSearch={setRunSearch}
          onToggleConfigDiff={() => setShowConfigDiff((prev) => !prev)}
          onToggleRunSelection={toggleRunSelection}
          onClearSelectedRuns={() => setSelectedRunIds([])}
          onCompareSelected={handleCompareSelected}
          onChangeComparePair={(primaryId, secondaryId) => {
            setComparePair({ primary: primaryId, secondary: secondaryId });
            setSelectedRunIds(
              secondaryId ? [primaryId, secondaryId] : [primaryId]
            );
          }}
          onRetryComparison={() => void jobComparisonQuery.refetch()}
          onNavigateRun={(href) => router.push(href)}
          onTriggerBaseline={(targetJobId) =>
            triggerBaselineMutation.mutate(targetJobId)
          }
          onTriggerPatch={(baselineRunId) =>
            triggerPatchMutation.mutate(baselineRunId)
          }
          onChangePage={setPage}
          onChangePageSize={setPageSize}
        />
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
