import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/lib/auth', () => ({
  useAuth: () => ({
    token: 'jwt-test-token',
    user: {
      sub: 'local:demo',
      username: 'demo',
      tenant_id: 'tenant-demo',
      auth_mode: 'local_dev',
    },
    loading: false,
    authMode: 'local_dev',
    login: vi.fn(),
    loginWithOidc: vi.fn(),
    logout: vi.fn(),
  }),
}));

import { AskAIDrawer } from '@/components/AskAIDrawer';

describe('AskAIDrawer', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it('renders nothing when closed', () => {
    const { container } = render(
      <AskAIDrawer open={false} onClose={vi.fn()} activeRunId="run-1" />
    );
    expect(container.firstChild).toBeNull();
  });

  it('loads history, submits a question, displays citations/configs, and clears history', async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (url.startsWith('/api/v1/ask-ai/history?')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve({ scope: 'current_run', items: [] }),
        });
      }
      if (url === '/api/v1/ask-ai') {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () =>
            Promise.resolve({
              answer:
                'Enable `spark.sql.adaptive.skewJoin.enabled` to split skewed partitions.',
              scope: 'current_run',
              citations: [
                {
                  doc_file: 'docs/sql-performance-tuning.md',
                  section_anchor: '#optimizing-skew-join',
                  section_breadcrumb: 'Skew Join',
                  spark_version: '3.5',
                  config_keys: ['spark.sql.adaptive.skewJoin.enabled'],
                  snippet: 'AQE optimizes skew joins dynamically.',
                  score: 0.95,
                },
              ],
              suggested_configs: [
                {
                  config_key: 'spark.sql.adaptive.skewJoin.enabled',
                  current_value: 'false',
                  recommended_value: 'true',
                  scope: 'RUNTIME',
                  rationale: 'Enable AQE skew join splitting.',
                  doc_anchor:
                    'docs/sql-performance-tuning.md#optimizing-skew-join',
                },
              ],
              blocked_injections: [],
              cost_usd: 0.0,
              llm_mode: 'mock',
            }),
        });
      }
      if (url === '/api/v1/ask-ai/history/clear') {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve({ cleared: 1 }),
        });
      }
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve({}),
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    const onClose = vi.fn();
    render(
      <AskAIDrawer
        open
        onClose={onClose}
        activeRunId="run-skew-1"
        activeJobId="job-skew-issue"
        activeJobTitle="Data Skew Join"
      />
    );

    expect(screen.getByTestId('ask-ai-drawer')).toBeInTheDocument();
    expect(screen.getByTestId('ask-scope-run')).toHaveAttribute(
      'aria-selected',
      'true'
    );

    const input = screen.getByTestId('ask-ai-input');
    await user.type(input, 'Why did stage 2 skew?');
    await user.click(screen.getByTestId('ask-ai-submit'));

    await waitFor(() =>
      expect(screen.getByTestId('ask-ai-entry')).toBeInTheDocument()
    );
    expect(
      screen.getByText('spark.sql.adaptive.skewJoin.enabled = true')
    ).toBeInTheDocument();
    expect(
      screen.getByText('docs/sql-performance-tuning.md#optimizing-skew-join')
    ).toBeInTheDocument();

    // Clear persisted history
    await user.click(screen.getByTestId('ask-clear-history'));
    await waitFor(() =>
      expect(screen.queryByTestId('ask-ai-entry')).not.toBeInTheDocument()
    );

    // Escape closes drawer
    await user.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('displays guardrail safety badge when response is blocked', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () =>
        Promise.resolve({
          scope: 'all_history',
          items: [
            {
              message_id: 'msg-blocked',
              scope: 'all_history',
              question: 'DROP TABLE tasks',
              created_at: '2026-12-22T12:00:00Z',
              response: {
                answer: 'Mutating SQL commands are blocked.',
                scope: 'all_history',
                citations: [],
                suggested_configs: [],
                blocked_injections: ['sql_mutation'],
                cost_usd: 0.0,
                llm_mode: 'guardrail_blocked',
                guardrail: {
                  status: 'blocked',
                  category: 'mutation_attempt',
                  layer: 'input_shield',
                  reason: 'Read-only policy.',
                  details: [],
                },
              },
            },
          ],
        }),
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<AskAIDrawer open onClose={vi.fn()} activeRunId={null} />);

    await waitFor(() =>
      expect(screen.getByTestId('ask-guardrail-badge')).toHaveTextContent(
        'Blocked by Safety Policy'
      )
    );
  });
});
