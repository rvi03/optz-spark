'use client';

import { CheckCircle2, Cpu } from 'lucide-react';
import type { ReactElement } from 'react';

import { stripInternalCodes } from '@/lib/analytics';
import { formatDurationMs, formatTimestamp, formatUsd } from '@/lib/format';
import type { AgentTraceEvent } from '@/lib/types';

interface RunTraceTabProps {
  traces: readonly AgentTraceEvent[];
}

/**
 * Multi-agent trace inspector separating LLM steps from zero-cost deterministic
 * DuckDB, Neo4j, Qdrant, and PySHACL steps.
 */
export function RunTraceTab({ traces }: RunTraceTabProps): ReactElement {
  const llmSteps = traces.filter((e) => e.token_count > 0 || e.cost_usd > 0);
  const deterministicCount = traces.length - llmSteps.length;
  const totalTok = llmSteps.reduce((s, e) => s + e.token_count, 0);
  const totalCost = llmSteps.reduce((s, e) => s + e.cost_usd, 0);

  return (
    <section className="space-y-3.5" data-testid="panel-trace">
      {traces.length === 0 ? (
        <div className="optz-surface p-8 text-center mono text-[12px] text-[var(--muted)]">
          Waiting for LangGraph multi-agent steps...
        </div>
      ) : (
        <>
          <div className="optz-surface px-4 py-2.5 flex items-center justify-between gap-3 flex-wrap mono text-[11px] text-[var(--muted)]">
            <span>
              {traces.length} steps &middot;{' '}
              <span className="text-[var(--accent)]">
                {llmSteps.length} LLM call
                {llmSteps.length === 1 ? '' : 's'} ({totalTok.toLocaleString()}{' '}
                tok &middot; {formatUsd(totalCost)})
              </span>{' '}
              &middot; {deterministicCount} deterministic tool / SHACL step
              {deterministicCount === 1 ? '' : 's'} (no LLM)
            </span>
            <span className="text-[10px] uppercase tracking-[0.08em]">
              SQL / Neo4j / Qdrant / PySHACL run with zero LLM tokens
            </span>
          </div>

          <div className="optz-surface divide-y divide-[var(--hairline)] overflow-hidden">
            {traces.map((ev, idx) => {
              const isCritic = ev.agent_name.toLowerCase().includes('critic');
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
                          className={isCritic ? 'optz-tag accent' : 'optz-tag'}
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
                          <span className="optz-tag accent">LLM CALL</span>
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
                      <span className="text-[var(--subtle)]">no LLM cost</span>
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
  );
}
