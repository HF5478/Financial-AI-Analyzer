import React, { useState } from 'react';

export interface CompanyLogoProps {
  ticker: string;
  name: string;
  /** Width and height in px. The image gets matching attributes so layout does not shift. */
  size?: number;
  className?: string;
  /**
   * Set when the company name is already shown next to the logo. The logo is then hidden from
   * assistive tech (`alt=""`, `aria-hidden`). Otherwise the image is announced as "<name> logo".
   */
  decorative?: boolean;
}

const LOGO_BASE_URL = 'https://financialmodelingprep.com/image-stock';

/**
 * Monogram gradients for logo fallbacks. The -600/-700 stops keep white initials at or above
 * 4.5:1 contrast. Spelled out in full so Tailwind's JIT can detect the classes.
 */
const MONOGRAM_GRADIENTS = [
  'from-indigo-600 to-violet-700',
  'from-sky-700 to-blue-700',
  'from-emerald-700 to-teal-700',
  'from-fuchsia-700 to-pink-700',
  'from-amber-700 to-orange-700',
  'from-rose-700 to-red-700',
  'from-cyan-700 to-sky-700',
  'from-lime-700 to-emerald-700',
] as const;

/**
 * Some logos are drawn in white for dark backgrounds and vanish on a white tile. Sample the
 * opaque pixels and report true when they are overwhelmingly light. Any failure (no canvas in
 * jsdom, tainted canvas) means "not light", which keeps the white tile.
 */
const isMostlyLight = (img: HTMLImageElement): boolean => {
  try {
    const canvas = document.createElement('canvas');
    const n = 32;
    canvas.width = n;
    canvas.height = n;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    if (!ctx) return false;
    ctx.drawImage(img, 0, 0, n, n);
    const { data } = ctx.getImageData(0, 0, n, n);
    let sum = 0;
    let count = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i + 3] < 128) continue;
      sum += (0.2126 * data[i] + 0.7152 * data[i + 1] + 0.0722 * data[i + 2]) / 255;
      count += 1;
    }
    return count > 12 && sum / count > 0.85;
  } catch {
    return false;
  }
};

/** Small deterministic string hash (djb2-style) so each ticker keeps the same gradient. */
const hashTicker = (s: string): number => {
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return h;
};

/**
 * Company logo in a white rounded tile. Logos are designed for light backgrounds, so the tile
 * stays white in both themes, except for logos drawn in white, which get a dark tile. While the image loads, or if it fails, a gradient monogram of the
 * ticker's first letters is shown instead.
 */
export const CompanyLogo: React.FC<CompanyLogoProps> = ({
  ticker,
  name,
  size = 40,
  className = '',
  decorative = false,
}) => {
  const symbol = ticker.trim().toUpperCase();
  const [outcome, setOutcome] = useState<{ symbol: string; ok: boolean; light?: boolean } | null>(null);
  const loaded = outcome !== null && outcome.symbol === symbol && outcome.ok;
  const lightLogo = loaded && outcome?.light === true;
  const failed = symbol === '' || (outcome !== null && outcome.symbol === symbol && !outcome.ok);

  const gradient = MONOGRAM_GRADIENTS[hashTicker(symbol) % MONOGRAM_GRADIENTS.length];
  const initials = symbol.replace(/[^A-Z]/g, '').slice(0, 2) || symbol.slice(0, 2);
  const monogramFontSize = Math.max(10, Math.round(size * 0.34));

  return (
    <span
      aria-hidden={decorative ? 'true' : undefined}
      className={`relative inline-flex shrink-0 rounded-xl ${className}`}
      style={{ width: size, height: size }}
    >
      <span
        aria-hidden="true"
        className={`absolute inset-0 flex items-center justify-center rounded-xl bg-gradient-to-br ${gradient} select-none font-bold tracking-tight text-white transition-opacity duration-200 motion-reduce:transition-none ${
          loaded ? 'opacity-0' : 'opacity-100'
        }`}
        style={{ fontSize: monogramFontSize }}
      >
        {initials}
      </span>
      {!failed && (
        <span
          className={`absolute inset-0 rounded-xl ${
            lightLogo ? 'bg-[#1f2937] ring-white/10' : 'bg-white ring-black/5'
          } shadow-sm ring-1 ring-inset transition-opacity duration-200 motion-reduce:transition-none ${
            loaded ? 'opacity-100' : 'opacity-0'
          }`}
        >
          <img
            src={`${LOGO_BASE_URL}/${encodeURIComponent(symbol)}.png`}
            alt={decorative ? '' : `${name} logo`}
            width={size}
            height={size}
            loading="lazy"
            decoding="async"
            referrerPolicy="no-referrer"
            crossOrigin="anonymous"
            onLoad={(e) => setOutcome({ symbol, ok: true, light: isMostlyLight(e.currentTarget) })}
            onError={() => setOutcome({ symbol, ok: false })}
            className="h-full w-full rounded-xl object-contain p-[10%]"
          />
        </span>
      )}
    </span>
  );
};

export default CompanyLogo;
