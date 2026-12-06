import React, { useState, useEffect, useRef } from 'react';
import { Search as SearchIcon, Building2, ChevronRight, Loader2 } from 'lucide-react';
import { CompanyResponse, searchCompanies } from '../api';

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
  const debounceTimer = useRef<NodeJS.Timeout | null>(null);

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
    <div className={`mx-auto w-full max-w-3xl px-4 pb-16 pt-16 sm:pt-28 ${className}`}>
      <div className="relative">
        {/* Explicit (non-token) colours so the bar always stands out from the page in both themes. */}
        <div className="group relative flex items-center overflow-hidden rounded-2xl border border-zinc-300 bg-white shadow-pop ring-1 ring-black/5 transition-all duration-150 focus-within:border-indigo-500 focus-within:ring-4 focus-within:ring-indigo-500/20 dark:border-[#52525b] dark:bg-[#27272a] dark:ring-white/10 dark:focus-within:border-indigo-400">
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
                className="group flex w-full items-center justify-between px-4 py-3.5 text-left transition-colors hover:bg-zinc-50 sm:px-5"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <span className="num rounded-md bg-indigo-50 px-2 py-1 font-mono text-xs font-semibold text-indigo-700 ring-1 ring-inset ring-indigo-200 dark:bg-indigo-500/15 dark:text-indigo-300 dark:ring-indigo-500/30">
                    {c.ticker}
                  </span>
                  <div className="min-w-0">
                    <div className="truncate font-medium text-zinc-900 group-hover:text-indigo-700 dark:group-hover:text-indigo-300">
                      {c.name}
                    </div>
                    <div className="truncate text-xs text-zinc-500">
                      SIC {c.sic} · {c.sic_description} · CIK {c.cik}
                    </div>
                  </div>
                </div>
                <ChevronRight className="h-4 w-4 shrink-0 text-zinc-400 transition-transform group-hover:translate-x-0.5 group-hover:text-indigo-600 dark:group-hover:text-indigo-400" aria-hidden="true" />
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
          <div id="popular-heading" className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-zinc-500">
            <Building2 className="h-4 w-4" aria-hidden="true" />
            <span>Popular S&amp;P 500 companies</span>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {SAMPLE_COMPANIES.map((c) => (
              <button
                key={c.ticker}
                type="button"
                onClick={() => handleSelect(c)}
                className="group flex items-center justify-between rounded-xl border border-zinc-200 bg-surface p-4 text-left shadow-card transition-all duration-150 hover:-translate-y-px hover:border-indigo-300 hover:shadow-pop dark:hover:border-indigo-500/50"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="num rounded-md bg-zinc-100 px-2 py-0.5 font-mono text-xs font-semibold text-zinc-800">
                      {c.ticker}
                    </span>
                    <span className="truncate text-sm font-medium text-zinc-900">{c.name}</span>
                  </div>
                  <div className="mt-1 truncate text-xs text-zinc-500">
                    SIC {c.sic} · {c.sic_description}
                  </div>
                </div>
                <ChevronRight className="h-4 w-4 shrink-0 text-zinc-400 transition-colors group-hover:text-indigo-600 dark:group-hover:text-indigo-400" aria-hidden="true" />
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
};

export default Search;
