/**
 * Concept-matched, icon-first architecture blueprints for System Overview and each
 * core AI component (Agent Swarm, Ask AI, MCP Servers, Hybrid RAG, Bi-Temporal Memory,
 * Spark Ontology, and Pydantic Evals).
 */

import type { ArchGlyphName, GlyphTone } from '../ArchGlyphs';

export type ArchitectureDiagramId =
  | 'overview'
  | 'swarm'
  | 'ask_ai'
  | 'mcp'
  | 'rag'
  | 'memory'
  | 'ontology'
  | 'evals';

export type ArchitectureDeploymentMode = 'oss' | 'aws';

export interface DiagramSheet {
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
  title: string;
  subtitle: string;
  tone: GlyphTone;
}

export interface DiagramNode {
  id: string;
  x: number;
  y: number;
  title: string;
  subtitle: string;
  glyph: ArchGlyphName;
  tone: GlyphTone;
  tools?: readonly string[];
}

export interface DiagramArrow {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  label?: string;
  tone: GlyphTone;
  dashed?: boolean;
  labelOffsetX?: number;
  labelOffsetY?: number;
}

export interface DiagramCurve {
  d: string;
  lx?: number;
  ly?: number;
  label?: string;
  tone: GlyphTone;
  dashed?: boolean;
}

export interface DiagramBridgeLabel {
  x: number;
  y: number;
  text: string;
  tone: GlyphTone;
}

export interface ArchitectureDiagramSpec {
  id: ArchitectureDiagramId;
  tabLabel: string;
  sheets: readonly DiagramSheet[];
  nodes: readonly DiagramNode[];
  arrows: readonly DiagramArrow[];
  curves: readonly DiagramCurve[];
  bridgeLabels: readonly DiagramBridgeLabel[];
}
