'use client';

import { useEffect, useMemo, useRef, type ReactElement } from 'react';

import { computeSparkMemoryBreakdown, formatMemoryMb } from '@/lib/analytics';
import { echarts } from '@/lib/echarts-lite';
import { formatBytes, formatDurationMs } from '@/lib/format';
import { useTheme } from '@/lib/theme';
import type { ExecutorWorkerMetricsRow, TelemetryReport } from '@/lib/types';

interface WorkerAllocationChartProps {
  workers: readonly ExecutorWorkerMetricsRow[];
  telemetry: TelemetryReport | null;
}

function useResolvedWorkers(
  workers: readonly ExecutorWorkerMetricsRow[],
  telemetry: TelemetryReport | null
): {
  resolvedWorkers: ExecutorWorkerMetricsRow[];
  executorMemoryMb: number;
  isLivePerWorker: boolean;
} {
  const memBreakdown = useMemo(
    () => computeSparkMemoryBreakdown(telemetry?.spark_configs ?? {}),
    [telemetry?.spark_configs]
  );

  const resolvedWorkers = useMemo<ExecutorWorkerMetricsRow[]>(() => {
    if (workers.length > 0) {
      return [...workers];
    }
    if (!telemetry) {
      return [];
    }
    const count = Math.max(
      telemetry.application.peak_executors || memBreakdown.executorInstances,
      1
    );
    const coresPerWorker = Math.max(
      Math.round(
        (telemetry.application.total_executor_cores ||
          memBreakdown.totalWorkerCores) / count
      ),
      1
    );
    const durationMs = Math.max(telemetry.application.duration_ms, 1);
    const busyMsPerWorker = telemetry.efficiency.busy_core_ms / count;
    const cpuMsPerWorker =
      busyMsPerWorker * (telemetry.efficiency.cpu_efficiency_pct / 100);
    const gcMsPerWorker =
      busyMsPerWorker * (telemetry.efficiency.gc_overhead_pct / 100);
    const consumedCores = Number(
      Math.min(coresPerWorker, cpuMsPerWorker / durationMs).toFixed(2)
    );
    const busyPct = Number(
      Math.min(
        100,
        (busyMsPerWorker / (durationMs * coresPerWorker)) * 100
      ).toFixed(1)
    );

    return Array.from({ length: count }, (_, idx) => ({
      executor_id: String(idx),
      host: `worker-${idx + 1}`,
      total_cores: coresPerWorker,
      active_duration_ms: durationMs,
      is_oom_or_lost: false,
      total_tasks: Math.round(
        telemetry.top_stages.reduce((s, st) => s + st.num_tasks, 0) / count
      ),
      run_time_ms: busyMsPerWorker,
      cpu_time_ms: cpuMsPerWorker,
      gc_time_ms: gcMsPerWorker,
      cpu_efficiency_pct: telemetry.efficiency.cpu_efficiency_pct,
      busy_utilization_pct: busyPct,
      consumed_cores: consumedCores,
      gc_overhead_pct: telemetry.efficiency.gc_overhead_pct,
      peak_execution_memory_bytes: Math.round(
        telemetry.efficiency.total_memory_spill_bytes > 0
          ? memBreakdown.executorMemoryMb * 1024 * 1024 * 0.72
          : memBreakdown.executorMemoryMb * 1024 * 1024 * 0.25
      ),
      memory_spilled_bytes: Math.round(
        telemetry.efficiency.total_memory_spill_bytes / count
      ),
      disk_spilled_bytes: Math.round(
        telemetry.efficiency.total_disk_spill_bytes / count
      ),
      shuffle_read_bytes: Math.round(
        telemetry.efficiency.total_shuffle_read_bytes / count
      ),
      shuffle_write_bytes: Math.round(
        telemetry.efficiency.total_shuffle_write_bytes / count
      ),
    }));
  }, [workers, telemetry, memBreakdown]);

  return {
    resolvedWorkers,
    executorMemoryMb: memBreakdown.executorMemoryMb,
    isLivePerWorker: workers.length > 0,
  };
}

/**
 * Multi-worker ECharts bar chart comparing Allocated Heap Memory vs Actual
 * Consumed Peak Execution Memory and Memory/Disk Spill for every worker.
 */
export function WorkerMemoryAllocationChart({
  workers,
  telemetry,
}: WorkerAllocationChartProps): ReactElement {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const { mode } = useTheme();
  const { resolvedWorkers, executorMemoryMb, isLivePerWorker } =
    useResolvedWorkers(workers, telemetry);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || resolvedWorkers.length === 0) {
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
    const allocatedColor = dark
      ? 'rgba(236,236,236,0.28)'
      : 'rgba(30,27,24,0.22)';
    const ink = dark ? '#ECECEC' : '#1E1B18';
    const muted = dark ? '#8E8E8E' : '#6B6359';
    const border = dark ? 'rgba(255,255,255,0.085)' : 'rgba(35,32,28,0.11)';
    const surface = dark ? '#101010' : '#FDFBF7';

    const toMb = (bytes: number): number =>
      Number((bytes / (1024 * 1024)).toFixed(1));

    const labels = resolvedWorkers.map((w) => `Worker ${w.executor_id}`);
    const allocatedData = resolvedWorkers.map(() => executorMemoryMb);
    const consumedData = resolvedWorkers.map((w) =>
      toMb(w.peak_execution_memory_bytes)
    );
    const spillData = resolvedWorkers.map((w) =>
      toMb(
        w.disk_spilled_bytes > 0 ? w.disk_spilled_bytes : w.memory_spilled_bytes
      )
    );

    chart.setOption(
      {
        animationDuration: 240,
        grid: {
          left: 12,
          right: 12,
          top: 34,
          bottom: 8,
          containLabel: true,
        },
        legend: {
          left: 6,
          top: 0,
          itemWidth: 9,
          itemHeight: 6,
          itemGap: 12,
          textStyle: {
            color: muted,
            fontFamily: 'IBM Plex Mono, monospace',
            fontSize: 9.5,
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
            const w =
              typeof idx === 'number' ? resolvedWorkers[idx] : undefined;
            if (!w) {
              return '';
            }
            const usedPct = Math.round(
              (w.peak_execution_memory_bytes /
                Math.max(executorMemoryMb * 1024 * 1024, 1)) *
                100
            );
            return [
              `<div style="font-weight:600;margin-bottom:3px">Worker ${w.executor_id} (${w.host})</div>`,
              `Allocated Heap: <b>${formatMemoryMb(executorMemoryMb)}</b>`,
              `Consumed Peak Exec: <b>${formatBytes(w.peak_execution_memory_bytes)}</b> (${usedPct}%)`,
              `Memory Spill: <b>${formatBytes(w.memory_spilled_bytes)}</b> · Disk Spill: <b>${formatBytes(w.disk_spilled_bytes)}</b>`,
            ].join('<br/>');
          },
        },
        xAxis: {
          type: 'category',
          data: labels,
          axisTick: { show: false },
          axisLine: { lineStyle: { color: border } },
          axisLabel: {
            color: muted,
            fontFamily: 'IBM Plex Mono, monospace',
            fontSize: 10,
            interval: 0,
          },
        },
        yAxis: {
          type: 'value',
          name: 'MB',
          nameGap: 8,
          nameTextStyle: {
            color: muted,
            fontFamily: 'IBM Plex Mono, monospace',
            fontSize: 9,
          },
          max: (extent: { max: number }) =>
            extent.max > 0 ? Math.ceil(extent.max * 1.18) : executorMemoryMb,
          splitLine: { lineStyle: { color: border, type: 'dashed' } },
          axisLabel: {
            color: muted,
            fontFamily: 'IBM Plex Mono, monospace',
            fontSize: 9.5,
          },
        },
        series: [
          {
            name: 'Allocated (MB)',
            type: 'bar',
            barMaxWidth: 26,
            barGap: '14%',
            data: allocatedData,
            itemStyle: { color: allocatedColor, borderRadius: [3, 3, 0, 0] },
            label: {
              show: true,
              position: 'top',
              distance: 4,
              color: muted,
              fontFamily: 'IBM Plex Mono, monospace',
              fontSize: 9.5,
              formatter: '{c}m',
            },
          },
          {
            name: 'Consumed Peak (MB)',
            type: 'bar',
            barMaxWidth: 26,
            data: consumedData,
            itemStyle: { color: accent, borderRadius: [3, 3, 0, 0] },
            label: {
              show: true,
              position: 'top',
              distance: 4,
              color: accent,
              fontFamily: 'IBM Plex Mono, monospace',
              fontSize: 9.5,
              formatter: (p: { value?: unknown }) => {
                const v = Number(p.value ?? 0);
                return v > 0 ? `${v}m` : '0m';
              },
            },
          },
          {
            name: 'Spill (MB)',
            type: 'bar',
            barMaxWidth: 26,
            data: spillData,
            itemStyle: { color: warn, borderRadius: [3, 3, 0, 0] },
            label: {
              show: true,
              position: 'top',
              distance: 4,
              color: warn,
              fontFamily: 'IBM Plex Mono, monospace',
              fontSize: 9.5,
              formatter: (p: { value?: unknown }) => {
                const v = Number(p.value ?? 0);
                return v > 0 ? `${v}m` : '';
              },
            },
          },
        ],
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
  }, [mode, resolvedWorkers, executorMemoryMb]);

  useEffect(() => {
    return () => {
      chartRef.current?.dispose();
      chartRef.current = null;
    };
  }, []);

  return (
    <div
      className="optz-surface p-4 flex flex-col gap-2"
      data-testid="worker-memory-chart-card"
    >
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-baseline gap-2.5 flex-wrap">
          <div className="optz-eyebrow">
            <span className="optz-eyebrow-sq" />
            <span>Memory</span>
          </div>
          <h2 className="text-[14.5px] font-medium tracking-[-0.015em] text-[var(--ink)]">
            Worker Memory: Allocated vs Consumed
          </h2>
        </div>
        <span className="mono text-[10px] text-[var(--muted)]">
          {formatMemoryMb(executorMemoryMb)} / worker
          {!isLivePerWorker && resolvedWorkers.length > 0 ? ' · est' : ''}
        </span>
      </div>

      {resolvedWorkers.length === 0 ? (
        <div className="h-[200px] flex items-center justify-center mono text-[11px] text-[var(--muted)] rounded-[5px] border border-dashed border-[var(--border)] bg-[var(--bg)]">
          Waiting for worker memory telemetry...
        </div>
      ) : (
        <div
          ref={containerRef}
          className="w-full h-[200px]"
          data-testid="worker-memory-chart"
        />
      )}
    </div>
  );
}

/**
 * Multi-worker ECharts bar chart comparing Allocated CPU Cores vs Actual
 * Consumed Cores and JVM GC Core Overhead for every worker.
 */
export function WorkerCpuAllocationChart({
  workers,
  telemetry,
}: WorkerAllocationChartProps): ReactElement {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const { mode } = useTheme();
  const { resolvedWorkers, isLivePerWorker } = useResolvedWorkers(
    workers,
    telemetry
  );

  useEffect(() => {
    const el = containerRef.current;
    if (!el || resolvedWorkers.length === 0) {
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
    const allocatedColor = dark
      ? 'rgba(236,236,236,0.28)'
      : 'rgba(30,27,24,0.22)';
    const ink = dark ? '#ECECEC' : '#1E1B18';
    const muted = dark ? '#8E8E8E' : '#6B6359';
    const border = dark ? 'rgba(255,255,255,0.085)' : 'rgba(35,32,28,0.11)';
    const surface = dark ? '#101010' : '#FDFBF7';

    const labels = resolvedWorkers.map((w) => `Worker ${w.executor_id}`);
    const allocatedCores = resolvedWorkers.map((w) =>
      Math.max(w.total_cores, 1)
    );
    const consumedCores = resolvedWorkers.map((w) => {
      if (
        w.consumed_cores !== null &&
        w.consumed_cores !== undefined &&
        !Number.isNaN(w.consumed_cores)
      ) {
        return Number(w.consumed_cores.toFixed(2));
      }
      const denom = Math.max(w.active_duration_ms, 1);
      return Number(
        Math.min(Math.max(w.total_cores, 1), w.cpu_time_ms / denom).toFixed(2)
      );
    });
    const gcCores = resolvedWorkers.map((w) => {
      const denom = Math.max(w.active_duration_ms, 1);
      return Number(
        Math.min(Math.max(w.total_cores, 1), w.gc_time_ms / denom).toFixed(2)
      );
    });

    chart.setOption(
      {
        animationDuration: 240,
        grid: {
          left: 12,
          right: 12,
          top: 34,
          bottom: 8,
          containLabel: true,
        },
        legend: {
          left: 6,
          top: 0,
          itemWidth: 9,
          itemHeight: 6,
          itemGap: 12,
          textStyle: {
            color: muted,
            fontFamily: 'IBM Plex Mono, monospace',
            fontSize: 9.5,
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
            const w =
              typeof idx === 'number' ? resolvedWorkers[idx] : undefined;
            if (!w || idx === undefined) {
              return '';
            }
            const usedC = consumedCores[idx] ?? 0;
            const allocC = allocatedCores[idx] ?? 1;
            const utilPct = Math.round((usedC / allocC) * 100);
            return [
              `<div style="font-weight:600;margin-bottom:3px">Worker ${w.executor_id} (${w.total_tasks} tasks)</div>`,
              `Allocated CPU: <b>${allocC.toFixed(1)} cores</b>`,
              `Consumed CPU: <b>${usedC.toFixed(2)} cores</b> (${utilPct}% of allocated)`,
              `CPU Eff: <b>${(w.cpu_efficiency_pct ?? 0).toFixed(1)}%</b> · GC Overhead: <b>${(w.gc_overhead_pct ?? 0).toFixed(1)}%</b>`,
              `Task Run Time: <b>${formatDurationMs(w.run_time_ms)}</b>`,
            ].join('<br/>');
          },
        },
        xAxis: {
          type: 'category',
          data: labels,
          axisTick: { show: false },
          axisLine: { lineStyle: { color: border } },
          axisLabel: {
            color: muted,
            fontFamily: 'IBM Plex Mono, monospace',
            fontSize: 10,
            interval: 0,
          },
        },
        yAxis: {
          type: 'value',
          name: 'CORES',
          nameGap: 8,
          nameTextStyle: {
            color: muted,
            fontFamily: 'IBM Plex Mono, monospace',
            fontSize: 9,
          },
          max: (extent: { max: number }) =>
            extent.max > 0 ? Number((extent.max * 1.2).toFixed(1)) : 2,
          splitLine: { lineStyle: { color: border, type: 'dashed' } },
          axisLabel: {
            color: muted,
            fontFamily: 'IBM Plex Mono, monospace',
            fontSize: 9.5,
          },
        },
        series: [
          {
            name: 'Allocated (Cores)',
            type: 'bar',
            barMaxWidth: 26,
            barGap: '14%',
            data: allocatedCores,
            itemStyle: { color: allocatedColor, borderRadius: [3, 3, 0, 0] },
            label: {
              show: true,
              position: 'top',
              distance: 4,
              color: muted,
              fontFamily: 'IBM Plex Mono, monospace',
              fontSize: 9.5,
              formatter: '{c}c',
            },
          },
          {
            name: 'Consumed (Cores)',
            type: 'bar',
            barMaxWidth: 26,
            data: consumedCores,
            itemStyle: { color: accent, borderRadius: [3, 3, 0, 0] },
            label: {
              show: true,
              position: 'top',
              distance: 4,
              color: accent,
              fontFamily: 'IBM Plex Mono, monospace',
              fontSize: 9.5,
              formatter: '{c}c',
            },
          },
          {
            name: 'GC Overhead (Cores)',
            type: 'bar',
            barMaxWidth: 26,
            data: gcCores,
            itemStyle: { color: warn, borderRadius: [3, 3, 0, 0] },
            label: {
              show: true,
              position: 'top',
              distance: 4,
              color: warn,
              fontFamily: 'IBM Plex Mono, monospace',
              fontSize: 9.5,
              formatter: (p: { value?: unknown }) => {
                const v = Number(p.value ?? 0);
                return v >= 0.02 ? `${v}c` : '';
              },
            },
          },
        ],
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
  }, [mode, resolvedWorkers]);

  useEffect(() => {
    return () => {
      chartRef.current?.dispose();
      chartRef.current = null;
    };
  }, []);

  const totalAllocatedCores = resolvedWorkers.reduce(
    (sum, w) => sum + Math.max(w.total_cores, 1),
    0
  );

  return (
    <div
      className="optz-surface p-4 flex flex-col gap-2"
      data-testid="worker-cpu-chart-card"
    >
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-baseline gap-2.5 flex-wrap">
          <div className="optz-eyebrow">
            <span className="optz-eyebrow-sq" />
            <span>CPU</span>
          </div>
          <h2 className="text-[14.5px] font-medium tracking-[-0.015em] text-[var(--ink)]">
            Worker CPU: Allocated vs Consumed
          </h2>
        </div>
        <span className="mono text-[10px] text-[var(--muted)]">
          {totalAllocatedCores} total core{totalAllocatedCores === 1 ? '' : 's'}
          {!isLivePerWorker && resolvedWorkers.length > 0 ? ' · est' : ''}
        </span>
      </div>

      {resolvedWorkers.length === 0 ? (
        <div className="h-[200px] flex items-center justify-center mono text-[11px] text-[var(--muted)] rounded-[5px] border border-dashed border-[var(--border)] bg-[var(--bg)]">
          Waiting for worker CPU telemetry...
        </div>
      ) : (
        <div
          ref={containerRef}
          className="w-full h-[200px]"
          data-testid="worker-cpu-chart"
        />
      )}
    </div>
  );
}
