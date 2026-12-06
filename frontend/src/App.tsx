import React, { useState, useEffect } from 'react';
import { CompanyResponse, getHealth, HealthResponse } from './api';
import Search from './pages/Search';
import { Button } from './components/ui/Button';
import { BrandMark } from './components/ui/BrandMark';
import Company from './pages/Company';
import Compare from './pages/Compare';
import AIAnalyst from './pages/AIAnalyst';
import { Search as SearchIcon, Server, Columns2, Sparkles, LayoutDashboard, Moon, Sun } from 'lucide-react';
import { FooterWave } from './components/FooterWave';
import { applyTheme, useThemeMode } from './lib/theme';

export type AppPage = 'dashboard' | 'analyst';

export /** Items fanned on an arc (radius 98px) around the logo. `angle` is degrees below the x axis. */
const MENU_RADIUS = 98;
const MENU_ITEMS: { key: AppPage; label: string; Icon: typeof LayoutDashboard; angle: number }[] = [
  { key: 'dashboard', label: 'Dashboard', Icon: LayoutDashboard, angle: 26 },
  { key: 'analyst', label: 'AI Analyst', Icon: Sparkles, angle: 68 },
];

const App: React.FC = () => {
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

  return (
    <div className="app-canvas flex min-h-screen flex-col overflow-x-clip font-sans text-zinc-900">
      {/* Global Header */}
      <header className="sticky top-0 z-30 border-b border-zinc-200/80 bg-surface/85 shadow-card backdrop-blur supports-[backdrop-filter]:bg-surface/70">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-3 px-4 sm:px-6 lg:px-8">
          <div className="group/menu relative flex items-center">
            <button
              type="button"
              onClick={handleBackToSearch}
              aria-label="Financial AI Analyzer — home"
              aria-haspopup="true"
              className="group relative z-50 flex shrink-0 items-center rounded-xl transition-transform duration-200 ease-smooth motion-safe:hover:scale-105 motion-reduce:transition-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 focus-visible:ring-offset-surface"
            >
              <BrandMark
                size={36}
                className="transition-shadow duration-200 ease-smooth motion-safe:group-hover:shadow-glow motion-reduce:transition-none"
              />
            </button>

            {/* Radial page menu: icons sit on an arc around the logo, each with a capsule label. */}
            <div className="invisible absolute left-1/2 top-1/2 z-40 h-[230px] w-[280px] opacity-0 transition-[opacity,visibility] delay-100 duration-200 group-hover/menu:visible group-hover/menu:opacity-100 group-hover/menu:delay-0 group-focus-within/menu:visible group-focus-within/menu:opacity-100 group-focus-within/menu:delay-0 motion-reduce:transition-none">
              <svg aria-hidden="true" className="pointer-events-none absolute left-0 top-0 h-full w-full overflow-visible">
                <defs>
                  <linearGradient id="menu-arc" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="rgb(129 140 248)" stopOpacity="0.9" />
                    <stop offset="100%" stopColor="rgb(192 38 211)" stopOpacity="0.15" />
                  </linearGradient>
                </defs>
                <path
                  d={`M ${(MENU_RADIUS * Math.cos(0.05)).toFixed(1)} ${(MENU_RADIUS * Math.sin(0.05)).toFixed(1)} A ${MENU_RADIUS} ${MENU_RADIUS} 0 0 1 ${(MENU_RADIUS * Math.cos(1.4)).toFixed(1)} ${(MENU_RADIUS * Math.sin(1.4)).toFixed(1)}`}
                  fill="none"
                  stroke="url(#menu-arc)"
                  strokeWidth="3"
                  strokeLinecap="round"
                  strokeDasharray="0.1 9"
                />
              </svg>
              <nav aria-label="Main view" className="absolute left-0 top-0">
                {MENU_ITEMS.map(({ key, label, Icon, angle }, i) => {
                  const active = page === key;
                  const rad = (angle * Math.PI) / 180;
                  const x = Math.round(MENU_RADIUS * Math.cos(rad));
                  const y = Math.round(MENU_RADIUS * Math.sin(rad));
                  return (
                    <button
                      key={key}
                      type="button"
                      aria-pressed={active}
                      aria-label={label}
                      onClick={(e) => {
                        setPage(key);
                        e.currentTarget.blur();
                      }}
                      style={{ '--x': `${x}px`, '--y': `${y}px`, transitionDelay: `${i * 70}ms` } as React.CSSProperties}
                      className="group/item absolute -ml-5 -mt-5 flex h-10 w-10 items-center justify-center rounded-full opacity-0 transition-[transform,opacity] duration-300 ease-smooth focus-visible:outline-none [transform:translate(0,0)_scale(0.3)] group-hover/menu:opacity-100 group-hover/menu:[transform:translate(var(--x),var(--y))] group-focus-within/menu:opacity-100 group-focus-within/menu:[transform:translate(var(--x),var(--y))] motion-reduce:transition-none"
                    >
                      <span
                        className={`flex h-10 w-10 items-center justify-center rounded-full shadow-card ring-1 ring-inset transition-[transform,box-shadow] duration-200 group-hover/item:scale-110 group-focus-visible/item:ring-2 group-focus-visible/item:ring-brand-500 motion-reduce:transition-none ${
                          active
                            ? 'bg-action-gradient text-white ring-white/25 shadow-glow-sm'
                            : 'bg-surface text-brand-700 ring-brand-300/60 dark:text-brand-300 dark:ring-brand-500/40'
                        }`}
                      >
                        <Icon className="h-[18px] w-[18px]" aria-hidden="true" />
                      </span>
                      <span
                        aria-hidden="true"
                        style={{ transform: `rotate(${angle}deg)` }}
                        className={`pointer-events-none absolute left-[52px] top-1/2 -mt-3 flex h-6 origin-[-32px_50%] items-center whitespace-nowrap rounded-full border px-3 text-[11px] font-semibold ${
                          active
                            ? 'border-brand-400/70 bg-gradient-to-r from-brand-500/35 via-brand-500/15 to-transparent text-brand-800 dark:text-white'
                            : 'border-brand-400/40 bg-gradient-to-r from-brand-500/20 via-brand-500/8 to-transparent text-brand-700 dark:text-brand-200'
                        }`}
                      >
                        {label}
                      </span>
                    </button>
                  );
                })}
              </nav>
            </div>
          </div>

          <div className="flex items-center gap-2 sm:gap-3">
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
                title="Connecting to API backend…"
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
              className="flex h-8 w-8 items-center justify-center rounded-lg text-zinc-500 transition-[background-color,color] duration-200 ease-smooth hover:bg-brand-50 hover:text-brand-700 dark:hover:bg-brand-500/15 dark:hover:text-brand-300"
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

      {/* Footer: only the animated wave, blended into the page canvas (no divider, no background). */}
      <footer aria-hidden="true" className="relative mt-16 h-28">
        <FooterWave />
      </footer>
    </div>
  );
};

export default App;
