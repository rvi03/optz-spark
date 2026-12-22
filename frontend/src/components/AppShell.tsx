'use client';

import {
  Boxes,
  Command,
  Layers,
  LayoutDashboard,
  LogOut,
  Menu,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  ShieldCheck,
  Sparkles,
  X,
  type LucideIcon,
} from 'lucide-react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactElement,
  type ReactNode,
} from 'react';

import { useAuth } from '@/lib/auth';
import type { AskScope } from '@/lib/types';

import { AskAIDrawer } from './AskAIDrawer';
import { BrandMark } from './BrandMark';
import { ThemeToggleButton } from './ThemeToggleButton';

export interface AskAIOpenTarget {
  scope?: AskScope;
  runId?: string | null;
  jobId?: string | null;
  jobTitle?: string | null;
}

interface AskAIContextValue {
  openAskAI: (target?: AskAIOpenTarget) => void;
}

const AskAIContext = createContext<AskAIContextValue>({
  openAskAI: () => undefined,
});

/**
 * Hook for opening the contextual Ask AI drawer scoped to any Job or Run.
 */
export function useAskAI(): AskAIContextValue {
  return useContext(AskAIContext);
}

interface AskAITriggerButtonProps {
  scope: AskScope;
  runId?: string | null;
  jobId?: string | null;
  jobTitle?: string | null;
  label?: string;
  compact?: boolean;
  variant?: 'ghost' | 'accent';
  testId?: string;
}

/**
 * Reusable contextual Ask AI launcher for Job rows, Job headers, Run rows, and Run headers.
 */
export function AskAITriggerButton({
  scope,
  runId = null,
  jobId = null,
  jobTitle = null,
  label = 'Ask AI',
  compact = false,
  variant = 'ghost',
  testId,
}: AskAITriggerButtonProps): ReactElement {
  const { openAskAI } = useAskAI();

  const className =
    variant === 'accent'
      ? `mono text-[10px] uppercase tracking-[0.08em] ${
          compact ? 'px-2 py-1' : 'px-2.5 py-1.5 h-[30px]'
        } rounded-[5px] border border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)] hover:opacity-90 inline-flex items-center gap-1 cursor-pointer`
      : `optz-btn-ghost ${compact ? '!h-[26px] !px-2 !text-[10px]' : '!h-[30px] !px-2.5'}`;

  return (
    <button
      type="button"
      data-testid={testId}
      onClick={(e) => {
        e.stopPropagation();
        openAskAI({ scope, runId, jobId, jobTitle });
      }}
      className={className}
    >
      <Sparkles className="w-3 h-3 shrink-0" />
      <span>{label}</span>
    </button>
  );
}

interface AppShellProps {
  children: ReactNode;
  activeRunId?: string | null;
  activeJobId?: string | null;
  activeJobTitle?: string | null;
  pageLabel?: string;
  pageDetail?: string | null;
  fitViewport?: boolean;
}

interface SidebarNavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  match: (normalizedPath: string) => boolean;
}

const WORKSPACE_NAV: readonly SidebarNavItem[] = [
  {
    href: '/',
    label: 'Home',
    icon: LayoutDashboard,
    match: (path) => path === '/',
  },
  {
    href: '/jobs',
    label: 'Jobs',
    icon: Layers,
    match: (path) => path.startsWith('/jobs') || path.startsWith('/run'),
  },
];

const PLATFORM_NAV: readonly SidebarNavItem[] = [
  {
    href: '/architecture',
    label: 'Architecture',
    icon: Network,
    match: (path) => path.startsWith('/architecture'),
  },
  {
    href: '/components',
    label: 'Components',
    icon: Boxes,
    match: (path) => path.startsWith('/components'),
  },
  {
    href: '/evals',
    label: 'Evals',
    icon: ShieldCheck,
    match: (path) => path.startsWith('/evals'),
  },
];

function resolveBreadcrumb(
  normalizedPath: string,
  activeRunId: string | null,
  pageLabel?: string,
  pageDetail?: string | null
): { section: string; detail: string | null } {
  if (pageLabel) {
    return { section: pageLabel, detail: pageDetail ?? activeRunId };
  }
  if (normalizedPath === '/') {
    return { section: 'Home', detail: null };
  }
  if (normalizedPath.startsWith('/jobs')) {
    return { section: 'Jobs', detail: pageDetail ?? null };
  }
  if (normalizedPath.startsWith('/run')) {
    return {
      section: 'Jobs',
      detail: pageDetail ?? activeRunId ?? 'Run Inspection',
    };
  }
  if (normalizedPath.startsWith('/architecture')) {
    return { section: 'Architecture', detail: null };
  }
  if (normalizedPath.startsWith('/components')) {
    return { section: 'Components', detail: null };
  }
  if (normalizedPath.startsWith('/evals')) {
    return { section: 'Evals', detail: null };
  }
  return { section: 'Workspace', detail: null };
}

/**
 * Minimal authenticated SaaS layout shell with left sidebar navigation, slim header, and Cmd+K Ask AI.
 */
export function AppShell({
  children,
  activeRunId = null,
  activeJobId = null,
  activeJobTitle = null,
  pageLabel,
  pageDetail = null,
  fitViewport = false,
}: AppShellProps): ReactElement {
  const { user, token, loading, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [askOpen, setAskOpen] = useState<boolean>(false);
  const [askTarget, setAskTarget] = useState<AskAIOpenTarget | null>(null);
  const [mobileNavOpen, setMobileNavOpen] = useState<boolean>(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(false);

  useEffect(() => {
    try {
      if (window.localStorage.getItem('optz_sidebar_collapsed') === '1') {
        setSidebarCollapsed(true);
      }
    } catch {
      // Ignore storage read errors.
    }
  }, []);

  const toggleSidebarCollapsed = useCallback((): void => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem('optz_sidebar_collapsed', next ? '1' : '0');
      } catch {
        // Ignore storage write errors.
      }
      return next;
    });
  }, []);

  const openAskAI = useCallback((target?: AskAIOpenTarget): void => {
    setAskTarget(target ?? null);
    setAskOpen(true);
  }, []);

  const askContextValue = useMemo<AskAIContextValue>(
    () => ({ openAskAI }),
    [openAskAI]
  );

  useEffect(() => {
    if (!loading && !token) {
      router.replace('/login');
    }
  }, [loading, token, router]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent): void => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setAskTarget(null);
        setAskOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  useEffect(() => {
    setMobileNavOpen(false);
  }, [pathname]);

  if (loading || !token) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[var(--bg)]">
        <div className="flex flex-col items-center gap-4">
          <BrandMark size={34} />
          <p className="mono text-[11px] uppercase tracking-[0.14em] text-[var(--muted)]">
            Verifying Session...
          </p>
        </div>
      </div>
    );
  }

  const normalizedPath = pathname?.replace(/\/$/, '') || '/';
  const breadcrumb = resolveBreadcrumb(
    normalizedPath,
    activeRunId,
    pageLabel,
    pageDetail
  );

  const drawerRunId =
    askTarget && 'runId' in askTarget ? (askTarget.runId ?? null) : activeRunId;
  const drawerJobId =
    askTarget && 'jobId' in askTarget ? (askTarget.jobId ?? null) : activeJobId;
  const drawerJobTitle =
    askTarget && 'jobTitle' in askTarget
      ? (askTarget.jobTitle ?? null)
      : activeJobTitle;
  const drawerInitialScope = askTarget?.scope ?? null;

  const handleLogout = (): void => {
    logout();
    router.replace('/login');
  };

  const renderNavGroup = (
    title: string,
    items: readonly SidebarNavItem[],
    collapsed = false
  ): ReactElement => (
    <div className="space-y-1">
      {!collapsed && (
        <div className="px-2.5 pb-1 mono text-[9.5px] uppercase tracking-[0.14em] text-[var(--subtle)]">
          {title}
        </div>
      )}
      {items.map((item) => {
        const Icon = item.icon;
        const isActive = item.match(normalizedPath);
        return (
          <Link
            key={item.href}
            href={item.href}
            title={collapsed ? item.label : undefined}
            data-testid={`nav-${item.label.toLowerCase()}`}
            className={`group relative flex items-center ${
              collapsed
                ? 'justify-center px-0 py-2'
                : 'gap-2.5 px-2.5 py-1.5 2xl:py-2'
            } rounded-[6px] text-[13px] 2xl:text-[13.5px] transition-colors ${
              isActive
                ? 'bg-[var(--accent-soft)] text-[var(--ink)] font-medium'
                : 'text-[var(--body)] hover:text-[var(--ink)] hover:bg-[rgba(128,128,128,0.08)]'
            }`}
          >
            {isActive && (
              <span
                className="absolute left-0 top-1.5 bottom-1.5 w-[2.5px] rounded-r bg-[var(--accent)]"
                aria-hidden="true"
              />
            )}
            <Icon
              className={`w-[16px] h-[16px] shrink-0 ${
                isActive
                  ? 'text-[var(--accent)]'
                  : 'text-[var(--muted)] group-hover:text-[var(--ink)]'
              }`}
              strokeWidth={1.7}
            />
            {!collapsed && <span className="truncate">{item.label}</span>}
          </Link>
        );
      })}
    </div>
  );

  const buildSidebarContent = (collapsed: boolean): ReactElement => (
    <div className="flex flex-col h-full bg-[var(--sidebar-bg)]">
      {/* Brand Header */}
      <div
        className={`h-[50px] 2xl:h-[56px] ${
          collapsed ? 'px-2 justify-center' : 'px-3.5 justify-between'
        } border-b border-[var(--border)] flex items-center gap-2 shrink-0`}
      >
        {!collapsed && (
          <Link href="/" aria-label="Optz-Spark Home" className="min-w-0">
            <BrandMark size={22} />
          </Link>
        )}
        <button
          type="button"
          onClick={toggleSidebarCollapsed}
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          data-testid="toggle-sidebar-btn"
          className="hidden lg:inline-flex w-7 h-7 items-center justify-center rounded-[5px] text-[var(--muted)] hover:text-[var(--ink)] hover:bg-[var(--surface-2)] transition-colors cursor-pointer shrink-0"
        >
          {collapsed ? (
            <PanelLeftOpen className="w-4 h-4" strokeWidth={1.65} />
          ) : (
            <PanelLeftClose className="w-4 h-4" strokeWidth={1.65} />
          )}
        </button>
      </div>

      {/* Primary & Platform Navigation */}
      <nav
        className={`flex-1 overflow-y-auto ${
          collapsed ? 'px-2 py-3 space-y-4' : 'px-2.5 py-3.5 space-y-5'
        }`}
        aria-label="Sidebar Navigation"
      >
        {renderNavGroup('Workspace', WORKSPACE_NAV, collapsed)}
        {renderNavGroup('Platform', PLATFORM_NAV, collapsed)}
      </nav>

      {/* Account Footer */}
      {user && (
        <div className="border-t border-[var(--border)] p-2.5 shrink-0">
          {collapsed ? (
            <div className="flex flex-col items-center gap-2">
              <div
                title={`${user.username} (${user.tenant_id})`}
                className="w-7 h-7 rounded-[5px] bg-[var(--accent-soft)] border border-[var(--accent-border)] text-[var(--accent)] mono text-[11px] font-medium flex items-center justify-center uppercase"
              >
                {user.username.slice(0, 2)}
              </div>
              <button
                type="button"
                onClick={handleLogout}
                title="Sign out"
                aria-label="Sign out"
                data-testid="logout-btn"
                className="w-7 h-7 inline-flex items-center justify-center rounded-[5px] text-[var(--muted)] hover:text-[var(--ink)] hover:bg-[var(--surface-2)] transition-colors cursor-pointer"
              >
                <LogOut className="w-3.5 h-3.5" strokeWidth={1.65} />
              </button>
            </div>
          ) : (
            <div className="flex items-center justify-between gap-2 px-2 py-1.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)]">
              <div className="flex items-center gap-2 min-w-0">
                <div className="w-7 h-7 rounded-[5px] bg-[var(--accent-soft)] border border-[var(--accent-border)] text-[var(--accent)] mono text-[11px] font-medium flex items-center justify-center uppercase shrink-0">
                  {user.username.slice(0, 2)}
                </div>
                <div className="min-w-0">
                  <div className="text-[12px] font-medium text-[var(--ink)] truncate">
                    {user.username}
                  </div>
                  <div className="mono text-[9px] uppercase tracking-[0.08em] text-[var(--muted)] truncate">
                    {user.tenant_id}
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={handleLogout}
                title="Sign out"
                aria-label="Sign out"
                data-testid="logout-btn"
                className="w-7 h-7 inline-flex items-center justify-center rounded-[5px] text-[var(--muted)] hover:text-[var(--ink)] hover:bg-[var(--surface-2)] transition-colors cursor-pointer shrink-0"
              >
                <LogOut className="w-3.5 h-3.5" strokeWidth={1.65} />
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );

  return (
    <AskAIContext.Provider value={askContextValue}>
      <div
        className={`${
          fitViewport
            ? 'min-h-screen xl:h-screen xl:overflow-hidden'
            : 'min-h-screen'
        } flex bg-[var(--bg)] text-[var(--ink)]`}
      >
        {/* Desktop Fixed Left Sidebar (Sleek & Collapsible for Laptops) */}
        <aside
          className={`hidden lg:block shrink-0 border-r border-[var(--border)] sticky top-0 h-screen transition-[width] duration-200 ${
            sidebarCollapsed
              ? 'w-[58px]'
              : 'w-[196px] xl:w-[212px] 2xl:w-[232px]'
          }`}
          data-testid="left-sidebar"
        >
          {buildSidebarContent(sidebarCollapsed)}
        </aside>

        {/* Mobile Drawer Sidebar */}
        {mobileNavOpen && (
          <div
            className="fixed inset-0 z-50 lg:hidden flex"
            role="dialog"
            aria-modal="true"
            aria-label="Navigation menu"
          >
            <div className="relative w-[240px] max-w-[82vw] h-full border-r border-[var(--border)]">
              <button
                type="button"
                onClick={() => setMobileNavOpen(false)}
                aria-label="Close navigation menu"
                className="absolute top-3 right-3 z-10 w-8 h-8 inline-flex items-center justify-center rounded-[6px] text-[var(--muted)] hover:text-[var(--ink)] hover:bg-[var(--surface-2)] cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
              {buildSidebarContent(false)}
            </div>
            <button
              type="button"
              aria-label="Close menu backdrop"
              onClick={() => setMobileNavOpen(false)}
              className="flex-1 bg-[var(--overlay)]"
            />
          </div>
        )}

        {/* Main Content Column */}
        <div className="flex-1 min-w-0 min-h-0 flex flex-col">
          {/* Slim Contextual Top Bar */}
          <header className="sticky top-0 z-40 h-[50px] 2xl:h-[56px] border-b border-[var(--border)] bg-[var(--bg)]">
            <div className="h-full px-4 xl:px-6 flex items-center justify-between gap-3">
              <div className="flex items-center gap-3 min-w-0">
                <button
                  type="button"
                  onClick={() => setMobileNavOpen(true)}
                  aria-label="Open navigation menu"
                  className="lg:hidden w-8 h-8 inline-flex items-center justify-center rounded-[6px] border border-[var(--border)] text-[var(--ink)] cursor-pointer"
                >
                  <Menu className="w-4 h-4" />
                </button>

                <div className="flex items-center gap-2 min-w-0 mono text-[11px] uppercase tracking-[0.11em]">
                  <span className="text-[var(--ink)] font-medium truncate">
                    {breadcrumb.section}
                  </span>
                  {breadcrumb.detail && (
                    <>
                      <span className="text-[var(--subtle)]">/</span>
                      <span className="text-[var(--muted)] truncate">
                        {breadcrumb.detail}
                      </span>
                    </>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() => openAskAI()}
                  data-testid="open-ask-ai"
                  className="optz-cta"
                >
                  <span className="optz-cta-sq" />
                  <span>Ask AI</span>
                  <span className="hidden sm:inline-flex items-center gap-0.5 opacity-70 text-[10px] pl-1 border-l border-current/25">
                    <Command className="w-2.5 h-2.5" />K
                  </span>
                </button>

                <ThemeToggleButton />
              </div>
            </div>
          </header>

          <main
            className={
              fitViewport
                ? 'flex-1 min-h-0 xl:overflow-hidden flex flex-col'
                : 'flex-1 py-4 xl:py-5 2xl:py-6 pb-8'
            }
          >
            {children}
          </main>
        </div>

        <AskAIDrawer
          open={askOpen}
          onClose={() => setAskOpen(false)}
          activeRunId={drawerRunId}
          activeJobId={drawerJobId}
          activeJobTitle={drawerJobTitle}
          initialScope={drawerInitialScope}
        />
      </div>
    </AskAIContext.Provider>
  );
}
