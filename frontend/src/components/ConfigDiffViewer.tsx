'use client';

import { Check, Copy } from 'lucide-react';
import { useMemo, useState, type ReactElement } from 'react';

import type { ConfigChange } from '@/lib/types';

interface ConfigDiffViewerProps {
  title?: string;
  shaclValidated?: boolean;
  changes: readonly ConfigChange[];
  sparkSubmitFlags?: readonly string[];
}

function normalizeConfigVal(raw: string | null | undefined): string {
  if (raw === null || raw === undefined) {
    return '';
  }
  return raw.trim().toLowerCase();
}

/**
 * Monospace Spark 3.5 configuration diff viewer that suppresses no-op entries
 * where current and recommended values are already identical.
 */
export function ConfigDiffViewer({
  title = 'Verified Apache Spark 3.5 Optimization Config',
  shaclValidated = true,
  changes,
  sparkSubmitFlags = [],
}: ConfigDiffViewerProps): ReactElement {
  const [copiedMode, setCopiedMode] = useState<'diff' | 'flags' | null>(null);

  const { effectiveChanges, alreadyActiveChanges } = useMemo(() => {
    const effective: ConfigChange[] = [];
    const alreadyActive: ConfigChange[] = [];
    for (const change of changes) {
      const cur = normalizeConfigVal(change.current_value);
      const rec = normalizeConfigVal(change.recommended_value);
      if (cur !== '' && cur === rec) {
        alreadyActive.push(change);
      } else {
        effective.push(change);
      }
    }
    return {
      effectiveChanges: effective,
      alreadyActiveChanges: alreadyActive,
    };
  }, [changes]);

  const lines = useMemo(
    () =>
      effectiveChanges.flatMap((change) => {
        const out: { type: 'del' | 'add'; text: string; key: string }[] = [];
        if (change.current_value !== null && change.current_value !== '') {
          out.push({
            type: 'del',
            text: `- ${change.config_key} = ${change.current_value}`,
            key: `del-${change.config_key}`,
          });
        }
        out.push({
          type: 'add',
          text: `+ ${change.config_key} = ${change.recommended_value}`,
          key: `add-${change.config_key}`,
        });
        return out;
      }),
    [effectiveChanges]
  );

  const handleCopyDiff = async (): Promise<void> => {
    const text = lines.map((line) => line.text).join('\n');
    await navigator.clipboard.writeText(text);
    setCopiedMode('diff');
    window.setTimeout(() => setCopiedMode(null), 1600);
  };

  const handleCopyFlags = async (): Promise<void> => {
    const text =
      effectiveChanges.length > 0
        ? effectiveChanges
            .map((c) => `--conf ${c.config_key}=${c.recommended_value}`)
            .join(' ')
        : sparkSubmitFlags.join(' ');
    await navigator.clipboard.writeText(text);
    setCopiedMode('flags');
    window.setTimeout(() => setCopiedMode(null), 1600);
  };

  return (
    <div className="rounded-[7px] border border-[var(--border)] bg-[var(--bg)] overflow-hidden">
      <div className="px-4 py-2.5 border-b border-[var(--hairline)] flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-3 flex-wrap">
          <span className="mono text-[10.5px] uppercase tracking-[0.1em] text-[var(--muted)]">
            {title}
          </span>
          <span
            className={`mono text-[10px] uppercase tracking-[0.1em] ${
              shaclValidated ? 'text-[var(--accent)]' : 'text-[var(--warn)]'
            }`}
          >
            {shaclValidated ? 'SHACL PASS · DOC CITED' : 'PENDING SHACL CHECK'}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void handleCopyDiff()}
            className="mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1 rounded-[4px] border border-[var(--border)] text-[var(--muted)] hover:text-[var(--ink)] hover:border-[var(--border-strong)] inline-flex items-center gap-1 cursor-pointer"
          >
            {copiedMode === 'diff' ? (
              <>
                <Check className="w-3 h-3 text-[var(--accent)]" />
                <span>Copied Diff</span>
              </>
            ) : (
              <>
                <Copy className="w-3 h-3" />
                <span>Copy Diff</span>
              </>
            )}
          </button>
          <button
            type="button"
            onClick={() => void handleCopyFlags()}
            className="mono text-[10px] uppercase tracking-[0.08em] px-2.5 py-1 rounded-[4px] border border-[var(--border)] text-[var(--muted)] hover:text-[var(--ink)] hover:border-[var(--border-strong)] inline-flex items-center gap-1 cursor-pointer"
          >
            {copiedMode === 'flags' ? (
              <>
                <Check className="w-3 h-3 text-[var(--accent)]" />
                <span>Copied Flags</span>
              </>
            ) : (
              <>
                <Copy className="w-3 h-3" />
                <span>spark-submit</span>
              </>
            )}
          </button>
        </div>
      </div>

      <pre className="px-4 py-3.5 mono text-[12px] leading-[1.7] overflow-x-auto m-0">
        {lines.length === 0 ? (
          <span className="text-[var(--muted)]">
            # All recommended Spark 3.5 configs are already active on this run.
          </span>
        ) : (
          lines.map((line) => (
            <div
              key={line.key}
              className={line.type === 'del' ? 'diff-del' : 'diff-add'}
            >
              {line.text}
            </div>
          ))
        )}
      </pre>

      {alreadyActiveChanges.length > 0 && (
        <div className="px-4 py-2 border-t border-[var(--hairline)] bg-[var(--surface)] mono text-[10.5px] text-[var(--muted)]">
          Already active ({alreadyActiveChanges.length}):{' '}
          {alreadyActiveChanges
            .map((c) => `${c.config_key}=${c.recommended_value}`)
            .join(' · ')}
        </div>
      )}
    </div>
  );
}
