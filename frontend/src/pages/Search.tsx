import React, { useState, useEffect, useRef } from 'react';
import { Search as SearchIcon, Building2, ChevronRight, List, Loader2 } from 'lucide-react';
import { CompanyResponse, searchCompanies } from '../api';
import { CompanyLogo } from '../components/ui/CompanyLogo';
import { SectorMap } from '../components/SectorMap';
import { CompanyListModal, loadAllCompanies } from '../components/CompanyListModal';

interface SearchProps {
  onSelectCompany: (company: CompanyResponse) => void;
  className?: string;
}

const SAMPLE_COMPANIES: Array<{ ticker: string; name: string; sic: number; sic_description: string; cik: number }> = [
  { ticker: 'AAPL', name: 'Apple Inc.', cik: 320193, sic: 3571, sic_description: 'Electronic Computers' },
  { ticker: 'MSFT', name: 'Microsoft Corporation', cik: 789019, sic: 7372, sic_description: 'Services-Prepackaged Software' },
  { ticker: 'NVDA', name: 'NVIDIA Corporation', cik: 1045810, sic: 3674, sic_description: 'Semiconductors & Related Devices' },
  { ticker: 'AMZN', name: 'Amazon.com, Inc.', cik: 1018724, sic: 5961, sic_description: 'Retail-Catalog & Mail-Order Houses' },
];

export const Search: React.FC<SearchProps> = ({ onSelectCompany, className = '' }) => {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<CompanyResponse[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hasSearched, setHasSearched] = useState(false);
  const [allOpen, setAllOpen] = useState(false);
  const [coverageCount, setCoverageCount] = useState(0);
  const debounceTimer = useRef<NodeJS.Timeout | null>(null);

  // Coverage count for the "View all" button. Shares the modal's cache, so opening the modal costs nothing extra.
  useEffect(() => {
    let active = true;
    loadAllCompanies()
      .then((list) => {
        if (active) setCoverageCount(list.length);
      })
      .catch(() => {
        // The count stays hidden. The modal reports load errors itself.
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!query.trim()) {
      setResults([]);
      setLoading(false);
      setHasSearched(false);
      return;
    }

    if (debounceTimer.current) {
      clearTimeout(debounceTimer.current);
    }

    setLoading(true);
    setError(null);

    debounceTimer.current = setTimeout(async () => {
      try {
        const res = await searchCompanies(query.trim());
        setResults(res);
        setHasSearched(true);
      } catch (err: any) {
        setError(err.message || 'Failed to search companies');
        setResults([]);
      } finally {
        setLoading(false);
      }
    }, 250);

    return () => {
      if (debounceTimer.current) {
        clearTimeout(debounceTimer.current);
      }
    };
  }, [query]);

  const handleSelect = (company: CompanyResponse) => {
    onSelectCompany(company);
  };

  return (
    <>
    <div className={`mx-auto w-full max-w-3xl px-4 pb-10 pt-16 sm:pt-28 ${className}`}>
      <div className="relative">
        {/* Decorative aura behind the search bar (purely visual). */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -inset-x-[55%] -inset-y-44 opacity-70 dark:opacity-100 [background:radial-gradient(closest-side,rgb(var(--grad-start)/0.30),rgb(var(--grad-mid)/0.14)_45%,rgb(var(--grad-end)/0.06)_70%,transparent)]"
        />
        {/* Explicit (non-token) colours so the bar always stands out from the page in both themes. */}
        <div className="group relative flex items-center overflow-hidden rounded-2xl border border-zinc-300 bg-white shadow-soft ring-1 ring-black/5 transition-[border-color,box-shadow] duration-200 ease-smooth focus-within:border-brand-500 focus-within:shadow-glow focus-within:ring-4 focus-within:ring-brand-500/20 dark:border-[#52525b] dark:bg-[#27272a] dark:ring-white/10 dark:focus-within:border-brand-400">
          <div className="pl-4 text-zinc-500">
            {loading ? (
              <Loader2 className="h-5 w-5 animate-spin text-indigo-600 dark:text-indigo-400" aria-hidden="true" />
            ) : (
              <SearchIcon className="h-5 w-5" aria-hidden="true" />
            )}
          </div>
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by ticker or company name, e.g. AAPL or Microsoft"
            className="w-full bg-transparent py-5 pl-3 pr-4 text-lg text-zinc-900 placeholder-zinc-500 focus:outline-none dark:text-white dark:placeholder-[#a1a1aa]"
            autoFocus
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery('')}
              className="mr-3 rounded-md px-2 py-1 text-xs font-medium text-zinc-600 transition-colors hover:bg-zinc-100 hover:text-zinc-900"
            >
              Clear
            </button>
          )}
        </div>

        {/* Results List */}
        {results.length > 0 && (
          <div className="mt-2 divide-y divide-zinc-100 overflow-hidden rounded-xl border border-zinc-200 bg-surface shadow-pop">
            {results.map((c) => (
              <button
                key={c.ticker}
                type="button"
                onClick={() => handleSelect(c)}
                className="group flex w-full items-center justify-between px-4 py-3.5 text-left transition-colors duration-150 hover:bg-brand-50/70 focus-visible:bg-brand-50/70 sm:px-5 dark:hover:bg-brand-500/10"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <CompanyLogo ticker={c.ticker} name={c.name} size={36} decorative />
                  <span className="num rounded-md bg-indigo-50 px-2 py-1 font-mono text-xs font-semibold text-indigo-700 ring-1 ring-inset ring-indigo-200 dark:bg-indigo-500/15 dark:text-indigo-300 dark:ring-indigo-500/30">
                    {c.ticker}
                  </span>
                  <div className="min-w-0">
                    <div className="truncate font-medium text-zinc-900 group-hover:text-brand-700 dark:group-hover:text-brand-300">
                      {c.name}
                    </div>
                    <div className="truncate text-xs text-zinc-500">
                      SIC {c.sic} · {c.sic_description} · CIK {c.cik}
                    </div>
                  </div>
                </div>
                <ChevronRight className="h-4 w-4 shrink-0 text-zinc-400 transition-transform duration-200 ease-smooth group-hover:translate-x-0.5 group-hover:text-brand-600 dark:group-hover:text-brand-400" aria-hidden="true" />
              </button>
            ))}
          </div>
        )}

        {/* No Results state */}
        {hasSearched && results.length === 0 && !loading && (
          <div className="mt-4 rounded-xl border border-dashed border-zinc-300 bg-surface p-8 text-center">
            <p className="font-medium text-zinc-800">No tracked companies matched "{query}".</p>
            <p className="mt-1 text-xs text-zinc-500">
              CoverageList covers non-financial S&P 500 companies (excluding SIC 6000–6799).
            </p>
          </div>
        )}

        {/* Error state */}
        {error && (
          <div role="alert" className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300">
            {error}
          </div>
        )}
      </div>

      {/* Sample Companies Quick Selection */}
      {!query && (
        <section className="mt-12" aria-labelledby="popular-heading">
          <div className="mb-3 flex items-center justify-between gap-3">
            <div id="popular-heading" className="flex min-w-0 items-center gap-2 text-xs font-semibold uppercase tracking-wider text-zinc-500">
              <Building2 className="h-4 w-4 shrink-0 text-brand-600 dark:text-brand-300" aria-hidden="true" />
              <span>Popular S&amp;P 500 companies</span>
            </div>
            <button
              type="button"
              onClick={() => setAllOpen(true)}
              aria-haspopup="dialog"
              className="inline-flex shrink-0 touch-manipulation items-center gap-1.5 rounded-full border border-zinc-200 bg-surface px-3 py-1.5 text-xs font-semibold text-zinc-700 shadow-card transition-[border-color,background-color,color,box-shadow] duration-150 ease-smooth hover:border-brand-300 hover:bg-brand-50 hover:text-brand-700 hover:shadow-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 focus-visible:ring-offset-surface motion-reduce:transition-none dark:hover:border-brand-500/50 dark:hover:bg-brand-500/10 dark:hover:text-brand-300 [-webkit-tap-highlight-color:transparent]"
            >
              <List className="h-3.5 w-3.5" aria-hidden="true" />
              <span>View all companies</span>
              {coverageCount > 0 && (
                <span className="num rounded-full bg-zinc-100 px-1.5 py-px text-[11px] font-semibold tabular-nums text-zinc-600">
                  {coverageCount}
                </span>
              )}
            </button>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {SAMPLE_COMPANIES.map((c) => (
              <button
                key={c.ticker}
                type="button"
                onClick={() => handleSelect(c)}
                className="group relative flex items-center justify-between overflow-hidden rounded-2xl border border-zinc-200 bg-surface p-4 text-left shadow-card transition-[transform,box-shadow,border-color] duration-200 ease-smooth hover:-translate-y-px hover:border-brand-300 hover:shadow-soft motion-reduce:transition-none motion-reduce:hover:translate-y-0 dark:hover:border-brand-500/50"
              >
                <span aria-hidden="true" className="absolute inset-y-0 left-0 w-1 bg-brand-gradient opacity-0 transition-opacity duration-200 group-hover:opacity-100" />
                <div className="flex min-w-0 items-center gap-3">
                  <CompanyLogo ticker={c.ticker} name={c.name} size={40} decorative />
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="num rounded-md bg-brand-50 px-2 py-0.5 font-mono text-xs font-semibold text-brand-700 ring-1 ring-inset ring-brand-200 dark:bg-brand-500/15 dark:text-brand-300 dark:ring-brand-500/30">
                        {c.ticker}
                      </span>
                      <span className="truncate text-sm font-medium text-zinc-900">{c.name}</span>
                    </div>
                    <div className="mt-1 truncate text-xs text-zinc-500">
                      SIC {c.sic} · {c.sic_description}
                    </div>
                  </div>
                </div>
                <ChevronRight className="h-4 w-4 shrink-0 text-zinc-400 transition-colors duration-200 group-hover:text-brand-600 dark:group-hover:text-brand-400" aria-hidden="true" />
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
    {!query && (
      <div className="mx-auto w-full max-w-5xl px-4 pb-8">
        <SectorMap onSelectCompany={handleSelect} />
      </div>
    )}
    <CompanyListModal open={allOpen} onClose={() => setAllOpen(false)} onSelectCompany={handleSelect} />
    </>
  );
};

export default Search;
