import type {
  ArchGlyphName,
  GlyphTone,
} from '@/components/architecture/ArchGlyphs';

export type EvalComponentId =
  'mcp' | 'agents' | 'rag' | 'ontology' | 'memory' | 'telemetry' | 'guardrails';

export type EvalTabId = 'overview' | EvalComponentId;

export type MetricFormat =
  'pct' | 'decimal' | 'signed' | 'ms' | 'sec' | 'usd' | 'int';

export type MetricVerdict = 'pass' | 'warn' | 'info';

export interface ComponentMetricSpec {
  key: string;
  sourceLayerId: string;
  label: string;
  description: string;
  format: MetricFormat;
  target: string;
  evaluate: (value: number) => MetricVerdict;
  /** Optional mapping to 0..1 dial fill when used as a hero metric. */
  dialPct?: (value: number) => number;
}

export interface ComponentMetricGroupSpec {
  id: string;
  title: string;
  subtitle: string;
  metrics: readonly ComponentMetricSpec[];
}

export interface ComponentSubModule {
  name: string;
  detail: string;
  badge: string;
}

export interface EvalComponentSpec {
  id: EvalComponentId;
  name: string;
  shortName: string;
  tagline: string;
  stack: string;
  tone: GlyphTone;
  glyph: ArchGlyphName;
  sourceLayerIds: readonly string[];
  exploreHref: string;
  exploreLabel: string;
  gatePolicy: string;
  primaryMetricKey: string;
  primaryLayerId: string;
  primaryLabel: string;
  primaryFormat: MetricFormat;
  primaryDialPct: (value: number) => number;
  subModules: readonly ComponentSubModule[];
  heroMetrics: readonly {
    key: string;
    sourceLayerId: string;
    name: string;
    format: MetricFormat;
    note: string;
    dialPct: (value: number) => number;
    evaluate: (value: number) => MetricVerdict;
  }[];
  groups: readonly ComponentMetricGroupSpec[];
}

export interface ResolvedMetric {
  spec: ComponentMetricSpec;
  value: number | null;
  displayValue: string;
  verdict: MetricVerdict;
}

export interface ResolvedHeroDial {
  indexLabel: string;
  name: string;
  displayValue: string;
  pct: number;
  note: string;
  passed: boolean;
}

export interface ResolvedComponentEval {
  spec: EvalComponentSpec;
  passed: boolean;
  passedGates: number;
  totalGates: number;
  totalMetrics: number;
  primaryDisplay: string;
  primaryPct: number;
  heroDials: ResolvedHeroDial[];
  groups: {
    id: string;
    title: string;
    subtitle: string;
    metrics: ResolvedMetric[];
  }[];
  graderModalities: string[];
}

export function formatEvalMetric(
  value: number | null,
  format: MetricFormat
): string {
  if (value === null || Number.isNaN(value)) {
    return '--';
  }
  switch (format) {
    case 'pct':
      return `${(value * 100).toFixed(value === 0 || value === 1 ? 0 : 1)}%`;
    case 'decimal':
      return value.toFixed(value === 0 || value === 1 ? 2 : 3);
    case 'signed':
      return `${value >= 0 ? '+' : ''}${value.toFixed(3)}`;
    case 'ms':
      return `${value >= 100 ? value.toFixed(0) : value.toFixed(1)} ms`;
    case 'sec':
      return `${value < 0.1 ? value.toFixed(4) : value.toFixed(2)} s`;
    case 'usd':
      return `$${value.toFixed(4)}`;
    case 'int':
      return Math.round(value).toLocaleString();
  }
}

export const gte =
  (threshold: number): ((v: number) => MetricVerdict) =>
  (v) =>
    v >= threshold ? 'pass' : 'warn';

export const lte =
  (threshold: number): ((v: number) => MetricVerdict) =>
  (v) =>
    v <= threshold ? 'pass' : 'warn';

export const eq =
  (target: number): ((v: number) => MetricVerdict) =>
  (v) =>
    v === target ? 'pass' : 'warn';

export const infoOnly = (): MetricVerdict => 'info';

export const clamp01 = (v: number): number => Math.max(0, Math.min(1, v));
export const invert01 = (v: number): number => clamp01(1 - v);
