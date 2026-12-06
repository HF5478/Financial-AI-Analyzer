import { useEffect, useId, useMemo, useRef, useState } from 'react';
import type {
  ChangeEvent,
  KeyboardEvent as ReactKeyboardEvent,
  MouseEvent as ReactMouseEvent,
  UIEvent as ReactUIEvent,
} from 'react';
import { createPortal } from 'react-dom';
import { Search as SearchIcon, X } from 'lucide-react';
import { getSectors, type CompanyResponse, type SectorGroup } from '../api';
import { CompanyLogo } from './ui/CompanyLogo';

/** Rows rendered per chunk. Keeps the DOM small for the ~400-company coverage list. */
const CHUNK_SIZE = 60;
/** Distance from the bottom of the list (px) at which the next chunk loads while scrolling. */
const LOAD_MORE_THRESHOLD = 240;
const DIALOG_MS = 150;
const SKELETON_ROWS = 8;
const ROW_SELECTOR = '[data-company-row]';
const FOCUSABLE_SELECTOR = 'button:not([disabled]), input:not([disabled])';
const NUMBER_FORMAT = new Intl.NumberFormat();

const plural = (n: number): string => (n === 1 ? 'company' : 'companies');

/* ------------------------------------------------------------------------- */
/* Module-level cache: the coverage list is fetched once and reused.          */
/* ------------------------------------------------------------------------- */

let cachedCompanies: CompanyResponse[] | null = null;
let inFlight: Promise<CompanyResponse[]> | null = null;

/** Flattens sector groups into one list, de-duplicated by ticker and sorted by ticker. */
export function flattenCoverage(groups: SectorGroup[]): CompanyResponse[] {
  const byTicker = new Map<string, CompanyResponse>();
  for (const group of groups) {
    for (const company of group.companies) {
      if (!byTicker.has(company.ticker)) byTicker.set(company.ticker, company);
    }
  }
  return [...byTicker.values()].sort((a, b) => (a.ticker < b.ticker ? -1 : a.ticker > b.ticker ? 1 : 0));
}

/** The full coverage list if it has already been loaded, otherwise null. */
export function getCachedCompanies(): CompanyResponse[] | null {
  return cachedCompanies;
}

/**
 * Loads the full coverage list (all ~405 companies) from GET /api/sectors. Concurrent callers share
 * one request, and a successful result is cached. A failure is not cached, so a later call retries.
 */
export function loadAllCompanies(): Promise<CompanyResponse[]> {
  if (cachedCompanies) return Promise.resolve(cachedCompanies);
  if (!inFlight) {
    inFlight = getSectors()
      .then((groups) => {
        cachedCompanies = flattenCoverage(groups);
        return cachedCompanies;
      })
      .finally(() => {
        inFlight = null;
      });
  }
  return inFlight;
}

/** Test helper: forgets the cached list so each test starts from a cold cache. */
export function __resetCompanyListCacheForTests(): void {
  cachedCompanies = null;
  inFlight = null;
}

/* ------------------------------------------------------------------------- */
/* Component                                                                 */
/* ------------------------------------------------------------------------- */

export interface CompanyListModalProps {
  open: boolean;
  onClose: () => void;
  /** Called with the picked company. The modal closes right after. */
  onSelectCompany: (company: CompanyResponse) => void;
}

/**
 * Modal dialog listing every covered company. It is searchable by ticker or name, chunked so the
 * list stays light, and keyboard-operable. Focus is trapped while open and returned to the element
 * that had focus before opening. Rendered through a portal into document.body.
 */
export function CompanyListModal({ open, onClose, onSelectCompany }: CompanyListModalProps) {
  const titleId = useId();
  const inputId = useId();
  const listId = useId();

  const [companies, setCompanies] = useState<CompanyResponse[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(CHUNK_SIZE);

  const dialogRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const pressedOnBackdrop = useRef(false);

  // Load on open. Cached data is applied synchronously, so reopening is instant.
  useEffect(() => {
    if (!open) return;
    const cached = getCachedCompanies();
    setFailed(false);
    if (cached) {
      setCompanies(cached);
      return;
    }
    let active = true;
    loadAllCompanies()
      .then((list) => {
        if (active) setCompanies(list);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [open, attempt]);

  // Lock body scroll, start from a fresh search, focus the input, and restore everything on close.
  useEffect(() => {
    if (!open) return;
    const returnFocusTo = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    setQuery('');
    setLimit(CHUNK_SIZE);
    inputRef.current?.focus();
    return () => {
      document.body.style.overflow = previousOverflow;
      if (returnFocusTo?.isConnected) returnFocusTo.focus();
    };
  }, [open]);

  // Escape closes. Tab and Shift+Tab wrap inside the dialog.
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== 'Tab') return;
      const dialog = dialogRef.current;
      if (!dialog) return;
      const focusables = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR));
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (!first || !last) {
        event.preventDefault();
        return;
      }
      const active = document.activeElement;
      const outside = !dialog.contains(active);
      if (event.shiftKey) {
        if (active === first || outside) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || outside) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  const normalized = query.trim().toLowerCase();
  const filtered = useMemo(() => {
    if (!companies) return [];
    if (!normalized) return companies;
    return companies.filter(
      (c) => c.ticker.toLowerCase().includes(normalized) || c.name.toLowerCase().includes(normalized),
    );
  }, [companies, normalized]);

  if (!open) return null;

  const total = companies?.length ?? 0;
  const visible = filtered.slice(0, limit);
  const remaining = filtered.length - visible.length;

  let countLabel = 'Loading companies…';
  if (companies) {
    countLabel = normalized
      ? `Showing ${NUMBER_FORMAT.format(filtered.length)} of ${NUMBER_FORMAT.format(total)}`
      : `${NUMBER_FORMAT.format(total)} covered ${plural(total)}`;
  } else if (failed) {
    countLabel = 'Could not load companies';
  }

  const getRows = (): HTMLElement[] =>
    Array.from(listRef.current?.querySelectorAll<HTMLElement>(ROW_SELECTOR) ?? []);

  const showMore = () => setLimit((n) => n + CHUNK_SIZE);

  const handleScroll = (event: ReactUIEvent<HTMLDivElement>) => {
    if (remaining <= 0) return;
    const el = event.currentTarget;
    if (el.scrollTop + el.clientHeight >= el.scrollHeight - LOAD_MORE_THRESHOLD) showMore();
  };

  const handleInputKeyDown = (event: ReactKeyboardEvent<HTMLInputElement>) => {
    if (event.key !== 'ArrowDown') return;
    const first = getRows()[0];
    if (first) {
      event.preventDefault();
      first.focus();
    }
  };

  const handleListKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
    const rows = getRows();
    const index = rows.indexOf(document.activeElement as HTMLElement);
    if (index === -1) return;
    event.preventDefault();
    if (event.key === 'ArrowDown') {
      rows[Math.min(index + 1, rows.length - 1)]?.focus();
    } else if (index === 0) {
      inputRef.current?.focus();
    } else {
      rows[index - 1]?.focus();
    }
  };

  const handleSelect = (company: CompanyResponse) => {
    onSelectCompany(company);
    onClose();
  };

  // Close on a backdrop click only when the press also started on the backdrop, so a text-selection
  // drag that ends outside the panel does not dismiss the dialog.
  const handleBackdropMouseDown = (event: ReactMouseEvent<HTMLDivElement>) => {
    pressedOnBackdrop.current = event.target === event.currentTarget;
  };
  const handleBackdropClick = (event: ReactMouseEvent<HTMLDivElement>) => {
    if (pressedOnBackdrop.current && event.target === event.currentTarget) onClose();
    pressedOnBackdrop.current = false;
  };

  const renderBody = () => {
    if (failed && !companies) {
      return (
        <div
          role="alert"
          className="m-2 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300"
        >
          <p className="font-medium">Couldn’t load the company list.</p>
          <p className="mt-1">Check that the API server is running, then retry.</p>
          <button
            type="button"
            onClick={() => setAttempt((n) => n + 1)}
            className="mt-3 rounded-lg border border-rose-300 bg-surface px-3 py-1.5 text-xs font-semibold text-rose-700 transition-colors duration-150 hover:bg-rose-100/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 focus-visible:ring-offset-surface dark:text-rose-300 dark:hover:bg-rose-500/20"
          >
            Retry
          </button>
        </div>
      );
    }

    if (!companies) {
      return (
        <div aria-hidden="true" className="space-y-1 px-2 py-2">
          {Array.from({ length: SKELETON_ROWS }, (_, i) => (
            <div key={i} className="flex items-center gap-3 px-3 py-2.5">
              <div className="h-7 w-7 shrink-0 animate-pulse rounded-xl bg-zinc-200 motion-reduce:animate-none" />
              <div className="h-4 w-14 animate-pulse rounded-md bg-zinc-200 motion-reduce:animate-none" />
              <div className="h-4 max-w-xs flex-1 animate-pulse rounded-md bg-zinc-200 motion-reduce:animate-none" />
            </div>
          ))}
        </div>
      );
    }

    if (total === 0) {
      return <p className="px-4 py-12 text-center text-sm text-zinc-600">No companies are covered yet.</p>;
    }

    if (filtered.length === 0) {
      return (
        <p className="px-4 py-12 text-center text-sm text-zinc-600">
          No companies match “{query.trim()}”. Try a ticker or part of a name.
        </p>
      );
    }

    return (
      <>
        <ul aria-label="Covered companies" className="space-y-0.5">
          {visible.map((c) => (
            <li key={c.ticker}>
              <button
                type="button"
                data-company-row
                onClick={() => handleSelect(c)}
                className="group flex w-full min-w-0 items-center gap-3 rounded-xl px-3 py-2.5 text-left transition-colors duration-150 hover:bg-brand-50 focus-visible:bg-brand-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand-500 dark:hover:bg-brand-500/10 dark:focus-visible:bg-brand-500/10 [-webkit-tap-highlight-color:transparent]"
              >
                <CompanyLogo ticker={c.ticker} name={c.name} size={28} decorative />
                <span
                  translate="no"
                  className="num w-16 shrink-0 rounded-md bg-brand-50 px-2 py-0.5 text-center font-mono text-xs font-semibold text-brand-700 ring-1 ring-inset ring-brand-200 dark:bg-brand-500/15 dark:text-brand-300 dark:ring-brand-500/30"
                >
                  {c.ticker}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium text-zinc-900 group-hover:text-brand-700 dark:group-hover:text-brand-300">
                    {c.name}
                  </span>
                  <span className="block truncate text-xs text-zinc-500">{c.sic_description}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
        {remaining > 0 && (
          <div className="px-2 pb-2 pt-3">
            <button
              type="button"
              onClick={showMore}
              className="w-full rounded-xl border border-dashed border-zinc-300 py-2.5 text-sm font-medium text-zinc-700 transition-colors duration-150 hover:border-brand-400 hover:text-brand-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 focus-visible:ring-offset-surface dark:hover:text-brand-300"
            >
              Show {NUMBER_FORMAT.format(Math.min(CHUNK_SIZE, remaining))} more
            </button>
          </div>
        )}
      </>
    );
  };

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-center justify-center overscroll-contain bg-black/60 p-4 backdrop-blur-sm animate-fade-in motion-reduce:animate-none sm:p-6"
      style={{ animationDuration: `${DIALOG_MS}ms` }}
      onMouseDown={handleBackdropMouseDown}
      onClick={handleBackdropClick}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="flex max-h-[85vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-zinc-200 bg-surface shadow-pop animate-scale-in motion-reduce:animate-none"
        style={{ animationDuration: `${DIALOG_MS}ms` }}
      >
        <div className="flex items-start justify-between gap-4 px-5 pb-4 pt-5 sm:px-6">
          <div className="min-w-0">
            <h2 id={titleId} className="text-lg font-semibold tracking-tight text-zinc-900 text-balance">
              All companies
            </h2>
            <p className="mt-0.5 text-sm text-zinc-600" aria-live="polite">
              {countLabel}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close company list"
            className="shrink-0 rounded-lg p-1.5 text-zinc-500 transition-colors duration-150 hover:bg-zinc-100 hover:text-zinc-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
          >
            <X aria-hidden="true" className="h-4 w-4" />
          </button>
        </div>

        <div className="border-y border-zinc-200 px-5 py-3 sm:px-6">
          <label htmlFor={inputId} className="sr-only">
            Filter companies by ticker or name
          </label>
          <div className="relative">
            <SearchIcon
              aria-hidden="true"
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500"
            />
            <input
              ref={inputRef}
              id={inputId}
              type="search"
              name="company-filter"
              value={query}
              onChange={(e: ChangeEvent<HTMLInputElement>) => {
                setQuery(e.target.value);
                setLimit(CHUNK_SIZE);
              }}
              onKeyDown={handleInputKeyDown}
              placeholder="Filter by ticker or name, e.g. AAPL…"
              autoComplete="off"
              spellCheck={false}
              aria-controls={listId}
              className="w-full rounded-xl border border-zinc-300 bg-surface py-2.5 pl-9 pr-3 text-sm text-zinc-900 placeholder-zinc-500 transition-[border-color,box-shadow] duration-150 focus:border-brand-500 focus:outline-none focus:ring-4 focus:ring-brand-500/20"
            />
          </div>
        </div>

        <div
          id={listId}
          ref={listRef}
          onScroll={handleScroll}
          onKeyDown={handleListKeyDown}
          className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-2 py-2 sm:px-3"
        >
          {renderBody()}
        </div>
      </div>
    </div>,
    document.body,
  );
}

export default CompanyListModal;
