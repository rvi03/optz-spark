'use client';

import type { ReactElement } from 'react';

import type { getGlyphSwatches } from '@/components/architecture/ArchGlyphs';
import type { OntologyNodeType } from '@/lib/types';

import { NODE_STYLE, type NeoEdge, type NeoNode } from './types';

function portPoint(
  node: NeoNode,
  towardX: number,
  towardY: number,
  pad: number
): { x: number; y: number } {
  const vx = towardX - node.x;
  const vy = towardY - node.y;
  const len = Math.hypot(vx, vy) || 1;
  const ux = vx / len;
  const uy = vy / len;
  const rx = Math.max(node.r + 8, 40) + pad;
  const ry = uy > 0.25 ? 66 + pad : Math.max(node.r + 6, 36) + pad;
  const denom = Math.hypot(ux / rx, uy / ry) || 1;
  const t = 1 / denom;
  return { x: node.x + ux * t, y: node.y + uy * t };
}

interface OntologyGraphEdgesProps {
  edges: readonly NeoEdge[];
  nodeById: Map<string, NeoNode>;
  selectedNodeId: string | null;
  dark: boolean;
  swatches: ReturnType<typeof getGlyphSwatches>;
}

/**
 * Anchored quadratic Bezier relationship edges with pill labels for Neo4j graph.
 */
export function OntologyGraphEdges({
  edges,
  nodeById,
  selectedNodeId,
  dark,
  swatches,
}: OntologyGraphEdgesProps): ReactElement {
  const edgeColor = (relation: string): { stroke: string; marker: string } => {
    if (relation === 'CONFLICTS_WITH') {
      return { stroke: swatches.terracotta.ink, marker: 'neo-arr-terracotta' };
    }
    if (relation === 'INDICATES') {
      return { stroke: swatches.plum.ink, marker: 'neo-arr-plum' };
    }
    if (relation === 'RESOLVED_BY') {
      return { stroke: swatches.teal.ink, marker: 'neo-arr-teal' };
    }
    if (relation === 'INCURS') {
      return { stroke: swatches.sand.ink, marker: 'neo-arr-sand' };
    }
    return { stroke: swatches.sage.ink, marker: 'neo-arr-sage' };
  };

  const sheetBg = dark ? '#111111' : '#FCF8F1';

  return (
    <>
      {edges.map((edge) => {
        const src = nodeById.get(edge.source);
        const dst = nodeById.get(edge.target);
        if (!src || !dst) return null;

        const cdx = dst.x - src.x;
        const cdy = dst.y - src.y;
        const cdist = Math.hypot(cdx, cdy) || 1;
        const nx = -cdy / cdist;
        const ny = cdx / cdist;
        const curve = edge.curve ?? 0;
        const mx = (src.x + dst.x) / 2 + nx * curve;
        const my = (src.y + dst.y) / 2 + ny * curve;

        const startPt = portPoint(src, mx, my, 2);
        const endPt = portPoint(dst, mx, my, 5);
        const labelX = 0.25 * startPt.x + 0.5 * mx + 0.25 * endPt.x;
        const labelY = 0.25 * startPt.y + 0.5 * my + 0.25 * endPt.y;

        const { stroke, marker } = edgeColor(edge.relation);
        const touchesSelected =
          selectedNodeId !== null &&
          (edge.source === selectedNodeId || edge.target === selectedNodeId);
        const isConflict = edge.relation === 'CONFLICTS_WITH';
        const pillW = Math.max(edge.relation.length * 6.2 + 12, 54);

        return (
          <g key={edge.id}>
            <path
              d={`M ${startPt.x.toFixed(1)} ${startPt.y.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${endPt.x.toFixed(1)} ${endPt.y.toFixed(1)}`}
              fill="none"
              stroke={stroke}
              strokeWidth={touchesSelected ? 2 : 1.55}
              strokeLinecap="round"
              strokeDasharray={isConflict ? '5 4' : undefined}
              markerEnd={`url(#${marker})`}
            />
            <rect
              x={labelX - pillW / 2}
              y={labelY - 8.5}
              width={pillW}
              height={17}
              rx={4}
              fill={sheetBg}
              stroke={stroke}
              strokeOpacity={touchesSelected ? 0.55 : 0.28}
              strokeWidth={0.9}
            />
            <text
              x={labelX}
              y={labelY + 0.5}
              textAnchor="middle"
              dominantBaseline="central"
              fill={stroke}
              fontSize={8.5}
              fontFamily="IBM Plex Mono, monospace"
              fontWeight={500}
              letterSpacing="0.06em"
            >
              {edge.relation}
            </text>
          </g>
        );
      })}
    </>
  );
}

interface OntologyGraphLegendProps {
  source: string;
  sparkVersion: string;
  swatches: ReturnType<typeof getGlyphSwatches>;
}

/**
 * Compact node-type legend bar overlaid at the bottom of the Neo4j SVG canvas.
 */
export function OntologyGraphLegend({
  source,
  sparkVersion,
  swatches,
}: OntologyGraphLegendProps): ReactElement {
  return (
    <div className="absolute bottom-2.5 left-3 right-3 flex items-center justify-between gap-2 flex-wrap pointer-events-none">
      <div className="inline-flex items-center gap-2.5 px-3 py-1 rounded-full border border-[var(--hairline)] bg-[var(--surface)] mono text-[9.5px]">
        {(Object.keys(NODE_STYLE) as OntologyNodeType[]).map((t) => {
          const st = NODE_STYLE[t];
          const sw = swatches[st.tone];
          return (
            <span
              key={t}
              className="inline-flex items-center gap-1"
              style={{ color: sw.ink }}
            >
              <span
                className="w-2 h-2 rounded-full"
                style={{ background: sw.ink }}
              />
              <span>{st.badge}</span>
            </span>
          );
        })}
      </div>

      <span className="mono text-[9.5px] text-[var(--muted)] px-2.5 py-1 rounded-full border border-[var(--hairline)] bg-[var(--surface)]">
        {source.toUpperCase()} &middot; Spark {sparkVersion} &middot; Drag any
        circle
      </span>
    </div>
  );
}
