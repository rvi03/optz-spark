import { describe, expect, it } from 'vitest';

import {
  formatBytes,
  formatComputeHours,
  formatDateTime,
  formatDurationMs,
  formatRatio,
  formatSavingsUsd,
  formatTimestamp,
  formatUsd,
} from '@/lib/format';

describe('format helpers', () => {
  it('formats durations across ms, seconds, minutes, and empty values', () => {
    expect(formatDurationMs(null)).toBe('0ms');
    expect(formatDurationMs(undefined)).toBe('0ms');
    expect(formatDurationMs(-10)).toBe('0ms');
    expect(formatDurationMs(450)).toBe('450ms');
    expect(formatDurationMs(12500)).toBe('12.5s');
    expect(formatDurationMs(125000)).toBe('2m 05s');
  });

  it('formats byte counts cleanly across IEC binary units', () => {
    expect(formatBytes(null)).toBe('0 B');
    expect(formatBytes(0)).toBe('0 B');
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1024 * 12.5)).toBe('12.5 KB');
    expect(formatBytes(1024 * 1024 * 200)).toBe('200 MB');
    expect(formatBytes(1024 ** 3 * 2.5)).toBe('2.5 GB');
  });

  it('formats LLM USD costs with sub-cent precision', () => {
    expect(formatUsd(0)).toBe('$0.0000');
    expect(formatUsd(null)).toBe('$0.0000');
    expect(formatUsd(0.0025)).toBe('$0.0025');
    expect(formatUsd(0.042)).toBe('$0.042');
  });

  it('formats ratios, compute hours, and cloud savings', () => {
    expect(formatRatio(undefined)).toBe('1.00x');
    expect(formatRatio(2.754)).toBe('2.75x');

    expect(formatComputeHours(0)).toBe('0.0 hrs');
    expect(formatComputeHours(0.01)).toBe('36.0s');
    expect(formatComputeHours(0.04)).toBe('2.4m');
    expect(formatComputeHours(2.5)).toBe('2.50 hrs');
    expect(formatComputeHours(42.4)).toBe('42.4 hrs');

    expect(formatSavingsUsd(0)).toBe('$0.00');
    expect(formatSavingsUsd(0.0045)).toBe('$0.0045');
    expect(formatSavingsUsd(18.5)).toBe('$18.50');
    expect(formatSavingsUsd(240)).toBe('$240');
  });

  it('formats valid and invalid ISO timestamps safely', () => {
    expect(formatTimestamp(null)).toBe('--');
    expect(formatTimestamp('not-a-date')).toBe('not-a-date');
    expect(formatTimestamp('2026-12-22T12:34:56Z')).toMatch(
      /\d{2}:\d{2}:\d{2}/
    );

    expect(formatDateTime(undefined)).toBe('--');
    expect(formatDateTime('invalid')).toBe('invalid');
    expect(formatDateTime('2026-12-22T12:34:56Z')).toMatch(/\d{2}:\d{2}/);
  });
});
