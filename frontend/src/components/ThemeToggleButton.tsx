'use client';

import { Moon, Sun } from 'lucide-react';
import type { ReactElement } from 'react';

import { useTheme } from '@/lib/theme';

/**
 * Monochrome button that toggles dark obsidian and warm ivory light color modes (shortcut L).
 */
export function ThemeToggleButton(): ReactElement {
  const { mode, toggleMode } = useTheme();

  return (
    <button
      type="button"
      onClick={toggleMode}
      title="Toggle Dark / Warm Ivory Light Mode (L)"
      aria-label="Toggle color mode"
      data-testid="theme-toggle"
      className="w-[34px] h-[34px] inline-flex items-center justify-center rounded-[6px] text-[var(--ink)] opacity-80 hover:opacity-100 hover:bg-[rgba(128,128,128,0.12)] transition-all cursor-pointer border border-transparent hover:border-[var(--border)]"
    >
      {mode === 'dark' ? (
        <Sun className="w-[15px] h-[15px]" strokeWidth={1.65} />
      ) : (
        <Moon className="w-[15px] h-[15px]" strokeWidth={1.65} />
      )}
    </button>
  );
}
