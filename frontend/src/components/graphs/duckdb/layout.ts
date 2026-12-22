import {
  Activity,
  AlertTriangle,
  AppWindow,
  ArrowLeftRight,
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
  Shield,
  ShieldAlert,
  ShieldCheck,
  Shuffle,
  SlidersHorizontal,
  Terminal,
  Workflow,
  type LucideIcon,
} from 'lucide-react';

import type { GlyphTone } from '@/components/architecture/ArchGlyphs';
import type { TelemetrySchemaTable, TelemetrySqlRuleSpec } from '@/lib/types';

export interface RuleGroupSummary {
  groupId: string;
  label: string;
  rules: TelemetrySqlRuleSpec[];
  sourceTables: string[];
}

export type SelectionState =
  { kind: 'table'; tableName: string } | { kind: 'ruleGroup'; groupId: string };

export interface TableRowSpec {
  name: string;
  dataType: string;
  keyKind: 'PK' | 'FK' | 'COL';
  fkTarget?: string;
}

export interface TableLayoutBox {
  x: number;
  y: number;
  w: number;
  h: number;
  rows: TableRowSpec[];
  hasFooter: boolean;
  hiddenCount: number;
}

export interface ErEdge {
  id: string;
  parentTable: string;
  parentColumn: string;
  childTable: string;
  childColumn: string;
  tone: GlyphTone;
}

export interface Point {
  x: number;
  y: number;
}

export interface ComputedErEdge {
  edge: ErEdge;
  path: string;
  parentPoint: Point;
  parentDir: 1 | -1;
  childPoint: Point;
  childDir: 1 | -1;
  labelPoint: Point;
}

export const CANVAS_W = 1180;
export const CANVAS_H = 700;
export const HEADER_H = 30;
export const ROW_H = 21;
export const FOOTER_H = 21;
export const DEFAULT_TABLE_W = 228;
export const TASKS_TABLE_W = 252;

export const INITIAL_POSITIONS: Record<string, Point> = {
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

export const TABLE_VISUALS: Record<
  string,
  { icon: LucideIcon; tone: GlyphTone }
> = {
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

export const RULE_GROUP_VISUALS: Record<
  string,
  { icon: LucideIcon; tone: GlyphTone }
> = {
  skew_stragglers: { icon: BarChart3, tone: 'terracotta' },
  memory_gc: { icon: Flame, tone: 'terracotta' },
  shuffle_scan: { icon: Shuffle, tone: 'sand' },
  plans_udf: { icon: Code2, tone: 'plum' },
  cache_failures: { icon: ShieldAlert, tone: 'cobalt' },
};

export const PIPELINE_ICONS: readonly { icon: LucideIcon; tone: GlyphTone }[] =
  [
    { icon: HardDrive, tone: 'cobalt' },
    { icon: Shield, tone: 'terracotta' },
    { icon: FileSpreadsheet, tone: 'teal' },
    { icon: Database, tone: 'sage' },
  ];

export const RULE_GROUP_ORDER = [
  'skew_stragglers',
  'memory_gc',
  'shuffle_scan',
  'plans_udf',
  'cache_failures',
] as const;

export function getColumnCategoryVisual(category: string): {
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

export function truncateMono(text: string, maxChars: number): string {
  if (text.length <= maxChars) {
    return text;
  }
  return `${text.slice(0, maxChars - 1)}…`;
}

export function buildTableRows(tbl: TelemetrySchemaTable): TableRowSpec[] {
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

export function routeErEdge(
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

  if (pRight + 16 <= cBox.x) {
    const px = pRight;
    const cx = cBox.x;
    const dx = cx - px;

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
