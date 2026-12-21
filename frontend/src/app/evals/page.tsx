'use client';

import { useQuery } from '@tanstack/react-query';
import {
  Bot,
  Database,
  History,
  LayoutGrid,
  Lock,
  Network,
  Plug,
  SearchCode,
  ShieldCheck,
  type LucideIcon,
} from 'lucide-react';
import { useMemo, useState, type ReactElement } from 'react';

import { AppShell } from '@/components/AppShell';
import { ComponentEvalPanel } from '@/components/evals/ComponentEvalPanel';
import { OverviewEvalPanel } from '@/components/evals/OverviewEvalPanel';
import { fetchEvalsGolden, fetchEvalsLatest } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import {
  EVAL_COMPONENTS,
  resolveComponentEval,
  type EvalComponentId,
  type EvalTabId,
} from '@/lib/eval-components';

const COMPONENT_TAB_ICONS: Record<EvalTabId, LucideIcon> = {
  overview: LayoutGrid,
  mcp: Plug,
  agents: Bot,
  rag: SearchCode,
  ontology: Network,
  memory: History,
  telemetry: Database,
  guardrails: ShieldCheck,
};

/**
 * Strictly read-only Component-Based Evaluation Scorecard covering MCP Servers,
 * Agent Swarm, Hybrid RAG, Spark Ontology, Bi-Temporal Memory, Event Telemetry,
 * and Ask AI & Guardrails.
 */
export default function EvalsScorecardPage(): ReactElement {
  const { token } = useAuth();
  const [activeTab, setActiveTab] = useState<EvalTabId>('overview');

  const latestQuery = useQuery({
    queryKey: ['evals-latest'],
    queryFn: () => fetchEvalsLatest(token as string),
    enabled: Boolean(token),
  });

  const goldenQuery = useQuery({
    queryKey: ['evals-golden'],
    queryFn: () => fetchEvalsGolden(token as string),
    enabled: Boolean(token),
  });

  const scorecard = latestQuery.data?.scorecard ?? null;
  const goldenCases = goldenQuery.data?.cases ?? [];

  const resolvedComponents = useMemo(
    () => EVAL_COMPONENTS.map((spec) => resolveComponentEval(spec, scorecard)),
    [scorecard]
  );

  const selectedComponent = useMemo(
    () =>
      activeTab === 'overview'
        ? null
        : (resolvedComponents.find((c) => c.spec.id === activeTab) ?? null),
    [activeTab, resolvedComponents]
  );

  const handleSelectComponent = (id: EvalComponentId): void => {
    setActiveTab(id);
    if (typeof window !== 'undefined') {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  };

  const tabs: readonly {
    id: EvalTabId;
    label: string;
    passed: boolean | null;
  }[] = [
    {
      id: 'overview',
      label: 'Overview',
      passed: scorecard ? scorecard.overall_passed : null,
    },
    ...resolvedComponents.map((c) => ({
      id: c.spec.id as EvalTabId,
      label: c.spec.name,
      passed: scorecard ? c.passed : null,
    })),
  ];

  const pageDetail = selectedComponent ? selectedComponent.spec.name : null;

  return (
    <AppShell pageLabel="Evals" pageDetail={pageDetail}>
      <div className="optz-page space-y-5">
        {/* Page Header */}
        <section className="flex items-end justify-between gap-4 flex-wrap">
          <div className="space-y-1.5">
            <div className="optz-eyebrow">
              <span className="optz-eyebrow-sq" />
              <span>Pydantic Evals &middot; Component-Level Quality Gates</span>
            </div>
            <h1 className="optz-title">Component Evaluation Scorecard</h1>
            <p className="optz-subtitle max-w-[68ch]">
              Evaluation gates organized by Optz-Spark application component:
              MCP Servers, Agent Swarm, Hybrid RAG, Spark Ontology, Bi-Temporal
              Memory, Event Telemetry, and Ask AI Guardrails.
            </p>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <span className="optz-tag accent">
              <Lock className="w-3 h-3" />
              <span>READ-ONLY GATE</span>
            </span>
            <span className="optz-tag" data-testid="eval-framework-badge">
              <span>
                {(scorecard?.framework ?? 'pydantic-evals').toUpperCase()}
              </span>
            </span>
          </div>
        </section>

        {/* Application Component Tab Switcher */}
        <section
          className="optz-surface px-3 py-2 flex items-center justify-between gap-3 flex-wrap"
          data-testid="eval-component-tabs"
        >
          <div
            className="inline-flex items-center p-0.5 rounded-[6px] border border-[var(--border)] bg-[var(--bg)] flex-wrap gap-0.5"
            role="tablist"
            aria-label="Evaluated application components"
          >
            {tabs.map((tab) => {
              const Icon = COMPONENT_TAB_ICONS[tab.id];
              const isActive = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  onClick={() => setActiveTab(tab.id)}
                  data-testid={`eval-tab-${tab.id}`}
                  className={`inline-flex items-center gap-1.5 mono text-[10.5px] uppercase tracking-[0.07em] px-2.5 py-1.5 rounded-[5px] transition-colors cursor-pointer ${
                    isActive
                      ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                      : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5 shrink-0" />
                  <span>{tab.label}</span>
                  {tab.id !== 'overview' && tab.passed !== null && (
                    <span
                      className={`w-[5.5px] h-[5.5px] rounded-full shrink-0 ${
                        tab.passed ? 'bg-[var(--accent)]' : 'bg-[var(--warn)]'
                      }`}
                      aria-hidden="true"
                    />
                  )}
                </button>
              );
            })}
          </div>
        </section>

        {/* Active View: Overview or Selected Component */}
        {activeTab === 'overview' || !selectedComponent ? (
          <OverviewEvalPanel
            scorecard={scorecard}
            isLoading={latestQuery.isLoading}
            resolvedComponents={resolvedComponents}
            goldenCases={goldenCases}
            onSelectComponent={handleSelectComponent}
          />
        ) : (
          <ComponentEvalPanel
            evalData={selectedComponent}
            goldenCases={goldenCases}
            hasScorecard={Boolean(scorecard)}
          />
        )}
      </div>
    </AppShell>
  );
}
