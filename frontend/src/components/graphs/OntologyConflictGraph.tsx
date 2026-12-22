'use client';

import { Maximize2, ZoomIn, ZoomOut } from 'lucide-react';
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
  type ReactElement,
  type WheelEvent as ReactWheelEvent,
} from 'react';

import {
  ArchGlyph,
  getGlyphSwatches,
} from '@/components/architecture/ArchGlyphs';
import { useTheme } from '@/lib/theme';
import type { OntologyConflictEdge, OntologyDependencyEdge } from '@/lib/types';

import {
  OntologyGraphEdges,
  OntologyGraphLegend,
} from './ontology/OntologyGraphPrimitives';
import { OntologyNodeInspector } from './ontology/OntologyNodeInspector';
import { TOPIC_GRAPHS } from './ontology/topics';
import {
  CANVAS_H,
  CANVAS_W,
  NODE_STYLE,
  type InspectorTab,
  type NeoNode,
  type TopicId,
} from './ontology/types';

interface OntologyConflictGraphProps {
  source: string;
  sparkVersion: string;
  stats: Record<string, number>;
  dependencies: readonly OntologyDependencyEdge[];
  conflicts: readonly OntologyConflictEdge[];
}

/**
 * Clean, full-brightness Neo4j Circular Knowledge Graph organized by focused Spark 3.5 topics.
 * Zero dimmed/disabled nodes, zero tangled overlaps, draggable circles, and docked inspector.
 */
export function OntologyConflictGraph({
  source,
  sparkVersion,
  stats,
  dependencies,
  conflicts,
}: OntologyConflictGraphProps): ReactElement {
  const { mode } = useTheme();
  const dark = mode === 'dark';
  const swatches = getGlyphSwatches(dark);

  const [topicId, setTopicId] = useState<TopicId>('bn01');
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>('node');
  const [selectedNodeId, setSelectedNodeId] = useState<string>('rc-bn01');
  const [zoom, setZoom] = useState<number>(1);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [dragPositions, setDragPositions] = useState<
    Record<string, { x: number; y: number }>
  >({});

  const svgRef = useRef<SVGSVGElement | null>(null);
  const dragRef = useRef<{
    kind: 'node' | 'pan';
    nodeId?: string;
    startX: number;
    startY: number;
    origX: number;
    origY: number;
  } | null>(null);

  const topic = useMemo(
    () => TOPIC_GRAPHS.find((t) => t.id === topicId) ?? TOPIC_GRAPHS[0],
    [topicId]
  );

  useEffect(() => {
    if (!topic) return;
    setDragPositions({});
    setZoom(1);
    setPan({ x: 0, y: 0 });
    setSelectedNodeId(topic.defaultSelectedId);
  }, [topic]);

  const nodes = useMemo(
    () =>
      (topic?.nodes ?? []).map((n) => {
        const moved = dragPositions[n.id];
        return moved ? { ...n, x: moved.x, y: moved.y } : n;
      }),
    [topic, dragPositions]
  );

  const nodeById = useMemo(() => {
    const map = new Map<string, NeoNode>();
    for (const n of nodes) {
      map.set(n.id, n);
    }
    return map;
  }, [nodes]);

  const edges = useMemo(() => topic?.edges ?? [], [topic]);
  const selectedNode = nodeById.get(selectedNodeId) ?? nodes[0] ?? null;

  const selectedRelations = useMemo(() => {
    if (!selectedNode) {
      return { outgoing: [], incoming: [] };
    }
    const outgoing = edges
      .filter((e) => e.source === selectedNode.id)
      .map((e) => ({ edge: e, neighbor: nodeById.get(e.target) ?? null }))
      .filter((item) => item.neighbor !== null);
    const incoming = edges
      .filter((e) => e.target === selectedNode.id)
      .map((e) => ({ edge: e, neighbor: nodeById.get(e.source) ?? null }))
      .filter((item) => item.neighbor !== null);
    return { outgoing, incoming };
  }, [selectedNode, edges, nodeById]);

  const clientToSvgScale = (): number => {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) return 1;
    return CANVAS_W / rect.width / zoom;
  };

  const handleCanvasMouseDown = (e: ReactMouseEvent<SVGSVGElement>): void => {
    if ((e.target as HTMLElement).closest('[data-neo4j-node="true"]')) {
      return;
    }
    dragRef.current = {
      kind: 'pan',
      startX: e.clientX,
      startY: e.clientY,
      origX: pan.x,
      origY: pan.y,
    };
  };

  const handleNodeMouseDown = (
    e: ReactMouseEvent<SVGGElement>,
    node: NeoNode
  ): void => {
    e.stopPropagation();
    dragRef.current = {
      kind: 'node',
      nodeId: node.id,
      startX: e.clientX,
      startY: e.clientY,
      origX: node.x,
      origY: node.y,
    };
  };

  const handleMouseMove = (e: ReactMouseEvent<SVGSVGElement>): void => {
    const drag = dragRef.current;
    if (!drag) return;
    const scale = clientToSvgScale();
    const dx = (e.clientX - drag.startX) * scale;
    const dy = (e.clientY - drag.startY) * scale;
    if (drag.kind === 'pan') {
      setPan({ x: drag.origX + dx, y: drag.origY + dy });
    } else if (drag.kind === 'node' && drag.nodeId) {
      const id = drag.nodeId;
      setDragPositions((prev) => ({
        ...prev,
        [id]: { x: drag.origX + dx, y: drag.origY + dy },
      }));
    }
  };

  const handleMouseUp = (): void => {
    dragRef.current = null;
  };

  const handleWheel = (e: ReactWheelEvent<SVGSVGElement>): void => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.08 : 0.92;
    setZoom((z) =>
      Math.max(0.65, Math.min(1.9, Number((z * factor).toFixed(2))))
    );
  };

  return (
    <div
      className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 overflow-hidden"
      data-testid="ontology-conflict-graph"
    >
      <div className="lg:col-span-8 min-h-[380px] lg:min-h-0 flex flex-col border-b lg:border-b-0 lg:border-r border-[var(--border)] bg-[var(--bg)] relative overflow-hidden">
        <div className="px-3.5 py-2 border-b border-[var(--hairline)] bg-[var(--surface)] flex items-center justify-between gap-2 flex-wrap shrink-0">
          <div className="flex items-center gap-1.5 flex-wrap">
            {TOPIC_GRAPHS.map((item) => {
              const active = item.id === topicId;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setTopicId(item.id)}
                  data-testid={`ontology-topic-${item.id}`}
                  className={`mono text-[10px] px-2.5 py-1 rounded-[5px] border transition-colors cursor-pointer ${
                    active
                      ? 'bg-[var(--accent-soft)] text-[var(--accent)] border-[var(--accent-border)]'
                      : 'bg-[var(--bg)] text-[var(--muted)] border-[var(--hairline)] hover:text-[var(--ink)] hover:border-[var(--border-strong)]'
                  }`}
                >
                  {item.shortLabel}
                </button>
              );
            })}
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() =>
                setZoom((z) => Math.min(1.9, Number((z * 1.15).toFixed(2))))
              }
              aria-label="Zoom in"
              className="w-6 h-6 rounded-[4px] border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-[var(--ink)] inline-flex items-center justify-center cursor-pointer"
            >
              <ZoomIn className="w-3 h-3" />
            </button>
            <button
              type="button"
              onClick={() =>
                setZoom((z) => Math.max(0.65, Number((z * 0.87).toFixed(2))))
              }
              aria-label="Zoom out"
              className="w-6 h-6 rounded-[4px] border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-[var(--ink)] inline-flex items-center justify-center cursor-pointer"
            >
              <ZoomOut className="w-3 h-3" />
            </button>
            <button
              type="button"
              onClick={() => {
                setZoom(1);
                setPan({ x: 0, y: 0 });
                setDragPositions({});
              }}
              aria-label="Reset view"
              className="w-6 h-6 rounded-[4px] border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-[var(--ink)] inline-flex items-center justify-center cursor-pointer"
            >
              <Maximize2 className="w-3 h-3" />
            </button>
          </div>
        </div>

        <div className="flex-1 min-h-0 relative overflow-hidden">
          <svg
            ref={svgRef}
            viewBox={`0 0 ${CANVAS_W} ${CANVAS_H}`}
            preserveAspectRatio="xMidYMid meet"
            className="w-full h-full block select-none cursor-grab active:cursor-grabbing"
            onMouseDown={handleCanvasMouseDown}
            onMouseMove={handleMouseMove}
            onMouseUp={handleMouseUp}
            onMouseLeave={handleMouseUp}
            onWheel={handleWheel}
          >
            <defs>
              {[
                { id: 'neo-arr-sage', color: swatches.sage.edge },
                { id: 'neo-arr-terracotta', color: swatches.terracotta.edge },
                { id: 'neo-arr-plum', color: swatches.plum.edge },
                { id: 'neo-arr-teal', color: swatches.teal.edge },
                { id: 'neo-arr-sand', color: swatches.sand.edge },
              ].map((m) => (
                <marker
                  key={m.id}
                  id={m.id}
                  viewBox="0 0 10 10"
                  refX="8.5"
                  refY="5"
                  markerWidth="6.5"
                  markerHeight="6.5"
                  orient="auto"
                >
                  <path
                    d="M 1.5 1.8 L 8.5 5 L 1.5 8.2"
                    fill="none"
                    stroke={m.color}
                    strokeWidth="1.8"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </marker>
              ))}
            </defs>

            <rect
              x="0"
              y="0"
              width={CANVAS_W}
              height={CANVAS_H}
              fill={dark ? '#0A0A0A' : '#F8F3EB'}
            />
            <rect
              x="18"
              y="18"
              width={CANVAS_W - 36}
              height={CANVAS_H - 54}
              rx="14"
              fill={dark ? '#111111' : '#FCF8F1'}
              stroke={dark ? 'rgba(255,255,255,0.085)' : 'rgba(35,32,28,0.11)'}
              strokeWidth="1"
            />

            <g
              transform={`translate(${CANVAS_W / 2 + pan.x}, ${CANVAS_H / 2 + pan.y}) scale(${zoom}) translate(${-CANVAS_W / 2}, ${-CANVAS_H / 2})`}
            >
              <OntologyGraphEdges
                edges={edges}
                nodeById={nodeById}
                selectedNodeId={selectedNode?.id ?? null}
                dark={dark}
                swatches={swatches}
              />

              {nodes.map((node) => {
                const style = NODE_STYLE[node.nodeType];
                const sw = swatches[style.tone];
                const isSelected = selectedNode?.id === node.id;

                return (
                  <g
                    key={node.id}
                    data-neo4j-node="true"
                    data-testid={`neo4j-node-${node.id}`}
                    transform={`translate(${node.x}, ${node.y})`}
                    className="cursor-pointer"
                    onMouseDown={(e) => handleNodeMouseDown(e, node)}
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedNodeId(node.id);
                      setInspectorTab('node');
                    }}
                  >
                    {isSelected && (
                      <circle
                        r={node.r + 7}
                        fill={sw.halo}
                        stroke={sw.ink}
                        strokeOpacity={0.55}
                        strokeWidth={1.4}
                        strokeDasharray="3 3"
                      />
                    )}
                    <ArchGlyph
                      name={style.glyph}
                      tone={style.tone}
                      x={0}
                      y={0}
                      dark={dark}
                    />
                    <text
                      y={44}
                      textAnchor="middle"
                      fill={dark ? '#ECECEC' : '#1E1B18'}
                      fontSize={12}
                      fontFamily="var(--font-inter), 'Inter', sans-serif"
                      fontWeight={600}
                      letterSpacing="-0.015em"
                    >
                      {node.label}
                    </text>
                    <text
                      y={59}
                      textAnchor="middle"
                      fill={sw.ink}
                      fontSize={9.2}
                      fontFamily="IBM Plex Mono, monospace"
                    >
                      {node.sublabel}
                    </text>
                  </g>
                );
              })}
            </g>
          </svg>

          <OntologyGraphLegend
            source={source}
            sparkVersion={sparkVersion}
            swatches={swatches}
          />
        </div>
      </div>

      <OntologyNodeInspector
        inspectorTab={inspectorTab}
        onSelectTab={setInspectorTab}
        selectedNode={selectedNode}
        selectedRelations={selectedRelations}
        topic={topic}
        stats={stats}
        conflicts={conflicts}
        dependencies={dependencies}
        swatches={swatches}
        onSelectNode={setSelectedNodeId}
      />
    </div>
  );
}
