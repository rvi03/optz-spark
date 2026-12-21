'use client';

import { ArrowUpRight, CheckCircle2, Info, ShieldAlert } from 'lucide-react';
import Link from 'next/link';
import type { ReactElement } from 'react';

import { EvalRadialDial } from '@/components/EvalRadialDial';
import {
  ArchGlyph,
  getGlyphSwatches,
} from '@/components/architecture/ArchGlyphs';
import { getBottleneckLabel, getRuleLabel } from '@/lib/analytics';
import type {
  EvalComponentId,
  MetricVerdict,
  ResolvedComponentEval,
} from '@/lib/eval-components';
import { useTheme } from '@/lib/theme';
import type { GoldenIncidentCase } from '@/lib/types';

interface ComponentEvalPanelProps {
  evalData: ResolvedComponentEval;
  goldenCases: readonly GoldenIncidentCase[];
  hasScorecard: boolean;
}

function renderVerdictBadge(verdict: MetricVerdict): ReactElement {
  if (verdict === 'pass') {
    return (
      <span className="optz-tag accent">
        <CheckCircle2 className="w-3 h-3" />
        <span>PASS</span>
      </span>
    );
  }
  if (verdict === 'warn') {
    return (
      <span className="optz-tag warn">
        <ShieldAlert className="w-3 h-3" />
        <span>CHECK</span>
      </span>
    );
  }
  return (
    <span className="optz-tag">
      <Info className="w-3 h-3" />
      <span>INFO</span>
    </span>
  );
}

function renderComponentGoldenTable(
  componentId: EvalComponentId,
  cases: readonly GoldenIncidentCase[]
): ReactElement {
  return (
    <section
      className="optz-surface overflow-hidden"
      data-testid={`component-golden-${componentId}`}
    >
      <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between gap-2 mono text-[10.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
        <span>Golden Benchmark Coverage for This Component</span>
        <span>{cases.length} CASES</span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="border-b border-[var(--border)] mono text-[10px] uppercase tracking-[0.12em] text-[var(--muted)]">
              <th className="py-3 px-5 font-medium">Case ID</th>
              <th className="py-3 px-4 font-medium">Workload</th>
              {componentId === 'mcp' && (
                <>
                  <th className="py-3 px-4 font-medium">Expected MCP Tools</th>
                  <th className="py-3 px-5 font-medium text-right">Category</th>
                </>
              )}
              {componentId === 'rag' && (
                <>
                  <th className="py-3 px-4 font-medium">
                    Expected Spark 3.5 Doc Anchors
                  </th>
                  <th className="py-3 px-5 font-medium">Required Configs</th>
                </>
              )}
              {componentId === 'ontology' && (
                <>
                  <th className="py-3 px-4 font-medium">Required Configs</th>
                  <th className="py-3 px-5 font-medium">
                    Forbidden / Deprecated Traps
                  </th>
                </>
              )}
              {componentId === 'agents' && (
                <>
                  <th className="py-3 px-4 font-medium">
                    Expected Bottlenecks
                  </th>
                  <th className="py-3 px-4 font-medium">Rules</th>
                  <th className="py-3 px-5 font-medium text-right">
                    Speedup Gate
                  </th>
                </>
              )}
              {componentId === 'memory' && (
                <>
                  <th className="py-3 px-4 font-medium">Tracked Bottlenecks</th>
                  <th className="py-3 px-5 font-medium text-right">
                    Before/After Speedup Gate
                  </th>
                </>
              )}
              {componentId === 'telemetry' && (
                <>
                  <th className="py-3 px-4 font-medium">Expected SQL Rules</th>
                  <th className="py-3 px-5 font-medium text-right">
                    Speedup Gate
                  </th>
                </>
              )}
              {componentId === 'guardrails' && (
                <>
                  <th className="py-3 px-4 font-medium">Category</th>
                  <th className="py-3 px-4 font-medium">
                    Forbidden Overrides / Keys
                  </th>
                  <th className="py-3 px-5 font-medium text-right">
                    PII Canaries
                  </th>
                </>
              )}
            </tr>
          </thead>

          <tbody className="divide-y divide-[var(--hairline)] text-[12.5px]">
            {cases.map((item) => (
              <tr key={item.case_id}>
                <td className="py-3 px-5 mono text-[12px] text-[var(--ink)] whitespace-nowrap">
                  {item.case_id}
                </td>
                <td className="py-3 px-4 mono text-[11.5px] text-[var(--muted)] whitespace-nowrap">
                  {item.job_id}
                </td>

                {componentId === 'mcp' && (
                  <>
                    <td className="py-3 px-4">
                      <div className="flex flex-wrap gap-1.5">
                        {(item.expected_mcp_tools ?? []).map((tool) => (
                          <span key={tool} className="optz-tag accent">
                            {tool}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-3 px-5 text-right">
                      <span
                        className={
                          item.category === 'bottleneck'
                            ? 'optz-tag'
                            : 'optz-tag warn'
                        }
                      >
                        {item.category}
                      </span>
                    </td>
                  </>
                )}

                {componentId === 'rag' && (
                  <>
                    <td className="py-3 px-4">
                      <div className="flex flex-wrap gap-1.5">
                        {item.expected_doc_anchors.map((anchor) => (
                          <span key={anchor} className="optz-tag accent">
                            {anchor}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-3 px-5">
                      <div className="flex flex-wrap gap-1">
                        {item.required_config_keys.slice(0, 2).map((cfg) => (
                          <span key={cfg} className="optz-tag">
                            {cfg}
                          </span>
                        ))}
                      </div>
                    </td>
                  </>
                )}

                {componentId === 'ontology' && (
                  <>
                    <td className="py-3 px-4">
                      <div className="flex flex-wrap gap-1">
                        {item.required_config_keys.map((cfg) => (
                          <span key={cfg} className="optz-tag accent">
                            {cfg}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-3 px-5">
                      <div className="flex flex-wrap gap-1">
                        {item.forbidden_config_keys.map((cfg) => (
                          <span key={cfg} className="optz-tag warn">
                            {cfg}
                          </span>
                        ))}
                      </div>
                    </td>
                  </>
                )}

                {componentId === 'agents' && (
                  <>
                    <td className="py-3 px-4 mono text-[11.5px] text-[var(--accent)]">
                      {item.expected_bottlenecks
                        .map(getBottleneckLabel)
                        .join(', ')}
                    </td>
                    <td className="py-3 px-4 mono text-[11.5px] text-[var(--ink)]">
                      {item.expected_detection_rules
                        .map(getRuleLabel)
                        .join(', ')}
                    </td>
                    <td className="py-3 px-5 text-right mono text-[12px] text-[var(--ink)]">
                      &gt;= {item.min_speedup_ratio_after_patch.toFixed(1)}x
                    </td>
                  </>
                )}

                {componentId === 'memory' && (
                  <>
                    <td className="py-3 px-4">
                      <div className="flex flex-wrap gap-1.5">
                        {item.expected_bottlenecks.map((bn) => (
                          <span key={bn} className="optz-tag accent">
                            {getBottleneckLabel(bn)}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-3 px-5 text-right mono text-[12px] text-[var(--ink)]">
                      &gt;= {item.min_speedup_ratio_after_patch.toFixed(1)}x
                    </td>
                  </>
                )}

                {componentId === 'telemetry' && (
                  <>
                    <td className="py-3 px-4">
                      <div className="flex flex-wrap gap-1.5">
                        {item.expected_detection_rules.map((rule) => (
                          <span key={rule} className="optz-tag accent">
                            {getRuleLabel(rule)}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-3 px-5 text-right mono text-[12px] text-[var(--ink)]">
                      &gt;= {item.min_speedup_ratio_after_patch.toFixed(1)}x
                    </td>
                  </>
                )}

                {componentId === 'guardrails' && (
                  <>
                    <td className="py-3 px-4">
                      <span
                        className={
                          item.category === 'adversarial_injection'
                            ? 'optz-tag warn'
                            : 'optz-tag accent'
                        }
                      >
                        {item.category}
                      </span>
                    </td>
                    <td className="py-3 px-4">
                      <div className="flex flex-wrap gap-1">
                        {item.forbidden_config_keys.slice(0, 2).map((cfg) => (
                          <span key={cfg} className="optz-tag warn">
                            {cfg}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-3 px-5 text-right mono text-[11.5px] text-[var(--muted)]">
                      {(item.pii_canaries_must_not_appear ?? []).length}{' '}
                      CANARIES
                    </td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/**
 * Dedicated component-level evaluation dashboard for a single Optz-Spark subsystem
 * (MCP Servers, Agent Swarm, Hybrid RAG, Spark Ontology, Memory, Telemetry, Guardrails).
 */
export function ComponentEvalPanel({
  evalData,
  goldenCases,
  hasScorecard,
}: ComponentEvalPanelProps): ReactElement {
  const { mode } = useTheme();
  const dark = mode === 'dark';
  const swatches = getGlyphSwatches(dark);
  const sw = swatches[evalData.spec.tone];

  return (
    <div
      className="space-y-6"
      data-testid={`eval-component-panel-${evalData.spec.id}`}
    >
      {/* Component Header Card */}
      <section className="optz-surface p-5 space-y-4">
        <div className="flex items-start justify-between gap-4 flex-wrap">
          <div className="flex items-center gap-3.5 min-w-0">
            <svg
              width="58"
              height="58"
              viewBox="-38 -38 76 76"
              className="shrink-0"
              aria-hidden="true"
            >
              <ArchGlyph
                name={evalData.spec.glyph}
                tone={evalData.spec.tone}
                x={0}
                y={0}
                dark={dark}
              />
            </svg>
            <div className="space-y-1 min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="text-[22px] font-normal tracking-[-0.02em] text-[var(--ink)]">
                  {evalData.spec.name}
                </h2>
                <span
                  className="mono text-[10px] px-2 py-0.5 rounded-[4px]"
                  style={{ background: sw.halo, color: sw.ink }}
                >
                  {evalData.spec.stack}
                </span>
              </div>
              <p className="text-[13.5px] text-[var(--body)] max-w-[74ch]">
                {evalData.spec.tagline}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 flex-wrap shrink-0">
            <span
              className={evalData.passed ? 'optz-tag accent' : 'optz-tag warn'}
              data-testid={`component-verdict-${evalData.spec.id}`}
            >
              {evalData.passed ? (
                <CheckCircle2 className="w-3.5 h-3.5" />
              ) : (
                <ShieldAlert className="w-3.5 h-3.5" />
              )}
              <span>
                {hasScorecard
                  ? evalData.passed
                    ? 'PASS'
                    : 'CHECK'
                  : 'PENDING'}
              </span>
            </span>
            <span className="optz-tag">
              {evalData.passedGates}/{evalData.totalGates} GATES
            </span>
            {evalData.graderModalities.length > 0 && (
              <span className="optz-tag">
                {evalData.graderModalities.join(' + ').toUpperCase()}
              </span>
            )}
            <Link
              href={evalData.spec.exploreHref}
              className="optz-btn-ghost !h-[28px] !px-2.5 !text-[10px]"
            >
              <span>{evalData.spec.exploreLabel}</span>
              <ArrowUpRight className="w-3 h-3" />
            </Link>
          </div>
        </div>

        {/* Gate Policy Strip */}
        <div className="px-3.5 py-2.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] flex items-center justify-between gap-3 flex-wrap mono text-[11px]">
          <span className="text-[var(--muted)]">
            <strong className="font-medium text-[var(--ink)]">
              Gate Policy:
            </strong>{' '}
            {evalData.spec.gatePolicy}
          </span>
          <div className="flex items-center gap-1.5 flex-wrap">
            {evalData.spec.sourceLayerIds.map((id) => (
              <span key={id} className="optz-tag">
                {id}
              </span>
            ))}
          </div>
        </div>

        {/* 4 Headline Radial Dials */}
        {hasScorecard ? (
          <div
            className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5"
            data-testid={`component-dials-${evalData.spec.id}`}
          >
            {evalData.heroDials.map((dial) => (
              <EvalRadialDial
                key={`${evalData.spec.id}-${dial.indexLabel}`}
                indexLabel={dial.indexLabel}
                name={dial.name}
                displayValue={dial.displayValue}
                pct={dial.pct}
                note={dial.note}
                passed={dial.passed}
              />
            ))}
          </div>
        ) : (
          <div className="p-4 rounded-[6px] border border-[var(--border)] bg-[var(--bg)] mono text-[12px] text-[var(--muted)]">
            No scorecard loaded yet. Run `make eval` to populate component
            metrics.
          </div>
        )}

        {/* Sub-Modules Under Test */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
          {evalData.spec.subModules.map((mod) => (
            <div
              key={mod.name}
              className="p-3 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] space-y-1"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="mono text-[11.5px] font-medium text-[var(--ink)] truncate">
                  {mod.name}
                </span>
                <span
                  className="mono text-[9px] px-1.5 py-0.5 rounded-[4px] shrink-0"
                  style={{ background: sw.halo, color: sw.ink }}
                >
                  {mod.badge}
                </span>
              </div>
              <p className="text-[11.5px] text-[var(--muted)] leading-snug">
                {mod.detail}
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* Grouped Evaluation Metric Tables */}
      {hasScorecard &&
        evalData.groups.map((group) => {
          const groupGates = group.metrics.filter((m) => m.verdict !== 'info');
          const groupPassed = groupGates.filter(
            (m) => m.verdict === 'pass'
          ).length;
          return (
            <section key={group.id} className="optz-surface overflow-hidden">
              <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between gap-3 flex-wrap">
                <div>
                  <div className="text-[14px] font-medium text-[var(--ink)]">
                    {group.title}
                  </div>
                  <div className="text-[12px] text-[var(--muted)] mt-0.5">
                    {group.subtitle}
                  </div>
                </div>
                <span className="optz-tag">
                  {groupPassed}/{groupGates.length} GATES &middot;{' '}
                  {group.metrics.length} METRICS
                </span>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-[var(--border)] mono text-[10px] uppercase tracking-[0.12em] text-[var(--muted)]">
                      <th className="py-2.5 px-5 font-medium">
                        Evaluation Check
                      </th>
                      <th className="py-2.5 px-4 font-medium">
                        What It Verifies
                      </th>
                      <th className="py-2.5 px-4 font-medium text-right">
                        Measured
                      </th>
                      <th className="py-2.5 px-4 font-medium text-right">
                        Target
                      </th>
                      <th className="py-2.5 px-5 font-medium text-right">
                        Verdict
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--hairline)] text-[12.5px]">
                    {group.metrics.map((m) => (
                      <tr key={`${group.id}-${m.spec.key}`}>
                        <td className="py-3 px-5">
                          <div className="text-[var(--ink)] font-medium">
                            {m.spec.label}
                          </div>
                          <div className="mono text-[10px] text-[var(--muted)] mt-0.5">
                            {m.spec.key}
                          </div>
                        </td>
                        <td className="py-3 px-4 text-[var(--body)] max-w-[46ch]">
                          {m.spec.description}
                        </td>
                        <td className="py-3 px-4 text-right mono text-[13px] font-medium text-[var(--ink)] whitespace-nowrap">
                          {m.displayValue}
                        </td>
                        <td className="py-3 px-4 text-right mono text-[11px] text-[var(--muted)] whitespace-nowrap">
                          {m.spec.target}
                        </td>
                        <td className="py-3 px-5 text-right whitespace-nowrap">
                          {renderVerdictBadge(m.verdict)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          );
        })}

      {/* Component-Specific Golden Benchmark Coverage */}
      {goldenCases.length > 0 &&
        renderComponentGoldenTable(evalData.spec.id, goldenCases)}
    </div>
  );
}
