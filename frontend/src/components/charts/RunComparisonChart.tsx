'use client';

import { useEffect, useMemo, useRef, type ReactElement } from 'react';

import { echarts } from '@/lib/echarts-lite';
import { formatBytes, formatDurationMs } from '@/lib/format';
import { useTheme } from '@/lib/theme';
import type { RunComparisonResponse } from '@/lib/types';

interface RunComparisonChartProps {
  data: RunComparisonResponse;
}

interface MetricBarItem {
  label: string;
  directionHint: string;
  beforeScaled: number;
  afterScaled: number;
  beforeText: string;
  afterText: string;
  deltaText: string;
  improved: boolean | null;
}

function buildAllMetricBars(data: RunComparisonResponse): MetricBarItem[] {
  const m = data.metrics;
  const hasBefore = Boolean(data.baseline_run);
  const hasAfter = Boolean(data.patched_run);

  const scalePair = (
    a: number | null | undefined,
    b: number | null | undefined,
    capMax?: number
  ): [number, number] => {
    const va = a ?? 0;
    const vb = b ?? 0;
    if (capMax !== undefined) {
      return [
        Number(Math.min(100, (va / capMax) * 100).toFixed(1)),
        Number(Math.min(100, (vb / capMax) * 100).toFixed(1)),
      ];
    }
    const maxVal = Math.max(va, vb);
    if (maxVal <= 0) {
      return [0, 0];
    }
    return [
      Number(((va / maxVal) * 100).toFixed(1)),
      Number(((vb / maxVal) * 100).toFixed(1)),
    ];
  };

  const pctChange = (
    before: number | null | undefined,
    after: number | null | undefined,
    lowerIsBetter: boolean
  ): { text: string; improved: boolean | null } => {
    if (
      !hasBefore ||
      !hasAfter ||
      before === null ||
      before === undefined ||
      after === null ||
      after === undefined
    ) {
      return { text: '', improved: null };
    }
    if (before === 0 && after === 0) {
      return { text: '0%', improved: null };
    }
    if (before === 0) {
      return {
        text: '+100%',
        improved: !lowerIsBetter,
      };
    }
    const pct = ((after - before) / before) * 100;
    if (Math.abs(pct) < 0.5) {
      return { text: '0%', improved: null };
    }
    const rounded =
      Math.abs(pct) >= 10 ? Math.round(pct) : Number(pct.toFixed(1));
    return {
      text: `${rounded > 0 ? '+' : ''}${rounded}%`,
      improved: lowerIsBetter ? pct < 0 : pct > 0,
    };
  };

  const ppChange = (
    before: number | null | undefined,
    after: number | null | undefined,
    higherIsBetter: boolean
  ): { text: string; improved: boolean | null } => {
    if (
      !hasBefore ||
      !hasAfter ||
      before === null ||
      before === undefined ||
      after === null ||
      after === undefined
    ) {
      return { text: '', improved: null };
    }
    const diff = Number((after - before).toFixed(1));
    if (Math.abs(diff) < 0.1) {
      return { text: '0 pp', improved: null };
    }
    return {
      text: `${diff > 0 ? '+' : ''}${diff} pp`,
      improved: higherIsBetter ? diff > 0 : diff < 0,
    };
  };

  const [durB, durA] = scalePair(m.baseline_duration_ms, m.patched_duration_ms);
  const durDelta = pctChange(
    m.baseline_duration_ms,
    m.patched_duration_ms,
    true
  );

  const [shufB, shufA] = scalePair(
    m.baseline_shuffle_write_bytes,
    m.patched_shuffle_write_bytes
  );
  const shufDelta = pctChange(
    m.baseline_shuffle_write_bytes,
    m.patched_shuffle_write_bytes,
    true
  );

  const [spillB, spillA] = scalePair(
    m.baseline_disk_spill_bytes,
    m.patched_disk_spill_bytes
  );
  const spillDelta = pctChange(
    m.baseline_disk_spill_bytes,
    m.patched_disk_spill_bytes,
    true
  );

  const [skewB, skewA] = scalePair(
    m.baseline_max_skew_ratio,
    m.patched_max_skew_ratio
  );
  const skewDelta = pctChange(
    m.baseline_max_skew_ratio,
    m.patched_max_skew_ratio,
    true
  );

  const [cpuB, cpuA] = scalePair(
    m.baseline_cpu_efficiency_pct,
    m.patched_cpu_efficiency_pct,
    100
  );
  const cpuDelta = ppChange(
    m.baseline_cpu_efficiency_pct,
    m.patched_cpu_efficiency_pct,
    true
  );

  const [gcB, gcA] = scalePair(
    m.baseline_gc_overhead_pct,
    m.patched_gc_overhead_pct
  );
  const gcDelta = ppChange(
    m.baseline_gc_overhead_pct,
    m.patched_gc_overhead_pct,
    false
  );

  const findBefore = data.what_happened.findings_before.length;
  const findAfter = data.what_happened.findings_after.length;
  const [findB, findA] = scalePair(findBefore, hasAfter ? findAfter : null);
  const findDelta = pctChange(findBefore, hasAfter ? findAfter : null, true);

  return [
    {
      label: 'Shuffle Write',
      directionHint: 'Lower is better',
      beforeScaled: hasBefore ? shufB : 0,
      afterScaled: hasAfter ? shufA : 0,
      beforeText:
        m.baseline_shuffle_write_bytes !== null
          ? formatBytes(m.baseline_shuffle_write_bytes)
          : '--',
      afterText:
        m.patched_shuffle_write_bytes !== null
          ? formatBytes(m.patched_shuffle_write_bytes)
          : '--',
      deltaText: shufDelta.text,
      improved: shufDelta.improved,
    },
    {
      label: 'Disk Spill',
      directionHint: 'Lower is better',
      beforeScaled: hasBefore ? spillB : 0,
      afterScaled: hasAfter ? spillA : 0,
      beforeText:
        m.baseline_disk_spill_bytes !== null
          ? formatBytes(m.baseline_disk_spill_bytes)
          : '--',
      afterText:
        m.patched_disk_spill_bytes !== null
          ? formatBytes(m.patched_disk_spill_bytes)
          : '--',
      deltaText: spillDelta.text,
      improved: spillDelta.improved,
    },
    {
      label: 'Max Skew',
      directionHint: 'Lower is better',
      beforeScaled: hasBefore ? skewB : 0,
      afterScaled: hasAfter ? skewA : 0,
      beforeText:
        m.baseline_max_skew_ratio !== null
          ? `${m.baseline_max_skew_ratio.toFixed(1)}x`
          : '--',
      afterText:
        m.patched_max_skew_ratio !== null
          ? `${m.patched_max_skew_ratio.toFixed(1)}x`
          : '--',
      deltaText: skewDelta.text,
      improved: skewDelta.improved,
    },
    {
      label: 'CPU Eff',
      directionHint: 'Higher is better',
      beforeScaled: hasBefore ? cpuB : 0,
      afterScaled: hasAfter ? cpuA : 0,
      beforeText:
        m.baseline_cpu_efficiency_pct !== null
          ? `${m.baseline_cpu_efficiency_pct.toFixed(0)}%`
          : '--',
      afterText:
        m.patched_cpu_efficiency_pct !== null
          ? `${m.patched_cpu_efficiency_pct.toFixed(0)}%`
          : '--',
      deltaText: cpuDelta.text,
      improved: cpuDelta.improved,
    },
    {
      label: 'GC Overhead',
      directionHint: 'Lower is better',
      beforeScaled: hasBefore ? gcB : 0,
      afterScaled: hasAfter ? gcA : 0,
      beforeText:
        m.baseline_gc_overhead_pct !== null
          ? `${m.baseline_gc_overhead_pct.toFixed(1)}%`
          : '--',
      afterText:
        m.patched_gc_overhead_pct !== null
          ? `${m.patched_gc_overhead_pct.toFixed(1)}%`
          : '--',
      deltaText: gcDelta.text,
      improved: gcDelta.improved,
    },
    {
      label: 'Findings',
      directionHint: 'Lower is better',
      beforeScaled: hasBefore ? findB : 0,
      afterScaled: hasAfter ? findA : 0,
      beforeText: hasBefore ? String(findBefore) : '--',
      afterText: hasAfter ? String(findAfter) : '--',
      deltaText: findDelta.text,
      improved: findDelta.improved,
    },
    {
      label: 'Wall Time',
      directionHint: 'Includes JVM/S3 startup',
      beforeScaled: hasBefore ? durB : 0,
      afterScaled: hasAfter ? durA : 0,
      beforeText:
        m.baseline_duration_ms !== null
          ? formatDurationMs(m.baseline_duration_ms)
          : '--',
      afterText:
        m.patched_duration_ms !== null
          ? formatDurationMs(m.patched_duration_ms)
          : '--',
      deltaText: durDelta.text,
      improved: durDelta.improved,
    },
  ];
}

/**
 * Unified multi-metric ECharts diagram comparing Before vs After across
 * Shuffle Write, Disk Spill, Max Skew, CPU Efficiency, GC, Findings, and Wall Time.
 */
export function RunComparisonChart({
  data,
}: RunComparisonChartProps): ReactElement {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const { mode } = useTheme();

  const items = useMemo(() => buildAllMetricBars(data), [data]);
  const hasBefore = Boolean(data.baseline_run);
  const hasAfter = Boolean(data.patched_run);
  const improvedCount = items.filter((i) => i.improved === true).length;
  const regressedCount = items.filter((i) => i.improved === false).length;

  const baseCores = data.baseline_run?.executor_cores ?? 0;
  const patchCores = data.patched_run?.executor_cores ?? 0;
  const coresMismatch =
    baseCores > 0 && patchCores > 0 && baseCores !== patchCores;

  useEffect(() => {
    const el = containerRef.current;
    if (!el || (!hasBefore && !hasAfter)) {
      if (chartRef.current) {
        chartRef.current.dispose();
        chartRef.current = null;
      }
      return undefined;
    }

    let chart = chartRef.current;
    if (!chart) {
      chart = echarts.init(el);
      chartRef.current = chart;
    }

    const dark = mode === 'dark';
    const accent = dark ? '#B6DCB8' : '#256F3E';
    const warn = dark ? '#E2B89B' : '#B4532A';
    const ink = dark ? '#ECECEC' : '#1E1B18';
    const muted = dark ? '#8E8E8E' : '#6B6359';
    const border = dark ? 'rgba(255,255,255,0.085)' : 'rgba(35,32,28,0.11)';
    const surface = dark ? '#101010' : '#FDFBF7';

    const series: unknown[] = [];

    if (hasBefore) {
      series.push({
        name: `Before (${data.baseline_run?.run_id ?? 'baseline'})`,
        type: 'bar',
        barMaxWidth: 26,
        barGap: '18%',
        barCategoryGap: '34%',
        data: items.map((item) => item.beforeScaled),
        itemStyle: { color: warn, borderRadius: [3, 3, 0, 0] },
        label: {
          show: true,
          position: 'top',
          distance: 4,
          color: warn,
          fontFamily: 'IBM Plex Mono, monospace',
          fontSize: 9.5,
          formatter: (params: { dataIndex?: number }) => {
            const idx = params.dataIndex;
            return typeof idx === 'number'
              ? (items[idx]?.beforeText ?? '')
              : '';
          },
        },
      });
    }

    if (hasAfter) {
      series.push({
        name: `After (${data.patched_run?.run_id ?? 'optimized'})`,
        type: 'bar',
        barMaxWidth: 26,
        data: items.map((item) => ({
          value: item.afterScaled,
          itemStyle: {
            color: item.improved === false ? warn : accent,
            opacity: item.improved === false ? 0.65 : 1,
            borderRadius: [3, 3, 0, 0],
          },
        })),
        label: {
          show: true,
          position: 'top',
          distance: 4,
          color: accent,
          fontFamily: 'IBM Plex Mono, monospace',
          fontSize: 9.5,
          fontWeight: 500,
          formatter: (params: { dataIndex?: number }) => {
            const idx = params.dataIndex;
            const item = typeof idx === 'number' ? items[idx] : undefined;
            if (!item) {
              return '';
            }
            return item.deltaText
              ? `${item.afterText}\n(${item.deltaText})`
              : item.afterText;
          },
        },
      });
    }

    chart.setOption(
      {
        animationDuration: 260,
        grid: {
          left: 14,
          right: 14,
          top: 50,
          bottom: 12,
          containLabel: true,
        },
        legend: {
          left: 8,
          top: 4,
          itemWidth: 10,
          itemHeight: 6,
          itemGap: 16,
          textStyle: {
            color: muted,
            fontFamily: 'IBM Plex Mono, monospace',
            fontSize: 10,
          },
        },
        tooltip: {
          trigger: 'axis',
          axisPointer: { type: 'shadow' },
          backgroundColor: surface,
          borderColor: border,
          textStyle: {
            color: ink,
            fontFamily: 'IBM Plex Mono, monospace',
            fontSize: 11,
          },
          formatter: (rawParams: unknown) => {
            const list = Array.isArray(rawParams)
              ? (rawParams as { dataIndex?: number }[])
              : [];
            const idx = list[0]?.dataIndex;
            const item = typeof idx === 'number' ? items[idx] : undefined;
            if (!item) {
              return '';
            }
            const lines = [
              `<div style="font-weight:600;margin-bottom:2px">${item.label}</div>`,
              `<div style="color:${muted};font-size:10px;margin-bottom:4px">${item.directionHint}</div>`,
            ];
            if (hasBefore) {
              lines.push(
                `<span style="color:${warn}">Before</span>: <b>${item.beforeText}</b>`
              );
            }
            if (hasAfter) {
              lines.push(
                `<span style="color:${accent}">After</span>: <b>${item.afterText}</b>`
              );
            }
            if (item.deltaText) {
              lines.push(`Delta: <b>${item.deltaText}</b>`);
            }
            return lines.join('<br/>');
          },
        },
        xAxis: {
          type: 'category',
          data: items.map((item) => item.label),
          axisTick: { show: false },
          axisLine: { lineStyle: { color: border } },
          axisLabel: {
            color: ink,
            fontFamily: 'IBM Plex Mono, monospace',
            fontSize: 10.5,
            margin: 10,
            interval: 0,
          },
        },
        yAxis: {
          type: 'value',
          max: 128,
          interval: 25,
          splitLine: { lineStyle: { color: border, type: 'dashed' } },
          axisLabel: {
            color: muted,
            fontFamily: 'IBM Plex Mono, monospace',
            fontSize: 9.5,
            formatter: (val: number) => (val <= 100 ? `${val}%` : ''),
          },
        },
        series,
      },
      true
    );

    const handleResize = (): void => {
      chartRef.current?.resize();
    };
    const resizeObserver =
      typeof ResizeObserver !== 'undefined'
        ? new ResizeObserver(handleResize)
        : null;
    resizeObserver?.observe(el);
    window.addEventListener('resize', handleResize);
    handleResize();

    return () => {
      resizeObserver?.disconnect();
      window.removeEventListener('resize', handleResize);
    };
  }, [
    mode,
    items,
    hasBefore,
    hasAfter,
    data.baseline_run?.run_id,
    data.patched_run?.run_id,
  ]);

  useEffect(() => {
    return () => {
      chartRef.current?.dispose();
      chartRef.current = null;
    };
  }, []);

  return (
    <div
      className="optz-surface p-4 2xl:p-5 space-y-3"
      data-testid="run-comparison-chart"
    >
      <div className="flex items-start justify-between gap-3 flex-wrap">
        <div>
          <div className="optz-eyebrow mb-1">
            <span className="optz-eyebrow-sq" />
            <span>All-Metrics Before vs After</span>
          </div>
          <h3 className="text-[16px] font-normal tracking-[-0.015em] text-[var(--ink)]">
            Shuffle, Spill, Skew, CPU, GC, Findings &amp; Wall Time
          </h3>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {hasBefore && hasAfter && (
            <span className="optz-tag accent">
              {improvedCount} IMPROVED
              {regressedCount > 0 ? ` · ${regressedCount} HIGHER` : ''}
            </span>
          )}
          {coresMismatch && (
            <span className="optz-tag warn">
              CORES {baseCores}c vs {patchCores}c
            </span>
          )}
          <span className="optz-tag">RELATIVE SCALE (0–100%)</span>
        </div>
      </div>

      <div ref={containerRef} className="w-full h-[270px]" />

      {/* Compact All-Metrics Summary Strip (Equal Weight, Not Wall-Time Only) */}
      <div className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-7 gap-2 pt-2 border-t border-[var(--hairline)]">
        {items.map((item) => (
          <div
            key={item.label}
            className="px-2.5 py-2 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] space-y-0.5"
          >
            <div className="mono text-[9.5px] uppercase tracking-[0.08em] text-[var(--muted)] truncate">
              {item.label}
            </div>
            <div className="mono text-[11px] text-[var(--ink)] truncate">
              <span className="text-[var(--muted)]">{item.beforeText}</span>
              <span className="text-[var(--subtle)] mx-1">-&gt;</span>
              <span
                className={
                  item.improved === true
                    ? 'text-[var(--accent)] font-medium'
                    : item.improved === false
                      ? 'text-[var(--warn)] font-medium'
                      : 'text-[var(--ink)]'
                }
              >
                {item.afterText}
              </span>
            </div>
            {item.deltaText && (
              <div
                className={`mono text-[9.5px] ${
                  item.improved === true
                    ? 'text-[var(--accent)]'
                    : item.improved === false
                      ? 'text-[var(--warn)]'
                      : 'text-[var(--muted)]'
                }`}
              >
                {item.deltaText}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
