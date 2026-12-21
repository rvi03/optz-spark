'use client';

import {
  Activity,
  AlertTriangle,
  AppWindow,
  ArrowLeftRight,
  ArrowRight,
  BarChart3,
  Clock,
  Code2,
  Cpu,
  Database,
  FileSpreadsheet,
  Flame,
  GitBranch,
  HardDrive,
  KeyRound,
  Layers,
  Link2,
  Minus,
  Plus,
  RotateCcw,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Shuffle,
  SlidersHorizontal,
  Terminal,
  Workflow,
  type LucideIcon,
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
import { getBottleneckLabel, getRuleLabel } from '@/lib/analytics';
import { useTheme } from '@/lib/theme';
import type {
  TelemetryPipelineStep,
  TelemetrySchemaTable,
  TelemetrySqlRuleSpec,
} from '@/lib/types';

interface DuckDBTelemetryGraphProps {
  pipelineSteps: readonly TelemetryPipelineStep[];
  tables: readonly TelemetrySchemaTable[];
  rules: readonly TelemetrySqlRuleSpec[];
}

interface RuleGroupSummary {
  groupId: string;
  label: string;
  rules: TelemetrySqlRuleSpec[];
  sourceTables: string[];
}

type SelectionState =
  { kind: 'table'; tableName: string } | { kind: 'ruleGroup'; groupId: string };

interface TableRowSpec {
  name: string;
  dataType: string;
  keyKind: 'PK' | 'FK' | 'COL';
  fkTarget?: string;
}

interface TableLayoutBox {
  x: number;
  y: number;
  w: number;
  h: number;
  rows: TableRowSpec[];
  hasFooter: boolean;
  hiddenCount: number;
}

interface ErEdge {
  id: string;
  parentTable: string;
  parentColumn: string;
  childTable: string;
  childColumn: string;
  tone: GlyphTone;
}

interface Point {
  x: number;
  y: number;
}

const CANVAS_W = 1180;
const CANVAS_H = 700;
const HEADER_H = 30;
const ROW_H = 21;
const FOOTER_H = 21;
const DEFAULT_TABLE_W = 228;
const TASKS_TABLE_W = 252;

const INITIAL_POSITIONS: Record<string, Point> = {
  application: { x: 24, y: 256 },
  configs: { x: 314, y: 24 },
  sql_executions: { x: 314, y: 184 },
  jobs: { x: 314, y: 344 },
  executors: { x: 314, y: 504 },
  sql_plans: { x: 608, y: 132 },
  stages: { x: 608, y: 300 },
  storage_blocks: { x: 608, y: 534 },
  tasks: { x: 904, y: 74 },
  failures: { x: 904, y: 414 },
};

const TABLE_VISUALS: Record<string, { icon: LucideIcon; tone: GlyphTone }> = {
  application: { icon: AppWindow, tone: 'cobalt' },
  executors: { icon: Cpu, tone: 'cobalt' },
  configs: { icon: SlidersHorizontal, tone: 'sand' },
  jobs: { icon: Workflow, tone: 'teal' },
  stages: { icon: Layers, tone: 'teal' },
  tasks: { icon: Activity, tone: 'sage' },
  sql_executions: { icon: Terminal, tone: 'plum' },
  sql_plans: { icon: GitBranch, tone: 'plum' },
  storage_blocks: { icon: HardDrive, tone: 'terracotta' },
  failures: { icon: AlertTriangle, tone: 'terracotta' },
};

const RULE_GROUP_VISUALS: Record<
  string,
  { icon: LucideIcon; tone: GlyphTone }
> = {
  skew_stragglers: { icon: BarChart3, tone: 'terracotta' },
  memory_gc: { icon: Flame, tone: 'terracotta' },
  shuffle_scan: { icon: Shuffle, tone: 'sand' },
  plans_udf: { icon: Code2, tone: 'plum' },
  cache_failures: { icon: ShieldAlert, tone: 'cobalt' },
};

const PIPELINE_ICONS: readonly { icon: LucideIcon; tone: GlyphTone }[] = [
  { icon: HardDrive, tone: 'cobalt' },
  { icon: Shield, tone: 'terracotta' },
  { icon: FileSpreadsheet, tone: 'teal' },
  { icon: Database, tone: 'sage' },
];

const RULE_GROUP_ORDER = [
  'skew_stragglers',
  'memory_gc',
  'shuffle_scan',
  'plans_udf',
  'cache_failures',
] as const;

function getColumnCategoryVisual(category: string): {
  icon: LucideIcon;
  tone: GlyphTone;
} {
  switch (category) {
    case 'Timing':
      return { icon: Clock, tone: 'sage' };
    case 'Memory & Spill':
      return { icon: Flame, tone: 'terracotta' };
    case 'Shuffle & I/O':
      return { icon: ArrowLeftRight, tone: 'teal' };
    case 'Compute':
      return { icon: Cpu, tone: 'cobalt' };
    case 'Config':
      return { icon: SlidersHorizontal, tone: 'sand' };
    case 'Status':
      return { icon: ShieldCheck, tone: 'plum' };
    default:
      return { icon: KeyRound, tone: 'cobalt' };
  }
}

function inferSqlType(columnName: string): string {
  if (
    columnName === 'app_id' ||
    columnName === 'executor_id' ||
    columnName === 'config_key' ||
    columnName === 'error_signature' ||
    columnName.endsWith('_name') ||
    columnName.endsWith('_reason') ||
    columnName.endsWith('_phase')
  ) {
    return 'VARCHAR';
  }
  if (
    columnName.startsWith('is_') ||
    columnName.startsWith('was_') ||
    columnName.startsWith('use_') ||
    columnName === 'failed' ||
    columnName === 'deserialized' ||
    columnName === 'log_complete'
  ) {
    return 'BOOL';
  }
  if (
    columnName.endsWith('_id') ||
    columnName.endsWith('_ms') ||
    columnName.endsWith('_bytes') ||
    columnName.endsWith('_records')
  ) {
    return 'BIGINT';
  }
  return 'INT';
}

function compactSqlType(raw: string): string {
  const upper = raw.toUpperCase();
  if (upper.includes('STRING') || upper.includes('UTF8')) {
    return 'VARCHAR';
  }
  if (upper === 'BOOLEAN') {
    return 'BOOL';
  }
  if (upper === 'INTEGER' || upper === 'INT32') {
    return 'INT';
  }
  if (upper === 'INT64') {
    return 'BIGINT';
  }
  if (upper === 'FLOAT64') {
    return 'DOUBLE';
  }
  return upper.length > 8 ? upper.slice(0, 8) : upper;
}

function truncateMono(text: string, maxChars: number): string {
  if (text.length <= maxChars) {
    return text;
  }
  return `${text.slice(0, maxChars - 1)}…`;
}

function buildTableRows(tbl: TelemetrySchemaTable): TableRowSpec[] {
  const typeByCol = new Map<string, string>();
  for (const col of tbl.major_columns) {
    typeByCol.set(col.name, compactSqlType(col.data_type));
  }

  const rows: TableRowSpec[] = [];
  const seen = new Set<string>();

  rows.push({
    name: tbl.primary_key,
    dataType: typeByCol.get(tbl.primary_key) ?? inferSqlType(tbl.primary_key),
    keyKind: 'PK',
  });
  seen.add(tbl.primary_key);

  for (const fk of tbl.foreign_keys) {
    if (!seen.has(fk.column)) {
      rows.push({
        name: fk.column,
        dataType: typeByCol.get(fk.column) ?? inferSqlType(fk.column),
        keyKind: 'FK',
        fkTarget: fk.target_table,
      });
      seen.add(fk.column);
    }
  }

  const extraLimit =
    tbl.table_name === 'tasks'
      ? 6
      : tbl.table_name === 'stages' || tbl.table_name === 'application'
        ? 3
        : 2;
  let added = 0;
  for (const col of tbl.major_columns) {
    if (seen.has(col.name)) {
      continue;
    }
    rows.push({
      name: col.name,
      dataType: compactSqlType(col.data_type),
      keyKind: 'COL',
    });
    seen.add(col.name);
    added += 1;
    if (added >= extraLimit) {
      break;
    }
  }
  return rows;
}

function rowCenterY(box: TableLayoutBox, colName: string): number {
  const idx = box.rows.findIndex((r) => r.name === colName);
  const clamped = idx >= 0 ? idx : 0;
  return box.y + HEADER_H + clamped * ROW_H + ROW_H / 2;
}

function roundedOrthogonalPath(points: readonly Point[], radius = 8): string {
  const first = points[0];
  if (!first || points.length < 2) {
    return '';
  }
  const clean: Point[] = [first];
  for (let i = 1; i < points.length; i += 1) {
    const prev = clean[clean.length - 1];
    const curr = points[i];
    if (prev && curr && Math.hypot(curr.x - prev.x, curr.y - prev.y) > 0.5) {
      clean.push(curr);
    }
  }
  const start = clean[0];
  const last = clean[clean.length - 1];
  if (!start || !last || clean.length < 2) {
    return '';
  }
  let d = `M ${start.x.toFixed(1)} ${start.y.toFixed(1)}`;
  for (let i = 1; i < clean.length - 1; i += 1) {
    const p0 = clean[i - 1];
    const p1 = clean[i];
    const p2 = clean[i + 1];
    if (!p0 || !p1 || !p2) {
      continue;
    }
    const d1 = Math.hypot(p1.x - p0.x, p1.y - p0.y);
    const d2 = Math.hypot(p2.x - p1.x, p2.y - p1.y);
    const r = Math.min(radius, d1 / 2, d2 / 2);
    const xBefore = p1.x - ((p1.x - p0.x) / d1) * r;
    const yBefore = p1.y - ((p1.y - p0.y) / d1) * r;
    const xAfter = p1.x + ((p2.x - p1.x) / d2) * r;
    const yAfter = p1.y + ((p2.y - p1.y) / d2) * r;
    d += ` L ${xBefore.toFixed(1)} ${yBefore.toFixed(1)} Q ${p1.x.toFixed(1)} ${p1.y.toFixed(1)} ${xAfter.toFixed(1)} ${yAfter.toFixed(1)}`;
  }
  d += ` L ${last.x.toFixed(1)} ${last.y.toFixed(1)}`;
  return d;
}

interface ComputedErEdge {
  edge: ErEdge;
  path: string;
  parentPoint: Point;
  parentDir: 1 | -1;
  childPoint: Point;
  childDir: 1 | -1;
  labelPoint: Point;
}

function routeErEdge(
  edge: ErEdge,
  boxes: Map<string, TableLayoutBox>,
  staggerIndex: number
): ComputedErEdge | null {
  const pBox = boxes.get(edge.parentTable);
  const cBox = boxes.get(edge.childTable);
  if (!pBox || !cBox) {
    return null;
  }

  const py = rowCenterY(pBox, edge.parentColumn);
  const cy = rowCenterY(cBox, edge.childColumn);

  const pRight = pBox.x + pBox.w;
  const cRight = cBox.x + cBox.w;

  // Standard left-to-right ER flow
  if (pRight + 16 <= cBox.x) {
    const px = pRight;
    const cx = cBox.x;
    const dx = cx - px;

    // Multi-column jump (e.g., executors -> tasks / failures): route cleanly through open horizontal highway
    if (dx > 180) {
      const stagesBox = boxes.get('stages');
      const storageBox = boxes.get('storage_blocks');
      let highwayY = 496;
      if (stagesBox && storageBox) {
        const gapTop = stagesBox.y + stagesBox.h;
        const gapBot = storageBox.y;
        if (gapBot - gapTop >= 36) {
          highwayY = (gapTop + gapBot) / 2;
        }
      }
      const laneOffset = edge.childTable === 'tasks' ? -7 : 7;
      const laneY = highwayY + laneOffset;
      const turnX1 = px + 24;
      const turnX2 = cx - (edge.childTable === 'tasks' ? 24 : 30);

      const waypoints: Point[] = [
        { x: px, y: py },
        { x: turnX1, y: py },
        { x: turnX1, y: laneY },
        { x: turnX2, y: laneY },
        { x: turnX2, y: cy },
        { x: cx, y: cy },
      ];
      return {
        edge,
        path: roundedOrthogonalPath(waypoints, 8),
        parentPoint: { x: px, y: py },
        parentDir: 1,
        childPoint: { x: cx, y: cy },
        childDir: 1,
        labelPoint: { x: (turnX1 + turnX2) / 2, y: laneY - 10 },
      };
    }

    // Adjacent column orthogonal elbow with subtle channel staggering
    const stagger = ((staggerIndex % 3) - 1) * 7;
    const midX = Math.max(px + 20, Math.min(cx - 22, (px + cx) / 2 + stagger));
    const waypoints: Point[] =
      Math.abs(py - cy) < 2
        ? [
            { x: px, y: py },
            { x: cx, y: cy },
          ]
        : [
            { x: px, y: py },
            { x: midX, y: py },
            { x: midX, y: cy },
            { x: cx, y: cy },
          ];
    return {
      edge,
      path: roundedOrthogonalPath(waypoints, 8),
      parentPoint: { x: px, y: py },
      parentDir: 1,
      childPoint: { x: cx, y: cy },
      childDir: 1,
      labelPoint: { x: midX, y: (py + cy) / 2 },
    };
  }

  // Child dragged to the left of parent
  if (cRight + 16 <= pBox.x) {
    const px = pBox.x;
    const cx = cRight;
    const midX = (px + cx) / 2;
    const waypoints: Point[] = [
      { x: px, y: py },
      { x: midX, y: py },
      { x: midX, y: cy },
      { x: cx, y: cy },
    ];
    return {
      edge,
      path: roundedOrthogonalPath(waypoints, 8),
      parentPoint: { x: px, y: py },
      parentDir: -1,
      childPoint: { x: cx, y: cy },
      childDir: -1,
      labelPoint: { x: midX, y: (py + cy) / 2 },
    };
  }

  // Vertically stacked / horizontally overlapping tables: loop cleanly on the right side
  const loopX = Math.max(pRight, cRight) + 28 + (staggerIndex % 3) * 10;
  const waypoints: Point[] = [
    { x: pRight, y: py },
    { x: loopX, y: py },
    { x: loopX, y: cy },
    { x: cRight, y: cy },
  ];
  return {
    edge,
    path: roundedOrthogonalPath(waypoints, 8),
    parentPoint: { x: pRight, y: py },
    parentDir: 1,
    childPoint: { x: cRight, y: cy },
    childDir: -1,
    labelPoint: { x: loopX, y: (py + cy) / 2 },
  };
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

  // Interactive DbSchema canvas state (zoom, pan, draggable table positions)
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

  // Compute DbSchema layout boxes for all tables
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

  // Build all 1:N foreign-key relations from schema metadata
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

  // Incoming FKs (tables referencing selectedTable) for the docked right inspector
  const referencedBy = useMemo(() => {
    if (!selectedTable) {
      return [];
    }
    return erEdges.filter((e) => e.parentTable === selectedTable.table_name);
  }, [erEdges, selectedTable]);

  // Determine highlighted tables & edges based on selection / hover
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
      const scaleX = CANVAS_W / rect.width;
      const scaleY = CANVAS_H / rect.height;
      const scale = Math.max(scaleX, scaleY);
      return {
        x: (dxClient * scale) / zoom,
        y: (dyClient * scale) / zoom,
      };
    },
    [zoom]
  );

  const handleCanvasPointerDown = (
    e: ReactPointerEvent<SVGSVGElement>
  ): void => {
    if (e.button !== 0) {
      return;
    }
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
    if (e.button !== 0) {
      return;
    }
    e.stopPropagation();
    const box = tableBoxes.get(tableName);
    if (!box) {
      return;
    }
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
    if (!drag) {
      return;
    }
    const dxClient = e.clientX - drag.startClient.x;
    const dyClient = e.clientY - drag.startClient.y;
    const delta = clientToSvgDelta(dxClient, dyClient);

    if (drag.mode === 'pan') {
      setPan({
        x: drag.startPan.x + delta.x,
        y: drag.startPan.y + delta.y,
      });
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
    if (!drag) {
      return;
    }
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

  const selectedTableVisual = selectedTable
    ? (TABLE_VISUALS[selectedTable.table_name] ?? {
        icon: Database,
        tone: 'sage' as GlyphTone,
      })
    : { icon: Database, tone: 'sage' as GlyphTone };
  const SelectedTableIcon = selectedTableVisual.icon;
  const selectedTableSwatch = swatches[selectedTableVisual.tone];

  const selectedRuleVisual = selectedRuleGroup
    ? (RULE_GROUP_VISUALS[selectedRuleGroup.groupId] ?? {
        icon: ShieldCheck,
        tone: 'sage' as GlyphTone,
      })
    : { icon: ShieldCheck, tone: 'sage' as GlyphTone };
  const SelectedRuleIcon = selectedRuleVisual.icon;
  const selectedRuleSwatch = swatches[selectedRuleVisual.tone];

  // Flat matte theme colors for pure SVG DbSchema rendering
  const dotColor = dark
    ? 'rgba(236, 236, 236, 0.08)'
    : 'rgba(35, 32, 28, 0.1)';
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
    <div
      className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 overflow-hidden"
      data-testid="duckdb-telemetry-graph"
    >
      {/* LEFT PANE (~66%): DbSchema ER Diagram Canvas + Pipeline & SQL Rule Filter Strip */}
      <div className="lg:col-span-8 min-h-0 flex flex-col border-b lg:border-b-0 lg:border-r border-[var(--border)] bg-[var(--bg)] overflow-hidden">
        {/* Top Bar: 4-Step Pipeline Ribbon + Zoom/Reset Controls */}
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

        {/* Interactive DbSchema ER Canvas */}
        <div className="flex-1 min-h-[420px] relative overflow-hidden select-none">
          <svg
            ref={svgRef}
            viewBox={`0 0 ${CANVAS_W} ${CANVAS_H}`}
            preserveAspectRatio="xMidYMid meet"
            onPointerDown={handleCanvasPointerDown}
            onPointerMove={handleCanvasPointerMove}
            onPointerUp={handleCanvasPointerUp}
            onPointerCancel={handleCanvasPointerUp}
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
              {/* Layer 1: Orthogonal 1:N Crow's-Foot Foreign-Key Connectors */}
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
                  (edge.parentTable === focusTable ||
                    edge.childTable === focusTable);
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

                // Parent "1" bar tick coordinates
                const pTickX = parentPoint.x + parentDir * 9;
                // Child "N" crow's-foot coordinates
                const cStemX = childPoint.x - childDir * 11;
                const cBarX = childPoint.x - childDir * 14;

                return (
                  <g
                    key={edge.id}
                    opacity={opacity}
                    onMouseEnter={() => setHoveredEdgeId(edge.id)}
                    onMouseLeave={() => setHoveredEdgeId(null)}
                    style={{ transition: 'opacity 150ms ease' }}
                  >
                    <title>
                      {`${edge.childTable}.${edge.childColumn} -> ${edge.parentTable}.${edge.parentColumn} (N:1)`}
                    </title>
                    {/* Invisible wide hit-target for easy edge hover */}
                    <path
                      d={path}
                      fill="none"
                      stroke="transparent"
                      strokeWidth={12}
                    />
                    <path
                      d={path}
                      fill="none"
                      stroke={stroke}
                      strokeWidth={strokeWidth}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />

                    {/* Parent PK end-cap: anchor dot + perpendicular "1" bar */}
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

                    {/* Child FK end-cap: bar + 3-prong crow's-foot ("N") */}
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
                    <circle
                      cx={childPoint.x}
                      cy={childPoint.y}
                      r={2.2}
                      fill={stroke}
                    />

                    {/* Floating FK label pill when highlighted */}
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

              {/* Layer 2: Draggable DbSchema Table Entities */}
              {tables.map((tbl) => {
                const box = tableBoxes.get(tbl.table_name);
                if (!box) {
                  return null;
                }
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
                const dimmed =
                  selectedRuleGroup !== null && !isRuleSource ? true : false;

                const borderStroke = isSelected
                  ? sw.ink
                  : isRuleSource || isHovered
                    ? sw.edge
                    : isConnectedToFocus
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
                    onPointerDown={(e) =>
                      handleTablePointerDown(e, tbl.table_name)
                    }
                    onMouseEnter={() => setHoveredTable(tbl.table_name)}
                    onMouseLeave={() => setHoveredTable(null)}
                    style={{
                      cursor: 'pointer',
                      transition: 'opacity 150ms ease',
                    }}
                  >
                    {/* Outer Table Card */}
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

                    {/* Tinted Header Bar + Top 3px Accent Strip */}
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

                    {/* Table Name & Column Count Pill */}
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

                    {/* SQL Column Rows */}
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

                          {/* PK / FK Badge or Column Dot */}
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

                          {/* Column Name */}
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

                          {/* SQL Data Type */}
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

                    {/* Footer: Remaining Column Count */}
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

          {/* Compact DbSchema Legend Overlay */}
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

        {/* Compact Bottom Strip: SQL Rule Family Highlights */}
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

      {/* RIGHT PANE (~34%): Docked Schema / SQL Rule Inspector */}
      <div className="lg:col-span-4 min-h-0 flex flex-col bg-[var(--surface)] overflow-hidden">
        <div className="flex-1 min-h-0 overflow-y-auto p-5 space-y-4">
          {selectedRuleGroup ? (
            <div
              className="space-y-4"
              data-testid="duckdb-rule-group-inspector"
            >
              <div className="flex items-start gap-3">
                <span
                  className="w-9 h-9 rounded-[7px] inline-flex items-center justify-center shrink-0"
                  style={{
                    background: selectedRuleSwatch.halo,
                    border: `1px solid ${selectedRuleSwatch.edge}`,
                    color: selectedRuleSwatch.ink,
                  }}
                >
                  <SelectedRuleIcon className="w-4 h-4" />
                </span>
                <div className="min-w-0 space-y-1">
                  <div className="mono text-[9.5px] uppercase tracking-[0.1em] text-[var(--muted)]">
                    SQL Rule Family &middot; {selectedRuleGroup.rules.length}{' '}
                    Rules
                  </div>
                  <h3 className="text-[16px] font-medium text-[var(--ink)] leading-tight">
                    {selectedRuleGroup.label}
                  </h3>
                </div>
              </div>

              <div className="flex items-center gap-1.5 flex-wrap">
                <span className="mono text-[9.5px] uppercase text-[var(--muted)] mr-1">
                  Queries:
                </span>
                {selectedRuleGroup.sourceTables.map((src) => (
                  <button
                    key={src}
                    type="button"
                    onClick={() =>
                      setSelection({ kind: 'table', tableName: src })
                    }
                    className="optz-tag accent cursor-pointer hover:opacity-85"
                  >
                    {src}.parquet -&gt;
                  </button>
                ))}
              </div>

              <div className="space-y-2.5">
                {selectedRuleGroup.rules.map((rule) => (
                  <div
                    key={rule.rule_id}
                    className="p-3.5 rounded-[7px] border border-[var(--border)] bg-[var(--bg)] space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2 mono text-[11px]">
                      <span
                        className="font-medium"
                        style={{ color: selectedRuleSwatch.ink }}
                      >
                        {getBottleneckLabel(rule.bottleneck_id)}
                      </span>
                      <span className="text-[10px] text-[var(--muted)]">
                        {rule.source_tables.join(' + ')}
                      </span>
                    </div>
                    <div className="text-[13px] font-medium text-[var(--ink)]">
                      {rule.title}
                    </div>
                    <p className="mono text-[11px] text-[var(--body)] leading-relaxed">
                      {rule.signal}
                    </p>
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {rule.key_columns.map((col) => (
                        <span
                          key={col}
                          className="px-2 py-0.5 rounded-[4px] border border-[var(--hairline)] bg-[var(--surface)] mono text-[10px] text-[var(--muted)]"
                        >
                          {col}
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : selectedTable ? (
            <div className="space-y-4" data-testid="duckdb-table-inspector">
              <div className="flex items-start gap-3">
                <span
                  className="w-9 h-9 rounded-[7px] inline-flex items-center justify-center shrink-0"
                  style={{
                    background: selectedTableSwatch.halo,
                    border: `1px solid ${selectedTableSwatch.edge}`,
                    color: selectedTableSwatch.ink,
                  }}
                >
                  <SelectedTableIcon className="w-4 h-4" />
                </span>
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="mono text-[15px] font-medium text-[var(--ink)]">
                      {selectedTable.table_name}.parquet
                    </span>
                    <span
                      className="mono text-[10px] px-1.5 py-0.5 rounded-[4px]"
                      style={{
                        background: selectedTableSwatch.halo,
                        color: selectedTableSwatch.ink,
                      }}
                    >
                      {selectedTable.total_columns} COLS
                    </span>
                  </div>
                  <p className="text-[12.5px] text-[var(--body)] leading-relaxed">
                    {selectedTable.description}
                  </p>
                </div>
              </div>

              <div className="space-y-2">
                <div className="flex items-center gap-1.5 flex-wrap mono text-[10px]">
                  <span className="inline-flex items-center gap-1 px-2 py-1 rounded-[5px] border border-[var(--border)] bg-[var(--bg)] text-[var(--ink)]">
                    <KeyRound className="w-3 h-3" style={{ color: pkInk }} />
                    <span>PK: {selectedTable.primary_key}</span>
                  </span>
                  {selectedTable.foreign_keys.map((fk) => (
                    <button
                      key={`${fk.column}-${fk.target_table}`}
                      type="button"
                      onClick={() =>
                        setSelection({
                          kind: 'table',
                          tableName: fk.target_table,
                        })
                      }
                      className="inline-flex items-center gap-1 px-2 py-1 rounded-[5px] border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-[var(--ink)] cursor-pointer"
                    >
                      <Link2 className="w-3 h-3" style={{ color: fkInk }} />
                      <span>
                        {fk.column} -&gt; {fk.target_table}
                      </span>
                    </button>
                  ))}
                </div>

                {referencedBy.length > 0 && (
                  <div className="flex items-center gap-1.5 flex-wrap mono text-[10px]">
                    <span className="text-[9.5px] uppercase tracking-[0.08em] text-[var(--muted)]">
                      Referenced by:
                    </span>
                    {referencedBy.map((rel) => (
                      <button
                        key={rel.id}
                        type="button"
                        onClick={() =>
                          setSelection({
                            kind: 'table',
                            tableName: rel.childTable,
                          })
                        }
                        className="px-2 py-0.5 rounded-[4px] border border-[var(--hairline)] bg-[var(--bg)] text-[var(--body)] hover:border-[var(--border-strong)] cursor-pointer"
                      >
                        {rel.childTable}.{rel.childColumn}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {selectedTable.used_by_rules.length > 0 && (
                <div className="flex items-center gap-1.5 flex-wrap">
                  <span className="mono text-[9.5px] uppercase tracking-[0.08em] text-[var(--muted)]">
                    Feeds Rules:
                  </span>
                  {selectedTable.used_by_rules.map((rid) => (
                    <span key={rid} className="optz-tag accent">
                      {getRuleLabel(rid)}
                    </span>
                  ))}
                </div>
              )}

              <div className="space-y-2">
                <div className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
                  Major Analytical Columns ({selectedTable.major_columns.length}{' '}
                  of {selectedTable.total_columns})
                </div>
                <div className="space-y-1.5">
                  {selectedTable.major_columns.map((col) => {
                    const colVisual = getColumnCategoryVisual(col.category);
                    const ColIcon = colVisual.icon;
                    const colSw = swatches[colVisual.tone];
                    return (
                      <div
                        key={col.name}
                        className="p-2.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] flex items-start gap-2.5"
                      >
                        <span
                          className="w-6 h-6 rounded-[5px] inline-flex items-center justify-center shrink-0 mt-0.5"
                          style={{
                            background: colSw.halo,
                            color: colSw.ink,
                          }}
                          title={col.category}
                        >
                          <ColIcon className="w-3.5 h-3.5" />
                        </span>
                        <div className="min-w-0 flex-1 space-y-0.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="mono text-[11.5px] font-medium text-[var(--ink)] truncate">
                              {col.name}
                            </span>
                            <span className="mono text-[9.5px] text-[var(--subtle)] shrink-0">
                              {col.data_type}
                            </span>
                          </div>
                          <div className="text-[11.5px] text-[var(--muted)] leading-snug">
                            {col.note}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
