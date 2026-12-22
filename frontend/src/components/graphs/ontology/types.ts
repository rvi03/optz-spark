import {
  AlertTriangle,
  Flame,
  Scale,
  SlidersHorizontal,
  Wrench,
  type LucideIcon,
} from 'lucide-react';

import type {
  ArchGlyphName,
  GlyphTone,
} from '@/components/architecture/ArchGlyphs';
import type { OntologyNodeType } from '@/lib/types';

export type TopicId =
  'bn01' | 'bn02' | 'bn04' | 'bn06' | 'bn09' | 'bn10' | 'guardrails';

export type InspectorTab = 'node' | 'shacl';

export interface NeoNode {
  id: string;
  label: string;
  sublabel: string;
  fullName: string;
  nodeType: OntologyNodeType;
  description: string;
  properties: Record<string, string>;
  x: number;
  y: number;
  r: number;
}

export interface NeoEdge {
  id: string;
  source: string;
  target: string;
  relation: string;
  curve?: number;
}

export interface OntologyTopicGraph {
  id: TopicId;
  shortLabel: string;
  cypher: string;
  defaultSelectedId: string;
  nodes: readonly NeoNode[];
  edges: readonly NeoEdge[];
}

export const CANVAS_W = 980;
export const CANVAS_H = 540;

export const NODE_STYLE: Record<
  OntologyNodeType,
  { badge: string; icon: LucideIcon; glyph: ArchGlyphName; tone: GlyphTone }
> = {
  Symptom: {
    badge: ':Symptom',
    icon: AlertTriangle,
    glyph: 'diagnostics',
    tone: 'terracotta',
  },
  RootCause: {
    badge: ':RootCause',
    icon: Flame,
    glyph: 'ontology',
    tone: 'plum',
  },
  Action: {
    badge: ':Action',
    icon: Wrench,
    glyph: 'patch',
    tone: 'teal',
  },
  SparkConfig: {
    badge: ':SparkConfig',
    icon: SlidersHorizontal,
    glyph: 'shacl',
    tone: 'sage',
  },
  Tradeoff: {
    badge: ':Tradeoff',
    icon: Scale,
    glyph: 'guard',
    tone: 'sand',
  },
};

export function shortConfigKey(key: string): string {
  return key
    .replace(/^spark\.sql\.adaptive\.coalescePartitions\./, 'coalesce.')
    .replace(/^spark\.sql\.adaptive\.skewJoin\./, 'skewJoin.')
    .replace(/^spark\.sql\.adaptive\./, 'aqe.')
    .replace(/^spark\.sql\.execution\./, 'exec.')
    .replace(/^spark\.sql\./, 'sql.')
    .replace(/^spark\.dynamicAllocation\./, 'dra.')
    .replace(/^spark\.memory\./, 'mem.')
    .replace(/^spark\./, '');
}
