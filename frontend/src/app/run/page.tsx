'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Activity,
  ArrowLeft,
  Layers,
  ShieldCheck,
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
import { CitationDrawer } from '@/components/CitationDrawer';
import { StagesList } from '@/components/StagesList';
import { computeSparkMemoryBreakdown } from '@/lib/analytics';
import {
  fetchArchitectureDuckDB,
  fetchClusterInfo,
  fetchJobsCatalog,
  fetchRunComparison,
  fetchRunDetail,
  triggerApplyPatchAndRerun,
} from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { formatDurationMs, formatRatio, formatUsd } from '@/lib/format';
import type {
  AgentTraceEvent,
  CitationSpan,
  ConfigChange,
  ConfigScope,
} from '@/lib/types';

import { RunDiagnosisTab } from './RunDiagnosisTab';
import { RunStepper, stageRank } from './RunStepper';
import { RunTraceTab } from './RunTraceTab';
import { useRunEventStream } from './useRunEventStream';

type DiagnosisTab = 'diagnosis' | 'telemetry' | 'trace';

function parseTabParam(raw: string | null): DiagnosisTab {
  if (raw === 'telemetry' || raw === 'trace' || raw === 'diagnosis') {
    return raw;
  }
  return 'diagnosis';
}

function RunDiagnosisContent(): ReactElement {
  const { token } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const queryClient = useQueryClient();

  const runId = searchParams.get('id') ?? '';
  const tabParam = searchParams.get('tab');
  const [activeTab, setActiveTab] = useState<DiagnosisTab>(() =>
    parseTabParam(tabParam)
  );
  const [selectedCitation, setSelectedCitation] = useState<CitationSpan | null>(
    null
  );

  useEffect(() => {
    setActiveTab(parseTabParam(tabParam));
  }, [tabParam, runId]);

  const jobsQuery = useQuery({
    queryKey: ['jobs-catalog'],
    queryFn: () => fetchJobsCatalog(token as string),
    enabled: Boolean(token),
    staleTime: 60_000,
  });

  const clusterQuery = useQuery({
    queryKey: ['cluster-info'],
    queryFn: () => fetchClusterInfo(token as string),
    enabled: Boolean(token),
    staleTime: 30_000,
    retry: 1,
  });

  const detailQuery = useQuery({
    queryKey: ['run-detail', runId],
    queryFn: () => fetchRunDetail(token as string, runId),
    enabled: Boolean(token && runId),
    refetchInterval: (query) => {
      const currentStatus = query.state.data?.run.status;
      if (currentStatus === 'READY' || currentStatus === 'FAILED') {
        return false;
      }
      return 2000;
    },
  });

  const polledStatus = detailQuery.data?.run.status;
  const { liveStatus, liveTraces } = useRunEventStream(
    token,
    runId,
    polledStatus,
    queryClient
  );

  const currentStatus = useMemo(() => {
    if (polledStatus === 'READY' || polledStatus === 'FAILED') {
      return polledStatus;
    }
    if (liveStatus === 'READY' || liveStatus === 'FAILED') {
      return liveStatus;
    }
    if (polledStatus && liveStatus) {
      return stageRank(polledStatus) >= stageRank(liveStatus)
        ? polledStatus
        : liveStatus;
    }
    return liveStatus ?? polledStatus ?? 'QUEUED';
  }, [liveStatus, polledStatus]);
  const isTerminal = currentStatus === 'READY' || currentStatus === 'FAILED';

  useEffect(() => {
    if (polledStatus === 'READY' || polledStatus === 'FAILED') {
      void queryClient.invalidateQueries({ queryKey: ['runs-dashboard'] });
      void queryClient.invalidateQueries({ queryKey: ['job-runs'] });
    }
  }, [polledStatus, queryClient]);

  const duckdbQuery = useQuery({
    queryKey: ['run-duckdb', runId],
    queryFn: () => fetchArchitectureDuckDB(token as string, runId),
    enabled: Boolean(
      token &&
      runId &&
      detailQuery.data?.telemetry_report !== null &&
      detailQuery.data?.telemetry_report !== undefined
    ),
  });

  const comparisonDetailQuery = useQuery({
    queryKey: ['run-comparison-inline', runId],
    queryFn: () => fetchRunComparison(token as string, runId),
    enabled: Boolean(
      token &&
      runId &&
      detailQuery.data?.run.variant === 'patched' &&
      detailQuery.data?.run.status === 'READY'
    ),
    staleTime: 30_000,
  });

  const applyPatchMutation = useMutation({
    mutationFn: () => triggerApplyPatchAndRerun(token as string, runId),
    onSuccess: (resp) => {
      void queryClient.invalidateQueries({ queryKey: ['runs-dashboard'] });
      void queryClient.invalidateQueries({ queryKey: ['job-runs'] });
      router.push(`/run?id=${encodeURIComponent(resp.run_id)}`);
    },
  });

  const detail = detailQuery.data;
  const telemetry = detail?.telemetry_report ?? null;
  const diagnosis = detail?.diagnosis_report ?? null;
  const comparison = detail?.comparison ?? null;
  const comparisonDetail = comparisonDetailQuery.data ?? null;
  const traces = useMemo<AgentTraceEvent[]>(() => {
    if (detail && detail.trace_events.length > 0) {
      return detail.trace_events;
    }
    return liveTraces;
  }, [detail, liveTraces]);

  const swarmSkipped = useMemo<boolean>(() => {
    if (currentStatus !== 'READY') return false;
    if (
      traces.some(
        (t) =>
          t.event_type === 'swarm_skipped' ||
          t.agent_name === 'fast_healthy_summary' ||
          t.agent_name === 'diagnostics_gate'
      )
    ) {
      return true;
    }
    return (
      (detail?.run.cost_usd ?? 0) === 0 &&
      (detail?.run.total_tokens ?? 0) === 0 &&
      (diagnosis?.root_causes.length ?? 0) === 0 &&
      diagnosis?.patch === null
    );
  }, [
    currentStatus,
    traces,
    detail?.run.cost_usd,
    detail?.run.total_tokens,
    diagnosis,
  ]);

  const appliedPatchChanges = useMemo<ConfigChange[]>(() => {
    const items = comparisonDetail?.config_fix.changes ?? [];
    return items.map((item) => ({
      config_key: item.config_key,
      current_value: item.before_value,
      recommended_value: item.after_value,
      scope: (item.scope === 'STATIC' ? 'STATIC' : 'RUNTIME') as ConfigScope,
      rationale: item.rationale,
      doc_anchor: item.doc_anchor,
    }));
  }, [comparisonDetail]);

  const jobSpec = useMemo(
    () =>
      (jobsQuery.data ?? []).find((j) => j.job_id === detail?.run.job_id) ??
      null,
    [jobsQuery.data, detail?.run.job_id]
  );

  const workerRows = useMemo(
    () => duckdbQuery.data?.executors?.workers ?? [],
    [duckdbQuery.data?.executors?.workers]
  );
  const cluster = clusterQuery.data ?? null;
  const runMemConfig = useMemo(
    () => computeSparkMemoryBreakdown(telemetry?.spark_configs ?? {}),
    [telemetry?.spark_configs]
  );
  const peakConsumedBytes = useMemo(
    () =>
      workerRows.reduce(
        (maxVal, w) => Math.max(maxVal, w.peak_execution_memory_bytes),
        0
      ),
    [workerRows]
  );

  if (!runId) {
    return (
      <AppShell>
        <div className="optz-page py-12 space-y-4">
          <p className="mono text-[12px] text-[var(--muted)]">
            No run identifier selected.
          </p>
          <Link href="/jobs" className="optz-cta">
            Return to Jobs
          </Link>
        </div>
      </AppShell>
    );
  }

  const backToJobHref = detail?.run.job_id
    ? `/jobs/detail?job=${encodeURIComponent(detail.run.job_id)}`
    : '/jobs';

  return (
    <AppShell
      activeRunId={runId}
      activeJobId={detail?.run.job_id ?? null}
      activeJobTitle={jobSpec?.title ?? detail?.run.job_id ?? null}
      pageDetail={runId}
    >
      <div className="sticky top-[50px] 2xl:top-[56px] z-30 -mt-4 xl:-mt-5 2xl:-mt-6 mb-4 border-b border-[var(--border)] bg-[var(--bg)]">
        <div className="optz-page py-2 flex items-center justify-between gap-2.5 flex-wrap">
          <div className="flex items-center gap-2.5 flex-wrap min-w-0">
            <Link
              href={backToJobHref}
              className="inline-flex items-center gap-1 mono text-[10.5px] uppercase tracking-[0.1em] text-[var(--muted)] hover:text-[var(--ink)] shrink-0"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Job</span>
            </Link>
            <span className="text-[var(--subtle)]">/</span>
            <h1 className="text-[17px] font-medium tracking-[-0.02em] text-[var(--ink)] truncate">
              {jobSpec?.title ?? detail?.run.job_id ?? runId}
            </h1>
            <span
              className={
                detail?.run.variant === 'patched'
                  ? 'optz-tag accent'
                  : 'optz-tag'
              }
            >
              {detail?.run.variant === 'patched'
                ? 'OPTIMIZED'
                : (detail?.run.variant ?? 'baseline').toUpperCase()}
            </span>
            {diagnosis?.verified && (
              <span
                className="optz-tag accent"
                data-testid="critic-verified-badge"
              >
                <ShieldCheck className="w-3 h-3" />
                <span>{swarmSkipped ? 'CLEAN RUN' : 'VERIFIED'}</span>
              </span>
            )}
            {comparison && (
              <span className="optz-tag accent">
                {formatRatio(comparison.speedup_ratio)} FASTER
              </span>
            )}
            <span className="mono text-[10.5px] text-[var(--muted)] hidden xl:inline">
              {formatDurationMs(detail?.run.duration_ms ?? 0)} &middot;{' '}
              {formatUsd(detail?.run.cost_usd ?? 0)}
            </span>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <div
              className="inline-flex items-center p-0.5 rounded-[6px] border border-[var(--border)] bg-[var(--surface)]"
              role="tablist"
            >
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'diagnosis'}
                onClick={() => setActiveTab('diagnosis')}
                data-testid="tab-diagnosis"
                className={`mono text-[10px] uppercase tracking-[0.09em] px-2.5 py-1 rounded-[4px] inline-flex items-center gap-1.5 cursor-pointer transition-colors ${
                  activeTab === 'diagnosis'
                    ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                    : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
                }`}
              >
                <Sparkles className="w-3 h-3" />
                <span>Root Cause &amp; Fix</span>
              </button>

              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'telemetry'}
                onClick={() => setActiveTab('telemetry')}
                data-testid="tab-telemetry"
                className={`mono text-[10px] uppercase tracking-[0.09em] px-2.5 py-1 rounded-[4px] inline-flex items-center gap-1.5 cursor-pointer transition-colors ${
                  activeTab === 'telemetry'
                    ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                    : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
                }`}
              >
                <Layers className="w-3 h-3" />
                <span>Stages</span>
              </button>

              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'trace'}
                onClick={() => setActiveTab('trace')}
                data-testid="tab-trace"
                className={`mono text-[10px] uppercase tracking-[0.09em] px-2.5 py-1 rounded-[4px] inline-flex items-center gap-1.5 cursor-pointer transition-colors ${
                  activeTab === 'trace'
                    ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                    : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
                }`}
              >
                <Activity className="w-3 h-3" />
                <span>Trace ({traces.length})</span>
              </button>
            </div>

            <AskAITriggerButton
              scope="current_run"
              runId={runId}
              jobId={detail?.run.job_id ?? null}
              jobTitle={jobSpec?.title ?? detail?.run.job_id ?? null}
              label="Ask AI · Run"
              variant="accent"
              testId="ask-ai-run-header"
            />

            {detail?.run.parent_run_id && (
              <Link
                href={`/run?id=${encodeURIComponent(detail.run.parent_run_id)}`}
                className="optz-btn-ghost !h-[30px]"
              >
                <span>Baseline</span>
              </Link>
            )}

            {detail?.run.variant !== 'patched' && (
              <button
                type="button"
                disabled={!isTerminal || applyPatchMutation.isPending}
                onClick={() => applyPatchMutation.mutate()}
                data-testid="apply-patch-rerun-btn"
                className="optz-cta !h-[30px]"
              >
                <Zap className="w-3.5 h-3.5" />
                <span>
                  {applyPatchMutation.isPending
                    ? 'Optimizing...'
                    : 'Optimize & Re-Run'}
                </span>
              </button>
            )}
          </div>
        </div>
      </div>

      <div className="optz-page space-y-4">
        <RunStepper currentStatus={currentStatus} swarmSkipped={swarmSkipped} />

        {detail?.error_message && (
          <div className="px-4 py-3 rounded-[6px] border border-[var(--warn-border)] bg-[var(--warn-soft)] text-[var(--warn)] mono text-[12px]">
            {detail.error_message}
          </div>
        )}

        {activeTab === 'diagnosis' && (
          <RunDiagnosisTab
            cluster={cluster}
            runMemConfig={runMemConfig}
            telemetry={telemetry}
            diagnosis={diagnosis}
            comparison={comparison}
            comparisonDetail={comparisonDetail}
            detail={detail}
            workerRows={workerRows}
            peakConsumedBytes={peakConsumedBytes}
            appliedPatchChanges={appliedPatchChanges}
            onSelectCitation={setSelectedCitation}
          />
        )}

        {activeTab === 'telemetry' && (
          <section className="space-y-4" data-testid="panel-telemetry">
            {!telemetry ? (
              <div className="optz-surface p-8 text-center mono text-[12px] text-[var(--muted)]">
                Waiting for Spark stage telemetry...
              </div>
            ) : (
              <StagesList
                runId={runId}
                fallbackStages={telemetry.top_stages}
                hasTelemetry={Boolean(telemetry)}
              />
            )}
          </section>
        )}

        {activeTab === 'trace' && <RunTraceTab traces={traces} />}
      </div>

      <CitationDrawer
        citation={selectedCitation}
        onClose={() => setSelectedCitation(null)}
      />
    </AppShell>
  );
}

/**
 * Clean Run Diagnosis workspace with slim sticky header, 2 focused charts,
 * unified Root Cause & Patch layout, and natural full-page scrolling.
 */
export default function RunDiagnosisPage(): ReactElement {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center bg-[var(--bg)] mono text-[11px] uppercase tracking-[0.12em] text-[var(--muted)]">
          Loading Run Workspace...
        </div>
      }
    >
      <RunDiagnosisContent />
    </Suspense>
  );
}
