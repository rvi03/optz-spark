'use client';

import type { ReactElement } from 'react';

interface GlobalErrorProps {
  error: Error & { digest?: string };
  reset: () => void;
}

/**
 * Root-level Next.js error boundary catching failures in the root layout.
 */
export default function GlobalError({
  error,
  reset,
}: GlobalErrorProps): ReactElement {
  return (
    <html lang="en" data-color-mode="dark">
      <body
        style={{
          backgroundColor: '#0A0A0A',
          color: '#F5F5F5',
          fontFamily: 'system-ui, -apple-system, sans-serif',
          margin: 0,
          minHeight: '100vh',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: '24px',
        }}
      >
        <div
          style={{
            maxWidth: '460px',
            width: '100%',
            padding: '28px',
            borderRadius: '8px',
            border: '1px solid rgba(255, 255, 255, 0.14)',
            backgroundColor: '#121212',
          }}
        >
          <h1
            style={{
              fontSize: '20px',
              fontWeight: 500,
              margin: '0 0 12px 0',
            }}
          >
            Optz-Spark encountered an unexpected error
          </h1>
          <p
            style={{
              fontSize: '13.5px',
              lineHeight: 1.6,
              color: '#A3A3A3',
              margin: '0 0 18px 0',
            }}
          >
            Please reload the application. If the issue persists, check the API
            readiness probe.
          </p>
          {error.digest && (
            <p
              style={{
                fontSize: '11px',
                color: '#737373',
                fontFamily: 'monospace',
                margin: '0 0 18px 0',
              }}
            >
              REF {error.digest}
            </p>
          )}
          <button
            type="button"
            onClick={reset}
            style={{
              backgroundColor: '#4ADE80',
              color: '#0A0A0A',
              border: 'none',
              borderRadius: '6px',
              padding: '9px 16px',
              fontSize: '12px',
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            Reload Application
          </button>
        </div>
      </body>
    </html>
  );
}
