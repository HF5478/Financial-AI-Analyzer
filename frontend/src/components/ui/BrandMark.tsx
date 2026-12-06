import React, { useId } from 'react';

export interface BrandMarkProps {
  /** Rendered width and height in px. The viewBox is square, so the mark scales without distortion. */
  size?: number;
  className?: string;
}

/**
 * App brand mark: three ascending candlestick bars with an AI sparkle above the tallest one, on an
 * indigo → violet → fuchsia tile (the same stops as the `brand-gradient` token).
 *
 * Decorative only (`aria-hidden`). Place it inside a control that already has an accessible name.
 * The white artwork and the translucent gloss read on both light and dark headers.
 */
export const BrandMark: React.FC<BrandMarkProps> = ({ size = 40, className = '' }) => {
  // useId returns strings like ":r0:", which are awkward inside url(#…). Strip them to be safe.
  const uid = useId().replace(/[^a-zA-Z0-9_-]/g, '');
  const tileId = `${uid}-tile`;
  const glossId = `${uid}-gloss`;
  const glowId = `${uid}-glow`;

  return (
    <svg
      aria-hidden="true"
      focusable="false"
      width={size}
      height={size}
      viewBox="0 0 40 40"
      className={`shrink-0 rounded-[28%] shadow-glow-sm ring-1 ring-inset ring-white/20 ${className}`}
    >
      <defs>
        <linearGradient id={tileId} x1="0" y1="0" x2="40" y2="40" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#4f46e5" />
          <stop offset="0.55" stopColor="#7c3aed" />
          <stop offset="1" stopColor="#c026d3" />
        </linearGradient>
        <linearGradient id={glossId} x1="0" y1="0" x2="0" y2="23" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#fff" stopOpacity="0.42" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
        <filter id={glowId} x="-100%" y="-100%" width="300%" height="300%">
          <feGaussianBlur stdDeviation="1.6" />
        </filter>
      </defs>

      {/* Tile */}
      <rect width="40" height="40" rx="11" fill={`url(#${tileId})`} />
      {/* Inner highlight: a curved gloss across the top third */}
      <path d="M0 11 Q0 0 11 0 H29 Q40 0 40 11 V15 Q20 23 0 15 Z" fill={`url(#${glossId})`} />
      {/* Hairline inner edge for definition on dark backgrounds */}
      <rect x="0.5" y="0.5" width="39" height="39" rx="10.5" fill="none" stroke="#fff" strokeOpacity="0.22" />

      {/* Candlesticks: rising left to right */}
      <path
        d="M11.5 20V32M20 15V29M28.5 10V26"
        stroke="#fff"
        strokeOpacity="0.6"
        strokeWidth="1.6"
        strokeLinecap="round"
        fill="none"
      />
      <rect x="9" y="23" width="5" height="6" rx="1.2" fill="#fff" fillOpacity="0.72" />
      <rect x="17.5" y="18" width="5" height="8" rx="1.2" fill="#fff" fillOpacity="0.88" />
      <rect x="26" y="13" width="5" height="10" rx="1.2" fill="#fff" />

      {/* AI sparkle (4-point star with concave sides), with a soft glow underneath */}
      <path
        d="M33.5 4.1 Q33.5 8.5 37.9 8.5 Q33.5 8.5 33.5 12.9 Q33.5 8.5 29.1 8.5 Q33.5 8.5 33.5 4.1 Z"
        fill="#fff"
        fillOpacity="0.9"
        filter={`url(#${glowId})`}
      />
      <path
        d="M33.5 4.1 Q33.5 8.5 37.9 8.5 Q33.5 8.5 33.5 12.9 Q33.5 8.5 29.1 8.5 Q33.5 8.5 33.5 4.1 Z"
        fill="#fff"
      />
    </svg>
  );
};

export default BrandMark;
