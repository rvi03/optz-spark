'use client';

import { AlertCircle, ArrowRight, Check, Minus } from 'lucide-react';
import type { ReactElement } from 'react';

const STEPPER_STAGES: readonly { key: string; idx: string; label: string }[] = [
  { key: 'SPARK_RUNNING', idx: '01', label: 'Spark Running' },
  { key: 'LOGS_PARSED', idx: '02', label: 'Logs Parsed' },
  { key: 'AGENTS_DIAGNOSING', idx: '03', label: 'Agents Diagnosing' },
  { key: 'READY', idx: '04', label: 'Ready' },
];

export function stageRank(status: string): number {
  switch (status) {
    case 'SPARK_RUNNING':
      return 0;
    case 'LOGS_PARSED':
      return 1;
    case 'AGENTS_DIAGNOSING':
      return 2;
    case 'READY':
      return 3;
    default:
      return -1;
  }
}

interface RunStepperProps {
  currentStatus: string;
  swarmSkipped: boolean;
}

/**
 * Connected 4-stage pipeline flow indicator for a Spark diagnostic run.
 */
export function RunStepper({
  currentStatus,
  swarmSkipped,
}: RunStepperProps): ReactElement {
  const activeStepIndex = stageRank(currentStatus);

  return (
    <section
      className="optz-surface px-4 py-3"
      data-testid="sse-progress-stepper"
      aria-label="Run execution flow"
    >
      <ol className="flex items-center justify-between gap-2 overflow-x-auto">
        {STEPPER_STAGES.map((step, idx) => {
          const isFailed = currentStatus === 'FAILED';
          const skipped = step.key === 'AGENTS_DIAGNOSING' && swarmSkipped;
          const done =
            !skipped &&
            (currentStatus === 'READY' || (!isFailed && activeStepIndex > idx));
          const active = !skipped && !isFailed && activeStepIndex === idx;
          const failedHere =
            isFailed &&
            (activeStepIndex >= 0 ? activeStepIndex === idx : idx === 0);
          const isLast = idx === STEPPER_STAGES.length - 1;
          const connectorDone =
            currentStatus === 'READY' || (!isFailed && activeStepIndex > idx);

          return (
            <li
              key={step.key}
              className={`flex items-center ${isLast ? 'shrink-0' : 'flex-1 min-w-0'}`}
            >
              <div className="inline-flex items-center gap-2.5 shrink-0">
                <span
                  className={`w-6 h-6 rounded-full border inline-flex items-center justify-center mono text-[10px] shrink-0 transition-colors ${
                    skipped
                      ? 'border-dashed border-[var(--border-strong)] bg-[var(--bg)] text-[var(--muted)]'
                      : done
                        ? 'border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)]'
                        : failedHere
                          ? 'border-[var(--warn-border)] bg-[var(--warn-soft)] text-[var(--warn)]'
                          : active
                            ? 'border-[var(--accent)] bg-[var(--surface-2)] text-[var(--ink)]'
                            : 'border-[var(--border)] bg-[var(--bg)] text-[var(--muted)]'
                  }`}
                >
                  {skipped ? (
                    <Minus className="w-3.5 h-3.5" strokeWidth={2} />
                  ) : done ? (
                    <Check className="w-3.5 h-3.5" strokeWidth={2.2} />
                  ) : failedHere ? (
                    <AlertCircle className="w-3.5 h-3.5" />
                  ) : active ? (
                    <span className="w-2 h-2 rounded-full bg-[var(--accent)] animate-pulse" />
                  ) : (
                    step.idx
                  )}
                </span>

                <div className="flex flex-col leading-tight">
                  <span
                    className={`text-[12px] font-medium whitespace-nowrap ${
                      skipped
                        ? 'text-[var(--muted)]'
                        : done
                          ? 'text-[var(--ink)]'
                          : failedHere
                            ? 'text-[var(--warn)]'
                            : active
                              ? 'text-[var(--ink)]'
                              : 'text-[var(--muted)]'
                    }`}
                  >
                    {step.label}
                  </span>
                  <span
                    className={`mono text-[9.5px] uppercase tracking-[0.08em] ${
                      skipped
                        ? 'text-[var(--muted)]'
                        : done
                          ? 'text-[var(--accent)]'
                          : failedHere
                            ? 'text-[var(--warn)]'
                            : active
                              ? 'text-[var(--accent)]'
                              : 'text-[var(--subtle)]'
                    }`}
                  >
                    {skipped
                      ? 'Skipped ($0)'
                      : done
                        ? 'Done'
                        : failedHere
                          ? 'Failed'
                          : active
                            ? 'Running'
                            : 'Pending'}
                  </span>
                </div>
              </div>

              {!isLast && (
                <div
                  className="flex-1 min-w-[28px] mx-3 flex items-center"
                  aria-hidden="true"
                >
                  <span
                    className={`flex-1 border-t ${
                      connectorDone
                        ? 'border-[var(--accent-border)]'
                        : 'border-dashed border-[var(--border-strong)]'
                    }`}
                  />
                  <ArrowRight
                    className={`w-3.5 h-3.5 -ml-1 shrink-0 ${
                      connectorDone
                        ? 'text-[var(--accent)]'
                        : 'text-[var(--subtle)]'
                    }`}
                    strokeWidth={1.75}
                  />
                </div>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
