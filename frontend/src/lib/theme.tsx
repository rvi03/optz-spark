'use client';

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

export type ColorMode = 'dark' | 'light';

interface ThemeContextValue {
  mode: ColorMode;
  toggleMode: () => void;
  setMode: (next: ColorMode) => void;
}

const STORAGE_KEY = 'optz_spark_color_mode';

const ThemeContext = createContext<ThemeContextValue | null>(null);

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  const tag = target.tagName;
  return (
    tag === 'INPUT' ||
    tag === 'TEXTAREA' ||
    tag === 'SELECT' ||
    target.isContentEditable
  );
}

/**
 * Manages dark obsidian (#0A0A0A) and warm ivory (#F8F3EB) light modes with L shortcut.
 */
export function ThemeProvider({
  children,
}: {
  children: ReactNode;
}): ReactNode {
  const [mode, setModeState] = useState<ColorMode>('dark');

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const queryTheme = params.get('theme');
    if (queryTheme === 'light' || queryTheme === 'dark') {
      setModeState(queryTheme);
      document.documentElement.setAttribute('data-color-mode', queryTheme);
      window.localStorage.setItem(STORAGE_KEY, queryTheme);
      return;
    }
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored === 'light' || stored === 'dark') {
      setModeState(stored);
      document.documentElement.setAttribute('data-color-mode', stored);
    } else {
      document.documentElement.setAttribute('data-color-mode', 'dark');
    }
  }, []);

  const setMode = useCallback((next: ColorMode): void => {
    setModeState(next);
    document.documentElement.setAttribute('data-color-mode', next);
    window.localStorage.setItem(STORAGE_KEY, next);
  }, []);

  const toggleMode = useCallback((): void => {
    setModeState((prev) => {
      const next: ColorMode = prev === 'light' ? 'dark' : 'light';
      document.documentElement.setAttribute('data-color-mode', next);
      window.localStorage.setItem(STORAGE_KEY, next);
      return next;
    });
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent): void => {
      if (
        event.metaKey ||
        event.ctrlKey ||
        event.altKey ||
        isEditableElement(event.target)
      ) {
        return;
      }
      if (event.key === 'l' || event.key === 'L') {
        toggleMode();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [toggleMode]);

  const value = useMemo<ThemeContextValue>(
    () => ({ mode, toggleMode, setMode }),
    [mode, toggleMode, setMode]
  );

  return (
    <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
  );
}

/**
 * Access the active color mode and toggle handler.
 */
export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error('useTheme must be used within ThemeProvider.');
  }
  return ctx;
}
