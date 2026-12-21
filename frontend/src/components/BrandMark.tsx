import type { ReactElement } from 'react';

interface BrandMarkProps {
  /** Pixel size of the squircle icon. */
  size?: number;
  /** Whether to render the OPTZ-SPARK monospace wordmark beside the icon. */
  showWordmark?: boolean;
}

/**
 * Renders the 3-step layered translucent squircle mark and OPTZ-SPARK wordmark.
 */
export function BrandMark({
  size = 30,
  showWordmark = true,
}: BrandMarkProps): ReactElement {
  return (
    <span className="inline-flex items-center gap-3 select-none">
      <svg
        width={size}
        height={size}
        viewBox="0 0 36 36"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="shrink-0 block"
        aria-hidden="true"
      >
        <rect
          x="0.75"
          y="0.75"
          width="34.5"
          height="34.5"
          rx="9.5"
          fill="var(--icon-bg)"
          stroke="var(--icon-stroke)"
          strokeWidth="1.2"
        />
        <rect
          x="6.8"
          y="17.4"
          width="10.2"
          height="10.2"
          rx="2.7"
          fill="var(--icon-tile)"
          fillOpacity="0.32"
        />
        <rect
          x="12.3"
          y="13.0"
          width="11.2"
          height="11.2"
          rx="2.9"
          fill="var(--icon-tile)"
          fillOpacity="0.64"
        />
        <rect
          x="18.0"
          y="8.2"
          width="11.8"
          height="11.8"
          rx="3.1"
          fill="var(--icon-tile)"
        />
      </svg>
      {showWordmark && (
        <span className="mono text-[12.2px] font-medium uppercase tracking-[0.28em] text-[var(--ink)]">
          OPTZ-SPARK
        </span>
      )}
    </span>
  );
}
