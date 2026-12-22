'use client';

import {
  ArrowLeft,
  ArrowRight,
  ChevronDown,
  ChevronRight,
  Flame,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { useState, type ReactElement } from 'react';

import type { getGlyphSwatches } from '@/components/architecture/ArchGlyphs';
import type { OntologyConflictEdge, OntologyDependencyEdge } from '@/lib/types';

import {
  NODE_STYLE,
  shortConfigKey,
  type InspectorTab,
  type NeoEdge,
  type NeoNode,
  type OntologyTopicGraph,
} from './types';

interface NeighborRelation {
  edge: NeoEdge;
  neighbor: NeoNode | null;
}

interface OntologyNodeInspectorProps {
  inspectorTab: InspectorTab;
  onSelectTab: (tab: InspectorTab) => void;
  selectedNode: NeoNode | null;
  selectedRelations: {
    outgoing: NeighborRelation[];
    incoming: NeighborRelation[];
  };
  topic: OntologyTopicGraph | undefined;
  stats: Record<string, number>;
  conflicts: readonly OntologyConflictEdge[];
  dependencies: readonly OntologyDependencyEdge[];
  swatches: ReturnType<typeof getGlyphSwatches>;
  onSelectNode: (nodeId: string) => void;
}

/**
 * Right-side docked inspector showing Neo4j node properties, neighbor hops,
 * read-only Cypher traversal, and collapsible PySHACL conflict/dependency rules.
 */
export function OntologyNodeInspector({
  inspectorTab,
  onSelectTab,
  selectedNode,
  selectedRelations,
  topic,
  stats,
  conflicts,
  dependencies,
  swatches,
  onSelectNode,
}: OntologyNodeInspectorProps): ReactElement {
  const [conflictsOpen, setConflictsOpen] = useState<boolean>(true);
  const [dependenciesOpen, setDependenciesOpen] = useState<boolean>(false);

  const selectedMeta = selectedNode ? NODE_STYLE[selectedNode.nodeType] : null;
  const SelectedIcon = selectedMeta?.icon ?? Flame;
  const selectedSwatch = selectedMeta
    ? swatches[selectedMeta.tone]
    : swatches.sage;

  return (
    <div className="lg:col-span-4 min-h-0 flex flex-col bg-[var(--surface)] overflow-hidden">
      <div className="px-4 py-2 border-b border-[var(--hairline)] bg-[var(--bg)] flex items-center justify-between gap-2 shrink-0">
        <div className="inline-flex items-center p-0.5 rounded-[5px] border border-[var(--border)] bg-[var(--surface)]">
          <button
            type="button"
            onClick={() => onSelectTab('node')}
            className={`mono text-[10px] uppercase tracking-[0.07em] px-2.5 py-1 rounded-[4px] cursor-pointer transition-colors ${
              inspectorTab === 'node'
                ? 'bg-[var(--accent-soft)] text-[var(--accent)]'
                : 'text-[var(--muted)] hover:text-[var(--ink)]'
            }`}
          >
            Node &amp; Cypher
          </button>
          <button
            type="button"
            onClick={() => onSelectTab('shacl')}
            className={`mono text-[10px] uppercase tracking-[0.07em] px-2.5 py-1 rounded-[4px] cursor-pointer transition-colors ${
              inspectorTab === 'shacl'
                ? 'bg-[var(--accent-soft)] text-[var(--accent)]'
                : 'text-[var(--muted)] hover:text-[var(--ink)]'
            }`}
          >
            SHACL Rules ({conflicts.length + dependencies.length})
          </button>
        </div>
        <span className="mono text-[9.5px] text-[var(--accent)]">
          PySHACL 100%
        </span>
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto p-5 space-y-4">
        {inspectorTab === 'node' && selectedNode ? (
          <div className="space-y-4" data-testid="neo4j-node-inspector">
            <div className="flex items-start gap-3">
              <span
                className="w-10 h-10 rounded-full inline-flex items-center justify-center shrink-0"
                style={{
                  background: selectedSwatch.halo,
                  border: `2px solid ${selectedSwatch.ink}`,
                  color: selectedSwatch.ink,
                }}
              >
                <SelectedIcon className="w-4 h-4" />
              </span>
              <div className="min-w-0 space-y-1">
                <span
                  className="inline-block mono text-[9.5px] px-2 py-0.5 rounded-full"
                  style={{
                    background: selectedSwatch.halo,
                    color: selectedSwatch.ink,
                  }}
                >
                  {selectedMeta?.badge}
                </span>
                <h3 className="text-[15px] font-medium text-[var(--ink)] leading-snug break-words">
                  {selectedNode.fullName}
                </h3>
              </div>
            </div>

            <p className="text-[12.5px] text-[var(--body)] leading-relaxed">
              {selectedNode.description}
            </p>

            <div className="rounded-[6px] border border-[var(--border)] bg-[var(--bg)] divide-y divide-[var(--hairline)] mono text-[11px]">
              {Object.entries(selectedNode.properties).map(([k, v]) => (
                <div
                  key={k}
                  className="px-3 py-2 flex items-center justify-between gap-2"
                >
                  <span className="text-[var(--muted)]">{k}</span>
                  <span className="text-[var(--ink)] truncate">{v}</span>
                </div>
              ))}
            </div>

            {selectedRelations.outgoing.length > 0 && (
              <div className="space-y-1.5">
                <div className="mono text-[9.5px] uppercase tracking-[0.1em] text-[var(--muted)] flex items-center gap-1">
                  <ArrowRight className="w-3 h-3 text-[var(--accent)]" />
                  <span>Outgoing Relationships</span>
                </div>
                <div className="space-y-1.5">
                  {selectedRelations.outgoing.map(({ edge, neighbor }) => {
                    if (!neighbor) return null;
                    const nMeta = NODE_STYLE[neighbor.nodeType];
                    const NIcon = nMeta.icon;
                    const nSw = swatches[nMeta.tone];
                    return (
                      <button
                        key={edge.id}
                        type="button"
                        onClick={() => onSelectNode(neighbor.id)}
                        className="w-full p-2.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] hover:border-[var(--border-strong)] flex items-center gap-2.5 text-left cursor-pointer transition-colors"
                      >
                        <span
                          className="w-7 h-7 rounded-full inline-flex items-center justify-center shrink-0"
                          style={{
                            background: nSw.halo,
                            border: `1.5px solid ${nSw.edge}`,
                            color: nSw.ink,
                          }}
                        >
                          <NIcon className="w-3.5 h-3.5" />
                        </span>
                        <div className="min-w-0 flex-1">
                          <div className="mono text-[9.5px] text-[var(--accent)]">
                            -[:{edge.relation}]-&gt;
                          </div>
                          <div className="mono text-[11.5px] text-[var(--ink)] truncate">
                            {neighbor.label}
                          </div>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {selectedRelations.incoming.length > 0 && (
              <div className="space-y-1.5">
                <div className="mono text-[9.5px] uppercase tracking-[0.1em] text-[var(--muted)] flex items-center gap-1">
                  <ArrowLeft className="w-3 h-3 text-[var(--warn)]" />
                  <span>Incoming Relationships</span>
                </div>
                <div className="space-y-1.5">
                  {selectedRelations.incoming.map(({ edge, neighbor }) => {
                    if (!neighbor) return null;
                    const nMeta = NODE_STYLE[neighbor.nodeType];
                    const NIcon = nMeta.icon;
                    const nSw = swatches[nMeta.tone];
                    return (
                      <button
                        key={edge.id}
                        type="button"
                        onClick={() => onSelectNode(neighbor.id)}
                        className="w-full p-2.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] hover:border-[var(--border-strong)] flex items-center gap-2.5 text-left cursor-pointer transition-colors"
                      >
                        <span
                          className="w-7 h-7 rounded-full inline-flex items-center justify-center shrink-0"
                          style={{
                            background: nSw.halo,
                            border: `1.5px solid ${nSw.edge}`,
                            color: nSw.ink,
                          }}
                        >
                          <NIcon className="w-3.5 h-3.5" />
                        </span>
                        <div className="min-w-0 flex-1">
                          <div className="mono text-[9.5px] text-[var(--muted)]">
                            &lt;-[:{edge.relation}]-
                          </div>
                          <div className="mono text-[11.5px] text-[var(--ink)] truncate">
                            {neighbor.label}
                          </div>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {topic && (
              <div className="space-y-1.5 pt-1">
                <div className="mono text-[9.5px] uppercase tracking-[0.1em] text-[var(--muted)]">
                  Read-Only Neo4j Cypher Traversal
                </div>
                <div className="p-3 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] mono text-[10.5px] text-[var(--accent)] leading-relaxed break-words">
                  {topic.cypher}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-4" data-testid="neo4j-shacl-inspector">
            <div className="space-y-1.5">
              <div className="mono text-[9.5px] uppercase tracking-[0.1em] text-[var(--muted)]">
                Neo4j :Ontology_* Nodes
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                {Object.entries(stats).map(([lbl, count]) => (
                  <div
                    key={lbl}
                    className="px-2.5 py-2 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] flex items-center justify-between gap-2"
                  >
                    <span className="mono text-[10px] text-[var(--muted)] truncate">
                      {lbl.replace('Ontology_', '')}
                    </span>
                    <span className="mono text-[12.5px] font-medium text-[var(--ink)]">
                      {count}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-[7px] border border-[var(--border)] bg-[var(--bg)] overflow-hidden">
              <button
                type="button"
                onClick={() => setConflictsOpen((prev) => !prev)}
                aria-expanded={conflictsOpen}
                data-testid="shacl-toggle-conflicts"
                className="w-full px-3 py-2.5 flex items-center justify-between gap-2 bg-[var(--surface)] hover:bg-[var(--surface-2)] transition-colors cursor-pointer"
              >
                <span className="mono text-[10px] uppercase tracking-[0.1em] text-[var(--warn)] flex items-center gap-1.5">
                  <ShieldAlert className="w-3.5 h-3.5" />
                  <span>Conflict Guardrails</span>
                </span>
                <span className="inline-flex items-center gap-1.5 mono text-[10px] text-[var(--muted)]">
                  <span className="px-1.5 py-0.5 rounded-[4px] bg-[var(--warn-soft)] text-[var(--warn)]">
                    {conflicts.length}
                  </span>
                  {conflictsOpen ? (
                    <ChevronDown className="w-3.5 h-3.5" />
                  ) : (
                    <ChevronRight className="w-3.5 h-3.5" />
                  )}
                </span>
              </button>

              {conflictsOpen && (
                <div className="p-2.5 space-y-1.5 border-t border-[var(--hairline)]">
                  {conflicts.map((c) => (
                    <div
                      key={c.id}
                      className="p-2.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--surface)] space-y-1"
                    >
                      <div className="mono text-[11px] text-[var(--warn)] break-all">
                        {shortConfigKey(c.source)} &lt;-&gt;{' '}
                        {shortConfigKey(c.target)}
                      </div>
                      <div className="mono text-[10px] text-[var(--muted)]">
                        {c.conflict_type} &middot; {c.invariant}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-[7px] border border-[var(--border)] bg-[var(--bg)] overflow-hidden">
              <button
                type="button"
                onClick={() => setDependenciesOpen((prev) => !prev)}
                aria-expanded={dependenciesOpen}
                data-testid="shacl-toggle-dependencies"
                className="w-full px-3 py-2.5 flex items-center justify-between gap-2 bg-[var(--surface)] hover:bg-[var(--surface-2)] transition-colors cursor-pointer"
              >
                <span className="mono text-[10px] uppercase tracking-[0.1em] text-[var(--accent)] flex items-center gap-1.5">
                  <ShieldCheck className="w-3.5 h-3.5" />
                  <span>Dependency Rules</span>
                </span>
                <span className="inline-flex items-center gap-1.5 mono text-[10px] text-[var(--muted)]">
                  <span className="px-1.5 py-0.5 rounded-[4px] bg-[var(--accent-soft)] text-[var(--accent)]">
                    {dependencies.length}
                  </span>
                  {dependenciesOpen ? (
                    <ChevronDown className="w-3.5 h-3.5" />
                  ) : (
                    <ChevronRight className="w-3.5 h-3.5" />
                  )}
                </span>
              </button>

              {dependenciesOpen && (
                <div className="p-2.5 space-y-1.5 border-t border-[var(--hairline)]">
                  {dependencies.map((d) => (
                    <div
                      key={d.id}
                      className="p-2.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--surface)] space-y-1"
                    >
                      <div className="mono text-[11px] text-[var(--accent)] break-all">
                        {shortConfigKey(d.source)} -&gt;{' '}
                        {shortConfigKey(d.target)}
                      </div>
                      <div className="mono text-[10px] text-[var(--muted)]">
                        {d.condition}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
