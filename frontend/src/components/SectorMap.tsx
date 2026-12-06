import type React from 'react';
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { getSectors, type CompanyResponse, type SectorGroup } from '../api';
import { squarify } from '../lib/treemap';
import { useCountUp } from '../lib/useCountUp';

/** Gap between tiles, in px. Each tile is inset by half of it on every side. */
const GAP = 4;
const MIN_MAP_HEIGHT = 300;
const MAX_MAP_HEIGHT = 460;
/** Width used before the container has been measured (and when it measures 0, e.g. in tests). */
const FALLBACK_WIDTH = 960;
const STAGGER_MS = 40;
const MAX_STAGGER_STEPS = 16;
const PANEL_ID = 'sector-map-panel';
const NUMBER_FORMAT = new Intl.NumberFormat();

/**
 * Vivid gradient pairs for tiles. Every stop is -600 or deeper so white text
 * clears WCAG AA (>= 4.5:1) on each tile, in both themes.
 */
const SECTOR_GRADIENTS = [
  'from-indigo-600 to-violet-700',
  'from-sky-700 to-blue-700',
  'from-emerald-700 to-teal-700',
  'from-fuchsia-600 to-pink-700',
  'from-amber-700 to-orange-700',
  'from-rose-600 to-red-700',
  'from-cyan-700 to-sky-800',
  'from-lime-700 to-green-700',
  'from-purple-600 to-indigo-700',
  'from-teal-700 to-cyan-800',
] as const;

/** Map height scales with width, clamped so tiles stay legible on phones and desktops. */
const mapHeightFor = (width: number): number =>
  Math.round(Math.min(MAX_MAP_HEIGHT, Math.max(MIN_MAP_HEIGHT, width * 0.45)));

const plural = (n: number): string => (n === 1 ? 'company' : 'companies');

/** Tile count that counts up from 0 when it first scrolls into view; the final text is unchanged. */
const TileCount: React.FC<{ count: number; compact: boolean }> = ({ count, compact }) => {
  const { ref, value } = useCountUp<HTMLSpanElement>(count, { duration: 1100, ignoreReducedMotion: true });
  const n = Math.round(value ?? count);
  return (
    <span ref={ref} className="num mt-auto text-xs font-medium text-white">
      {compact ? n : `${n} ${plural(count)}`}
    </span>
  );
};

type LoadState = 'loading' | 'ready' | 'error';

export interface SectorMapProps {
  /** Called with the company the user picked from a sector panel. */
  onSelectCompany: (company: CompanyResponse) => void;
}

/**
 * "Explore by sector": a squarified treemap of covered companies grouped by
 * industry. Tile area is proportional to company count. Selecting a tile opens
 * an inline panel listing that sector's companies.
 *
 * Hides itself entirely if the sectors request fails.
 */
export function SectorMap({ onSelectCompany }: SectorMapProps) {
  const [state, setState] = useState<LoadState>('loading');
  const [groups, setGroups] = useState<SectorGroup[]>([]);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [width, setWidth] = useState(FALLBACK_WIDTH);

  const containerRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const tileRefs = useRef(new Map<string, HTMLButtonElement>());

  // Fetch once on mount.
  useEffect(() => {
    let active = true;
    getSectors()
      .then((data) => {
        if (!active) return;
        setGroups(data);
        setState('ready');
      })
      .catch(() => {
        if (active) setState('error');
      });
    return () => {
      active = false;
    };
  }, []);

  // Track the map width so the treemap re-flows with the viewport.
  useLayoutEffect(() => {
    if (state !== 'ready') return;
    const el = containerRef.current;
    if (!el) return;
    const measure = () => {
      const measured = el.clientWidth;
      setWidth(measured > 0 ? measured : FALLBACK_WIDTH);
    };
    measure();
    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', measure);
      return () => window.removeEventListener('resize', measure);
    }
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [state]);

  const height = mapHeightFor(width);
  const rects = useMemo(
    () => squarify(groups.map((g) => g.count), width, height),
    [groups, width, height],
  );
  const totals = useMemo(
    () => ({
      companies: groups.reduce((sum, g) => sum + g.count, 0),
      sectors: groups.length,
    }),
    [groups],
  );
  const selected = useMemo(
    () => groups.find((g) => g.sic_group === selectedKey) ?? null,
    [groups, selectedKey],
  );

  // Move focus into the panel when it opens, so keyboard users land on its content.
  useEffect(() => {
    if (selectedKey !== null) panelRef.current?.focus();
  }, [selectedKey]);

  // Escape closes the panel and returns focus to the tile that opened it.
  useEffect(() => {
    if (selectedKey === null) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented) return;
      setSelectedKey(null);
      tileRefs.current.get(selectedKey)?.focus();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [selectedKey]);

  const [hoveredKey, setHoveredKey] = useState<string | null>(null);

  // Morph: the panel grows out of the tile that opened it (transform-origin points at that tile).
  useLayoutEffect(() => {
    const panel = panelRef.current;
    const tile = selectedKey !== null ? tileRefs.current.get(selectedKey) : undefined;
    if (!panel || !tile) return;
    const t = tile.getBoundingClientRect();
    const p = panel.getBoundingClientRect();
    panel.style.transformOrigin = `${Math.round(t.left + t.width / 2 - p.left)}px ${Math.round(t.top + t.height / 2 - p.top)}px`;
  }, [selectedKey]);

  const closePanel = () => {
    const key = selectedKey;
    setSelectedKey(null);
    if (key !== null) tileRefs.current.get(key)?.focus();
  };

  if (state === 'error') return null;
  if (state === 'ready' && groups.length === 0) return null;

  return (
    <section aria-labelledby="sector-map-heading" aria-busy={state === 'loading'} className="space-y-4">
      <header className="space-y-1">
        <h2 id="sector-map-heading" className="text-lg font-semibold tracking-tight text-zinc-900 text-balance">
          Explore by sector
        </h2>
        {state === 'ready' ? (
          <p className="sr-only">
            {NUMBER_FORMAT.format(totals.companies)} companies across {totals.sectors} sectors. Tile size
            shows company count; select a sector to browse it.
          </p>
        ) : (
          <p className="text-sm text-zinc-600">Grouping covered companies by industry…</p>
        )}
      </header>

      {state === 'loading' ? (
        <div role="status" aria-live="polite" className="h-[300px] md:h-[400px]">
          <span className="sr-only">Loading sectors…</span>
          <div aria-hidden="true" className="grid h-full grid-cols-4 grid-rows-3 gap-2">
            <div className="col-span-2 row-span-2 animate-pulse rounded-xl bg-zinc-200 motion-reduce:animate-none" />
            <div className="col-span-2 animate-pulse rounded-xl bg-zinc-200 motion-reduce:animate-none" />
            <div className="animate-pulse rounded-xl bg-zinc-200 motion-reduce:animate-none" />
            <div className="animate-pulse rounded-xl bg-zinc-200 motion-reduce:animate-none" />
            <div className="col-span-2 animate-pulse rounded-xl bg-zinc-200 motion-reduce:animate-none" />
            <div className="col-span-2 animate-pulse rounded-xl bg-zinc-200 motion-reduce:animate-none" />
          </div>
        </div>
      ) : (
        <div
          ref={containerRef}
          className="relative w-full"
          style={{ height }}
          data-testid="sector-map"
          onMouseLeave={() => setHoveredKey(null)}
        >
          {groups.map((group, i) => {
            const rect = rects[i];
            const key = group.sic_group;
            const isOpen = selectedKey === key;
            const w = Math.max(0, rect.w - GAP);
            const h = Math.max(0, rect.h - GAP);
            const showName = w >= 84 && h >= 56;
            const compactCount = w < 104;
            const showCount = w >= 40 && h >= 36;
            const label = `${group.sector}: ${group.count} ${plural(group.count)}`;
            const gradient = SECTOR_GRADIENTS[i % SECTOR_GRADIENTS.length];

            return (
              // Outer wrapper carries the entrance animation; the inner button owns hover and focus.
              // Keeping them apart stops the animation's fill-mode from pinning the hover transform.
              <div
                key={key}
                className={`absolute animate-scale-in transition-[opacity,filter] duration-300 motion-reduce:animate-none motion-reduce:transition-none ${
                  hoveredKey !== null && hoveredKey !== key ? 'opacity-50 saturate-50' : ''
                }`}
                style={{
                  left: rect.x + GAP / 2,
                  top: rect.y + GAP / 2,
                  width: w,
                  height: h,
                  animationDelay: `${Math.min(i, MAX_STAGGER_STEPS) * STAGGER_MS}ms`,
                }}
              >
                <div
                  className="h-full w-full animate-tile-drift"
                  style={{ animationDelay: `${(i % 9) * -0.9}s`, animationDuration: `${6 + (i % 5)}s` }}
                >
                <button
                  type="button"
                  onMouseEnter={() => setHoveredKey(key)}
                  onFocus={() => setHoveredKey(key)}
                  onBlur={() => setHoveredKey(null)}
                  id={`sector-tile-${key}`}
                  data-testid={`sector-tile-${key}`}
                  ref={(el) => {
                    if (el) tileRefs.current.set(key, el);
                    else tileRefs.current.delete(key);
                  }}
                  aria-label={label}
                  title={label}
                  aria-expanded={isOpen}
                  aria-controls={isOpen ? PANEL_ID : undefined}
                  onClick={() => setSelectedKey(isOpen ? null : key)}
                  className={[
                    'flex h-full w-full min-w-0 flex-col justify-between overflow-hidden rounded-xl',
                    'bg-gradient-to-br', gradient,
                    'p-3 text-left text-white shadow-card',
                    'group relative isolate transition-[transform,filter,box-shadow] duration-300 ease-smooth',
                    'hover:-translate-y-1 hover:scale-[1.03] hover:z-10 hover:brightness-110 hover:shadow-pop',
                    'active:translate-y-0',
                                        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 focus-visible:ring-offset-surface',
                    '[-webkit-tap-highlight-color:transparent]',
                    isOpen ? 'ring-2 ring-white/80' : '',
                  ].join(' ')}
                >
                  <span
                    aria-hidden="true"
                    className="pointer-events-none absolute inset-0 -z-10 -translate-x-full bg-gradient-to-r from-transparent via-white/25 to-transparent transition-transform duration-700 ease-out group-hover:translate-x-full"
                  />
                  {showName && (
                    <span className="line-clamp-3 break-words text-[13px] font-semibold leading-tight drop-shadow-sm">
                      {group.sector}
                    </span>
                  )}
                  {showCount && <TileCount count={group.count} compact={compactCount} />}
                </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {selected && (
        <div
          id={PANEL_ID}
          ref={panelRef}
          tabIndex={-1}
          role="region"
          aria-labelledby="sector-map-panel-title"
          data-testid="sector-panel"
          className="animate-panel-morph rounded-2xl border border-zinc-200 bg-surface p-4 shadow-card focus:outline-none"
        >
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <h3 id="sector-map-panel-title" className="text-base font-semibold text-zinc-900 text-balance">
                {selected.sector}
              </h3>
              <p className="text-sm text-zinc-600">
                {selected.count} {plural(selected.count)} ·{' '}
                {selected.sic_group === 'other'
                  ? 'Industries with fewer than 3 companies'
                  : `SIC major group ${selected.sic_group}`}
              </p>
            </div>
            <button
              type="button"
              onClick={closePanel}
              aria-label="Close sector panel"
              className="shrink-0 rounded-lg p-1.5 text-zinc-500 transition-colors duration-150 hover:bg-zinc-100 hover:text-zinc-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
            >
              <X aria-hidden="true" className="h-4 w-4" />
            </button>
          </div>

          <ul className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {selected.companies.map((company) => (
              <li key={company.ticker}>
                <button
                  type="button"
                  onClick={() => onSelectCompany(company)}
                  title={company.name}
                  className="flex w-full min-w-0 items-baseline gap-2 rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2 text-left transition-colors duration-150 hover:border-brand-400 hover:bg-zinc-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
                >
                  <span translate="no" className="num shrink-0 font-semibold text-zinc-900">
                    {company.ticker}
                  </span>
                  <span className="min-w-0 truncate text-sm text-zinc-600">{company.name}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

export default SectorMap;
