'use client';

import { useEffect, type ReactElement } from 'react';

interface ErrorBoundaryProps {
  error: Error & { digest?: string };
  reset: () => void;
}

/**
 * Route-level Next.js error boundary preventing uncaught React exceptions from crashing the shell.
 */
export default function RouteErrorBoundary({
  error,
  reset,
}: ErrorBoundaryProps): ReactElement {
  useEffect(() => {
    console.error('Route rendering error:', error.message);
    const isChunkError =
      error.name === 'ChunkLoadError' ||
      /loading chunk|chunkloaderror|failed to fetch dynamically imported module/i.test(
        error.message
      );
    if (isChunkError && typeof window !== 'undefined') {
      const key = 'optz_chunk_reload_ts';
      const last = Number(window.sessionStorage.getItem(key) ?? '0');
      if (Date.now() - last > 10_000) {
        window.sessionStorage.setItem(key, String(Date.now()));
        window.location.reload();
      }
    }
  }, [error]);

  return (
    <div className="min-h-screen flex items-center justify-center bg-[var(--bg)] text-[var(--ink)] p-6">
      <div className="optz-surface-elevated max-w-[460px] w-full p-7 space-y-4">
        <div className="optz-eyebrow">
          <span className="optz-eyebrow-sq warn" />
          <span>Application Error</span>
        </div>
        <h1 className="text-[22px] font-normal tracking-[-0.02em]">
          Something went wrong while rendering this view.
        </h1>
        <p className="text-[13.5px] leading-[1.6] text-[var(--body)]">
          The workspace caught an unexpected client error. Retry rendering or
          return to the dashboard.
        </p>
        {error.digest && (
          <p className="mono text-[11px] text-[var(--muted)]">
            REF {error.digest}
          </p>
        )}
        <div className="flex items-center gap-3 pt-2">
          <button type="button" onClick={reset} className="optz-cta">
            Retry View
          </button>
        </div>
      </div>
    </div>
  );
}
