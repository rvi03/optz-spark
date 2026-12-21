'use client';

import type { ReactElement } from 'react';

export type GlyphTone =
  'sage' | 'terracotta' | 'cobalt' | 'teal' | 'plum' | 'sand';

export interface ToneSwatch {
  primary: string;
  secondary: string;
  ink: string;
  edge: string;
  halo: string;
}

const DARK_SWATCHES: Record<GlyphTone, ToneSwatch> = {
  sage: {
    primary: '#4E8557',
    secondary: '#B6DCB8',
    ink: '#B6DCB8',
    edge: '#7FB386',
    halo: 'rgba(182, 220, 184, 0.14)',
  },
  terracotta: {
    primary: '#B06A49',
    secondary: '#E2B89B',
    ink: '#E2B89B',
    edge: '#D19977',
    halo: 'rgba(226, 184, 155, 0.14)',
  },
  cobalt: {
    primary: '#4B74A6',
    secondary: '#A5C2E3',
    ink: '#A5C2E3',
    edge: '#739BC9',
    halo: 'rgba(165, 194, 227, 0.14)',
  },
  teal: {
    primary: '#3B847C',
    secondary: '#9ED1CB',
    ink: '#9ED1CB',
    edge: '#68ABA3',
    halo: 'rgba(158, 209, 203, 0.14)',
  },
  plum: {
    primary: '#785896',
    secondary: '#C7B4DC',
    ink: '#C7B4DC',
    edge: '#9E82BA',
    halo: 'rgba(199, 180, 220, 0.14)',
  },
  sand: {
    primary: '#8F7B4A',
    secondary: '#D9C99E',
    ink: '#D9C99E',
    edge: '#B5A16F',
    halo: 'rgba(217, 201, 158, 0.14)',
  },
};

const LIGHT_SWATCHES: Record<GlyphTone, ToneSwatch> = {
  sage: {
    primary: '#2E7345',
    secondary: '#B6DCB8',
    ink: '#256F3E',
    edge: '#2E7345',
    halo: 'rgba(37, 111, 62, 0.10)',
  },
  terracotta: {
    primary: '#B4532A',
    secondary: '#E7C2AE',
    ink: '#9A431E',
    edge: '#B4532A',
    halo: 'rgba(180, 83, 42, 0.10)',
  },
  cobalt: {
    primary: '#365F8F',
    secondary: '#B2CBE6',
    ink: '#294D77',
    edge: '#365F8F',
    halo: 'rgba(54, 95, 143, 0.10)',
  },
  teal: {
    primary: '#256D65',
    secondary: '#A8D4CE',
    ink: '#1C5751',
    edge: '#256D65',
    halo: 'rgba(37, 109, 101, 0.10)',
  },
  plum: {
    primary: '#624580',
    secondary: '#CBB9DF',
    ink: '#4D3566',
    edge: '#624580',
    halo: 'rgba(98, 69, 128, 0.10)',
  },
  sand: {
    primary: '#7D6835',
    secondary: '#DACBA3',
    ink: '#635127',
    edge: '#7D6835',
    halo: 'rgba(125, 104, 53, 0.10)',
  },
};

/**
 * Resolve theme-matched color swatches for bespoke architecture glyphs and edges.
 */
export function getGlyphSwatches(dark: boolean): Record<GlyphTone, ToneSwatch> {
  return dark ? DARK_SWATCHES : LIGHT_SWATCHES;
}

export type ArchGlyphName =
  | 'console'
  | 'api'
  | 'valkey'
  | 'postgres'
  | 'spark'
  | 'scrubber'
  | 'parquet'
  | 'duckdb'
  | 'diagnostics'
  | 'router'
  | 'planner'
  | 'analysts'
  | 'patch'
  | 'critic'
  | 'rerun'
  | 'ontology'
  | 'memory'
  | 'rag'
  | 'evals'
  | 'docs'
  | 'chunker'
  | 'rrf'
  | 'shacl'
  | 'playbook'
  | 'golden'
  | 'stats'
  | 'guard';

interface ArchGlyphProps {
  name: ArchGlyphName;
  tone: GlyphTone;
  x: number;
  y: number;
  dark: boolean;
  scale?: number;
}

/**
 * Renders a crisp 64x64 illustrated vector architecture glyph tuned for dark and light modes.
 */
export function ArchGlyph({
  name,
  tone,
  x,
  y,
  dark,
  scale = 0.84,
}: ArchGlyphProps): ReactElement {
  const swatch = getGlyphSwatches(dark)[tone];
  const stroke = dark ? '#E2E2E2' : '#2E2A25';
  const coreBg = dark ? '#181818' : '#FDFBF7';

  const renderShape = (): ReactElement => {
    switch (name) {
      case 'console':
        return (
          <>
            <rect
              x="8"
              y="12"
              width="48"
              height="40"
              rx="8"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <path d="M 8 22 H 56" stroke={stroke} strokeWidth="1.5" />
            <rect
              x="8"
              y="12"
              width="48"
              height="10"
              rx="6"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.5"
            />
            <circle cx="15" cy="17" r="1.7" fill={coreBg} />
            <circle cx="21" cy="17" r="1.7" fill={swatch.secondary} />
            <rect
              x="14"
              y="28"
              width="14"
              height="18"
              rx="3"
              fill={swatch.secondary}
              stroke={stroke}
              strokeWidth="1.4"
            />
            <path
              d="M 33 31 H 49 M 33 37 H 46 M 33 43 H 42"
              stroke={swatch.ink}
              strokeWidth="2"
              strokeLinecap="round"
            />
          </>
        );

      case 'api':
        return (
          <>
            <rect
              x="11"
              y="11"
              width="42"
              height="42"
              rx="10"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <rect
              x="18"
              y="18"
              width="28"
              height="28"
              rx="6"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.5"
            />
            <path
              d="M 24 26 L 31 32 L 24 38 M 34 38 H 41"
              fill="none"
              stroke={swatch.ink}
              strokeWidth="2.3"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </>
        );

      case 'valkey':
        return (
          <>
            <rect
              x="10"
              y="14"
              width="44"
              height="36"
              rx="9"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <rect
              x="16"
              y="20"
              width="32"
              height="24"
              rx="5"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.4"
            />
            <polygon
              points="34,22 25,33 31,33 29,42 39,31 33,31"
              fill={swatch.secondary}
              stroke={stroke}
              strokeWidth="1.3"
              strokeLinejoin="round"
            />
          </>
        );

      case 'postgres':
        return (
          <>
            <path
              d="M 14 20 V 45 C 14 50, 22 53, 32 53 C 42 53, 50 50, 50 45 V 20 Z"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <ellipse
              cx="32"
              cy="20"
              rx="18"
              ry="6.5"
              fill={swatch.secondary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <path
              d="M 14 31 C 14 35, 22 38, 32 38 C 42 38, 50 35, 50 31 M 14 40 C 14 44, 22 47, 32 47 C 42 47, 50 44, 50 40"
              fill="none"
              stroke={coreBg}
              strokeWidth="1.7"
            />
          </>
        );

      case 'spark':
        return (
          <>
            <circle
              cx="32"
              cy="32"
              r="22"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <circle
              cx="32"
              cy="32"
              r="17"
              fill={swatch.primary}
              fillOpacity="0.28"
            />
            <polygon
              points="35,12 20,34 31,34 27,52 44,29 33,29"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
              strokeLinejoin="round"
            />
          </>
        );

      case 'scrubber':
        return (
          <>
            <path
              d="M 32 9 L 51 16 V 31 C 51 43, 42 50, 32 55 C 22 50, 13 43, 13 31 V 16 Z"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
              strokeLinejoin="round"
            />
            <path
              d="M 32 16 L 44 20.5 V 30.5 C 44 38.5, 38.5 44, 32 47.5 C 25.5 44, 20 38.5, 20 30.5 V 20.5 Z"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.4"
              strokeLinejoin="round"
            />
            <path
              d="M 26 32 L 30 36 L 39 27"
              fill="none"
              stroke={swatch.ink}
              strokeWidth="2.5"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </>
        );

      case 'parquet':
        return (
          <>
            <rect
              x="10"
              y="13"
              width="44"
              height="38"
              rx="7"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <rect
              x="15"
              y="19"
              width="9"
              height="26"
              rx="3"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.4"
            />
            <rect
              x="27.5"
              y="19"
              width="9"
              height="26"
              rx="3"
              fill={swatch.secondary}
              stroke={stroke}
              strokeWidth="1.4"
            />
            <rect
              x="40"
              y="19"
              width="9"
              height="26"
              rx="3"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.4"
            />
          </>
        );

      case 'duckdb':
        return (
          <>
            <circle
              cx="32"
              cy="32"
              r="22"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <circle
              cx="25"
              cy="32"
              r="8"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.5"
            />
            <rect
              x="37"
              y="27"
              width="12"
              height="10"
              rx="5"
              fill={swatch.secondary}
              stroke={stroke}
              strokeWidth="1.5"
            />
          </>
        );

      case 'diagnostics':
        return (
          <>
            <rect
              x="10"
              y="11"
              width="44"
              height="42"
              rx="8"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <path
              d="M 16 33 H 23 L 28 21 L 35 43 L 40 31 H 48"
              fill="none"
              stroke={swatch.ink}
              strokeWidth="2.4"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <circle
              cx="48"
              cy="31"
              r="3"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.3"
            />
          </>
        );

      case 'router':
        return (
          <>
            <circle
              cx="32"
              cy="32"
              r="21"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <path
              d="M 17 32 H 47 M 32 17 V 47"
              stroke={swatch.edge}
              strokeWidth="2"
              strokeLinecap="round"
            />
            <circle
              cx="32"
              cy="32"
              r="8"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.5"
            />
            <circle cx="32" cy="32" r="3" fill={swatch.secondary} />
          </>
        );

      case 'planner':
        return (
          <>
            <rect
              x="22"
              y="10"
              width="20"
              height="13"
              rx="4"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <rect
              x="9"
              y="39"
              width="19"
              height="14"
              rx="4"
              fill={swatch.secondary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <rect
              x="36"
              y="39"
              width="19"
              height="14"
              rx="4"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <path
              d="M 32 23 V 31 M 18.5 31 H 45.5 M 18.5 31 V 39 M 45.5 31 V 39"
              fill="none"
              stroke={stroke}
              strokeWidth="1.7"
              strokeLinecap="round"
            />
          </>
        );

      case 'analysts':
        return (
          <>
            <path
              d="M 32 18 L 16 43 H 48 Z"
              fill="none"
              stroke={stroke}
              strokeWidth="1.6"
              strokeLinejoin="round"
            />
            <circle
              cx="32"
              cy="17"
              r="7.5"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <circle
              cx="16"
              cy="44"
              r="7.5"
              fill={swatch.secondary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <circle
              cx="48"
              cy="44"
              r="7.5"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <circle
              cx="32"
              cy="34"
              r="4.5"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.5"
            />
          </>
        );

      case 'patch':
        return (
          <>
            <rect
              x="10"
              y="12"
              width="44"
              height="40"
              rx="8"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <rect
              x="16"
              y="18"
              width="32"
              height="28"
              rx="5"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.4"
            />
            <path
              d="M 22 26 H 38 M 22 32 H 42 M 22 38 H 34"
              stroke={swatch.ink}
              strokeWidth="2.1"
              strokeLinecap="round"
            />
          </>
        );

      case 'critic':
        return (
          <>
            <circle
              cx="32"
              cy="32"
              r="21"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <circle
              cx="32"
              cy="32"
              r="14"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.4"
            />
            <path
              d="M 24.5 32.5 L 29.5 37.5 L 40 26.5"
              fill="none"
              stroke={swatch.ink}
              strokeWidth="2.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </>
        );

      case 'rerun':
        return (
          <>
            <circle
              cx="32"
              cy="32"
              r="21"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <path
              d="M 19 25 C 22 15, 36 14, 43 21 M 45 39 C 42 49, 28 50, 21 43"
              fill="none"
              stroke={swatch.ink}
              strokeWidth="2.4"
              strokeLinecap="round"
            />
            <polygon
              points="41,14 47,22 37,23"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.4"
              strokeLinejoin="round"
            />
            <polygon
              points="23,50 17,42 27,41"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.4"
              strokeLinejoin="round"
            />
            <polygon
              points="29,26 38,32 29,38"
              fill={swatch.secondary}
              stroke={stroke}
              strokeWidth="1.3"
              strokeLinejoin="round"
            />
          </>
        );

      case 'ontology':
        return (
          <>
            <path
              d="M 18 20 L 46 18 L 45 45 L 18 44 Z M 18 20 L 45 45 M 46 18 L 18 44"
              fill="none"
              stroke={stroke}
              strokeWidth="1.5"
            />
            <circle
              cx="18"
              cy="20"
              r="6"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <circle
              cx="46"
              cy="18"
              r="6"
              fill={swatch.secondary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <circle
              cx="45"
              cy="45"
              r="6"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <circle
              cx="18"
              cy="44"
              r="6"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
          </>
        );

      case 'memory':
        return (
          <>
            <circle
              cx="32"
              cy="32"
              r="21"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <circle
              cx="32"
              cy="32"
              r="13.5"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.5"
            />
            <path
              d="M 32 22.5 V 32 L 39.5 36.5"
              fill="none"
              stroke={swatch.ink}
              strokeWidth="2.4"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </>
        );

      case 'rag':
        return (
          <>
            <polygon
              points="32,10 52,21 52,43 32,54 12,43 12,21"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
              strokeLinejoin="round"
            />
            <polygon
              points="32,18 45,25.5 45,39.5 32,47 19,39.5 19,25.5"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.5"
              strokeLinejoin="round"
            />
            <circle cx="32" cy="32.5" r="4.5" fill={swatch.secondary} />
          </>
        );

      case 'evals':
        return (
          <>
            <rect
              x="9"
              y="12"
              width="46"
              height="40"
              rx="8"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <path
              d="M 15 44 L 24 33 L 34 38 L 48 20 V 44 Z"
              fill={swatch.primary}
              fillOpacity="0.32"
            />
            <path
              d="M 15 44 L 24 33 L 34 38 L 48 20"
              fill="none"
              stroke={swatch.ink}
              strokeWidth="2.3"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <circle
              cx="24"
              cy="33"
              r="3"
              fill={swatch.secondary}
              stroke={stroke}
              strokeWidth="1.3"
            />
            <circle
              cx="48"
              cy="20"
              r="3.5"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.3"
            />
          </>
        );

      case 'docs':
        return (
          <>
            <rect
              x="13"
              y="10"
              width="38"
              height="44"
              rx="6"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <rect
              x="19"
              y="17"
              width="16"
              height="5"
              rx="2"
              fill={swatch.primary}
            />
            <path
              d="M 19 29 H 45 M 19 36 H 45 M 19 43 H 36"
              stroke={swatch.ink}
              strokeWidth="2"
              strokeLinecap="round"
            />
          </>
        );

      case 'chunker':
        return (
          <>
            <rect
              x="10"
              y="13"
              width="19"
              height="16"
              rx="4"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.5"
            />
            <rect
              x="35"
              y="13"
              width="19"
              height="16"
              rx="4"
              fill={swatch.secondary}
              stroke={stroke}
              strokeWidth="1.5"
            />
            <rect
              x="10"
              y="35"
              width="19"
              height="16"
              rx="4"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.5"
            />
            <rect
              x="35"
              y="35"
              width="19"
              height="16"
              rx="4"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.5"
            />
          </>
        );

      case 'rrf':
        return (
          <>
            <circle
              cx="17"
              cy="20"
              r="6"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.5"
            />
            <circle
              cx="17"
              cy="44"
              r="6"
              fill={swatch.secondary}
              stroke={stroke}
              strokeWidth="1.5"
            />
            <rect
              x="36"
              y="21"
              width="18"
              height="22"
              rx="6"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <path
              d="M 23 20 C 30 20, 30 32, 36 32 M 23 44 C 30 44, 30 32, 36 32"
              fill="none"
              stroke={swatch.ink}
              strokeWidth="2"
            />
            <circle cx="45" cy="32" r="4" fill={swatch.primary} />
          </>
        );

      case 'shacl':
        return (
          <>
            <polygon
              points="32,9 53,20 53,44 32,55 11,44 11,20"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
              strokeLinejoin="round"
            />
            <polygon
              points="32,16 46,23.5 46,40.5 32,48 18,40.5 18,23.5"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.4"
              strokeLinejoin="round"
            />
            <path
              d="M 25 32.5 L 30 37.5 L 40 26.5"
              fill="none"
              stroke={swatch.ink}
              strokeWidth="2.6"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </>
        );

      case 'playbook':
        return (
          <>
            <rect
              x="12"
              y="10"
              width="40"
              height="44"
              rx="7"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <rect
              x="18"
              y="15"
              width="28"
              height="34"
              rx="4"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.4"
            />
            <path
              d="M 23 24 L 26.5 27.5 L 32 21.5 M 35 24 H 41 M 23 34 H 41 M 23 41 H 37"
              fill="none"
              stroke={swatch.ink}
              strokeWidth="1.9"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </>
        );

      case 'golden':
        return (
          <>
            <circle
              cx="32"
              cy="32"
              r="21"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <polygon
              points="32,15 36.8,25.5 48,26.8 39.6,34.5 41.8,46 32,40.2 22.2,46 24.4,34.5 16,26.8 27.2,25.5"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.5"
              strokeLinejoin="round"
            />
          </>
        );

      case 'stats':
        return (
          <>
            <rect
              x="10"
              y="12"
              width="44"
              height="40"
              rx="8"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <rect
              x="17"
              y="32"
              width="7"
              height="14"
              rx="2"
              fill={swatch.secondary}
              stroke={stroke}
              strokeWidth="1.3"
            />
            <rect
              x="28.5"
              y="23"
              width="7"
              height="23"
              rx="2"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.3"
            />
            <rect
              x="40"
              y="18"
              width="7"
              height="28"
              rx="2"
              fill={swatch.ink}
              stroke={stroke}
              strokeWidth="1.3"
            />
          </>
        );

      case 'guard':
        return (
          <>
            <rect
              x="14"
              y="26"
              width="36"
              height="26"
              rx="7"
              fill={swatch.primary}
              stroke={stroke}
              strokeWidth="1.6"
            />
            <path
              d="M 22 26 V 20 C 22 13, 42 13, 42 20 V 26"
              fill="none"
              stroke={stroke}
              strokeWidth="2.4"
              strokeLinecap="round"
            />
            <rect
              x="20"
              y="32"
              width="24"
              height="14"
              rx="4"
              fill={coreBg}
              stroke={stroke}
              strokeWidth="1.4"
            />
            <circle cx="32" cy="39" r="3" fill={swatch.ink} />
          </>
        );
    }
  };

  return (
    <g
      transform={`translate(${x - 32 * scale}, ${y - 32 * scale}) scale(${scale})`}
    >
      {renderShape()}
    </g>
  );
}
