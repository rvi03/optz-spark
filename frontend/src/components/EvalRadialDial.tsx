import type { ReactElement } from 'react';

interface EvalRadialDialProps {
  indexLabel: string;
  name: string;
  displayValue: string;
  pct: number;
  note: string;
  passed: boolean;
}

/**
 * 270-degree sage/terracotta radial instrument dial for an evaluation quality layer.
 */
export function EvalRadialDial({
  indexLabel,
  name,
  displayValue,
  pct,
  note,
  passed,
}: EvalRadialDialProps): ReactElement {
  const clamped = Math.max(0, Math.min(1, pct));
  const radius = 19;
  const circumference = 2 * Math.PI * radius;
  const arcSpan = circumference * 0.75;
  const filled = arcSpan * clamped;
  const strokeColor = passed ? 'var(--accent)' : 'var(--warn)';

  return (
    <div
      className="px-4 py-4 rounded-[6.5px] border border-[var(--border)] bg-[var(--bg)] hover:border-[var(--border-strong)] transition-colors flex items-center gap-3.5"
      data-testid={`eval-dial-${indexLabel}`}
    >
      <svg
        className="w-12 h-12 shrink-0"
        viewBox="0 0 48 48"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
      >
        <g transform="rotate(135 24 24)">
          <circle
            cx="24"
            cy="24"
            r={radius}
            fill="none"
            stroke="var(--track)"
            strokeWidth="2.2"
            strokeDasharray={`${arcSpan.toFixed(1)} ${circumference.toFixed(1)}`}
            strokeLinecap="round"
          />
          <circle
            cx="24"
            cy="24"
            r={radius}
            fill="none"
            stroke={strokeColor}
            strokeWidth="2.4"
            strokeDasharray={`${filled.toFixed(1)} ${circumference.toFixed(1)}`}
            strokeLinecap="round"
          />
        </g>
        <circle cx="24" cy="24" r="2.2" fill={strokeColor} opacity="0.85" />
      </svg>

      <div className="flex flex-col gap-0.5 min-w-0">
        <div className="mono text-[9.8px] uppercase tracking-[0.1em] text-[var(--muted)] truncate">
          {indexLabel} &middot; {name}
        </div>
        <div className="mono text-[18.5px] font-medium leading-[1.15] text-[var(--ink)]">
          {displayValue}
        </div>
        <div
          className="mono text-[9.5px] uppercase tracking-[0.06em] truncate"
          style={{ color: strokeColor }}
        >
          {note}
        </div>
      </div>
    </div>
  );
}
