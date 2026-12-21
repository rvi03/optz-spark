'use client';

import { useEffect, useMemo, useRef, type ReactElement } from 'react';

import { getJobShortChartLabel, type JobRollup } from '@/lib/analytics';
import { echarts } from '@/lib/echarts-lite';
import { useTheme } from '@/lib/theme';

interface HomeRuntimeChartProps {
  rollups: readonly JobRollup[];
  onSelectJob?: (jobId: string) => void;
}

/**
 * Tree-shaken Apache ECharts vertical grouped bar chart comparing Baseline vs
 * Patched duration across Spark problem workloads.
 */
export function HomeRuntimeChart({
  rollups,
  onSelectJob,
}: HomeRuntimeChartProps): ReactElement {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const onSelectJobRef = useRef<((jobId: string) => void) | undefined>(
    onSelectJob
  );
  const jobIdsRef = useRef<string[]>([]);
  const { mode } = useTheme();

  useEffect(() => {
    onSelectJobRef.current = onSelectJob;
  }, [onSelectJob]);

  const seriesData = useMemo(() => {
    const active = rollups.filter(
      (r) => r.latestBaseline !== null || r.latestPatched !== null
    );
    return {
      count: active.length,
      shortLabels: active.map((r) =>
        getJobShortChartLabel(r.job.job_id, r.job.title)
      ),
      fullTitles: active.map((r) => r.job.title),
      jobIds: active.map((r) => r.job.job_id),
      baselineSecs: active.map((r) =>
        r.latestBaseline
          ? Number((r.latestBaseline.duration_ms / 1000).toFixed(2))
          : 0
      ),
      patchedSecs: active.map((r) =>
        r.latestPatched
          ? Number((r.latestPatched.duration_ms / 1000).toFixed(2))
          : 0
      ),
      speedups: active.map((r) => r.speedupRatio),
    };
  }, [rollups]);

  useEffect(() => {
    jobIdsRef.current = seriesData.jobIds;
  }, [seriesData.jobIds]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || seriesData.count === 0) {
      if (chartRef.current) {
        chartRef.current.dispose();
        chartRef.current = null;
      }
      return undefined;
    }

    let chart = chartRef.current;
    if (!chart) {
      chart = echarts.init(el);
      chart.on('click', (params: { dataIndex?: number }) => {
        const idx = params.dataIndex;
        const jobId =
          typeof idx === 'number' ? jobIdsRef.current[idx] : undefined;
        if (jobId && onSelectJobRef.current) {
          onSelectJobRef.current(jobId);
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

    chart.setOption({
      animationDuration: 280,
      grid: {
        left: 14,
        right: 16,
        top: 46,
        bottom: 12,
        containLabel: true,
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
            ? (rawParams as {
                dataIndex?: number;
                seriesName?: string;
                value?: number;
                marker?: string;
              }[])
            : [];
          const idx = items[0]?.dataIndex;
          const title =
            typeof idx === 'number' ? (seriesData.fullTitles[idx] ?? '') : '';
          const speedup =
            typeof idx === 'number' ? seriesData.speedups[idx] : null;
          const lines = items.map(
            (item) =>
              `${item.marker ?? ''}${item.seriesName ?? ''}: <b>${Number(item.value ?? 0).toFixed(2)}s</b>`
          );
          if (speedup !== null && speedup !== undefined && speedup > 1) {
            lines.push(
              `<span style="color:${accent}">Speedup: ${speedup.toFixed(2)}x</span>`
            );
          }
          return `<div style="margin-bottom:4px;font-weight:600">${title}</div>${lines.join('<br/>')}`;
        },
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
      xAxis: {
        type: 'category',
        data: seriesData.shortLabels,
        axisTick: { show: false },
        axisLine: { lineStyle: { color: border } },
        axisLabel: {
          color: muted,
          fontFamily: 'IBM Plex Mono, monospace',
          fontSize: 10.5,
          lineHeight: 14,
          margin: 10,
          interval: 0,
        },
      },
      yAxis: {
        type: 'value',
        name: 'SEC',
        nameGap: 10,
        nameTextStyle: {
          color: muted,
          fontFamily: 'IBM Plex Mono, monospace',
          fontSize: 9,
          align: 'right',
        },
        max: (extent: { max: number }) =>
          extent.max > 0 ? Math.ceil(extent.max * 1.18) : 10,
        splitLine: { lineStyle: { color: border, type: 'dashed' } },
        axisLabel: {
          color: muted,
          fontFamily: 'IBM Plex Mono, monospace',
          fontSize: 10,
        },
      },
      series: [
        {
          name: 'Baseline (s)',
          type: 'bar',
          barMaxWidth: 22,
          barGap: '18%',
          barCategoryGap: '34%',
          data: seriesData.baselineSecs,
          itemStyle: { color: warn, borderRadius: [3, 3, 0, 0] },
        },
        {
          name: 'Optimized (s)',
          type: 'bar',
          barMaxWidth: 22,
          data: seriesData.patchedSecs,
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
              const ratio =
                typeof idx === 'number' ? seriesData.speedups[idx] : null;
              if (ratio !== null && ratio !== undefined && ratio > 1) {
                return `${ratio.toFixed(1)}x`;
              }
              return '';
            },
          },
        },
      ],
    });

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
  }, [mode, seriesData]);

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
            <span>Measured Runtime Impact</span>
          </div>
          <h2 className="text-[17px] font-normal tracking-[-0.018em] text-[var(--ink)]">
            Baseline vs Optimized Duration
          </h2>
        </div>
        <span className="mono text-[10px] uppercase tracking-[0.1em] text-[var(--muted)]">
          CLICK BAR TO INSPECT
        </span>
      </div>

      {seriesData.count === 0 ? (
        <div className="h-[260px] flex flex-col items-center justify-center text-center gap-2 rounded-[6px] border border-dashed border-[var(--border)] bg-[var(--bg)] px-6">
          <p className="text-[13.5px] text-[var(--body)]">
            No completed Spark runs yet.
          </p>
          <p className="mono text-[10.5px] uppercase tracking-[0.08em] text-[var(--muted)]">
            Run a workload from the Jobs page to compare baseline vs optimized
            duration.
          </p>
        </div>
      ) : (
        <div
          ref={containerRef}
          className="w-full h-[260px] cursor-pointer"
          data-testid="home-runtime-chart"
        />
      )}
    </div>
  );
}
