'use client';

import type { ReactElement } from 'react';

import { AppShell } from '@/components/AppShell';
import { OptzArchitectureViz } from '@/components/architecture/OptzArchitectureViz';

/**
 * Full-viewport non-scrollable Architecture page displaying the icon-first blueprints.
 */
export default function ArchitecturePage(): ReactElement {
  return (
    <AppShell pageLabel="Architecture" fitViewport>
      <div className="flex-1 min-h-0 w-full px-3.5 xl:px-5 2xl:px-7 py-3 flex flex-col xl:overflow-hidden">
        <OptzArchitectureViz />
      </div>
    </AppShell>
  );
}
