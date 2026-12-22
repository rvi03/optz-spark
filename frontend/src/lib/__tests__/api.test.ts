import { describe, expect, it, vi } from 'vitest';

import {
  ApiError,
  buildRunEventsUrlWithTicket,
  clearAskAIHistory,
  fetchAskAIHistory,
  fetchRunComparison,
  fetchRunsDashboard,
  fetchRunStagesPage,
  loginWithCredentials,
  logoutSession,
  postAskAI,
  triggerSparkRun,
} from '@/lib/api';

function mockFetchJson(
  payload: unknown,
  options: { ok?: boolean; status?: number } = {}
): ReturnType<typeof vi.fn> {
  const fn = vi.fn().mockResolvedValue({
    ok: options.ok ?? true,
    status: options.status ?? 200,
    json: vi.fn().mockResolvedValue(payload),
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

describe('api client', () => {
  it('sends Bearer authorization and JSON body on authenticated POSTs', async () => {
    const fetchMock = mockFetchJson({ run_id: 'run-123', status: 'QUEUED' });
    const res = await triggerSparkRun('jwt-token', {
      job_id: 'job-skew-issue',
      variant: 'baseline',
    });

    expect(res.run_id).toBe('run-123');
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/runs',
      expect.objectContaining({
        method: 'POST',
        headers: expect.objectContaining({
          Authorization: 'Bearer jwt-token',
          'Content-Type': 'application/json',
        }),
      })
    );
  });

  it('builds query strings for runs, comparison, stages, Ask AI history, and SSE ticket', async () => {
    const fetchMock = mockFetchJson({ runs: [] });

    await fetchRunsDashboard('tok', 10, {
      jobId: 'job-skew-issue',
      offset: 20,
    });
    expect(fetchMock.mock.calls[0]?.[0]).toBe(
      '/api/v1/runs?limit=10&job_id=job-skew-issue&offset=20'
    );

    await fetchRunComparison('tok', 'run-a', 'run-b');
    expect(fetchMock.mock.calls[1]?.[0]).toBe(
      '/api/v1/runs/run-a/comparison?compare_with=run-b'
    );

    await fetchRunStagesPage('tok', 'run-a', {
      page: 2,
      pageSize: 25,
      filter: 'skew',
      q: 'join',
      sort: 'skew_desc',
    });
    expect(fetchMock.mock.calls[2]?.[0]).toBe(
      '/api/v1/runs/run-a/stages?page=2&page_size=25&filter=skew&q=join&sort=skew_desc'
    );

    await fetchAskAIHistory('tok', {
      scope: 'current_run',
      runId: 'run-a',
      jobId: 'job-skew-issue',
      limit: 30,
    });
    expect(fetchMock.mock.calls[3]?.[0]).toBe(
      '/api/v1/ask-ai/history?scope=current_run&limit=30&run_id=run-a&job_id=job-skew-issue'
    );

    expect(buildRunEventsUrlWithTicket('run-a', 'tkt-999')).toBe(
      '/api/v1/runs/run-a/events?ticket=tkt-999'
    );
  });

  it('surfaces backend detail message inside ApiError on non-OK HTTP responses', async () => {
    mockFetchJson(
      { detail: 'Invalid username or password.' },
      { ok: false, status: 401 }
    );

    await expect(
      loginWithCredentials({ username: 'demo', password: 'bad' })
    ).rejects.toEqual(
      expect.objectContaining({
        name: 'ApiError',
        status: 401,
        message: 'Invalid username or password.',
      })
    );

    // Non-JSON error body falls back to generic status text.
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 503,
        json: vi.fn().mockRejectedValue(new Error('not json')),
      })
    );
    await expect(logoutSession('tok')).rejects.toBeInstanceOf(ApiError);
  });

  it('posts Ask AI questions and clears Ask AI history via POST', async () => {
    const fetchMock = mockFetchJson({ answer: 'Enable skewJoin.', cleared: 2 });
    await postAskAI('tok', { question: 'Why skew?', scope: 'all_history' });
    await clearAskAIHistory('tok', { scope: 'all_history' });

    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/v1/ask-ai');
    expect(fetchMock.mock.calls[1]?.[0]).toBe('/api/v1/ask-ai/history/clear');
  });
});
