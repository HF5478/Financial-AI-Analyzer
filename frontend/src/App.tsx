import React, { useState, useEffect } from 'react';
import { CompanyResponse, getHealth, HealthResponse } from './api';
import Search from './pages/Search';
import { Button } from './components/ui/Button';
import Company from './pages/Company';
import Compare from './pages/Compare';
import AIAnalyst from './pages/AIAnalyst';
import { TrendingUp, Search as SearchIcon, Server, Columns2, Sparkles, LayoutDashboard, Moon, Sun } from 'lucide-react';
import { applyTheme, useThemeMode } from './lib/theme';

export type AppPage = 'dashboard' | 'analyst';

export const App: React.FC = () => {
  const [selectedCompany, setSelectedCompany] = useState<CompanyResponse | null>(null);
  const [compareMode, setCompareMode] = useState(false);
  const [compareSeed, setCompareSeed] = useState<CompanyResponse | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [page, setPage] = useState<AppPage>('dashboard');
  const theme = useThemeMode();
  const toggleTheme = () => applyTheme(theme === 'dark' ? 'light' : 'dark');

  useEffect(() => {
    getHealth()
      .then((data) => setHealth(data))
      .catch(() => {
        // Backend might be offline or starting up
        setHealth(null);
      });
  }, []);

  const handleSelectCompany = (company: CompanyResponse) => {
    setPage('dashboard');
    setSelectedCompany(company);
    setCompareMode(false);
  };

  const handleBackToSearch = () => {
    setPage('dashboard');
    setSelectedCompany(null);
    setCompareMode(false);
  };

  const handleOpenCompare = (seed: CompanyResponse | null = null) => {
    setPage('dashboard');
    setCompareSeed(seed);
    setSelectedCompany(null);
    setCompareMode(true);
  };

  const pageTabClass = (active: boolean) =>
    `inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-all duration-150 focus-visible:outline-offset-2 ${
      active
        ? 'bg-surface text-zinc-900 shadow-card ring-1 ring-zinc-200'
        : 'text-zinc-500 hover:text-zinc-900'
    }`;

  return (
    <div className="flex min-h-screen flex-col bg-zinc-50 font-sans text-zinc-900">
      {/* Global Header */}
      <header className="sticky top-0 z-30 border-b border-zinc-200 bg-surface/90 backdrop-blur supports-[backdrop-filter]:bg-surface/75">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-3 px-4 sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={handleBackToSearch}
              className="group flex min-w-0 items-center gap-2.5 text-left focus:outline-none"
            >
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-card ring-1 ring-inset ring-white/10 transition-colors group-hover:bg-indigo-500">
                <TrendingUp className="h-5 w-5" aria-hidden="true" />
              </div>
              <div className="min-w-0">
                <span className="block truncate text-sm font-semibold tracking-tight text-zinc-900 transition-colors group-hover:text-indigo-600 dark:group-hover:text-indigo-400 sm:text-base">
                  Financial AI Analyzer
                </span>
                <span className="hidden text-xs text-zinc-500 sm:block">
                  v0.2.0 · 405 S&amp;P 500 companies
                </span>
              </div>
            </button>
          </div>

          <div className="flex items-center gap-2 sm:gap-3">
            <nav aria-label="Main view" className="flex items-center gap-1 rounded-lg bg-zinc-100 p-1">
              <button
                type="button"
                aria-pressed={page === 'dashboard'}
                onClick={() => setPage('dashboard')}
                className={pageTabClass(page === 'dashboard')}
              >
                <LayoutDashboard className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Dashboard</span>
              </button>
              <button
                type="button"
                aria-pressed={page === 'analyst'}
                onClick={() => setPage('analyst')}
                className={pageTabClass(page === 'analyst')}
              >
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                <span>AI Analyst</span>
              </button>
            </nav>

            {page === 'dashboard' && (
              <Button
                variant={compareMode ? 'primary' : 'secondary'}
                size="sm"
                onClick={() => handleOpenCompare(selectedCompany)}
              >
                <Columns2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Compare</span>
              </Button>
            )}

            {page === 'dashboard' && (selectedCompany || compareMode) && (
              <Button size="sm" onClick={handleBackToSearch} className="hidden sm:inline-flex">
                <SearchIcon className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Search</span>
              </Button>
            )}

            {/* Backend Health Badge */}
            {health ? (
              <div
                className="hidden items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 ring-1 ring-inset ring-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:ring-emerald-500/30 md:flex"
                title={`SEC: ${health.sec_reachable ? 'OK' : 'FAIL'} | LM Studio: ${
                  health.lmstudio_reachable ? 'OK' : 'OFFLINE'
                } | OpenRouter: ${health.openrouter_configured ? 'OK' : 'NOT SET'}`}
              >
                <span className="relative flex h-2 w-2" aria-hidden="true">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-60" />
                  <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-500" />
                </span>
                <span>Backend Online</span>
              </div>
            ) : (
              <div
                className="hidden items-center gap-1.5 rounded-full bg-zinc-100 px-2.5 py-1 text-xs font-medium text-zinc-600 ring-1 ring-inset ring-zinc-200 md:flex"
                title="Connecting to API backend..."
              >
                <Server className="h-3.5 w-3.5 text-zinc-400" aria-hidden="true" />
                <span>API Standby</span>
              </div>
            )}

            <button
              type="button"
              onClick={toggleTheme}
              aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
              title={theme === 'dark' ? 'Light mode' : 'Dark mode'}
              className="flex h-8 w-8 items-center justify-center rounded-lg text-zinc-500 transition-colors duration-150 hover:bg-zinc-100 hover:text-zinc-900"
            >
              {theme === 'dark' ? <Sun className="h-4 w-4" aria-hidden="true" /> : <Moon className="h-4 w-4" aria-hidden="true" />}
            </button>
          </div>
        </div>
      </header>

      {/* Main Content Area */}
      <main className="flex-1">
        {page === 'analyst' ? (
          <AIAnalyst />
        ) : compareMode ? (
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
      <footer className="mt-12 border-t border-zinc-200 bg-surface py-6 text-center text-xs text-zinc-500">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-3">
          <p>
            Financial AI Analyzer · Grounded & Verified LLM Financial Analysis with Deterministic Ratios
          </p>
          <p className="text-zinc-500">
            SEC EDGAR Form 10-K Data · S&P 500 CoverageList
          </p>
        </div>
      </footer>
    </div>
  );
};

export default App;
