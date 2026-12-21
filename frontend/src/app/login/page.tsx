'use client';

import { Lock } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useEffect, useState, type FormEvent, type ReactElement } from 'react';

import { BrandMark } from '@/components/BrandMark';
import { IsometricStackCanvas } from '@/components/IsometricStackCanvas';
import { ThemeToggleButton } from '@/components/ThemeToggleButton';
import { useAuth } from '@/lib/auth';

/**
 * Username and password login screen (no MFA) with optional Cognito OIDC redirect.
 */
export default function LoginPage(): ReactElement {
  const { token, loading, authMode, login, loginWithOidc } = useAuth();
  const router = useRouter();
  const isLocalDev = authMode === 'local_dev';
  const [username, setUsername] = useState<string>(isLocalDev ? 'demo' : '');
  const [password, setPassword] = useState<string>(
    isLocalDev ? 'optz-demo-pass' : ''
  );
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!loading && token) {
      router.replace('/');
    }
  }, [loading, token, router]);

  const handleSubmit = async (
    event: FormEvent<HTMLFormElement>
  ): Promise<void> => {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(username.trim(), password);
      router.replace('/');
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : 'Invalid username or password.'
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleOidc = async (): Promise<void> => {
    setError(null);
    try {
      await loginWithOidc();
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : 'Unable to start Cognito login.'
      );
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-[var(--bg)] text-[var(--ink)]">
      <header className="w-full py-5">
        <div className="optz-container flex items-center justify-between">
          <BrandMark size={30} />
          <div className="flex items-center gap-3">
            <span className="mono text-[10.5px] uppercase tracking-[0.12em] text-[var(--muted)] hidden sm:inline">
              L Dark / Light Mode
            </span>
            <ThemeToggleButton />
          </div>
        </div>
      </header>

      <main className="flex-1 optz-container grid grid-cols-1 lg:grid-cols-12 gap-8 items-center py-6">
        <section className="lg:col-span-5 max-w-[440px] w-full mx-auto lg:mx-0">
          <div className="optz-surface-elevated p-7 sm:p-8 space-y-6">
            <div className="space-y-2.5">
              <div className="optz-eyebrow">
                <span className="optz-eyebrow-sq" />
                <span>Apache Spark 3.5 Optimization Platform</span>
              </div>
              <h1 className="text-[28px] font-normal leading-[1.1] tracking-[-0.028em] text-[var(--ink)]">
                Sign in to Optz-Spark
              </h1>
              <p className="text-[13.5px] text-[var(--body)] leading-[1.55]">
                Run curated Spark 3.5 workloads, inspect deterministic DuckDB
                telemetry, and verify SHACL-gated configuration patches.
              </p>
            </div>

            {error && (
              <div
                role="alert"
                className="px-3.5 py-2.5 rounded-[6px] border border-[var(--warn-border)] bg-[var(--warn-soft)] text-[var(--warn)] mono text-[11.5px]"
              >
                {error}
              </div>
            )}

            {authMode === 'cognito_oidc' ? (
              <div className="space-y-4">
                <button
                  type="button"
                  onClick={() => void handleOidc()}
                  className="optz-cta w-full h-[40px]"
                >
                  <span className="optz-cta-sq" />
                  <span>Continue with Amazon Cognito</span>
                </button>
                <p className="mono text-[10.5px] uppercase tracking-[0.08em] text-[var(--muted)] text-center">
                  Username + Password &middot; No MFA Required
                </p>
              </div>
            ) : (
              <form
                onSubmit={(e) => void handleSubmit(e)}
                className="space-y-4"
              >
                <div className="space-y-1.5">
                  <label
                    htmlFor="login-username"
                    className="block mono text-[10.5px] uppercase tracking-[0.12em] text-[var(--muted)]"
                  >
                    Username
                  </label>
                  <input
                    id="login-username"
                    type="text"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    autoComplete="username"
                    required
                    data-testid="login-username"
                    className="optz-input mono"
                  />
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor="login-password"
                    className="block mono text-[10.5px] uppercase tracking-[0.12em] text-[var(--muted)]"
                  >
                    Password
                  </label>
                  <input
                    id="login-password"
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="current-password"
                    required
                    data-testid="login-password"
                    className="optz-input mono"
                  />
                </div>

                <button
                  type="submit"
                  disabled={submitting}
                  data-testid="login-submit"
                  className="optz-cta w-full h-[40px] mt-2"
                >
                  <span className="optz-cta-sq" />
                  <span>{submitting ? 'Signing In...' : 'Sign In'}</span>
                </button>
              </form>
            )}

            <div className="pt-4 border-t border-[var(--hairline)] flex items-center justify-between gap-2 mono text-[10px] uppercase tracking-[0.1em] text-[var(--muted)]">
              <span className="inline-flex items-center gap-1.5">
                <Lock className="w-3 h-3 text-[var(--accent)]" />
                <span>JWT Bearer &middot; No MFA</span>
              </span>
              <span>Local Dev: demo / optz-demo-pass</span>
            </div>
          </div>
        </section>

        <section className="hidden lg:block lg:col-span-7 h-[520px] relative rounded-[8px] border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
          <div className="absolute top-5 left-6 z-10 pointer-events-none">
            <div className="optz-eyebrow mb-1.5">
              <span className="optz-eyebrow-sq" />
              <span>Autonomous Compute Telemetry</span>
            </div>
            <p className="text-[19px] font-normal tracking-[-0.02em] text-[var(--ink)] max-w-[30ch]">
              From skewed Spark runs to verified speedup.
            </p>
          </div>
          <IsometricStackCanvas />
        </section>
      </main>
    </div>
  );
}
