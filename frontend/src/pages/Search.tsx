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
    <div className={`max-w-3xl mx-auto px-4 py-12 ${className}`}>
      <div className="text-center mb-8">
        <h1 className="text-3xl font-extrabold text-gray-900 tracking-tight sm:text-4xl">
          Financial AI Analyzer
        </h1>
        <p className="mt-3 text-base text-gray-600 sm:text-lg">
          Deterministic financial ratios, multi-year XBRL analysis, and verified AI insights.
        </p>
      </div>

      <div className="relative">
        <div className="relative flex items-center shadow-sm rounded-xl overflow-hidden border-2 border-indigo-200 focus-within:border-indigo-600 focus-within:ring-2 focus-within:ring-indigo-100 bg-white">
          <div className="pl-4 text-gray-400">
            {loading ? (
              <Loader2 className="w-5 h-5 animate-spin text-indigo-600" />
            ) : (
              <SearchIcon className="w-5 h-5" />
            )}
          </div>
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by ticker symbol or company name (e.g. AAPL, Microsoft)..."
            className="w-full py-4 pl-3 pr-4 text-gray-900 placeholder-gray-400 focus:outline-none text-base"
            autoFocus
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery('')}
              className="mr-3 px-2 py-1 text-xs text-gray-400 hover:text-gray-600"
            >
              Clear
            </button>
          )}
        </div>

        {/* Results List */}
        {results.length > 0 && (
          <div className="mt-2 bg-white rounded-xl shadow-lg border border-gray-200 overflow-hidden divide-y divide-gray-100">
            {results.map((c) => (
              <button
                key={c.ticker}
                type="button"
                onClick={() => handleSelect(c)}
                className="w-full text-left px-5 py-3.5 flex items-center justify-between hover:bg-indigo-50/60 transition-colors group"
              >
                <div className="flex items-center gap-3">
                  <span className="font-mono font-bold text-sm bg-indigo-100 text-indigo-900 px-2.5 py-1 rounded">
                    {c.ticker}
                  </span>
                  <div>
                    <div className="font-medium text-gray-900 group-hover:text-indigo-900">
                      {c.name}
                    </div>
                    <div className="text-xs text-gray-500">
                      SIC {c.sic} · {c.sic_description} · CIK {c.cik}
                    </div>
                  </div>
                </div>
                <ChevronRight className="w-5 h-5 text-gray-400 group-hover:text-indigo-600 transition-transform group-hover:translate-x-0.5" />
              </button>
            ))}
          </div>
        )}

        {/* No Results state */}
        {hasSearched && results.length === 0 && !loading && (
          <div className="mt-4 p-8 bg-white rounded-xl border border-gray-200 text-center">
            <p className="text-gray-600 font-medium">No tracked companies matched "{query}".</p>
            <p className="text-xs text-gray-400 mt-1">
              CoverageList covers non-financial S&P 500 companies (excluding SIC 6000–6799).
            </p>
          </div>
        )}

        {/* Error state */}
        {error && (
          <div className="mt-4 p-4 bg-rose-50 border border-rose-200 rounded-lg text-rose-700 text-sm">
            {error}
          </div>
        )}
      </div>

      {/* Sample Companies Quick Selection */}
      {!query && (
        <div className="mt-10">
          <div className="flex items-center gap-2 mb-3 text-xs font-semibold uppercase tracking-wider text-gray-500">
            <Building2 className="w-4 h-4" />
            <span>Popular S&P 500 Companies</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {SAMPLE_COMPANIES.map((c) => (
              <button
                key={c.ticker}
                type="button"
                onClick={() => handleSelect(c)}
                className="p-4 bg-white border border-gray-200 rounded-xl hover:border-indigo-300 hover:shadow-sm text-left transition-all flex items-center justify-between"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-sm bg-gray-100 text-gray-800 px-2 py-0.5 rounded">
                      {c.ticker}
                    </span>
                    <span className="font-medium text-gray-900 text-sm">{c.name}</span>
                  </div>
                  <div className="text-xs text-gray-500 mt-1">
                    SIC {c.sic} · {c.sic_description}
                  </div>
                </div>
                <ChevronRight className="w-4 h-4 text-gray-400" />
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};

export default Search;
