'use client';

import {
  ArrowRight,
  Database,
  Minus,
  Plus,
  RotateCcw,
  ShieldCheck,
} from 'lucide-react';
import {
  useCallback,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type ReactElement,
} from 'react';

import {
  getGlyphSwatches,
  type GlyphTone,
} from '@/components/architecture/ArchGlyphs';
import { useTheme } from '@/lib/theme';
import type {
  TelemetryPipelineStep,
  TelemetrySchemaTable,
  TelemetrySqlRuleSpec,
} from '@/lib/types';

import { DuckDBErCanvas } from './duckdb/DuckDBErCanvas';
import { DuckDBInspector } from './duckdb/DuckDBInspector';
import {
  CANVAS_H,
  CANVAS_W,
  DEFAULT_TABLE_W,
  FOOTER_H,
  HEADER_H,
  INITIAL_POSITIONS,
  PIPELINE_ICONS,
  ROW_H,
  RULE_GROUP_ORDER,
  RULE_GROUP_VISUALS,
  TABLE_VISUALS,
  TASKS_TABLE_W,
  buildTableRows,
  routeErEdge,
  type ComputedErEdge,
  type ErEdge,
  type Point,
  type RuleGroupSummary,
  type SelectionState,
  type TableLayoutBox,
} from './duckdb/layout';

interface DuckDBTelemetryGraphProps {
  pipelineSteps: readonly TelemetryPipelineStep[];
  tables: readonly TelemetrySchemaTable[];
  rules: readonly TelemetrySqlRuleSpec[];
}

/**
 * Interactive DbSchema / ER Diagram explorer for DuckDB Event Telemetry.
 * Left: Pan/zoom/draggable 10-table ER schema with PK/FK rows and 1:N crow's-foot relations.
 * Right: Docked column dictionary and deterministic SQL rule inspector.
 */
export function DuckDBTelemetryGraph({
  pipelineSteps,
  tables,
  rules,
}: DuckDBTelemetryGraphProps): ReactElement {
  const { mode } = useTheme();
  const dark = mode === 'dark';
  const swatches = getGlyphSwatches(dark);

  const [selection, setSelection] = useState<SelectionState>({
    kind: 'table',
    tableName: 'tasks',
  });
  const [hoveredTable, setHoveredTable] = useState<string | null>(null);
  const [hoveredEdgeId, setHoveredEdgeId] = useState<string | null>(null);
  const [zoom, setZoom] = useState<number>(1);
  const [pan, setPan] = useState<Point>({ x: 0, y: 0 });
  const [positions, setPositions] = useState<Record<string, Point>>(() => ({
    ...INITIAL_POSITIONS,
  }));

  const svgRef = useRef<SVGSVGElement | null>(null);
  const dragRef = useRef<
    | {
        mode: 'table';
        tableName: string;
        startClient: Point;
        startPos: Point;
        moved: boolean;
      }
    | {
        mode: 'pan';
        startClient: Point;
        startPan: Point;
      }
    | null
  >(null);

  const tableByName = useMemo(() => {
    const map = new Map<string, TelemetrySchemaTable>();
    for (const t of tables) {
      map.set(t.table_name, t);
    }
    return map;
  }, [tables]);

  const ruleGroups = useMemo<RuleGroupSummary[]>(() => {
    const grouped = new Map<string, RuleGroupSummary>();
    for (const rule of rules) {
      const existing = grouped.get(rule.group_id);
      if (existing) {
        existing.rules.push(rule);
        for (const t of rule.source_tables) {
          if (!existing.sourceTables.includes(t)) {
            existing.sourceTables.push(t);
          }
        }
      } else {
        grouped.set(rule.group_id, {
          groupId: rule.group_id,
          label: rule.group_label,
          rules: [rule],
          sourceTables: [...rule.source_tables],
        });
      }
    }
    return RULE_GROUP_ORDER.map((id) => grouped.get(id)).filter(
      (item): item is RuleGroupSummary => Boolean(item)
    );
  }, [rules]);

  const selectedRuleGroup = useMemo(() => {
    if (selection.kind !== 'ruleGroup') {
      return null;
    }
    return ruleGroups.find((g) => g.groupId === selection.groupId) ?? null;
  }, [selection, ruleGroups]);

  const selectedTable = useMemo(() => {
    const targetName =
      selection.kind === 'table' ? selection.tableName : 'tasks';
    return tableByName.get(targetName) ?? tables[0] ?? null;
  }, [selection, tableByName, tables]);

  const activeRuleTables = useMemo(
    () => new Set(selectedRuleGroup?.sourceTables ?? []),
    [selectedRuleGroup]
  );

  const tableBoxes = useMemo(() => {
    const map = new Map<string, TableLayoutBox>();
    tables.forEach((tbl, idx) => {
      const pos = positions[tbl.table_name] ?? {
        x: 40 + (idx % 4) * 280,
        y: 40 + Math.floor(idx / 4) * 210,
      };
      const rows = buildTableRows(tbl);
      const hiddenCount = Math.max(0, tbl.total_columns - rows.length);
      const hasFooter = hiddenCount > 0;
      const w = tbl.table_name === 'tasks' ? TASKS_TABLE_W : DEFAULT_TABLE_W;
      const h = HEADER_H + rows.length * ROW_H + (hasFooter ? FOOTER_H : 0) + 4;
      map.set(tbl.table_name, {
        x: pos.x,
        y: pos.y,
        w,
        h,
        rows,
        hasFooter,
        hiddenCount,
      });
    });
    return map;
  }, [tables, positions]);

  const erEdges = useMemo<ErEdge[]>(() => {
    const list: ErEdge[] = [];
    for (const child of tables) {
      for (const fk of child.foreign_keys) {
        const parent = tableByName.get(fk.target_table);
        if (!parent) {
          continue;
        }
        const tone =
          TABLE_VISUALS[parent.table_name]?.tone ?? ('teal' as GlyphTone);
        list.push({
          id: `${parent.table_name}.${parent.primary_key}->${child.table_name}.${fk.column}`,
          parentTable: parent.table_name,
          parentColumn: parent.primary_key,
          childTable: child.table_name,
          childColumn: fk.column,
          tone,
        });
      }
    }
    return list;
  }, [tables, tableByName]);

  const computedEdges = useMemo<ComputedErEdge[]>(() => {
    const out: ComputedErEdge[] = [];
    erEdges.forEach((edge, idx) => {
      const routed = routeErEdge(edge, tableBoxes, idx);
      if (routed) {
        out.push(routed);
      }
    });
    return out;
  }, [erEdges, tableBoxes]);

  const referencedBy = useMemo(() => {
    if (!selectedTable) {
      return [];
    }
    return erEdges.filter((e) => e.parentTable === selectedTable.table_name);
  }, [erEdges, selectedTable]);

  const focusTable =
    hoveredTable ?? (selection.kind === 'table' ? selection.tableName : null);

  const clientToSvgDelta = useCallback(
    (dxClient: number, dyClient: number): Point => {
      const svg = svgRef.current;
      if (!svg) {
        return { x: dxClient / zoom, y: dyClient / zoom };
      }
      const rect = svg.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) {
        return { x: dxClient / zoom, y: dyClient / zoom };
      }
      const scale = Math.max(CANVAS_W / rect.width, CANVAS_H / rect.height);
      return { x: (dxClient * scale) / zoom, y: (dyClient * scale) / zoom };
    },
    [zoom]
  );

  const handleCanvasPointerDown = (
    e: ReactPointerEvent<SVGSVGElement>
  ): void => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = {
      mode: 'pan',
      startClient: { x: e.clientX, y: e.clientY },
      startPan: { ...pan },
    };
  };

  const handleTablePointerDown = (
    e: ReactPointerEvent<SVGGElement>,
    tableName: string
  ): void => {
    if (e.button !== 0) return;
    e.stopPropagation();
    const box = tableBoxes.get(tableName);
    if (!box) return;
    svgRef.current?.setPointerCapture(e.pointerId);
    dragRef.current = {
      mode: 'table',
      tableName,
      startClient: { x: e.clientX, y: e.clientY },
      startPos: { x: box.x, y: box.y },
      moved: false,
    };
  };

  const handleCanvasPointerMove = (
    e: ReactPointerEvent<SVGSVGElement>
  ): void => {
    const drag = dragRef.current;
    if (!drag) return;
    const dxClient = e.clientX - drag.startClient.x;
    const dyClient = e.clientY - drag.startClient.y;
    const delta = clientToSvgDelta(dxClient, dyClient);

    if (drag.mode === 'pan') {
      setPan({ x: drag.startPan.x + delta.x, y: drag.startPan.y + delta.y });
      return;
    }

    if (Math.hypot(dxClient, dyClient) > 3) {
      drag.moved = true;
    }
    if (drag.moved) {
      setPositions((prev) => ({
        ...prev,
        [drag.tableName]: {
          x: Math.round(drag.startPos.x + delta.x),
          y: Math.round(drag.startPos.y + delta.y),
        },
      }));
    }
  };

  const handleCanvasPointerUp = (e: ReactPointerEvent<SVGSVGElement>): void => {
    const drag = dragRef.current;
    if (!drag) return;
    if (svgRef.current?.hasPointerCapture(e.pointerId)) {
      svgRef.current.releasePointerCapture(e.pointerId);
    }
    if (drag.mode === 'table' && !drag.moved) {
      setSelection({ kind: 'table', tableName: drag.tableName });
    }
    dragRef.current = null;
  };

  const handleResetView = (): void => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
    setPositions({ ...INITIAL_POSITIONS });
  };

  return (
    <div
      className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 overflow-hidden"
      data-testid="duckdb-telemetry-graph"
    >
      <div className="lg:col-span-8 min-h-0 flex flex-col border-b lg:border-b-0 lg:border-r border-[var(--border)] bg-[var(--bg)] overflow-hidden">
        <div className="px-4 py-2 border-b border-[var(--hairline)] bg-[var(--surface)] flex items-center justify-between gap-2 flex-wrap shrink-0">
          <div className="flex items-center gap-1.5 flex-wrap">
            {pipelineSteps.map((step, idx) => {
              const meta = PIPELINE_ICONS[idx] ?? {
                icon: Database,
                tone: 'sage' as GlyphTone,
              };
              const StepIcon = meta.icon;
              const sw = swatches[meta.tone];
              return (
                <div
                  key={step.step}
                  className="inline-flex items-center gap-1.5"
                >
                  <span
                    title={step.detail}
                    className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-[5px] border mono text-[10px]"
                    style={{
                      background: sw.halo,
                      borderColor: sw.edge,
                      color: sw.ink,
                    }}
                  >
                    <StepIcon className="w-3 h-3 shrink-0" />
                    <span className="font-medium">{step.name}</span>
                  </span>
                  {idx < pipelineSteps.length - 1 && (
                    <ArrowRight className="w-3 h-3 text-[var(--subtle)] shrink-0" />
                  )}
                </div>
              );
            })}
          </div>

          <div className="flex items-center gap-1 shrink-0">
            <button
              type="button"
              onClick={() =>
                setZoom((z) => Math.max(0.65, Number((z - 0.12).toFixed(2))))
              }
              title="Zoom out"
              className="w-6 h-6 rounded-[5px] border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-[var(--ink)] inline-flex items-center justify-center cursor-pointer"
            >
              <Minus className="w-3 h-3" />
            </button>
            <span className="mono text-[10px] text-[var(--muted)] w-10 text-center">
              {Math.round(zoom * 100)}%
            </span>
            <button
              type="button"
              onClick={() =>
                setZoom((z) => Math.min(1.6, Number((z + 0.12).toFixed(2))))
              }
              title="Zoom in"
              className="w-6 h-6 rounded-[5px] border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-[var(--ink)] inline-flex items-center justify-center cursor-pointer"
            >
              <Plus className="w-3 h-3" />
            </button>
            <button
              type="button"
              onClick={handleResetView}
              title="Reset diagram layout and zoom"
              className="h-6 px-2 rounded-[5px] border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-[var(--ink)] inline-flex items-center gap-1 mono text-[10px] cursor-pointer ml-0.5"
            >
              <RotateCcw className="w-3 h-3" />
              <span>Reset</span>
            </button>
          </div>
        </div>

        <DuckDBErCanvas
          svgRef={svgRef}
          dark={dark}
          swatches={swatches}
          zoom={zoom}
          pan={pan}
          tables={tables}
          tableBoxes={tableBoxes}
          erEdges={erEdges}
          computedEdges={computedEdges}
          selection={selection}
          selectedRuleGroup={selectedRuleGroup}
          activeRuleTables={activeRuleTables}
          focusTable={focusTable}
          hoveredTable={hoveredTable}
          hoveredEdgeId={hoveredEdgeId}
          onHoverTable={setHoveredTable}
          onHoverEdge={setHoveredEdgeId}
          onCanvasPointerDown={handleCanvasPointerDown}
          onCanvasPointerMove={handleCanvasPointerMove}
          onCanvasPointerUp={handleCanvasPointerUp}
          onTablePointerDown={handleTablePointerDown}
        />

        <div className="px-4 py-2.5 border-t border-[var(--hairline)] bg-[var(--surface)] flex items-center justify-between gap-2 flex-wrap shrink-0">
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="mono text-[9.5px] uppercase tracking-[0.1em] text-[var(--muted)] mr-1">
              SQL Rules:
            </span>
            {ruleGroups.map((group) => {
              const meta = RULE_GROUP_VISUALS[group.groupId] ?? {
                icon: ShieldCheck,
                tone: 'sage' as GlyphTone,
              };
              const Icon = meta.icon;
              const sw = swatches[meta.tone];
              const isSelected =
                selection.kind === 'ruleGroup' &&
                selection.groupId === group.groupId;
              return (
                <button
                  key={group.groupId}
                  type="button"
                  onClick={() =>
                    setSelection(
                      isSelected
                        ? { kind: 'table', tableName: 'tasks' }
                        : { kind: 'ruleGroup', groupId: group.groupId }
                    )
                  }
                  data-testid={`duckdb-rule-group-${group.groupId}`}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[5px] border mono text-[10px] transition-all cursor-pointer"
                  style={{
                    borderColor: isSelected ? sw.ink : 'var(--border)',
                    background: isSelected ? sw.halo : 'var(--bg)',
                    color: isSelected ? sw.ink : 'var(--body)',
                  }}
                >
                  <Icon
                    className="w-3 h-3 shrink-0"
                    style={{ color: sw.ink }}
                  />
                  <span>{group.label}</span>
                  <span className="text-[9px] opacity-70">
                    ({group.rules.length})
                  </span>
                </button>
              );
            })}
          </div>
          <span className="mono text-[9.5px] text-[var(--subtle)] hidden xl:inline">
            14 SQL Rules
          </span>
        </div>
      </div>

      <DuckDBInspector
        dark={dark}
        swatches={swatches}
        selectedRuleGroup={selectedRuleGroup}
        selectedTable={selectedTable}
        referencedBy={referencedBy}
        onSelect={setSelection}
      />
    </div>
  );
}
