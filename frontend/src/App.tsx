import React, { useState, useEffect } from 'react';
import { CompanyResponse, getHealth, HealthResponse } from './api';
import Search from './pages/Search';
import Company from './pages/Company';
import Compare from './pages/Compare';
import { TrendingUp, Search as SearchIcon, Server, CheckCircle2, Columns2 } from 'lucide-react';

export const App: React.FC = () => {
  const [selectedCompany, setSelectedCompany] = useState<CompanyResponse | null>(null);
  const [compareMode, setCompareMode] = useState(false);
  const [compareSeed, setCompareSeed] = useState<CompanyResponse | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);

  useEffect(() => {
    getHealth()
      .then((data) => setHealth(data))
      .catch(() => {
        // Backend might be offline or starting up
        setHealth(null);
      });
  }, []);

  const handleSelectCompany = (company: CompanyResponse) => {
    setSelectedCompany(company);
    setCompareMode(false);
  };

  const handleBackToSearch = () => {
    setSelectedCompany(null);
    setCompareMode(false);
  };

  const handleOpenCompare = (seed: CompanyResponse | null = null) => {
    setCompareSeed(seed);
    setSelectedCompany(null);
    setCompareMode(true);
  };

  return (
    <div className="min-h-screen bg-gray-50 flex flex-col font-sans">
      {/* Global Header */}
      <header className="bg-white border-b border-gray-200 sticky top-0 z-30 shadow-xs">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={handleBackToSearch}
              className="flex items-center gap-2.5 text-left group focus:outline-none"
            >
              <div className="w-9 h-9 rounded-lg bg-indigo-600 flex items-center justify-center text-white shadow-sm group-hover:bg-indigo-700 transition-colors">
                <TrendingUp className="w-5 h-5" />
              </div>
              <div>
                <span className="font-extrabold text-base text-gray-900 group-hover:text-indigo-600 transition-colors tracking-tight">
                  Financial AI Analyzer
                </span>
                <span className="hidden sm:inline-block ml-2 text-xs font-medium text-gray-400">
                  v0.2.0 · 405 S&amp;P 500 companies
                </span>
              </div>
            </button>
          </div>

          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => handleOpenCompare(selectedCompany)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                compareMode
                  ? 'bg-indigo-600 text-white'
                  : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
              }`}
            >
              <Columns2 className="w-3.5 h-3.5" />
              <span>Compare</span>
            </button>

            {(selectedCompany || compareMode) && (
              <button
                type="button"
                onClick={handleBackToSearch}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-gray-100 text-gray-700 hover:bg-gray-200 transition-colors"
              >
                <SearchIcon className="w-3.5 h-3.5" />
                <span>Search</span>
              </button>
            )}

            {/* Backend Health Badge */}
            {health ? (
              <div
                className="hidden sm:flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200"
                title={`SEC: ${health.sec_reachable ? 'OK' : 'FAIL'} | LM Studio: ${
                  health.lmstudio_reachable ? 'OK' : 'OFFLINE'
                } | OpenRouter: ${health.openrouter_configured ? 'OK' : 'NOT SET'}`}
              >
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                <span>Backend Online</span>
              </div>
            ) : (
              <div
                className="hidden sm:flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full bg-gray-100 text-gray-600 border border-gray-200"
                title="Connecting to API backend..."
              >
                <Server className="w-3.5 h-3.5 text-gray-400" />
                <span>API Standby</span>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Main Content Area */}
      <main className="flex-1">
        {compareMode ? (
          <Compare
            key={compareSeed?.ticker ?? 'empty'}
            initialA={compareSeed}
            onBack={handleBackToSearch}
          />
        ) : selectedCompany ? (
          <Company
            ticker={selectedCompany.ticker}
            initialCompany={selectedCompany}
            onBackToSearch={handleBackToSearch}
            onCompare={handleOpenCompare}
          />
        ) : (
          <Search onSelectCompany={handleSelectCompany} />
        )}
      </main>

      {/* Footer */}
      <footer className="bg-white border-t border-gray-200 py-6 mt-12 text-center text-xs text-gray-500">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-3">
          <p>
            Financial AI Analyzer · Grounded & Verified LLM Financial Analysis with Deterministic Ratios
          </p>
          <p className="text-gray-400">
            SEC EDGAR Form 10-K Data · S&P 500 CoverageList
          </p>
        </div>
      </footer>
    </div>
  );
};

export default App;
