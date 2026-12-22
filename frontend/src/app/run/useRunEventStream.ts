'use client';

import type { QueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { buildRunEventsUrlWithTicket, createRunStreamTicket } from '@/lib/api';
import type { AgentTraceEvent, RunSseEnvelope } from '@/lib/types';

interface UseRunEventStreamResult {
  liveStatus: string | null;
  liveTraces: AgentTraceEvent[];
}

/**
 * Subscribe to a run's single-use-ticket SSE stream with exponential backoff
 * reconnects until a terminal READY or FAILED state is reached.
 */
export function useRunEventStream(
  token: string | null,
  runId: string,
  polledStatus: string | undefined,
  queryClient: QueryClient
): UseRunEventStreamResult {
  const [liveStatus, setLiveStatus] = useState<string | null>(null);
  const [liveTraces, setLiveTraces] = useState<AgentTraceEvent[]>([]);

  useEffect(() => {
    setLiveStatus(null);
    setLiveTraces([]);
  }, [runId]);

  useEffect(() => {
    if (!token || !runId) {
      return undefined;
    }
    if (polledStatus === 'READY' || polledStatus === 'FAILED') {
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
  }, [token, runId, polledStatus, queryClient]);

  return { liveStatus, liveTraces };
}
