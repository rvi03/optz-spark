import type { Metadata } from 'next';
import { IBM_Plex_Mono, Inter } from 'next/font/google';
import type { ReactElement, ReactNode } from 'react';

import { AuthProvider } from '@/lib/auth';
import { QueryProvider } from '@/lib/query-provider';
import { ThemeProvider } from '@/lib/theme';

import './globals.css';

const inter = Inter({
  subsets: ['latin'],
  weight: ['300', '400', '500', '600'],
  variable: '--font-inter',
  display: 'swap',
});

const ibmPlexMono = IBM_Plex_Mono({
  subsets: ['latin'],
  weight: ['400', '500', '600'],
  variable: '--font-ibm-plex-mono',
  display: 'swap',
});

export const metadata: Metadata = {
  title: 'Optz-Spark — Autonomous Spark 3.5 Telemetry & Optimization',
  description:
    'Agentic Apache Spark 3.5 telemetry diagnostics, SHACL-validated config patching, bi-temporal memory, and component-level evaluation platform.',
};

/**
 * Root HTML shell loading Inter and IBM Plex Mono typography plus core providers.
 */
export default function RootLayout({
  children,
}: {
  children: ReactNode;
}): ReactElement {
  return (
    <html
      lang="en"
      data-color-mode="dark"
      className={`${inter.variable} ${ibmPlexMono.variable}`}
      suppressHydrationWarning
    >
      <body>
        <ThemeProvider>
          <QueryProvider>
            <AuthProvider>{children}</AuthProvider>
          </QueryProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
