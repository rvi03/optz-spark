import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactElement } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { AuthProvider, useAuth } from '@/lib/auth';

function AuthProbe(): ReactElement {
  const { user, token, loading, login, logout } = useAuth();
  return (
    <div>
      <span data-testid="loading">{String(loading)}</span>
      <span data-testid="user">{user ? user.username : 'anonymous'}</span>
      <span data-testid="token">{token ?? 'none'}</span>
      <button
        type="button"
        onClick={() => void login('demo', 'optz-demo-pass')}
      >
        Sign In
      </button>
      <button type="button" onClick={logout}>
        Sign Out
      </button>
    </div>
  );
}

describe('AuthProvider and useAuth', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it('throws when useAuth is called outside AuthProvider', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
    expect(() => render(<AuthProbe />)).toThrow(
      'useAuth must be used within AuthProvider.'
    );
    spy.mockRestore();
  });

  it('logs in, persists session to localStorage, and revokes on logout', async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (url === '/api/v1/auth/login') {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () =>
            Promise.resolve({
              access_token: 'jwt-abc-123',
              token_type: 'bearer',
              username: 'demo',
              tenant_id: 'tenant-demo',
              auth_mode: 'local_dev',
            }),
        });
      }
      if (url === '/api/v1/auth/logout') {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve({ revoked: true, detail: 'ok' }),
        });
      }
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve({}),
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>
    );

    await waitFor(() =>
      expect(screen.getByTestId('loading')).toHaveTextContent('false')
    );
    expect(screen.getByTestId('user')).toHaveTextContent('anonymous');

    await user.click(screen.getByRole('button', { name: 'Sign In' }));
    await waitFor(() =>
      expect(screen.getByTestId('user')).toHaveTextContent('demo')
    );
    expect(screen.getByTestId('token')).toHaveTextContent('jwt-abc-123');
    expect(window.localStorage.getItem('optz_spark_access_token')).toBe(
      'jwt-abc-123'
    );

    await user.click(screen.getByRole('button', { name: 'Sign Out' }));
    await waitFor(() =>
      expect(screen.getByTestId('user')).toHaveTextContent('anonymous')
    );
    expect(window.localStorage.getItem('optz_spark_access_token')).toBeNull();
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/auth/logout',
      expect.objectContaining({ method: 'POST' })
    );
  });

  it('clears stale session when /api/v1/auth/me returns 401 on hydration', async () => {
    window.localStorage.setItem('optz_spark_access_token', 'stale-jwt');
    window.localStorage.setItem(
      'optz_spark_user_principal',
      JSON.stringify({
        sub: 'local:demo',
        username: 'demo',
        tenant_id: 'tenant-demo',
        auth_mode: 'local_dev',
      })
    );
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        json: () => Promise.resolve({ detail: 'Token revoked' }),
      })
    );

    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>
    );

    await waitFor(() =>
      expect(screen.getByTestId('user')).toHaveTextContent('anonymous')
    );
    expect(window.localStorage.getItem('optz_spark_access_token')).toBeNull();
  });
});
