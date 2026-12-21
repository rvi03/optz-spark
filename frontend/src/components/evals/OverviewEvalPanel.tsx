'use client';

import {
  ArrowUpRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { useState, type ReactElement } from 'react';

import {
  ArchGlyph,
  getGlyphSwatches,
} from '@/components/architecture/ArchGlyphs';
import { getRuleLabel } from '@/lib/analytics';
import {
  resolveStatShipGates,
  type EvalComponentId,
  type ResolvedComponentEval,
} from '@/lib/eval-components';
import { formatUsd } from '@/lib/format';
import { useTheme } from '@/lib/theme';
import type { EvalScorecard, GoldenIncidentCase } from '@/lib/types';

interface OverviewEvalPanelProps {
  scorecard: EvalScorecard | null;
  isLoading: boolean;
  resolvedComponents: readonly ResolvedComponentEval[];
  goldenCases: readonly GoldenIncidentCase[];
  onSelectComponent: (id: EvalComponentId) => void;
}

/**
 * Component-grouped Evals overview displaying all 7 application component scorecards,
 * statistical ship gates, and the Golden Spark 3.5 benchmark dataset.
 */
export function OverviewEvalPanel({
  scorecard,
  isLoading,
  resolvedComponents,
  goldenCases,
  onSelectComponent,
}: OverviewEvalPanelProps): ReactElement {
  const { mode } = useTheme();
  const dark = mode === 'dark';
  const swatches = getGlyphSwatches(dark);
  const [showAllStatGates, setShowAllStatGates] = useState<boolean>(false);

  const passedComponents = resolvedComponents.filter((c) => c.passed).length;
  const cascade = scorecard?.grader_cascade ?? {};
  const totalMetricsCount =
    scorecard?.layers.reduce(
      (acc, layer) => acc + Object.keys(layer.metrics).length,
      0
    ) ?? 0;

  const statGates = resolveStatShipGates(scorecard);
  const visibleStatMetrics = showAllStatGates
    ? statGates.metrics
    : statGates.metrics.slice(0, 6);

  return (
    <div className="space-y-6" data-testid="eval-overview-panel">
      {/* Summary KPI Strip */}
      <section className="optz-kpi-strip">
        <div className="optz-kpi-cell">
          <span className="mono text-[10.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
            Component Verdict
          </span>
          <div className="flex items-baseline justify-between gap-2">
            <span
              className={`mono text-[26px] font-medium ${
                !scorecard
                  ? 'text-[var(--muted)]'
                  : scorecard.overall_passed
                    ? 'text-[var(--accent)]'
                    : 'text-[var(--warn)]'
              }`}
            >
              {!scorecard
                ? 'PENDING'
                : scorecard.overall_passed
                  ? 'PASS'
                  : 'FAIL'}
            </span>
            <span className="mono text-[10.5px] text-[var(--muted)]">
              {passedComponents} / {resolvedComponents.length} COMPONENTS
            </span>
          </div>
        </div>

        <div className="optz-kpi-cell">
          <span className="mono text-[10.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
            Golden Dataset
          </span>
          <div className="flex items-baseline justify-between gap-2">
            <span className="mono text-[26px] font-medium text-[var(--ink)]">
              {goldenCases.length} Cases
            </span>
            <span className="mono text-[10.5px] text-[var(--muted)]">
              {totalMetricsCount} METRICS
            </span>
          </div>
        </div>

        <div className="optz-kpi-cell">
          <span className="mono text-[10.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
            Grader Cascade
          </span>
          <div className="flex items-baseline justify-between gap-2">
            <span className="mono text-[18px] font-medium text-[var(--ink)]">
              {cascade.code_based ?? totalMetricsCount} Code &lt;1ms
            </span>
            <span className="mono text-[10.5px] text-[var(--muted)]">
              ML {cascade.small_ml ?? 0} &middot; LLM {cascade.llm_judge ?? 0}
            </span>
          </div>
        </div>

        <div className="optz-kpi-cell">
          <span className="mono text-[10.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
            Eval Spend
          </span>
          <div className="flex items-baseline justify-between gap-2">
            <span className="mono text-[26px] font-medium text-[var(--accent)]">
              {formatUsd(scorecard?.total_cost_usd ?? 0)}
            </span>
            <span className="mono text-[10.5px] text-[var(--muted)]">
              CAP $0.25
            </span>
          </div>
        </div>
      </section>

      {/* Application Component Evaluation Grid */}
      <section className="optz-surface p-5 space-y-4">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div>
            <div className="optz-eyebrow mb-1">
              <span className="optz-eyebrow-sq" />
              <span>Application Component Evaluation Gates</span>
            </div>
            <h2 className="text-[19px] font-normal tracking-[-0.02em] text-[var(--ink)]">
              Select any platform component to inspect its checks, thresholds,
              and golden coverage
            </h2>
          </div>
          {scorecard && (
            <span
              className={
                scorecard.overall_passed ? 'optz-tag accent' : 'optz-tag warn'
              }
            >
              {scorecard.overall_passed ? (
                <ShieldCheck className="w-3.5 h-3.5" />
              ) : (
                <ShieldAlert className="w-3.5 h-3.5" />
              )}
              <span>
                {passedComponents}/{resolvedComponents.length} COMPONENTS PASS
              </span>
            </span>
          )}
        </div>

        {isLoading ? (
          <div className="mono text-[12px] text-[var(--muted)] py-4">
            Loading component evaluation metrics...
          </div>
        ) : scorecard ? (
          <div
            className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3.5"
            data-testid="eval-component-grid"
          >
            {resolvedComponents.map((item) => {
              const sw = swatches[item.spec.tone];
              return (
                <button
                  key={item.spec.id}
                  type="button"
                  onClick={() => onSelectComponent(item.spec.id)}
                  data-testid={`eval-component-card-${item.spec.id}`}
                  className="group text-left p-4 rounded-[7px] border border-[var(--border)] bg-[var(--bg)] hover:border-[var(--border-strong)] transition-colors flex flex-col gap-3.5 cursor-pointer"
                >
                  {/* Top row: Glyph + Title + Verdict */}
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3 min-w-0">
                      <svg
                        width="46"
                        height="46"
                        viewBox="-38 -38 76 76"
                        className="shrink-0"
                        aria-hidden="true"
                      >
                        <ArchGlyph
                          name={item.spec.glyph}
                          tone={item.spec.tone}
                          x={0}
                          y={0}
                          dark={dark}
                        />
                      </svg>
                      <div className="min-w-0">
                        <div className="text-[15px] font-medium text-[var(--ink)] flex items-center gap-1.5 truncate">
                          <span className="truncate">{item.spec.name}</span>
                          <ArrowUpRight className="w-3.5 h-3.5 text-[var(--muted)] group-hover:text-[var(--accent)] transition-colors shrink-0" />
                        </div>
                        <div
                          className="mono text-[10px] truncate mt-0.5"
                          style={{ color: sw.ink }}
                        >
                          {item.spec.stack}
                        </div>
                      </div>
                    </div>

                    <span
                      className={
                        item.passed
                          ? 'optz-tag accent shrink-0'
                          : 'optz-tag warn shrink-0'
                      }
                    >
                      {item.passed ? (
                        <CheckCircle2 className="w-3 h-3" />
                      ) : (
                        <ShieldAlert className="w-3 h-3" />
                      )}
                      <span>{item.passed ? 'PASS' : 'FAIL'}</span>
                    </span>
                  </div>

                  {/* Description */}
                  <p className="text-[12.5px] text-[var(--body)] leading-relaxed line-clamp-2">
                    {item.spec.tagline}
                  </p>

                  {/* 4 Key Metric Snapshot Chips */}
                  <div className="grid grid-cols-2 gap-2">
                    {item.heroDials.map((dial) => (
                      <div
                        key={dial.name}
                        className="px-2.5 py-2 rounded-[5px] border border-[var(--hairline)] bg-[var(--surface)]"
                      >
                        <div className="mono text-[9.5px] uppercase tracking-[0.06em] text-[var(--muted)] truncate">
                          {dial.name}
                        </div>
                        <div
                          className={`mono text-[14px] font-medium mt-0.5 ${
                            dial.passed
                              ? 'text-[var(--ink)]'
                              : 'text-[var(--warn)]'
                          }`}
                        >
                          {dial.displayValue}
                        </div>
                      </div>
                    ))}
                  </div>

                  {/* Card Footer */}
                  <div className="pt-2 border-t border-[var(--hairline)] flex items-center justify-between gap-2 mono text-[10px] text-[var(--muted)]">
                    <span>
                      {item.passedGates}/{item.totalGates} GATES &middot;{' '}
                      {item.totalMetrics} CHECKS
                    </span>
                    <span className="text-[var(--accent)] group-hover:underline">
                      Inspect &rarr;
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        ) : (
          <div className="p-6 rounded-[7px] border border-[var(--border)] bg-[var(--bg)] mono text-[12px] text-[var(--muted)]">
            No scorecard available yet. Run `make eval` to generate the
            component evaluation scorecard.
          </div>
        )}
      </section>

      {/* Statistical Ship Gates & Judge Calibration */}
      {scorecard && (
        <section className="optz-surface overflow-hidden">
          <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between gap-3 flex-wrap">
            <div>
              <div className="mono text-[10.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
                Statistical Ship Gates &amp; Judge Calibration (D7-EVAL-SCIENCE)
              </div>
              <div className="text-[12.5px] text-[var(--body)] mt-0.5">
                {statGates.thresholdNotes}
              </div>
            </div>

            <div className="flex items-center gap-2">
              <span
                className={
                  statGates.passed ? 'optz-tag accent' : 'optz-tag warn'
                }
              >
                <CheckCircle2 className="w-3 h-3" />
                <span>{statGates.passed ? 'CALIBRATED' : 'CHECK'}</span>
              </span>
              <button
                type="button"
                onClick={() => setShowAllStatGates((prev) => !prev)}
                className="optz-btn-ghost !h-[28px] !px-2.5 !text-[10px]"
              >
                {showAllStatGates ? (
                  <>
                    <ChevronUp className="w-3.5 h-3.5" />
                    <span>Compact View</span>
                  </>
                ) : (
                  <>
                    <ChevronDown className="w-3.5 h-3.5" />
                    <span>All {statGates.metrics.length} Gates</span>
                  </>
                )}
              </button>
            </div>
          </div>

          <div className="p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {visibleStatMetrics.map((m) => (
              <div
                key={m.spec.key}
                className="px-3.5 py-2.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] flex items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="text-[12.5px] font-medium text-[var(--ink)] truncate">
                    {m.spec.label}
                  </div>
                  <div className="mono text-[10px] text-[var(--muted)] truncate">
                    {m.spec.key} &middot; {m.spec.target}
                  </div>
                </div>
                <div className="text-right shrink-0">
                  <div
                    className={`mono text-[14px] font-medium ${
                      m.verdict === 'warn'
                        ? 'text-[var(--warn)]'
                        : m.verdict === 'pass'
                          ? 'text-[var(--accent)]'
                          : 'text-[var(--ink)]'
                    }`}
                  >
                    {m.displayValue}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Golden Spark 3.5 Dataset Table */}
      <section className="optz-surface overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between gap-2 mono text-[10.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
          <span>Golden Spark 3.5 Incident Dataset (Read-Only)</span>
          <span>{goldenCases.length} BENCHMARK CASES</span>
        </div>
        <div className="overflow-x-auto">
          <table
            className="w-full text-left border-collapse"
            data-testid="golden-dataset-table"
          >
            <thead>
              <tr className="border-b border-[var(--border)] mono text-[10px] uppercase tracking-[0.12em] text-[var(--muted)]">
                <th className="py-3 px-5 font-medium">Case ID</th>
                <th className="py-3 px-4 font-medium">Category</th>
                <th className="py-3 px-4 font-medium">Workload</th>
                <th className="py-3 px-4 font-medium">Expected Rules</th>
                <th className="py-3 px-4 font-medium">Expected MCP Tools</th>
                <th className="py-3 px-5 font-medium text-right">
                  Speedup Gate
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--hairline)] text-[12.5px]">
              {goldenCases.map((item) => (
                <tr key={item.case_id}>
                  <td className="py-3.5 px-5 mono text-[12px] text-[var(--ink)]">
                    {item.case_id}
                  </td>
                  <td className="py-3.5 px-4">
                    <span
                      className={
                        item.category === 'bottleneck'
                          ? 'optz-tag accent'
                          : 'optz-tag warn'
                      }
                    >
                      {item.category}
                    </span>
                  </td>
                  <td className="py-3.5 px-4 mono text-[11.5px] text-[var(--muted)]">
                    {item.job_id}
                  </td>
                  <td className="py-3.5 px-4 mono text-[11.5px] text-[var(--accent)]">
                    {item.expected_detection_rules
                      .map(getRuleLabel)
                      .join(', ')}
                  </td>
                  <td className="py-3.5 px-4">
                    <div className="flex flex-wrap gap-1">
                      {(item.expected_mcp_tools ?? []).map((tool) => (
                        <span key={tool} className="optz-tag">
                          {tool}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="py-3.5 px-5 text-right mono text-[12px] text-[var(--ink)]">
                    &gt;= {item.min_speedup_ratio_after_patch.toFixed(1)}x
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
