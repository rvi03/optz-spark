'use client';

import { useQuery } from '@tanstack/react-query';
import {
  Database,
  Lock,
  Network,
  SearchCode,
  type LucideIcon,
} from 'lucide-react';
import { useState, type FormEvent, type ReactElement } from 'react';

import { AppShell } from '@/components/AppShell';
import { CitationDrawer } from '@/components/CitationDrawer';
import { RagComponentPanel } from '@/components/components-explorer/RagComponentPanel';
import { DuckDBTelemetryGraph } from '@/components/graphs/DuckDBTelemetryGraph';
import { OntologyConflictGraph } from '@/components/graphs/OntologyConflictGraph';
import {
  fetchArchitectureOntology,
  fetchArchitectureRag,
  fetchArchitectureTelemetrySchema,
} from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { DEFAULT_ONTOLOGY_SNAPSHOT } from '@/lib/ontology-blueprint';
import { DEFAULT_TELEMETRY_BLUEPRINT } from '@/lib/telemetry-blueprint';
import type { CitationSpan } from '@/lib/types';

type ComponentLayer = 'telemetry' | 'ontology' | 'rag';

const COMPONENT_TABS: readonly {
  id: ComponentLayer;
  name: string;
  icon: LucideIcon;
}[] = [
  { id: 'telemetry', name: 'Event Telemetry', icon: Database },
  { id: 'ontology', name: 'Spark Ontology', icon: Network },
  { id: 'rag', name: 'Hybrid RAG', icon: SearchCode },
];

/**
 * Full-viewport, icon-first Components Explorer covering Event Telemetry,
 * Spark Ontology, and Hybrid RAG without duplicating per-job run views.
 */
export default function ComponentsPage(): ReactElement {
  const { token } = useAuth();
  const [activeLayer, setActiveLayer] = useState<ComponentLayer>('telemetry');
  const [ragInput, setRagInput] = useState<string>(
    'spark.sql.adaptive.skewJoin.enabled'
  );
  const [ragQueryText, setRagQueryText] = useState<string>(
    'spark.sql.adaptive.skewJoin.enabled'
  );
  const [selectedCitation, setSelectedCitation] = useState<CitationSpan | null>(
    null
  );

  const telemetrySchemaQuery = useQuery({
    queryKey: ['arch-telemetry-schema'],
    queryFn: () => fetchArchitectureTelemetrySchema(token as string),
    enabled: Boolean(token && activeLayer === 'telemetry'),
    retry: false,
    staleTime: 5 * 60 * 1000,
  });

  const telemetryBlueprint =
    telemetrySchemaQuery.data ?? DEFAULT_TELEMETRY_BLUEPRINT;

  const ontologyQuery = useQuery({
    queryKey: ['arch-ontology'],
    queryFn: () => fetchArchitectureOntology(token as string),
    enabled: Boolean(token && activeLayer === 'ontology'),
    retry: false,
    staleTime: 5 * 60 * 1000,
  });

  const ontologySnapshot = ontologyQuery.data ?? DEFAULT_ONTOLOGY_SNAPSHOT;

  const ragQuery = useQuery({
    queryKey: ['arch-rag', ragQueryText],
    queryFn: () => fetchArchitectureRag(token as string, ragQueryText, 5),
    enabled: Boolean(token && activeLayer === 'rag'),
    retry: false,
  });

  const handleRagSearch = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    if (ragInput.trim().length >= 2) {
      setRagQueryText(ragInput.trim());
    }
  };

  const handleRagQuickQuery = (query: string): void => {
    setRagInput(query);
    setRagQueryText(query);
  };

  const activeBadge = (() => {
    switch (activeLayer) {
      case 'telemetry':
        return `${telemetryBlueprint.table_count} TABLES · ${telemetryBlueprint.total_columns} COLS · ${telemetryBlueprint.rule_count} RULES`;
      case 'ontology':
        return `${ontologySnapshot.source.toUpperCase()} · ${ontologySnapshot.conflicts.length} CONFLICTS · ${ontologySnapshot.dependencies.length} DEPS`;
      case 'rag':
        return '11 SPARK 3.5 DOCS · QDRANT RRF';
    }
  })();

  return (
    <AppShell pageLabel="Components" fitViewport>
      <div className="flex-1 min-h-0 w-full px-3.5 xl:px-5 2xl:px-7 py-3 flex flex-col xl:overflow-hidden">
        <div className="optz-surface flex-1 min-h-0 flex flex-col overflow-hidden">
          {/* Single Slim Fit-to-Screen Icon Tab Bar */}
          <div
            className="px-3.5 py-2 border-b border-[var(--border)] flex items-center justify-between gap-3 flex-wrap shrink-0"
            data-testid="components-rail"
          >
            <div
              className="inline-flex items-center p-0.5 rounded-[6px] border border-[var(--border)] bg-[var(--bg)] flex-wrap"
              role="tablist"
              aria-label="Platform components"
            >
              {COMPONENT_TABS.map((step) => {
                const isActive = activeLayer === step.id;
                const TabIcon = step.icon;
                return (
                  <button
                    key={step.id}
                    type="button"
                    role="tab"
                    aria-selected={isActive}
                    onClick={() => setActiveLayer(step.id)}
                    data-testid={`component-tab-${step.id}`}
                    className={`inline-flex items-center gap-1.5 mono text-[10.5px] uppercase tracking-[0.07em] px-2.5 py-1.5 rounded-[5px] transition-colors cursor-pointer ${
                      isActive
                        ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                        : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
                    }`}
                  >
                    <TabIcon className="w-3.5 h-3.5 shrink-0" />
                    <span>{step.name}</span>
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <span className="optz-tag hidden md:inline-flex">
                {activeBadge}
              </span>
              <span className="optz-tag accent" data-testid="read-only-badge">
                <Lock className="w-3 h-3" />
                <span>READ-ONLY</span>
              </span>
            </div>
          </div>

          {/* 01 · EVENT TELEMETRY */}
          {activeLayer === 'telemetry' && (
            <section
              className="flex-1 min-h-0 flex flex-col overflow-hidden"
              data-testid="inspector-telemetry"
            >
              <DuckDBTelemetryGraph
                pipelineSteps={telemetryBlueprint.pipeline_steps}
                tables={telemetryBlueprint.tables}
                rules={telemetryBlueprint.rules}
              />
            </section>
          )}

          {/* 02 · SPARK ONTOLOGY */}
          {activeLayer === 'ontology' && (
            <section
              className="flex-1 min-h-0 flex flex-col overflow-hidden"
              data-testid="inspector-ontology"
            >
              <OntologyConflictGraph
                source={ontologySnapshot.source}
                sparkVersion={ontologySnapshot.spark_version}
                stats={ontologySnapshot.stats}
                dependencies={ontologySnapshot.dependencies}
                conflicts={ontologySnapshot.conflicts}
              />
            </section>
          )}

          {/* 03 · HYBRID RAG */}
          {activeLayer === 'rag' && (
            <RagComponentPanel
              ragInput={ragInput}
              activeQuery={ragQueryText}
              onRagInputChange={setRagInput}
              onSearchSubmit={handleRagSearch}
              onQuickQuery={handleRagQuickQuery}
              onInspectCitation={setSelectedCitation}
              isLoading={ragQuery.isLoading}
              data={ragQuery.data}
            />
          )}
        </div>
      </div>

      <CitationDrawer
        citation={selectedCitation}
        onClose={() => setSelectedCitation(null)}
      />
    </AppShell>
  );
}
