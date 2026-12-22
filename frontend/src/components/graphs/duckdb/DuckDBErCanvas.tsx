'use client';

import { Database } from 'lucide-react';
import type {
  PointerEvent as ReactPointerEvent,
  ReactElement,
  RefObject,
} from 'react';

import type {
  GlyphTone,
  getGlyphSwatches,
} from '@/components/architecture/ArchGlyphs';
import type { TelemetrySchemaTable } from '@/lib/types';

import { DuckDBErEdgesLayer } from './DuckDBErEdgesLayer';
import {
  CANVAS_H,
  CANVAS_W,
  HEADER_H,
  ROW_H,
  TABLE_VISUALS,
  truncateMono,
  type ComputedErEdge,
  type ErEdge,
  type Point,
  type RuleGroupSummary,
  type SelectionState,
  type TableLayoutBox,
} from './layout';

interface DuckDBErCanvasProps {
  svgRef: RefObject<SVGSVGElement | null>;
  dark: boolean;
  swatches: ReturnType<typeof getGlyphSwatches>;
  zoom: number;
  pan: Point;
  tables: readonly TelemetrySchemaTable[];
  tableBoxes: Map<string, TableLayoutBox>;
  erEdges: readonly ErEdge[];
  computedEdges: readonly ComputedErEdge[];
  selection: SelectionState;
  selectedRuleGroup: RuleGroupSummary | null;
  activeRuleTables: Set<string>;
  focusTable: string | null;
  hoveredTable: string | null;
  hoveredEdgeId: string | null;
  onHoverTable: (name: string | null) => void;
  onHoverEdge: (id: string | null) => void;
  onCanvasPointerDown: (e: ReactPointerEvent<SVGSVGElement>) => void;
  onCanvasPointerMove: (e: ReactPointerEvent<SVGSVGElement>) => void;
  onCanvasPointerUp: (e: ReactPointerEvent<SVGSVGElement>) => void;
  onTablePointerDown: (
    e: ReactPointerEvent<SVGGElement>,
    tableName: string
  ) => void;
}

/**
 * Interactive DbSchema SVG ER canvas rendering 1:N crow's-foot FK connectors
 * and draggable Parquet table cards.
 */
export function DuckDBErCanvas({
  svgRef,
  dark,
  swatches,
  zoom,
  pan,
  tables,
  tableBoxes,
  erEdges,
  computedEdges,
  selection,
  selectedRuleGroup,
  activeRuleTables,
  focusTable,
  hoveredTable,
  hoveredEdgeId,
  onHoverTable,
  onHoverEdge,
  onCanvasPointerDown,
  onCanvasPointerMove,
  onCanvasPointerUp,
  onTablePointerDown,
}: DuckDBErCanvasProps): ReactElement {
  const dotColor = dark ? 'rgba(236, 236, 236, 0.08)' : 'rgba(35, 32, 28, 0.1)';
  const cardBg = dark ? '#111111' : '#FCF8F1';
  const cardRowAlt = dark
    ? 'rgba(255, 255, 255, 0.02)'
    : 'rgba(35, 32, 28, 0.025)';
  const cardBorder = dark
    ? 'rgba(255, 255, 255, 0.12)'
    : 'rgba(35, 32, 28, 0.14)';
  const hairline = dark
    ? 'rgba(255, 255, 255, 0.06)'
    : 'rgba(35, 32, 28, 0.08)';
  const inkPrimary = dark ? '#ECECEC' : '#1E1B18';
  const inkMuted = dark ? '#8E8E8E' : '#6B6359';
  const inkSubtle = dark ? '#5A5A5A' : '#968D82';
  const idleEdgeColor = dark
    ? 'rgba(142, 142, 142, 0.42)'
    : 'rgba(107, 99, 89, 0.42)';
  const pkBg = dark ? 'rgba(217, 201, 158, 0.16)' : 'rgba(125, 104, 53, 0.12)';
  const pkInk = dark ? '#D9C99E' : '#635127';
  const fkBg = dark ? 'rgba(165, 194, 227, 0.16)' : 'rgba(54, 95, 143, 0.12)';
  const fkInk = dark ? '#A5C2E3' : '#294D77';

  return (
    <div className="flex-1 min-h-[420px] relative overflow-hidden select-none">
      <svg
        ref={svgRef}
        viewBox={`0 0 ${CANVAS_W} ${CANVAS_H}`}
        preserveAspectRatio="xMidYMid meet"
        onPointerDown={onCanvasPointerDown}
        onPointerMove={onCanvasPointerMove}
        onPointerUp={onCanvasPointerUp}
        onPointerCancel={onCanvasPointerUp}
        className="w-full h-full block cursor-grab active:cursor-grabbing"
      >
        <defs>
          <pattern
            id="dbschema-dot-grid"
            width="20"
            height="20"
            patternUnits="userSpaceOnUse"
          >
            <circle cx="2" cy="2" r="1.15" fill={dotColor} />
          </pattern>
        </defs>

        <rect
          width={CANVAS_W}
          height={CANVAS_H}
          fill="url(#dbschema-dot-grid)"
        />

        <g
          transform={`translate(${(CANVAS_W / 2) * (1 - zoom) + pan.x * zoom}, ${(CANVAS_H / 2) * (1 - zoom) + pan.y * zoom}) scale(${zoom})`}
        >
          <DuckDBErEdgesLayer
            computedEdges={computedEdges}
            swatches={swatches}
            selectedRuleGroup={selectedRuleGroup}
            activeRuleTables={activeRuleTables}
            focusTable={focusTable}
            hoveredEdgeId={hoveredEdgeId}
            cardBg={cardBg}
            idleEdgeColor={idleEdgeColor}
            onHoverEdge={onHoverEdge}
          />

          {tables.map((tbl) => {
            const box = tableBoxes.get(tbl.table_name);
            if (!box) return null;
            const meta = TABLE_VISUALS[tbl.table_name] ?? {
              icon: Database,
              tone: 'sage' as GlyphTone,
            };
            const sw = swatches[meta.tone];

            const isSelected =
              selection.kind === 'table' &&
              selection.tableName === tbl.table_name;
            const isRuleSource = activeRuleTables.has(tbl.table_name);
            const isHovered = hoveredTable === tbl.table_name;
            const isConnectedToFocus =
              focusTable !== null &&
              erEdges.some(
                (e) =>
                  (e.parentTable === focusTable &&
                    e.childTable === tbl.table_name) ||
                  (e.childTable === focusTable &&
                    e.parentTable === tbl.table_name)
              );
            const dimmed = selectedRuleGroup !== null && !isRuleSource;

            const borderStroke = isSelected
              ? sw.ink
              : isRuleSource || isHovered || isConnectedToFocus
                ? sw.edge
                : cardBorder;
            const borderWidth = isSelected || isRuleSource ? 1.8 : 1;
            const maxColChars = tbl.table_name === 'tasks' ? 24 : 20;

            return (
              <g
                key={tbl.table_name}
                data-testid={`duckdb-node-${tbl.table_name}`}
                transform={`translate(${box.x}, ${box.y})`}
                opacity={dimmed ? 0.36 : 1}
                onPointerDown={(e) => onTablePointerDown(e, tbl.table_name)}
                onMouseEnter={() => onHoverTable(tbl.table_name)}
                onMouseLeave={() => onHoverTable(null)}
                style={{ cursor: 'pointer', transition: 'opacity 150ms ease' }}
              >
                <rect
                  x={0}
                  y={0}
                  width={box.w}
                  height={box.h}
                  rx={7}
                  fill={cardBg}
                  stroke={borderStroke}
                  strokeWidth={borderWidth}
                />
                <path
                  d={`M 7 0 H ${box.w - 7} Q ${box.w} 0 ${box.w} 7 V ${HEADER_H} H 0 V 7 Q 0 0 7 0 Z`}
                  fill={sw.halo}
                />
                <path
                  d={`M 7 0 H ${box.w - 7} Q ${box.w} 0 ${box.w} 3.5 H 0 Q 0 0 7 0 Z`}
                  fill={sw.ink}
                />
                <line
                  x1={0}
                  y1={HEADER_H}
                  x2={box.w}
                  y2={HEADER_H}
                  stroke={sw.edge}
                  strokeWidth={1}
                />
                <text
                  x={10}
                  y={20}
                  fill={inkPrimary}
                  fontSize={11.5}
                  fontFamily="var(--font-mono), ui-monospace, monospace"
                  fontWeight={700}
                >
                  {tbl.table_name}
                </text>
                <rect
                  x={box.w - 50}
                  y={7.5}
                  width={41}
                  height={15}
                  rx={4}
                  fill={cardBg}
                  stroke={sw.edge}
                  strokeWidth={0.8}
                />
                <text
                  x={box.w - 29.5}
                  y={18}
                  textAnchor="middle"
                  fill={sw.ink}
                  fontSize={8.5}
                  fontFamily="var(--font-mono), ui-monospace, monospace"
                  fontWeight={600}
                >
                  {tbl.total_columns}c
                </text>

                {box.rows.map((row, idx) => {
                  const ry = HEADER_H + idx * ROW_H;
                  const isPk = row.keyKind === 'PK';
                  const isFk = row.keyKind === 'FK';
                  return (
                    <g key={row.name}>
                      {idx % 2 === 1 && (
                        <rect
                          x={1}
                          y={ry}
                          width={box.w - 2}
                          height={ROW_H}
                          fill={cardRowAlt}
                        />
                      )}
                      {idx > 0 && (
                        <line
                          x1={0}
                          y1={ry}
                          x2={box.w}
                          y2={ry}
                          stroke={hairline}
                          strokeWidth={0.8}
                        />
                      )}
                      {isPk ? (
                        <>
                          <rect
                            x={7}
                            y={ry + 4}
                            width={21}
                            height={13}
                            rx={3}
                            fill={pkBg}
                          />
                          <text
                            x={17.5}
                            y={ry + 13.5}
                            textAnchor="middle"
                            fill={pkInk}
                            fontSize={8}
                            fontFamily="var(--font-mono), ui-monospace, monospace"
                            fontWeight={700}
                          >
                            PK
                          </text>
                        </>
                      ) : isFk ? (
                        <>
                          <rect
                            x={7}
                            y={ry + 4}
                            width={21}
                            height={13}
                            rx={3}
                            fill={fkBg}
                          />
                          <text
                            x={17.5}
                            y={ry + 13.5}
                            textAnchor="middle"
                            fill={fkInk}
                            fontSize={8}
                            fontFamily="var(--font-mono), ui-monospace, monospace"
                            fontWeight={700}
                          >
                            FK
                          </text>
                        </>
                      ) : (
                        <circle
                          cx={17.5}
                          cy={ry + ROW_H / 2}
                          r={2.1}
                          fill={inkSubtle}
                        />
                      )}
                      <text
                        x={34}
                        y={ry + 14}
                        fill={isPk || isFk ? inkPrimary : inkMuted}
                        fontSize={10}
                        fontFamily="var(--font-mono), ui-monospace, monospace"
                        fontWeight={isPk ? 600 : 400}
                      >
                        {truncateMono(row.name, maxColChars)}
                      </text>
                      <text
                        x={box.w - 8}
                        y={ry + 13.8}
                        textAnchor="end"
                        fill={inkSubtle}
                        fontSize={8.5}
                        fontFamily="var(--font-mono), ui-monospace, monospace"
                      >
                        {row.dataType}
                      </text>
                    </g>
                  );
                })}

                {box.hasFooter && (
                  <g>
                    <line
                      x1={0}
                      y1={HEADER_H + box.rows.length * ROW_H}
                      x2={box.w}
                      y2={HEADER_H + box.rows.length * ROW_H}
                      stroke={hairline}
                      strokeWidth={1}
                    />
                    <text
                      x={box.w / 2}
                      y={HEADER_H + box.rows.length * ROW_H + 14.5}
                      textAnchor="middle"
                      fill={inkSubtle}
                      fontSize={8.5}
                      fontFamily="var(--font-mono), ui-monospace, monospace"
                    >
                      +{box.hiddenCount} more columns
                    </text>
                  </g>
                )}
              </g>
            );
          })}
        </g>
      </svg>

      <div className="absolute left-3 bottom-3 px-2.5 py-1.5 rounded-[6px] border border-[var(--border)] bg-[var(--surface)] flex items-center gap-3 mono text-[9.5px] text-[var(--muted)] pointer-events-none">
        <span className="inline-flex items-center gap-1">
          <span
            className="px-1 py-0.2 rounded-[3px] font-bold text-[8.5px]"
            style={{ background: pkBg, color: pkInk }}
          >
            PK
          </span>
          <span>Primary</span>
        </span>
        <span className="inline-flex items-center gap-1">
          <span
            className="px-1 py-0.2 rounded-[3px] font-bold text-[8.5px]"
            style={{ background: fkBg, color: fkInk }}
          >
            FK
          </span>
          <span>Foreign</span>
        </span>
        <span>|──&lt; 1:N Relation</span>
        <span className="hidden sm:inline text-[var(--subtle)]">
          Drag tables · Drag canvas to pan
        </span>
      </div>
    </div>
  );
}
