'use client';

import { BookOpen, X } from 'lucide-react';
import { useEffect, type ReactElement } from 'react';

import type { CitationSpan } from '@/lib/types';

interface CitationDrawerProps {
  citation: CitationSpan | null;
  onClose: () => void;
}

/**
 * Slide-over inspector displaying verbatim Apache Spark 3.5 documentation citation spans.
 */
export function CitationDrawer({
  citation,
  onClose,
}: CitationDrawerProps): ReactElement | null {
  useEffect(() => {
    if (!citation) {
      return undefined;
    }
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [citation, onClose]);

  if (!citation) {
    return null;
  }

  return (
    <div
      className="fixed inset-0 z-[190] flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-label="Spark 3.5 Documentation Citation"
      data-testid="citation-drawer"
    >
      <div
        className="fixed inset-0 bg-[var(--overlay)]"
        onClick={onClose}
      />
      <aside className="relative z-10 w-full max-w-[480px] h-full bg-[var(--surface)] border-l border-[var(--border)] flex flex-col">
        <div className="px-6 py-5 border-b border-[var(--border)] flex items-center justify-between gap-4">
          <div>
            <div className="optz-eyebrow mb-1.5">
              <span className="optz-eyebrow-sq" />
              <span>Apache Spark {citation.spark_version} Official Docs</span>
            </div>
            <h2 className="text-[18px] font-normal tracking-[-0.02em] text-[var(--ink)] flex items-center gap-2">
              <BookOpen className="w-4 h-4 text-[var(--accent)]" />
              <span>Grounded Citation Span</span>
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close citation drawer"
            className="w-8 h-8 inline-flex items-center justify-center rounded-[6px] border border-[var(--border)] text-[var(--muted)] hover:text-[var(--ink)] cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-5">
          <div className="p-4 rounded-[7px] border border-[var(--border)] bg-[var(--bg)] space-y-2">
            <div className="mono text-[10px] uppercase tracking-[0.12em] text-[var(--muted)]">
              Document Reference
            </div>
            <div className="mono text-[12.5px] text-[var(--accent)] break-all">
              {citation.doc_file}
              {citation.section_anchor}
            </div>
            <div className="text-[12.5px] text-[var(--muted)]">
              {citation.section_breadcrumb}
            </div>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <span className="optz-tag accent">
              RERANK SCORE {citation.score.toFixed(3)}
            </span>
            <span className="optz-tag">BRANCH-3.5 VERIFIED</span>
          </div>

          {citation.config_keys.length > 0 && (
            <div className="space-y-2">
              <div className="mono text-[10px] uppercase tracking-[0.12em] text-[var(--muted)]">
                Referenced Spark 3.5 Config Keys
              </div>
              <div className="flex flex-wrap gap-1.5">
                {citation.config_keys.map((key) => (
                  <span key={key} className="optz-tag accent">
                    {key}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="space-y-2">
            <div className="mono text-[10px] uppercase tracking-[0.12em] text-[var(--muted)]">
              Verbatim Documentation Excerpt
            </div>
            <div className="p-4 rounded-[7px] border border-[var(--hairline)] bg-[var(--bg)] text-[13.5px] leading-[1.65] text-[var(--body)] whitespace-pre-wrap">
              {citation.snippet}
            </div>
          </div>
        </div>
      </aside>
    </div>
  );
}
