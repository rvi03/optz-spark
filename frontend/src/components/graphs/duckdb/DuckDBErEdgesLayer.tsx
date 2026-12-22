'use client';

import type { ReactElement } from 'react';

import type { getGlyphSwatches } from '@/components/architecture/ArchGlyphs';

import type { ComputedErEdge, RuleGroupSummary } from './layout';

interface DuckDBErEdgesLayerProps {
  computedEdges: readonly ComputedErEdge[];
  swatches: ReturnType<typeof getGlyphSwatches>;
  selectedRuleGroup: RuleGroupSummary | null;
  activeRuleTables: Set<string>;
  focusTable: string | null;
  hoveredEdgeId: string | null;
  cardBg: string;
  idleEdgeColor: string;
  onHoverEdge: (id: string | null) => void;
}

/**
 * Orthogonal 1:N crow's-foot FK edge layer for the DuckDB ER schema canvas.
 */
export function DuckDBErEdgesLayer({
  computedEdges,
  swatches,
  selectedRuleGroup,
  activeRuleTables,
  focusTable,
  hoveredEdgeId,
  cardBg,
  idleEdgeColor,
  onHoverEdge,
}: DuckDBErEdgesLayerProps): ReactElement {
  return (
    <>
      {computedEdges.map((item) => {
        const {
          edge,
          path,
          parentPoint,
          parentDir,
          childPoint,
          childDir,
          labelPoint,
        } = item;
        const sw = swatches[edge.tone];
        const isRuleEdge =
          selectedRuleGroup !== null &&
          activeRuleTables.has(edge.parentTable) &&
          activeRuleTables.has(edge.childTable);
        const isTableEdge =
          focusTable !== null &&
          (edge.parentTable === focusTable || edge.childTable === focusTable);
        const isHovered = hoveredEdgeId === edge.id;
        const isActive = isHovered || isTableEdge || isRuleEdge;

        const stroke = isActive ? sw.ink : idleEdgeColor;
        const strokeWidth = isActive ? 2 : 1.25;
        const opacity =
          selectedRuleGroup !== null
            ? isRuleEdge
              ? 1
              : 0.25
            : focusTable !== null
              ? isActive
                ? 1
                : 0.35
              : 0.85;

        const pTickX = parentPoint.x + parentDir * 9;
        const cStemX = childPoint.x - childDir * 11;
        const cBarX = childPoint.x - childDir * 14;

        return (
          <g
            key={edge.id}
            opacity={opacity}
            onMouseEnter={() => onHoverEdge(edge.id)}
            onMouseLeave={() => onHoverEdge(null)}
            style={{ transition: 'opacity 150ms ease' }}
          >
            <title>
              {`${edge.childTable}.${edge.childColumn} -> ${edge.parentTable}.${edge.parentColumn} (N:1)`}
            </title>
            <path d={path} fill="none" stroke="transparent" strokeWidth={12} />
            <path
              d={path}
              fill="none"
              stroke={stroke}
              strokeWidth={strokeWidth}
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <circle
              cx={parentPoint.x}
              cy={parentPoint.y}
              r={2.6}
              fill={stroke}
            />
            <line
              x1={pTickX}
              y1={parentPoint.y - 5}
              x2={pTickX}
              y2={parentPoint.y + 5}
              stroke={stroke}
              strokeWidth={strokeWidth}
              strokeLinecap="round"
            />
            <line
              x1={cBarX}
              y1={childPoint.y - 4.5}
              x2={cBarX}
              y2={childPoint.y + 4.5}
              stroke={stroke}
              strokeWidth={strokeWidth}
              strokeLinecap="round"
            />
            <path
              d={`M ${cStemX} ${childPoint.y} L ${childPoint.x} ${childPoint.y - 5.5} M ${cStemX} ${childPoint.y} L ${childPoint.x} ${childPoint.y + 5.5}`}
              fill="none"
              stroke={stroke}
              strokeWidth={strokeWidth}
              strokeLinecap="round"
            />
            <circle cx={childPoint.x} cy={childPoint.y} r={2.2} fill={stroke} />

            {(isHovered || isTableEdge) && (
              <g pointerEvents="none">
                <rect
                  x={labelPoint.x - (edge.childColumn.length * 3.2 + 8)}
                  y={labelPoint.y - 8.5}
                  width={edge.childColumn.length * 6.4 + 16}
                  height={17}
                  rx={4}
                  fill={cardBg}
                  stroke={sw.edge}
                  strokeWidth={1}
                />
                <text
                  x={labelPoint.x}
                  y={labelPoint.y + 3}
                  textAnchor="middle"
                  fill={sw.ink}
                  fontSize={9}
                  fontFamily="var(--font-mono), ui-monospace, monospace"
                  fontWeight={600}
                >
                  {edge.childColumn}
                </text>
              </g>
            )}
          </g>
        );
      })}
    </>
  );
}
