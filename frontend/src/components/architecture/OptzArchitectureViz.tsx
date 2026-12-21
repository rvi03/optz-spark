'use client';

import { Cloud, Maximize2, Minimize2, Server } from 'lucide-react';
import { useEffect, useRef, useState, type ReactElement } from 'react';

import { useTheme } from '@/lib/theme';

import { ArchGlyph, getGlyphSwatches, type GlyphTone } from './ArchGlyphs';
import {
  ARCHITECTURE_DIAGRAMS,
  resolveArchitectureDiagram,
  type ArchitectureDeploymentMode,
  type ArchitectureDiagramId,
} from './arch-diagrams';

const FONT_SANS = "var(--font-inter), 'Inter', -apple-system, sans-serif";
const FONT_MONO = "var(--font-ibm-plex-mono), 'IBM Plex Mono', monospace";

/**
 * Single-screen, non-scrollable, icon-first Optz-Spark architecture viewer supporting
 * System Overview plus dedicated diagrams for Agent Swarm, Ask AI, MCP Servers,
 * Hybrid RAG, Memory, Ontology, and Evals.
 */
export function OptzArchitectureViz(): ReactElement {
  const frameRef = useRef<HTMLDivElement | null>(null);
  const { mode } = useTheme();
  const dark = mode === 'dark';
  const swatches = getGlyphSwatches(dark);

  const [activeId, setActiveId] = useState<ArchitectureDiagramId>('overview');
  const [deployMode, setDeployMode] =
    useState<ArchitectureDeploymentMode>('oss');
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const requested = params.get('tab');
    if (
      requested &&
      ARCHITECTURE_DIAGRAMS.some((item) => item.id === requested)
    ) {
      setActiveId(requested as ArchitectureDiagramId);
    }
    const requestedStack = params.get('stack');
    if (requestedStack === 'aws' || requestedStack === 'oss') {
      setDeployMode(requestedStack);
    }
  }, []);

  useEffect(() => {
    const onFsChange = (): void => {
      setIsFullscreen(Boolean(document.fullscreenElement));
    };
    document.addEventListener('fullscreenchange', onFsChange);
    return () => document.removeEventListener('fullscreenchange', onFsChange);
  }, []);

  const diagram = resolveArchitectureDiagram(activeId, deployMode);

  const ui = dark
    ? {
        canvasBg: '#0A0A0A',
        sheetBg: '#111111',
        sheetBorder: 'rgba(255,255,255,0.085)',
        ink: '#ECECEC',
        muted: '#8E8E8E',
      }
    : {
        canvasBg: '#F8F3EB',
        sheetBg: '#FCF8F1',
        sheetBorder: 'rgba(35,32,28,0.11)',
        ink: '#1E1B18',
        muted: '#6B6359',
      };

  const toggleFullscreen = async (): Promise<void> => {
    if (!frameRef.current) {
      return;
    }
    if (document.fullscreenElement) {
      await document.exitFullscreen();
    } else {
      await frameRef.current.requestFullscreen();
    }
  };

  if (!diagram) {
    return <div />;
  }

  return (
    <div
      ref={frameRef}
      data-testid="optz-architecture-viz"
      className="optz-surface flex-1 min-h-0 overflow-hidden flex flex-col"
    >
      {/* Diagram View Switcher + Fullscreen */}
      <div className="px-4 py-2 border-b border-[var(--border)] flex items-center justify-between gap-3 flex-wrap shrink-0">
        <div
          className="inline-flex items-center p-0.5 rounded-[6px] border border-[var(--border)] bg-[var(--bg)] flex-wrap"
          role="tablist"
          aria-label="Architecture component diagrams"
        >
          {ARCHITECTURE_DIAGRAMS.map((item) => {
            const active = item.id === activeId;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={active}
                data-testid={`arch-tab-${item.id}`}
                onClick={() => setActiveId(item.id)}
                className={`mono text-[10.5px] uppercase tracking-[0.08em] px-2.5 py-1.5 rounded-[5px] transition-colors cursor-pointer ${
                  active
                    ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                    : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
                }`}
              >
                {item.tabLabel}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <div
            className="inline-flex items-center p-0.5 rounded-[6px] border border-[var(--border)] bg-[var(--bg)]"
            role="group"
            aria-label="Deployment stack view"
          >
            <button
              type="button"
              data-testid="arch-stack-oss"
              aria-pressed={deployMode === 'oss'}
              onClick={() => setDeployMode('oss')}
              className={`inline-flex items-center gap-1 mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1 rounded-[5px] transition-colors cursor-pointer ${
                deployMode === 'oss'
                  ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                  : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
              }`}
            >
              <Server className="w-3 h-3" />
              <span>OSS Local</span>
            </button>
            <button
              type="button"
              data-testid="arch-stack-aws"
              aria-pressed={deployMode === 'aws'}
              onClick={() => setDeployMode('aws')}
              className={`inline-flex items-center gap-1 mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1 rounded-[5px] transition-colors cursor-pointer ${
                deployMode === 'aws'
                  ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                  : 'text-[var(--muted)] hover:text-[var(--ink)] border border-transparent'
              }`}
            >
              <Cloud className="w-3 h-3" />
              <span>AWS Cloud</span>
            </button>
          </div>

          <button
            type="button"
            onClick={() => void toggleFullscreen()}
            aria-label={isFullscreen ? 'Exit fullscreen' : 'Fullscreen'}
            title={isFullscreen ? 'Exit fullscreen' : 'Fullscreen'}
            className="w-7 h-7 inline-flex items-center justify-center rounded-[5px] border border-[var(--border)] bg-[var(--bg)] text-[var(--ink)] hover:border-[var(--border-strong)] cursor-pointer shrink-0"
          >
            {isFullscreen ? (
              <Minimize2 className="w-3.5 h-3.5" />
            ) : (
              <Maximize2 className="w-3.5 h-3.5" />
            )}
          </button>
        </div>
      </div>

      {/* Fit-to-Screen Non-Scrollable SVG Canvas */}
      <div className="flex-1 min-h-0 overflow-hidden bg-[var(--bg)] p-2 flex items-center justify-center">
        <svg
          viewBox="0 0 1600 848"
          preserveAspectRatio="xMidYMid meet"
          className="w-full h-full max-w-full max-h-full block select-none"
          role="img"
          aria-label={`Optz-Spark ${diagram.tabLabel} (${deployMode === 'aws' ? 'AWS Cloud' : 'OSS Local'}) Architecture Diagram`}
        >
          <defs>
            {(Object.keys(swatches) as GlyphTone[]).map((tone) => (
              <marker
                key={tone}
                id={`glyph-arr-${tone}`}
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
                  stroke={swatches[tone].edge}
                  strokeWidth="1.8"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </marker>
            ))}
          </defs>

          <rect width="1600" height="848" fill={ui.canvasBg} />

          {/* Floating Zone Sheets */}
          {diagram.sheets.map((sheet) => {
            const sw = swatches[sheet.tone];
            return (
              <g key={sheet.id}>
                <rect
                  x={sheet.x}
                  y={sheet.y}
                  width={sheet.w}
                  height={sheet.h}
                  rx="14"
                  fill={ui.sheetBg}
                  stroke={ui.sheetBorder}
                  strokeWidth="1"
                />
                <circle
                  cx={sheet.x + 24}
                  cy={sheet.y + 24}
                  r="4.5"
                  fill={sw.primary}
                />
                <text
                  x={sheet.x + 38}
                  y={sheet.y + 27.5}
                  fontFamily={FONT_MONO}
                  fontSize="10.5"
                  fontWeight="500"
                  letterSpacing="0.11em"
                  fill={sw.ink}
                >
                  {sheet.title}
                </text>
                <text
                  x={sheet.x + 20}
                  y={sheet.y + 45}
                  fontFamily={FONT_SANS}
                  fontSize="11"
                  fill={ui.muted}
                >
                  {sheet.subtitle}
                </text>
              </g>
            );
          })}

          {/* Bridge Labels */}
          {diagram.bridgeLabels.map((bl, idx) => (
            <text
              key={`${bl.text}-${idx}`}
              x={bl.x}
              y={bl.y}
              textAnchor="middle"
              fontFamily={FONT_MONO}
              fontSize="9.5"
              letterSpacing="0.1em"
              fill={swatches[bl.tone].ink}
              stroke={ui.canvasBg}
              strokeWidth="6"
              paintOrder="stroke"
            >
              {bl.text}
            </text>
          ))}

          {/* Orthogonal Rounded Paths & Feedback Loops */}
          {diagram.curves.map((curve, idx) => {
            const sw = swatches[curve.tone];
            return (
              <g key={`${curve.d}-${idx}`}>
                <path
                  d={curve.d}
                  fill="none"
                  stroke={sw.edge}
                  strokeWidth="1.6"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeDasharray={curve.dashed ? '5 4' : undefined}
                  markerEnd={`url(#glyph-arr-${curve.tone})`}
                />
                {curve.label &&
                  curve.lx !== undefined &&
                  curve.ly !== undefined && (
                    <text
                      x={curve.lx}
                      y={curve.ly}
                      textAnchor="middle"
                      fontFamily={FONT_MONO}
                      fontSize="9.6"
                      fontWeight="500"
                      fill={sw.ink}
                      stroke={ui.sheetBg}
                      strokeWidth="4"
                      paintOrder="stroke"
                    >
                      {curve.label}
                    </text>
                  )}
              </g>
            );
          })}

          {/* Straight Flow Arrows */}
          {diagram.arrows.map((arrow, idx) => {
            const sw = swatches[arrow.tone];
            const mx = (arrow.x1 + arrow.x2) / 2 + (arrow.labelOffsetX ?? 0);
            const my =
              (arrow.y1 + arrow.y2) / 2 +
              (arrow.labelOffsetY ?? (arrow.y1 === arrow.y2 ? -10 : 3));
            return (
              <g key={`${arrow.x1}-${arrow.y1}-${idx}`}>
                <line
                  x1={arrow.x1}
                  y1={arrow.y1}
                  x2={arrow.x2}
                  y2={arrow.y2}
                  stroke={sw.edge}
                  strokeWidth="1.6"
                  strokeLinecap="round"
                  strokeDasharray={arrow.dashed ? '4 4' : undefined}
                  markerEnd={`url(#glyph-arr-${arrow.tone})`}
                />
                {arrow.label && (
                  <text
                    x={mx}
                    y={my}
                    textAnchor="middle"
                    fontFamily={FONT_MONO}
                    fontSize="9.6"
                    fontWeight="500"
                    fill={sw.ink}
                    stroke={ui.sheetBg}
                    strokeWidth="4.5"
                    paintOrder="stroke"
                  >
                    {arrow.label}
                  </text>
                )}
              </g>
            );
          })}

          {/* Non-Selectable Icon-First Components */}
          {diagram.nodes.map((node) => {
            const sw = swatches[node.tone];
            return (
              <g key={node.id} data-testid={`viz-node-${node.id}`}>
                <ArchGlyph
                  name={node.glyph}
                  tone={node.tone}
                  x={node.x}
                  y={node.y}
                  dark={dark}
                />

                <text
                  x={node.x}
                  y={node.y + 44}
                  textAnchor="middle"
                  fontFamily={FONT_SANS}
                  fontSize="13.5"
                  fontWeight="600"
                  fill={ui.ink}
                  letterSpacing="-0.015em"
                >
                  {node.title}
                </text>
                <text
                  x={node.x}
                  y={node.y + 60}
                  textAnchor="middle"
                  fontFamily={FONT_MONO}
                  fontSize="9.8"
                  fill={sw.ink}
                >
                  {node.subtitle}
                </text>
                {node.tools && node.tools.length > 0 && (
                  <g>
                    <rect
                      x={node.x - 166}
                      y={node.y + 72}
                      width="332"
                      height={node.tools.length * 19 + 14}
                      rx="8"
                      fill={ui.canvasBg}
                      stroke={sw.edge}
                      strokeOpacity="0.45"
                      strokeWidth="1"
                    />
                    {node.tools.map((toolLine, tIdx) => {
                      const lineY = node.y + 89 + tIdx * 19;
                      return (
                        <g key={toolLine}>
                          <circle
                            cx={node.x - 154}
                            cy={lineY - 3}
                            r="2.2"
                            fill={sw.ink}
                            opacity="0.75"
                          />
                          <text
                            x={node.x - 145}
                            y={lineY}
                            textAnchor="start"
                            fontFamily={FONT_MONO}
                            fontSize="9.4"
                            fill={ui.ink}
                            opacity="0.9"
                          >
                            {toolLine}
                          </text>
                        </g>
                      );
                    })}
                  </g>
                )}
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
}
