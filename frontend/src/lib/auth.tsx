'use client';

import { UserManager, WebStorageStateStore } from 'oidc-client-ts';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

import {
  ApiError,
  fetchCurrentUser,
  loginWithCredentials,
  logoutSession,
} from './api';
import type { UserPrincipal } from './types';

const TOKEN_STORAGE_KEY = 'optz_spark_access_token';
const USER_STORAGE_KEY = 'optz_spark_user_principal';

const AUTH_MODE = (
  process.env.NEXT_PUBLIC_AUTH_MODE ?? 'local_dev'
).toLowerCase();

function createOidcManager(): UserManager | null {
  if (typeof window === 'undefined' || AUTH_MODE !== 'cognito_oidc') {
    return null;
  }
  const authority = process.env.NEXT_PUBLIC_OIDC_AUTHORITY ?? '';
  const clientId = process.env.NEXT_PUBLIC_OIDC_CLIENT_ID ?? '';
  const redirectUri =
    process.env.NEXT_PUBLIC_OIDC_REDIRECT_URI ??
    `${window.location.origin}/login/`;
  if (!authority || !clientId) {
    return null;
  }
  return new UserManager({
    authority,
    client_id: clientId,
    redirect_uri: redirectUri,
    response_type: 'code',
    scope: process.env.NEXT_PUBLIC_OIDC_SCOPE ?? 'openid profile email',
    userStore: new WebStorageStateStore({ store: window.localStorage }),
  });
}

interface AuthContextValue {
  token: string | null;
  user: UserPrincipal | null;
  loading: boolean;
  authMode: string;
  login: (username: string, password: string) => Promise<void>;
  loginWithOidc: () => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

/**
 * Provides JWT and optional Cognito OIDC authentication state without MFA.
 */
export function AuthProvider({ children }: { children: ReactNode }): ReactNode {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<UserPrincipal | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const clearSession = useCallback((): void => {
    setToken(null);
    setUser(null);
    if (typeof window !== 'undefined') {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
      window.localStorage.removeItem(USER_STORAGE_KEY);
    }
  }, []);

  useEffect(() => {
    let active = true;

    const hydrate = async (): Promise<void> => {
      try {
        const oidc = createOidcManager();
        if (oidc && window.location.search.includes('code=')) {
          const oidcUser = await oidc.signinRedirectCallback();
          const accessToken = oidcUser.access_token;
          const principal = await fetchCurrentUser(accessToken);
          if (!active) {
            return;
          }
          window.localStorage.setItem(TOKEN_STORAGE_KEY, accessToken);
          window.localStorage.setItem(
            USER_STORAGE_KEY,
            JSON.stringify(principal)
          );
          setToken(accessToken);
          setUser(principal);
          window.history.replaceState({}, '', '/');
          return;
        }

        const storedToken = window.localStorage.getItem(TOKEN_STORAGE_KEY);
        if (!storedToken) {
          return;
        }

        // Hydrate cached principal immediately so navigation never blocks on /auth/me.
        const rawUser = window.localStorage.getItem(USER_STORAGE_KEY);
        if (rawUser) {
          try {
            const cachedPrincipal = JSON.parse(rawUser) as UserPrincipal;
            if (
              cachedPrincipal &&
              typeof cachedPrincipal.username === 'string'
            ) {
              setToken(storedToken);
              setUser(cachedPrincipal);
              setLoading(false);
            }
          } catch {
            // Fall through to live /auth/me verification when cached JSON is malformed.
          }
        }

        const principal = await fetchCurrentUser(storedToken);
        if (!active) {
          return;
        }
        setToken(storedToken);
        setUser(principal);
        window.localStorage.setItem(
          USER_STORAGE_KEY,
          JSON.stringify(principal)
        );
      } catch (err: unknown) {
        if (err instanceof ApiError && err.status === 401) {
          clearSession();
        } else if (!active) {
          return;
        } else {
          clearSession();
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    };

    void hydrate();
    return () => {
      active = false;
    };
  }, [clearSession]);

  const login = useCallback(
    async (username: string, password: string): Promise<void> => {
      const resp = await loginWithCredentials({ username, password });
      const principal: UserPrincipal = {
        sub: `local:${resp.username}`,
        username: resp.username,
        tenant_id: resp.tenant_id,
        auth_mode: resp.auth_mode,
      };
      window.localStorage.setItem(TOKEN_STORAGE_KEY, resp.access_token);
      window.localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(principal));
      setToken(resp.access_token);
      setUser(principal);
    },
    []
  );

  const loginWithOidc = useCallback(async (): Promise<void> => {
    const oidc = createOidcManager();
    if (!oidc) {
      throw new Error('Cognito OIDC authority is not configured.');
    }
    await oidc.signinRedirect();
  }, []);

  const logout = useCallback((): void => {
    const activeToken =
      token ??
      (typeof window !== 'undefined'
        ? window.localStorage.getItem(TOKEN_STORAGE_KEY)
        : null);
    if (activeToken) {
      void logoutSession(activeToken).catch(() => {
        // Proceed with client-side session cleanup even if backend is offline.
      });
    }
    clearSession();
    const oidc = createOidcManager();
    if (oidc) {
      void oidc.removeUser();
    }
  }, [clearSession, token]);

  const value = useMemo<AuthContextValue>(
    () => ({
      token,
      user,
      loading,
      authMode: AUTH_MODE,
      login,
      loginWithOidc,
      logout,
    }),
    [token, user, loading, login, loginWithOidc, logout]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

/**
 * Access the authenticated user session and login/logout handlers.
 */
export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within AuthProvider.');
  }
  return ctx;
}
