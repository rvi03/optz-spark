'use client';

import { useEffect, useMemo, useRef, type ReactElement } from 'react';

import type { EnrichedRun } from '@/lib/analytics';
import { echarts } from '@/lib/echarts-lite';
import { formatBytes, formatDateTime, formatDurationMs } from '@/lib/format';
import { useTheme } from '@/lib/theme';

interface JobRunsChartProps {
  latestBaseline: EnrichedRun | null;
  latestPatched: EnrichedRun | null;
  onSelectRun?: (runId: string) => void;
}

interface MetricComparisonItem {
  label: string;
  baselineScaled: number;
  patchedScaled: number;
  baselineText: string;
  patchedText: string;
  deltaText: string;
  isHigherBetter: boolean;
}

function buildMetrics(
  baseline: EnrichedRun | null,
  patched: EnrichedRun | null
): MetricComparisonItem[] {
  const bDur = baseline?.duration_ms ?? 0;
  const pDur = patched?.duration_ms ?? 0;
  const maxDur = Math.max(bDur, pDur, 1);
  const durDelta =
    baseline && patched && bDur > 0
      ? Math.round(((pDur - bDur) / bDur) * 100)
      : null;

  const bSpill = baseline?.disk_spill_bytes ?? 0;
  const pSpill = patched?.disk_spill_bytes ?? 0;
  const maxSpill = Math.max(bSpill, pSpill, 1);
  const spillDelta =
    baseline && patched && bSpill > 0
      ? Math.round(((pSpill - bSpill) / bSpill) * 100)
      : null;

  const bShuf = baseline?.shuffle_write_bytes ?? 0;
  const pShuf = patched?.shuffle_write_bytes ?? 0;
  const maxShuf = Math.max(bShuf, pShuf, 1);
  const shufDelta =
    baseline && patched && bShuf > 0
      ? Math.round(((pShuf - bShuf) / bShuf) * 100)
      : null;

  const bCpu = baseline?.cpu_efficiency_pct ?? 0;
  const pCpu = patched?.cpu_efficiency_pct ?? 0;
  const cpuDelta =
    baseline?.cpu_efficiency_pct !== null &&
    baseline?.cpu_efficiency_pct !== undefined &&
    patched?.cpu_efficiency_pct !== null &&
    patched?.cpu_efficiency_pct !== undefined
      ? Number((pCpu - bCpu).toFixed(1))
      : null;

  const fmtPctDelta = (val: number | null): string => {
    if (val === null) {
      return '';
    }
    return `${val > 0 ? '+' : ''}${val}%`;
  };

  return [
    {
      label: 'Duration',
      baselineScaled: baseline ? Number(((bDur / maxDur) * 100).toFixed(1)) : 0,
      patchedScaled: patched ? Number(((pDur / maxDur) * 100).toFixed(1)) : 0,
      baselineText: baseline ? formatDurationMs(bDur) : '--',
      patchedText: patched ? formatDurationMs(pDur) : '--',
      deltaText: fmtPctDelta(durDelta),
      isHigherBetter: false,
    },
    {
      label: 'Disk Spill',
      baselineScaled:
        baseline && bSpill > 0
          ? Number(((bSpill / maxSpill) * 100).toFixed(1))
          : 0,
      patchedScaled:
        patched && pSpill > 0
          ? Number(((pSpill / maxSpill) * 100).toFixed(1))
          : 0,
      baselineText: baseline ? formatBytes(bSpill) : '--',
      patchedText: patched ? formatBytes(pSpill) : '--',
      deltaText: fmtPctDelta(spillDelta),
      isHigherBetter: false,
    },
    {
      label: 'Shuffle',
      baselineScaled:
        baseline && bShuf > 0
          ? Number(((bShuf / maxShuf) * 100).toFixed(1))
          : 0,
      patchedScaled:
        patched && pShuf > 0 ? Number(((pShuf / maxShuf) * 100).toFixed(1)) : 0,
      baselineText: baseline ? formatBytes(bShuf) : '--',
      patchedText: patched ? formatBytes(pShuf) : '--',
      deltaText: fmtPctDelta(shufDelta),
      isHigherBetter: false,
    },
    {
      label: 'CPU Eff',
      baselineScaled:
        baseline?.cpu_efficiency_pct !== null &&
        baseline?.cpu_efficiency_pct !== undefined
          ? Number(Math.min(100, bCpu).toFixed(1))
          : 0,
      patchedScaled:
        patched?.cpu_efficiency_pct !== null &&
        patched?.cpu_efficiency_pct !== undefined
          ? Number(Math.min(100, pCpu).toFixed(1))
          : 0,
      baselineText:
        baseline?.cpu_efficiency_pct !== null &&
        baseline?.cpu_efficiency_pct !== undefined
          ? `${bCpu.toFixed(0)}%`
          : '--',
      patchedText:
        patched?.cpu_efficiency_pct !== null &&
        patched?.cpu_efficiency_pct !== undefined
          ? `${pCpu.toFixed(0)}%`
          : '--',
      deltaText:
        cpuDelta !== null ? `${cpuDelta > 0 ? '+' : ''}${cpuDelta} pts` : '',
      isHigherBetter: true,
    },
  ];
}

/**
 * Single unified ECharts chart comparing the latest Baseline run vs the latest
 * Patched run across Duration, Disk Spill, Shuffle Write, and CPU Efficiency.
 */
export function JobRunsChart({
  latestBaseline,
  latestPatched,
  onSelectRun,
}: JobRunsChartProps): ReactElement {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const onSelectRunRef = useRef<((runId: string) => void) | undefined>(
    onSelectRun
  );
  const baselineIdRef = useRef<string | null>(latestBaseline?.run_id ?? null);
  const patchedIdRef = useRef<string | null>(latestPatched?.run_id ?? null);
  const { mode } = useTheme();

  useEffect(() => {
    onSelectRunRef.current = onSelectRun;
  }, [onSelectRun]);

  useEffect(() => {
    baselineIdRef.current = latestBaseline?.run_id ?? null;
    patchedIdRef.current = latestPatched?.run_id ?? null;
  }, [latestBaseline?.run_id, latestPatched?.run_id]);

  const metrics = useMemo(
    () => buildMetrics(latestBaseline, latestPatched),
    [latestBaseline, latestPatched]
  );

  const hasAnyRun = Boolean(latestBaseline || latestPatched);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !hasAnyRun) {
      if (chartRef.current) {
        chartRef.current.dispose();
        chartRef.current = null;
      }
      return undefined;
    }

    let chart = chartRef.current;
    if (!chart) {
      chart = echarts.init(el);
      chart.on('click', (params: { seriesName?: string }) => {
        const targetId =
          params.seriesName === 'Optimized'
            ? patchedIdRef.current
            : baselineIdRef.current;
        if (targetId && onSelectRunRef.current) {
          onSelectRunRef.current(targetId);
        }
      });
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

    if (latestBaseline) {
      series.push({
        name: 'Baseline',
        type: 'bar',
        barMaxWidth: 34,
        barGap: '20%',
        barCategoryGap: '36%',
        data: metrics.map((m) => m.baselineScaled),
        itemStyle: { color: warn, borderRadius: [3, 3, 0, 0] },
        label: {
          show: true,
          position: 'top',
          distance: 5,
          color: warn,
          fontFamily: 'IBM Plex Mono, monospace',
          fontSize: 10,
          formatter: (params: { dataIndex?: number }) => {
            const idx = params.dataIndex;
            return typeof idx === 'number'
              ? (metrics[idx]?.baselineText ?? '')
              : '';
          },
        },
      });
    }

    if (latestPatched) {
      series.push({
        name: 'Optimized',
        type: 'bar',
        barMaxWidth: 34,
        data: metrics.map((m) => m.patchedScaled),
        itemStyle: { color: accent, borderRadius: [3, 3, 0, 0] },
        label: {
          show: true,
          position: 'top',
          distance: 5,
          color: accent,
          fontFamily: 'IBM Plex Mono, monospace',
          fontSize: 10,
          fontWeight: 500,
          formatter: (params: { dataIndex?: number }) => {
            const idx = params.dataIndex;
            const item = typeof idx === 'number' ? metrics[idx] : undefined;
            if (!item) {
              return '';
            }
            return item.deltaText
              ? `${item.patchedText}\n(${item.deltaText})`
              : item.patchedText;
          },
        },
      });
    }

    chart.setOption(
      {
        animationDuration: 260,
        grid: {
          left: 16,
          right: 16,
          top: 46,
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
            const items = Array.isArray(rawParams)
              ? (rawParams as { dataIndex?: number }[])
              : [];
            const idx = items[0]?.dataIndex;
            const item = typeof idx === 'number' ? metrics[idx] : undefined;
            if (!item) {
              return '';
            }
            const lines = [
              `<div style="font-weight:600;margin-bottom:4px">${item.label}</div>`,
            ];
            if (latestBaseline) {
              lines.push(
                `<span style="color:${warn}">Baseline</span> (${latestBaseline.run_id}): <b>${item.baselineText}</b>`
              );
            }
            if (latestPatched) {
              lines.push(
                `<span style="color:${accent}">Optimized</span> (${latestPatched.run_id}): <b>${item.patchedText}</b>`
              );
            }
            if (item.deltaText) {
              lines.push(`Change: <b>${item.deltaText}</b>`);
            }
            return lines.join('<br/>');
          },
        },
        xAxis: {
          type: 'category',
          data: metrics.map((m) => m.label),
          axisTick: { show: false },
          axisLine: { lineStyle: { color: border } },
          axisLabel: {
            color: ink,
            fontFamily: 'IBM Plex Mono, monospace',
            fontSize: 11,
            margin: 10,
            interval: 0,
          },
        },
        yAxis: {
          type: 'value',
          max: 124,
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
  }, [mode, hasAnyRun, metrics, latestBaseline, latestPatched]);

  useEffect(() => {
    return () => {
      chartRef.current?.dispose();
      chartRef.current = null;
    };
  }, []);

  return (
    <div className="optz-surface p-5 flex flex-col justify-between h-full gap-3">
      <div className="flex items-start justify-between gap-3 flex-wrap">
        <div>
          <div className="optz-eyebrow mb-1">
            <span className="optz-eyebrow-sq" />
            <span>Latest Baseline vs Optimized</span>
          </div>
          <h2 className="text-[17px] font-normal tracking-[-0.018em] text-[var(--ink)]">
            Duration, Disk Spill, Shuffle &amp; CPU Efficiency
          </h2>
        </div>

        <div className="mono text-[10px] text-[var(--muted)] text-right leading-relaxed">
          {latestBaseline && (
            <div>
              Baseline: {latestBaseline.run_id} (
              {formatDateTime(latestBaseline.created_at)})
            </div>
          )}
          {latestPatched && (
            <div className="text-[var(--accent)]">
              Optimized: {latestPatched.run_id} (
              {formatDateTime(latestPatched.created_at)})
            </div>
          )}
        </div>
      </div>

      {!hasAnyRun ? (
        <div className="h-[260px] flex flex-col items-center justify-center text-center gap-2 rounded-[6px] border border-dashed border-[var(--border)] bg-[var(--bg)] px-6">
          <p className="text-[13.5px] text-[var(--body)]">
            No completed runs recorded for this job yet.
          </p>
          <p className="mono text-[10.5px] uppercase tracking-[0.08em] text-[var(--muted)]">
            Run a baseline execution above to compare all four metrics in one
            chart.
          </p>
        </div>
      ) : (
        <div
          ref={containerRef}
          className="w-full h-[260px] cursor-pointer"
          data-testid="job-runs-chart"
        />
      )}
    </div>
  );
}
