'use client';

import {
  Check,
  Copy,
  Send,
  ShieldAlert,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type ReactElement,
  type ReactNode,
} from 'react';

import {
  clearAskAIHistory,
  fetchAskAIHistory,
  postAskAI,
} from '@/lib/api';
import { useAuth } from '@/lib/auth';
import type {
  AskAIResponse,
  AskScope,
  CitationSpan,
  GuardrailStatus,
} from '@/lib/types';

interface AskAIDrawerProps {
  open: boolean;
  onClose: () => void;
  activeRunId: string | null;
  activeJobId?: string | null;
  activeJobTitle?: string | null;
  initialScope?: AskScope | null;
}

interface AskHistoryEntry {
  id: string;
  question: string;
  response: AskAIResponse;
  createdAt?: string;
}

function buildThreadStorageKey(
  tenantId: string | undefined,
  username: string | undefined,
  scope: AskScope,
  runId: string | null,
  jobId: string | null
): string {
  const tenant = tenantId ?? 'default';
  const userKey = username ?? 'anon';
  if (scope === 'current_run' && runId) {
    return `optz_ask_history:${tenant}:${userKey}:run:${runId}`;
  }
  if (scope === 'current_job' && jobId) {
    return `optz_ask_history:${tenant}:${userKey}:job:${jobId}`;
  }
  return `optz_ask_history:${tenant}:${userKey}:all_history`;
}

function readCachedEntries(storageKey: string): AskHistoryEntry[] {
  if (typeof window === 'undefined') {
    return [];
  }
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (!raw) {
      return [];
    }
    const parsed = JSON.parse(raw) as unknown;
    return Array.isArray(parsed) ? (parsed as AskHistoryEntry[]) : [];
  } catch {
    return [];
  }
}

function writeCachedEntries(
  storageKey: string,
  entries: AskHistoryEntry[]
): void {
  if (typeof window === 'undefined') {
    return;
  }
  try {
    window.localStorage.setItem(storageKey, JSON.stringify(entries.slice(-50)));
  } catch {
    // Ignore storage quota errors cleanly.
  }
}

function resolveDefaultScope(
  initialScope: AskScope | null | undefined,
  activeRunId: string | null,
  activeJobId: string | null
): AskScope {
  if (initialScope === 'current_run' && activeRunId) {
    return 'current_run';
  }
  if (initialScope === 'current_job' && activeJobId) {
    return 'current_job';
  }
  if (initialScope === 'all_history') {
    return 'all_history';
  }
  if (activeRunId) {
    return 'current_run';
  }
  if (activeJobId) {
    return 'current_job';
  }
  return 'all_history';
}

function renderInlineFormatting(text: string, keyPrefix: string): ReactNode[] {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    const key = `${keyPrefix}-${idx}`;
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={key}
          className="mono text-[12px] px-1.5 py-0.5 rounded-[4px] bg-[var(--surface-2)] text-[var(--accent)]"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={key} className="font-medium text-[var(--ink)]">
          {part.slice(2, -2)}
        </strong>
      );
    }
    return part;
  });
}

function renderChatAnswer(answer: string, entryId: string): ReactElement {
  const blocks = answer
    .split(/\n{2,}/)
    .map((b) => b.trim())
    .filter(Boolean);

  return (
    <div className="space-y-3 text-[13.5px] leading-[1.65] text-[var(--body)]">
      {blocks.map((block, bIdx) => {
        const lines = block
          .split('\n')
          .map((l) => l.trim())
          .filter(Boolean);
        const isBulletList =
          lines.length > 0 && lines.every((l) => /^[-*•]\s+/.test(l));
        const isNumberList =
          lines.length > 0 && lines.every((l) => /^\d+\.\s+/.test(l));

        if (isBulletList) {
          return (
            <ul
              key={`${entryId}-b-${bIdx}`}
              className="list-disc pl-5 space-y-1.5"
            >
              {lines.map((line, lIdx) => (
                <li key={`${entryId}-b-${bIdx}-l-${lIdx}`}>
                  {renderInlineFormatting(
                    line.replace(/^[-*•]\s+/, ''),
                    `${entryId}-${bIdx}-${lIdx}`
                  )}
                </li>
              ))}
            </ul>
          );
        }

        if (isNumberList) {
          return (
            <ol
              key={`${entryId}-b-${bIdx}`}
              className="list-decimal pl-5 space-y-1.5"
            >
              {lines.map((line, lIdx) => (
                <li key={`${entryId}-b-${bIdx}-l-${lIdx}`}>
                  {renderInlineFormatting(
                    line.replace(/^\d+\.\s+/, ''),
                    `${entryId}-${bIdx}-${lIdx}`
                  )}
                </li>
              ))}
            </ol>
          );
        }

        const singleLine = lines[0];
        if (
          lines.length === 1 &&
          singleLine !== undefined &&
          /^#{1,4}\s+/.test(singleLine)
        ) {
          return (
            <h3
              key={`${entryId}-b-${bIdx}`}
              className="text-[14px] font-medium text-[var(--ink)] pt-1"
            >
              {renderInlineFormatting(
                singleLine.replace(/^#{1,4}\s+/, ''),
                `${entryId}-${bIdx}-h`
              )}
            </h3>
          );
        }

        return (
          <p key={`${entryId}-b-${bIdx}`} className="whitespace-pre-line">
            {renderInlineFormatting(block, `${entryId}-${bIdx}`)}
          </p>
        );
      })}
    </div>
  );
}

/**
 * Natural conversational Spark 3.5 Ask AI drawer (Cmd+K) scoped to Run, Job, or History.
 */
export function AskAIDrawer({
  open,
  onClose,
  activeRunId,
  activeJobId = null,
  activeJobTitle = null,
  initialScope = null,
}: AskAIDrawerProps): ReactElement | null {
  const { token, user } = useAuth();
  const [scope, setScope] = useState<AskScope>(() =>
    resolveDefaultScope(initialScope, activeRunId, activeJobId)
  );
  const [question, setQuestion] = useState<string>('');
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [loadingHistory, setLoadingHistory] = useState<boolean>(false);
  const [clearingHistory, setClearingHistory] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [entries, setEntries] = useState<AskHistoryEntry[]>([]);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setScope(resolveDefaultScope(initialScope, activeRunId, activeJobId));
  }, [initialScope, activeRunId, activeJobId, open]);

  const effectiveScope = useMemo<AskScope>(() => {
    if (scope === 'current_run' && !activeRunId) {
      return activeJobId ? 'current_job' : 'all_history';
    }
    if (scope === 'current_job' && !activeJobId) {
      return activeRunId ? 'current_run' : 'all_history';
    }
    return scope;
  }, [scope, activeRunId, activeJobId]);

  const storageKey = useMemo(
    () =>
      buildThreadStorageKey(
        user?.tenant_id,
        user?.username,
        effectiveScope,
        activeRunId,
        activeJobId
      ),
    [user?.tenant_id, user?.username, effectiveScope, activeRunId, activeJobId]
  );

  // Hydrate immediately from localStorage cache, then sync authoritative DB history.
  useEffect(() => {
    if (!open || !token) {
      return undefined;
    }
    let cancelled = false;
    setError(null);

    const cached = readCachedEntries(storageKey);
    setEntries(cached);
    setLoadingHistory(true);

    void fetchAskAIHistory(token, {
      scope: effectiveScope,
      runId: effectiveScope === 'current_run' ? activeRunId : null,
      jobId:
        effectiveScope === 'current_job' || effectiveScope === 'current_run'
          ? activeJobId
          : null,
      limit: 50,
    })
      .then((res) => {
        if (cancelled) {
          return;
        }
        const loaded: AskHistoryEntry[] = res.items.map((item) => ({
          id: item.message_id,
          question: item.question,
          response: item.response,
          createdAt: item.created_at,
        }));
        setEntries(loaded);
        writeCachedEntries(storageKey, loaded);
      })
      .catch(() => {
        // Keep localStorage cached entries if offline/transient error.
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingHistory(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [open, token, effectiveScope, activeRunId, activeJobId, storageKey]);

  // Keep newest turn in view when entries load or update.
  useEffect(() => {
    if (!open) {
      return;
    }
    const el = scrollContainerRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [entries.length, open]);

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  const submitQuestion = async (promptText: string): Promise<void> => {
    const trimmed = promptText.trim();
    if (!token || trimmed.length < 3 || submitting) {
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      const priorHistory = entries
        .filter((e) => e.response.guardrail?.status !== 'blocked')
        .slice(-6)
        .map((e) => ({
          question: e.question,
          answer: e.response.answer,
        }));

      const response = await postAskAI(token, {
        question: trimmed,
        scope: effectiveScope,
        run_id: effectiveScope === 'current_run' ? activeRunId : null,
        job_id:
          effectiveScope === 'current_job' || effectiveScope === 'current_run'
            ? activeJobId
            : null,
        history: priorHistory,
      });
      setEntries((prev) => {
        const next: AskHistoryEntry[] = [
          ...prev,
          {
            id: `${Date.now()}-${prev.length}`,
            question: trimmed,
            response,
            createdAt: new Date().toISOString(),
          },
        ];
        writeCachedEntries(storageKey, next);
        return next;
      });
      setQuestion('');
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : 'Unable to query Ask AI assistant.'
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleClearHistory = async (): Promise<void> => {
    if (!token || clearingHistory || entries.length === 0) {
      return;
    }
    setClearingHistory(true);
    setError(null);
    try {
      await clearAskAIHistory(token, {
        scope: effectiveScope,
        run_id: effectiveScope === 'current_run' ? activeRunId : null,
        job_id:
          effectiveScope === 'current_job' || effectiveScope === 'current_run'
            ? activeJobId
            : null,
      });
      setEntries([]);
      writeCachedEntries(storageKey, []);
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : 'Unable to clear chat history.'
      );
    } finally {
      setClearingHistory(false);
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    void submitQuestion(question);
  };

  const copyConfig = async (key: string, value: string): Promise<void> => {
    await navigator.clipboard.writeText(`--conf ${key}=${value}`);
    setCopiedKey(key);
    window.setTimeout(() => setCopiedKey(null), 1600);
  };

  const contextSubtitle =
    scope === 'current_run' && activeRunId
      ? `Scoped to Run ${activeRunId}${activeJobTitle ? ` · ${activeJobTitle}` : ''}`
      : scope === 'current_job' && activeJobId
        ? `Scoped to Job ${activeJobTitle ?? activeJobId}`
        : 'Scoped across all tenant runs and Spark 3.5 documentation';

  return (
    <div
      className="fixed inset-0 z-[200] flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-label="Ask AI Spark 3.5 Assistant"
      data-testid="ask-ai-drawer"
    >
      <div
        className="fixed inset-0 bg-[var(--overlay)]"
        onClick={onClose}
      />

      <aside className="relative z-10 w-full max-w-[490px] 2xl:max-w-[560px] h-full bg-[var(--surface)] border-l border-[var(--border)] flex flex-col">
        <div className="px-6 py-5 border-b border-[var(--border)] flex items-center justify-between gap-4">
          <div className="min-w-0">
            <div className="optz-eyebrow mb-1.5">
              <span className="optz-eyebrow-sq" />
              <span>Apache Spark 3.5 Assistant</span>
            </div>
            <h2 className="text-[20px] font-normal tracking-[-0.02em] text-[var(--ink)] flex items-center gap-2">
              <Sparkles
                className="w-4 h-4 text-[var(--accent)] shrink-0"
                strokeWidth={1.65}
              />
              <span>Ask Optz-Spark AI</span>
            </h2>
            <p className="mono text-[10.5px] text-[var(--muted)] mt-1 truncate">
              {contextSubtitle}
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close Ask AI drawer"
            className="w-8 h-8 inline-flex items-center justify-center rounded-[6px] border border-[var(--border)] text-[var(--muted)] hover:text-[var(--ink)] hover:border-[var(--border-strong)] cursor-pointer shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-6 py-3.5 border-b border-[var(--hairline)] bg-[var(--bg)] flex items-center justify-between gap-3 flex-wrap">
          <div
            className="inline-flex rounded-[6px] border border-[var(--border)] p-0.5 bg-[var(--surface)] flex-wrap"
            role="tablist"
            aria-label="Ask AI context scope"
          >
            <button
              type="button"
              role="tab"
              aria-selected={scope === 'current_run' && Boolean(activeRunId)}
              disabled={!activeRunId}
              onClick={() => setScope('current_run')}
              data-testid="ask-scope-run"
              className={`mono text-[10px] uppercase tracking-[0.1em] px-2.5 py-1.5 rounded-[4px] transition-colors cursor-pointer ${
                scope === 'current_run' && activeRunId
                  ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                  : 'text-[var(--muted)] disabled:opacity-40 disabled:cursor-not-allowed border border-transparent'
              }`}
            >
              This Run{activeRunId ? ` (${activeRunId})` : ''}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={scope === 'current_job' && Boolean(activeJobId)}
              disabled={!activeJobId}
              onClick={() => setScope('current_job')}
              data-testid="ask-scope-job"
              className={`mono text-[10px] uppercase tracking-[0.1em] px-2.5 py-1.5 rounded-[4px] transition-colors cursor-pointer ${
                scope === 'current_job' && activeJobId
                  ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                  : 'text-[var(--muted)] disabled:opacity-40 disabled:cursor-not-allowed border border-transparent'
              }`}
            >
              This Job{activeJobId ? ` (${activeJobTitle ?? activeJobId})` : ''}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={scope === 'all_history'}
              onClick={() => setScope('all_history')}
              data-testid="ask-scope-history"
              className={`mono text-[10px] uppercase tracking-[0.1em] px-2.5 py-1.5 rounded-[4px] transition-colors cursor-pointer ${
                scope === 'all_history'
                  ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border)]'
                  : 'text-[var(--muted)] border border-transparent'
              }`}
            >
              All History
            </button>
          </div>
          <div className="flex items-center gap-2.5 shrink-0">
            {entries.length > 0 && (
              <>
                <span className="mono text-[10px] text-[var(--muted)]">
                  {entries.length} {entries.length === 1 ? 'turn' : 'turns'}
                </span>
                <button
                  type="button"
                  disabled={clearingHistory}
                  onClick={() => void handleClearHistory()}
                  data-testid="ask-clear-history"
                  className="mono text-[10px] uppercase tracking-[0.08em] text-[var(--muted)] hover:text-[var(--warn)] inline-flex items-center gap-1 cursor-pointer disabled:opacity-45"
                >
                  <Trash2 className="w-3 h-3" />
                  <span>{clearingHistory ? 'Clearing' : 'Clear'}</span>
                </button>
              </>
            )}
            <span className="mono text-[10px] uppercase tracking-[0.1em] text-[var(--muted)]">
              ESC TO CLOSE
            </span>
          </div>
        </div>

        <div
          ref={scrollContainerRef}
          className="flex-1 overflow-y-auto px-6 py-5 space-y-5"
        >
          {error && (
            <div className="p-3.5 rounded-[6px] border border-[var(--warn-border)] bg-[var(--warn-soft)] text-[var(--warn)] text-[12.5px] mono">
              {error}
            </div>
          )}

          {!loadingHistory && entries.length === 0 && (
            <div className="p-4 rounded-[8px] border border-[var(--hairline)] bg-[var(--bg)] space-y-1.5">
              <div className="mono text-[10.5px] uppercase tracking-[0.1em] text-[var(--muted)]">
                Persistent Conversation
              </div>
              <p className="text-[13px] leading-[1.55] text-[var(--body)]">
                Ask about root causes, config tuning, code rewrites, or
                before-vs-after speedups. Your chat history is saved
                automatically for this scope.
              </p>
            </div>
          )}

          {entries.map((entry) => {
            const grStatus: GuardrailStatus =
              entry.response.guardrail?.status ??
              (entry.response.blocked_injections.length > 0
                ? 'sanitized'
                : 'passed');
            const isBlocked = grStatus === 'blocked';

            return (
              <div
                key={entry.id}
                className="space-y-3"
                data-testid="ask-ai-entry"
              >
                {/* User Message */}
                <div className="flex justify-end">
                  <div className="max-w-[88%] px-4 py-2.5 rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] text-[13.5px] leading-[1.55] text-[var(--ink)]">
                    {entry.question}
                  </div>
                </div>

                {/* Assistant Response */}
                <div className="rounded-[10px] border border-[var(--border)] bg-[var(--bg)] p-4 space-y-4">
                  {isBlocked && (
                    <div
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[5px] border border-[var(--warn-border)] bg-[var(--warn-soft)] text-[var(--warn)] mono text-[10px] uppercase tracking-[0.08em]"
                      data-testid="ask-guardrail-badge"
                    >
                      <ShieldAlert className="w-3 h-3 shrink-0" />
                      <span>Blocked by Safety Policy</span>
                    </div>
                  )}

                  {renderChatAnswer(entry.response.answer, entry.id)}

                  {entry.response.suggested_configs.length > 0 && (
                    <div className="space-y-2 pt-1 border-t border-[var(--hairline)]">
                      <div className="mono text-[10px] uppercase tracking-[0.12em] text-[var(--muted)]">
                        Recommended Spark 3.5 Configs
                      </div>
                      <div className="space-y-1.5">
                        {entry.response.suggested_configs.map((cfg) => (
                          <div
                            key={cfg.config_key}
                            className="flex items-center justify-between gap-2 px-3 py-2 rounded-[6px] border border-[var(--border)] bg-[var(--surface)]"
                          >
                            <code className="mono text-[11.5px] text-[var(--accent)] truncate">
                              {cfg.config_key} = {cfg.recommended_value}
                            </code>
                            <button
                              type="button"
                              onClick={() =>
                                void copyConfig(
                                  cfg.config_key,
                                  cfg.recommended_value
                                )
                              }
                              className="mono text-[10px] uppercase tracking-[0.08em] text-[var(--muted)] hover:text-[var(--ink)] inline-flex items-center gap-1 shrink-0 cursor-pointer"
                            >
                              {copiedKey === cfg.config_key ? (
                                <>
                                  <Check className="w-3 h-3 text-[var(--accent)]" />
                                  <span>Copied</span>
                                </>
                              ) : (
                                <>
                                  <Copy className="w-3 h-3" />
                                  <span>Copy</span>
                                </>
                              )}
                            </button>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {entry.response.citations.length > 0 && (
                    <div className="space-y-2 pt-1 border-t border-[var(--hairline)]">
                      <div className="mono text-[10px] uppercase tracking-[0.12em] text-[var(--muted)]">
                        Spark 3.5 Reference Docs
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {entry.response.citations.map(
                          (cite: CitationSpan, idx: number) => (
                            <span
                              key={`${cite.doc_file}-${cite.section_anchor}-${idx}`}
                              className="optz-tag"
                              title={cite.snippet}
                            >
                              {cite.doc_file}
                              {cite.section_anchor}
                            </span>
                          )
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        <form
          onSubmit={handleSubmit}
          className="p-4 border-t border-[var(--border)] bg-[var(--bg)] flex items-center gap-2.5"
        >
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={
              scope === 'current_run' && activeRunId
                ? `Ask about run ${activeRunId} (skew, spill, stages, optimization)...`
                : scope === 'current_job' && activeJobId
                  ? `Ask about ${activeJobTitle ?? activeJobId} (trends, configs, speedup)...`
                  : 'Ask about skew, spill, AQE, broadcast thresholds, or run history...'
            }
            aria-label="Ask AI question"
            data-testid="ask-ai-input"
            className="optz-input flex-1"
            minLength={3}
            maxLength={1000}
            required
          />
          <button
            type="submit"
            disabled={submitting || question.trim().length < 3}
            data-testid="ask-ai-submit"
            className="optz-cta shrink-0 h-[38px]"
          >
            <Send className="w-3.5 h-3.5" />
            <span>{submitting ? 'Thinking' : 'Ask'}</span>
          </button>
        </form>
      </aside>
    </div>
  );
}
