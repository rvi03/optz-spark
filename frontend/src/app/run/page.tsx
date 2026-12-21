'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Activity,
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  CheckCircle2,
  Cpu,
  Layers,
  Minus,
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
import { ConfigDiffViewer } from '@/components/ConfigDiffViewer';
import { StagesList } from '@/components/StagesList';
import {
  WorkerCpuAllocationChart,
  WorkerMemoryAllocationChart,
} from '@/components/charts/WorkerMetricsChart';
import {
  computeSparkMemoryBreakdown,
  formatMemoryMb,
  getBottleneckLabel,
  getRuleLabel,
  stripInternalCodes,
} from '@/lib/analytics';
import {
  buildRunEventsUrlWithTicket,
  createRunStreamTicket,
  fetchArchitectureDuckDB,
  fetchClusterInfo,
  fetchJobsCatalog,
  fetchRunComparison,
  fetchRunDetail,
  triggerApplyPatchAndRerun,
} from '@/lib/api';
import { useAuth } from '@/lib/auth';
import {
  formatBytes,
  formatDurationMs,
  formatRatio,
  formatTimestamp,
  formatUsd,
} from '@/lib/format';
import type {
  AgentTraceEvent,
  CitationSpan,
  ConfigChange,
  ConfigScope,
  RunSseEnvelope,
} from '@/lib/types';

type DiagnosisTab = 'diagnosis' | 'telemetry' | 'trace';

const STEPPER_STAGES: readonly { key: string; idx: string; label: string }[] = [
  { key: 'SPARK_RUNNING', idx: '01', label: 'Spark Running' },
  { key: 'LOGS_PARSED', idx: '02', label: 'Logs Parsed' },
  { key: 'AGENTS_DIAGNOSING', idx: '03', label: 'Agents Diagnosing' },
  { key: 'READY', idx: '04', label: 'Ready' },
];

function stageRank(status: string): number {
  switch (status) {
    case 'SPARK_RUNNING':
      return 0;
    case 'LOGS_PARSED':
      return 1;
    case 'AGENTS_DIAGNOSING':
      return 2;
    case 'READY':
      return 3;
    default:
      return -1;
  }
}

function severityBadgeClass(severity: string): string {
  if (severity === 'CRITICAL' || severity === 'HIGH') {
    return 'optz-tag warn';
  }
  return 'optz-tag accent';
}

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
  const [liveStatus, setLiveStatus] = useState<string | null>(null);
  const [liveTraces, setLiveTraces] = useState<AgentTraceEvent[]>([]);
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

  useEffect(() => {
    setLiveStatus(null);
    setLiveTraces([]);
  }, [runId]);

  useEffect(() => {
    if (!token || !runId) {
      return undefined;
    }
    if (
      detailQuery.data?.run.status === 'READY' ||
      detailQuery.data?.run.status === 'FAILED'
    ) {
      return undefined;
    }

    let disposed = false;
    let terminalReached = false;
    let source: EventSource | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;
    const maxAttempts = 5;

    const cleanupSource = (): void => {
      if (source !== null) {
        source.close();
        source = null;
      }
      if (reconnectTimer !== null) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
    };

    const handleEnvelope = (raw: string): void => {
      try {
        const envelope = JSON.parse(raw) as RunSseEnvelope;
        const data = envelope.data ?? {};
        if (typeof data.status === 'string') {
          setLiveStatus(data.status);
        }
        if (envelope.event === 'agent_step') {
          const trace = data as unknown as AgentTraceEvent;
          if (typeof trace.agent_name === 'string') {
            setLiveTraces((prev) => {
              const exists = prev.some(
                (item) =>
                  item.step_index === trace.step_index &&
                  item.agent_name === trace.agent_name
              );
              return exists ? prev : [...prev, trace];
            });
          }
        }
        if (envelope.event === 'complete' || envelope.event === 'error') {
          terminalReached = true;
          void queryClient.invalidateQueries({
            queryKey: ['run-detail', runId],
          });
          void queryClient.invalidateQueries({
            queryKey: ['run-duckdb', runId],
          });
          void queryClient.invalidateQueries({ queryKey: ['runs-dashboard'] });
          void queryClient.invalidateQueries({ queryKey: ['job-runs'] });
          cleanupSource();
        }
      } catch {
        // Ignore malformed SSE keep-alive payloads.
      }
    };

    const scheduleReconnect = (): void => {
      if (disposed || terminalReached || attempt >= maxAttempts) {
        return;
      }
      const delayMs = Math.min(1000 * 2 ** attempt, 16000);
      attempt += 1;
      reconnectTimer = setTimeout(() => {
        void connect();
      }, delayMs);
    };

    const connect = async (): Promise<void> => {
      if (disposed || terminalReached) {
        return;
      }
      try {
        const ticketResp = await createRunStreamTicket(token, runId);
        if (disposed || terminalReached) {
          return;
        }
        const url = buildRunEventsUrlWithTicket(runId, ticketResp.ticket);
        const es = new EventSource(url);
        source = es;

        const onStage = (ev: MessageEvent<string>): void =>
          handleEnvelope(ev.data);
        const onAgent = (ev: MessageEvent<string>): void =>
          handleEnvelope(ev.data);
        const onComplete = (ev: MessageEvent<string>): void =>
          handleEnvelope(ev.data);
        const onServerErr = (ev: MessageEvent<string>): void => {
          if (typeof ev.data === 'string' && ev.data.length > 0) {
            handleEnvelope(ev.data);
          }
        };

        es.onopen = (): void => {
          attempt = 0;
        };
        es.onerror = (): void => {
          es.close();
          if (source === es) {
            source = null;
          }
          scheduleReconnect();
        };

        es.addEventListener('stage', onStage as EventListener);
        es.addEventListener('agent_step', onAgent as EventListener);
        es.addEventListener('complete', onComplete as EventListener);
        es.addEventListener('error', onServerErr as EventListener);
      } catch {
        scheduleReconnect();
      }
    };

    void connect();

    return () => {
      disposed = true;
      cleanupSource();
    };
  }, [token, runId, detailQuery.data?.run.status, queryClient]);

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
    if (currentStatus !== 'READY') {
      return false;
    }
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

  const activeStepIndex = stageRank(currentStatus);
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
      {/* Slim Sticky Run Action & Tab Bar (Natural Full-Page Scroll, No Trapped Box) */}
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

      {/* Main Content Container */}
      <div className="optz-page space-y-4">
        {/* Connected Natural Pipeline Flow */}
        <section
          className="optz-surface px-4 py-3"
          data-testid="sse-progress-stepper"
          aria-label="Run execution flow"
        >
          <ol className="flex items-center justify-between gap-2 overflow-x-auto">
            {STEPPER_STAGES.map((step, idx) => {
              const isFailed = currentStatus === 'FAILED';
              const skipped =
                step.key === 'AGENTS_DIAGNOSING' && swarmSkipped;
              const done =
                !skipped &&
                (currentStatus === 'READY' ||
                  (!isFailed && activeStepIndex > idx));
              const active = !skipped && !isFailed && activeStepIndex === idx;
              const failedHere =
                isFailed &&
                (activeStepIndex >= 0 ? activeStepIndex === idx : idx === 0);
              const isLast = idx === STEPPER_STAGES.length - 1;
              const connectorDone =
                currentStatus === 'READY' ||
                (!isFailed && activeStepIndex > idx);

              return (
                <li
                  key={step.key}
                  className={`flex items-center ${isLast ? 'shrink-0' : 'flex-1 min-w-0'}`}
                >
                  <div className="inline-flex items-center gap-2.5 shrink-0">
                    <span
                      className={`w-6 h-6 rounded-full border inline-flex items-center justify-center mono text-[10px] shrink-0 transition-colors ${
                        skipped
                          ? 'border-dashed border-[var(--border-strong)] bg-[var(--bg)] text-[var(--muted)]'
                          : done
                            ? 'border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)]'
                            : failedHere
                              ? 'border-[var(--warn-border)] bg-[var(--warn-soft)] text-[var(--warn)]'
                              : active
                                ? 'border-[var(--accent)] bg-[var(--surface-2)] text-[var(--ink)]'
                                : 'border-[var(--border)] bg-[var(--bg)] text-[var(--muted)]'
                      }`}
                    >
                      {skipped ? (
                        <Minus className="w-3.5 h-3.5" strokeWidth={2} />
                      ) : done ? (
                        <Check className="w-3.5 h-3.5" strokeWidth={2.2} />
                      ) : failedHere ? (
                        <AlertCircle className="w-3.5 h-3.5" />
                      ) : active ? (
                        <span className="w-2 h-2 rounded-full bg-[var(--accent)] animate-pulse" />
                      ) : (
                        step.idx
                      )}
                    </span>

                    <div className="flex flex-col leading-tight">
                      <span
                        className={`text-[12px] font-medium whitespace-nowrap ${
                          skipped
                            ? 'text-[var(--muted)]'
                            : done
                              ? 'text-[var(--ink)]'
                              : failedHere
                                ? 'text-[var(--warn)]'
                                : active
                                  ? 'text-[var(--ink)]'
                                  : 'text-[var(--muted)]'
                        }`}
                      >
                        {step.label}
                      </span>
                      <span
                        className={`mono text-[9.5px] uppercase tracking-[0.08em] ${
                          skipped
                            ? 'text-[var(--muted)]'
                            : done
                              ? 'text-[var(--accent)]'
                              : failedHere
                                ? 'text-[var(--warn)]'
                                : active
                                  ? 'text-[var(--accent)]'
                                  : 'text-[var(--subtle)]'
                        }`}
                      >
                        {skipped
                          ? 'Skipped ($0)'
                          : done
                            ? 'Done'
                            : failedHere
                              ? 'Failed'
                              : active
                                ? 'Running'
                                : 'Pending'}
                      </span>
                    </div>
                  </div>

                  {!isLast && (
                    <div
                      className="flex-1 min-w-[28px] mx-3 flex items-center"
                      aria-hidden="true"
                    >
                      <span
                        className={`flex-1 border-t ${
                          connectorDone
                            ? 'border-[var(--accent-border)]'
                            : 'border-dashed border-[var(--border-strong)]'
                        }`}
                      />
                      <ArrowRight
                        className={`w-3.5 h-3.5 -ml-1 shrink-0 ${
                          connectorDone
                            ? 'text-[var(--accent)]'
                            : 'text-[var(--subtle)]'
                        }`}
                        strokeWidth={1.75}
                      />
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
        </section>

        {detail?.error_message && (
          <div className="px-4 py-3 rounded-[6px] border border-[var(--warn-border)] bg-[var(--warn-soft)] text-[var(--warn)] mono text-[12px]">
            {detail.error_message}
          </div>
        )}

        {/* TAB 1: ROOT CAUSE & FIX (CLUSTER CONFIG + ALLOCATED VS CONSUMED + UNIFIED DIAGNOSIS) */}
        {activeTab === 'diagnosis' && (
          <section className="space-y-5" data-testid="panel-diagnosis">
            {/* Cluster Config & Allocation Summary Strip (FIRST THING YOU SEE) */}
            <div
              className="optz-kpi-strip"
              data-testid="run-cluster-config-strip"
            >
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
                  {cluster?.master_url ?? 'spark://spark-master:7077'} &middot;
                  Spark {telemetry?.application.spark_version ?? '3.5'}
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
                  executor cores &middot; {runMemConfig.shufflePartitions}{' '}
                  partitions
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
                  {formatBytes(
                    telemetry?.efficiency.total_disk_spill_bytes ?? 0
                  )}{' '}
                  &middot; Shuffle{' '}
                  {formatBytes(
                    telemetry?.efficiency.total_shuffle_write_bytes ?? 0
                  )}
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

            {/* 2 Side-by-Side Allocated vs Consumed Worker Charts (Memory + CPU) */}
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 2xl:gap-5">
              <div className="xl:col-span-6">
                <WorkerMemoryAllocationChart
                  workers={workerRows}
                  telemetry={telemetry}
                />
              </div>
              <div className="xl:col-span-6">
                <WorkerCpuAllocationChart
                  workers={workerRows}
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
                {/* LEFT (6): ONE UNIFIED ROOT CAUSE CARD */}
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
                          comparisonDetail.what_happened.resolved_bottlenecks
                            .length > 0 && (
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
                              {Object.entries(rc.evidence_metrics).map(
                                ([k, v]) => (
                                  <span key={k} className="optz-tag">
                                    {k}: {String(v)}
                                  </span>
                                )
                              )}
                            </div>
                          )}

                          {rc.citations.length > 0 && (
                            <div className="flex items-center gap-2 flex-wrap pt-1">
                              {rc.citations.map((cite, cIdx) => (
                                <button
                                  key={`${cite.doc_file}-${cite.section_anchor}-${cIdx}`}
                                  type="button"
                                  onClick={() => setSelectedCitation(cite)}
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

                {/* RIGHT (6): VERIFIED CONFIG PATCH + NOTES */}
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
                                {diagnosis.patch.code_rewrites.map(
                                  (rw, idx) => (
                                    <li key={idx}>{rw}</li>
                                  )
                                )}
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
                                      {t.risk_level} &middot;{' '}
                                      {t.impacted_resource}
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
                        changes={appliedPatchChanges}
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
        )}

        {/* TAB 2: GITHUB-STYLE SCALABLE STAGES LIST (BUILT FOR 1,000+ STAGES) */}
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

        {/* TAB 3: AGENT TRACE (CLEAR LLM vs DETERMINISTIC TOOL SEPARATION) */}
        {activeTab === 'trace' && (
          <section className="space-y-3.5" data-testid="panel-trace">
            {traces.length === 0 ? (
              <div className="optz-surface p-8 text-center mono text-[12px] text-[var(--muted)]">
                Waiting for LangGraph multi-agent steps...
              </div>
            ) : (
              <>
                {(() => {
                  const llmSteps = traces.filter(
                    (e) => e.token_count > 0 || e.cost_usd > 0
                  );
                  const deterministicCount = traces.length - llmSteps.length;
                  const totalTok = llmSteps.reduce(
                    (s, e) => s + e.token_count,
                    0
                  );
                  const totalCost = llmSteps.reduce(
                    (s, e) => s + e.cost_usd,
                    0
                  );
                  return (
                    <div className="optz-surface px-4 py-2.5 flex items-center justify-between gap-3 flex-wrap mono text-[11px] text-[var(--muted)]">
                      <span>
                        {traces.length} steps &middot;{' '}
                        <span className="text-[var(--accent)]">
                          {llmSteps.length} LLM call
                          {llmSteps.length === 1 ? '' : 's'} (
                          {totalTok.toLocaleString()} tok &middot;{' '}
                          {formatUsd(totalCost)})
                        </span>{' '}
                        &middot; {deterministicCount} deterministic tool / SHACL
                        step{deterministicCount === 1 ? '' : 's'} (no LLM)
                      </span>
                      <span className="text-[10px] uppercase tracking-[0.08em]">
                        SQL / Neo4j / Qdrant / PySHACL run with zero LLM tokens
                      </span>
                    </div>
                  );
                })()}

                <div className="optz-surface divide-y divide-[var(--hairline)] overflow-hidden">
                  {traces.map((ev, idx) => {
                    const isCritic = ev.agent_name
                      .toLowerCase()
                      .includes('critic');
                    const usedLlm = ev.token_count > 0 || ev.cost_usd > 0;
                    return (
                      <div
                        key={`${ev.step_index}-${ev.agent_name}-${idx}`}
                        className="p-4 flex items-start justify-between gap-4 flex-wrap hover:bg-[rgba(128,128,128,0.03)]"
                      >
                        <div className="flex items-start gap-3.5 min-w-0">
                          <span className="mono text-[11px] text-[var(--muted)] pt-0.5 w-6 shrink-0">
                            {String(ev.step_index).padStart(2, '0')}
                          </span>
                          <div className="space-y-1 min-w-0">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span
                                className={
                                  isCritic ? 'optz-tag accent' : 'optz-tag'
                                }
                              >
                                <Cpu className="w-3 h-3" />
                                <span>{ev.agent_name}</span>
                              </span>
                              <span className="optz-tag">{ev.event_type}</span>
                              {ev.tool_name && (
                                <span className="optz-tag accent">
                                  MCP: {ev.tool_name}
                                </span>
                              )}
                              {usedLlm ? (
                                <span className="optz-tag accent">
                                  LLM CALL
                                </span>
                              ) : (
                                <span className="optz-tag">
                                  DETERMINISTIC &middot; NO LLM
                                </span>
                              )}
                            </div>
                            <p className="text-[13px] text-[var(--body)]">
                              {stripInternalCodes(ev.summary)}
                            </p>
                          </div>
                        </div>

                        <div className="mono text-[11px] text-[var(--muted)] flex items-center gap-3 shrink-0">
                          <span>{formatDurationMs(ev.latency_ms)}</span>
                          {usedLlm ? (
                            <>
                              <span className="text-[var(--accent)]">
                                {ev.token_count.toLocaleString()} tok
                              </span>
                              <span className="text-[var(--ink)]">
                                {formatUsd(ev.cost_usd)}
                              </span>
                            </>
                          ) : (
                            <span className="text-[var(--subtle)]">
                              no LLM cost
                            </span>
                          )}
                          <span>{formatTimestamp(ev.timestamp)}</span>
                          {isCritic && (
                            <CheckCircle2 className="w-3.5 h-3.5 text-[var(--accent)]" />
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </>
            )}
          </section>
        )}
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
