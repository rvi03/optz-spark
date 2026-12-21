/**
 * Deterministic formatting helpers for Spark telemetry durations, bytes, and costs.
 */

/**
 * Format milliseconds into a compact human-readable duration string.
 */
export function formatDurationMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || Number.isNaN(ms) || ms <= 0) {
    return '0ms';
  }
  if (ms < 1000) {
    return `${Math.round(ms)}ms`;
  }
  const totalSec = ms / 1000;
  if (totalSec < 60) {
    return `${totalSec.toFixed(1)}s`;
  }
  const mins = Math.floor(totalSec / 60);
  const remSec = Math.round(totalSec % 60);
  return `${mins}m ${String(remSec).padStart(2, '0')}s`;
}

/**
 * Format raw byte counts into IEC binary units (B, KB, MB, GB, TB).
 */
export function formatBytes(bytes: number | null | undefined): string {
  if (
    bytes === null ||
    bytes === undefined ||
    Number.isNaN(bytes) ||
    bytes <= 0
  ) {
    return '0 B';
  }
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let val = bytes;
  let idx = 0;
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024;
    idx += 1;
  }
  const decimals = idx === 0 ? 0 : val >= 100 ? 0 : 1;
  const unit = units[idx] ?? 'B';
  return `${val.toFixed(decimals)} ${unit}`;
}

/**
 * Format USD cost with precision suited for sub-cent LLM calls.
 */
export function formatUsd(cost: number | null | undefined): string {
  if (cost === null || cost === undefined || Number.isNaN(cost) || cost <= 0) {
    return '$0.0000';
  }
  if (cost < 0.01) {
    return `$${cost.toFixed(4)}`;
  }
  return `$${cost.toFixed(3)}`;
}

/**
 * Format ISO timestamp into a compact tabular UTC string.
 */
export function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) {
    return '--';
  }
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) {
    return iso;
  }
  return dt.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

/**
 * Format a numeric ratio with one or two decimals.
 */
export function formatRatio(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) {
    return '1.00x';
  }
  return `${val.toFixed(2)}x`;
}

/**
 * Format compute hours into a crisp SaaS metric string (seconds, mins, or hrs).
 */
export function formatComputeHours(hours: number | null | undefined): string {
  if (
    hours === null ||
    hours === undefined ||
    Number.isNaN(hours) ||
    hours <= 0
  ) {
    return '0.0 hrs';
  }
  if (hours < 0.05) {
    const secs = hours * 3600;
    if (secs < 60) {
      return `${secs.toFixed(1)}s`;
    }
    return `${(secs / 60).toFixed(1)}m`;
  }
  if (hours < 10) {
    return `${hours.toFixed(2)} hrs`;
  }
  if (hours < 1000) {
    return `${hours.toFixed(1)} hrs`;
  }
  return `${Math.round(hours).toLocaleString()} hrs`;
}

/**
 * Format cloud compute savings in USD with human-readable magnitude.
 */
export function formatSavingsUsd(amount: number | null | undefined): string {
  if (
    amount === null ||
    amount === undefined ||
    Number.isNaN(amount) ||
    amount <= 0
  ) {
    return '$0.00';
  }
  if (amount < 0.01) {
    return `$${amount.toFixed(4)}`;
  }
  if (amount < 100) {
    return `$${amount.toFixed(2)}`;
  }
  return `$${Math.round(amount).toLocaleString()}`;
}

/**
 * Format ISO timestamp into a short date and time string.
 */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) {
    return '--';
  }
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) {
    return iso;
  }
  return dt.toLocaleString([], {
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}
