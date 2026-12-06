import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft, RefreshCw, AlertCircle, Search as SearchIcon, X } from 'lucide-react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import {
  AnalysisResponse,
  CompanyFinancialsResponse,
  CompanyResponse,
  RatioValueResponse,
  ScoreResult,
  getAnalysis,
  getFinancials,
  searchCompanies,
} from '../api';
import Disclaimer from '../components/Disclaimer';
import { formatRatioKey } from '../components/RatioTable';
import { formatProbabilityPct } from '../components/HealthScores';
import { Card } from '../components/ui/Card';
import { CompanyLogo } from '../components/ui/CompanyLogo';
import { useChartColors } from '../lib/theme';

// ---------------------------------------------------------------------------
// Pure helpers (exported for tests)
// ---------------------------------------------------------------------------

export type Direction = 'higher' | 'lower';

/** Which direction is "better" for each compared ratio. */
export const RATIO_DIRECTIONS: Record<string, Direction> = {
  gross_margin: 'higher',
  operating_margin: 'higher',
  net_margin: 'higher',
  roa: 'higher',
  roe: 'higher',
  current_ratio: 'higher',
  quick_ratio: 'higher',
  interest_coverage: 'higher',
  asset_turnover: 'higher',
  inventory_turnover: 'higher',
  receivables_turnover: 'higher',
  debt_to_equity: 'lower',
  liabilities_to_assets: 'lower',
  dso: 'lower',
};

export const formatNumeric = (value: number | null | undefined, unit?: string): string => {
  if (value === null || value === undefined || Number.isNaN(value)) return 'n/a';
  const u = (unit || '').toLowerCase();
  if (u === 'pct' || u === '%') return `${value.toFixed(1)}%`;
  if (u === 'x') return `${value.toFixed(2)}x`;
  if (u === 'days') return `${value.toFixed(1)} days`;
  return `${value.toFixed(2)}${unit ? ` ${unit}` : ''}`;
};

/** Usable ratio value: only status "ok" with a finite number, otherwise null. */
export const usableRatio = (r?: RatioValueResponse): number | null =>
  r && r.status === 'ok' && typeof r.value === 'number' && Number.isFinite(r.value) ? r.value : null;

/** Returns 'a' | 'b' | null (tie or any side missing) for the better company. */
export const betterSide = (
  key: string,
  a: number | null,
  b: number | null,
): 'a' | 'b' | null => {
  const dir = RATIO_DIRECTIONS[key];
  if (!dir || a === null || b === null || a === b) return null;
  const aWins = dir === 'higher' ? a > b : a < b;
  return aWins ? 'a' : 'b';
};

export const commonYears = (a: number[], b: number[]): number[] => {
  const setB = new Set(b);
  return a.filter((y) => setB.has(y)).sort((x, y) => y - x);
};

export interface TrendPoint {
  year: string;
  fy: number;
  revenueA: number | null;
  revenueB: number | null;
  netMarginA: number | null;
  netMarginB: number | null;
}

const revenueBillions = (f: CompanyFinancialsResponse, fy: number): number | null => {
  const v = f.facts?.[fy]?.['revenue']?.value;
  return typeof v === 'number' && Number.isFinite(v) ? +(v / 1e9).toFixed(2) : null;
};

const netMargin = (f: CompanyFinancialsResponse, fy: number): number | null => {
  const v = usableRatio(f.ratios?.[fy]?.['net_margin']);
  return v === null ? null : +v.toFixed(1);
};

export const buildTrendData = (
  a: CompanyFinancialsResponse,
  b: CompanyFinancialsResponse,
): TrendPoint[] => {
  const years = Array.from(new Set([...(a.fiscal_years || []), ...(b.fiscal_years || [])])).sort(
    (x, y) => x - y,
  );
  return years.map((fy) => ({
    year: `FY${fy}`,
    fy,
    revenueA: revenueBillions(a, fy),
    revenueB: revenueBillions(b, fy),
    netMarginA: netMargin(a, fy),
    netMarginB: netMargin(b, fy),
  }));
};

const SCORE_ROWS: Array<{ key: string; label: string; digits: number; pct?: boolean }> = [
  { key: 'altman_z2', label: "Altman Z''", digits: 2 },
  { key: 'piotroski_f', label: 'Piotroski F', digits: 0 },
  { key: 'beneish_m', label: 'Beneish M', digits: 2 },
  { key: 'dechow_f', label: 'Dechow F', digits: 2 },
  { key: 'chs', label: 'CHS failure prob.', digits: 2, pct: true },
];

const formatLabel = (label: string | null | undefined): string =>
  label ? label.replace(/_/g, ' ') : 'n/a';

const scoreValue = (s?: ScoreResult, digits = 2, pct = false): string =>
  s && s.status === 'ok' && s.value !== null && Number.isFinite(s.value)
    ? pct
      ? formatProbabilityPct(s.value)
      : s.value.toFixed(digits)
    : 'n/a';

const scoreLabel = (s?: ScoreResult): string =>
  s && s.status === 'ok' ? formatLabel(s.label) : 'n/a';

// ---------------------------------------------------------------------------
// Company picker
// ---------------------------------------------------------------------------

interface CompanyPickerProps {
  id: string;
  label: string;
  selected: CompanyResponse | null;
  onSelect: (c: CompanyResponse | null) => void;
}

export const CompanyPicker: React.FC<CompanyPickerProps> = ({ id, label, selected, onSelect }) => {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<CompanyResponse[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    const q = query.trim();
    if (!q) {
      setResults([]);
      setSearchError(null);
      return;
    }
    let active = true;
    timer.current = setTimeout(async () => {
      setSearching(true);
      setSearchError(null);
      try {
        const res = await searchCompanies(q);
        if (active) setResults(res.slice(0, 8));
      } catch (err: any) {
        if (active) setSearchError(err?.message || 'Search failed');
      } finally {
        if (active) setSearching(false);
      }
    }, 250);
    return () => {
      active = false;
      if (timer.current) clearTimeout(timer.current);
    };
  }, [query]);

  if (selected) {
    return (
      <div className="rounded-2xl border border-zinc-200 bg-surface p-3 shadow-card flex items-center justify-between">
        <div>
          <div className="text-xs font-semibold text-zinc-500 uppercase">{label}</div>
          <div className="flex items-center gap-2 mt-1">
            <CompanyLogo ticker={selected.ticker} name={selected.name} size={32} decorative />
            <span className="num rounded-full bg-action-gradient px-2.5 py-0.5 text-sm font-semibold text-white shadow-glow-sm">
              {selected.ticker.toUpperCase()}
            </span>
            <span className="font-semibold text-zinc-900 text-sm">{selected.name}</span>
          </div>
        </div>
        <button
          type="button"
          aria-label={`Clear ${label}`}
          onClick={() => {
            setQuery('');
            setResults([]);
            onSelect(null);
          }}
          className="rounded-md p-1 text-zinc-500 transition-colors duration-150 hover:bg-zinc-100 hover:text-zinc-800 dark:hover:bg-zinc-200"
        >
          <X className="w-4 h-4" />
        </button>
      </div>
    );
  }

  return (
    <div className="rounded-2xl border border-zinc-200 bg-surface p-3 shadow-card relative">
      <label htmlFor={id} className="text-xs font-semibold text-zinc-500 uppercase">
        {label}
      </label>
      <div className="relative mt-1">
        <SearchIcon className="w-4 h-4 text-zinc-500 absolute left-2.5 top-2.5" />
        <input
          id={id}
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search ticker or name…"
          className="w-full rounded-lg border border-zinc-300 bg-surface py-2 pl-8 pr-3 text-sm text-zinc-900 transition-[border-color,box-shadow] duration-150 hover:border-brand-300 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
        />
      </div>
      {searching && <p className="text-xs text-zinc-500 mt-2">Searching…</p>}
      {searchError && <p className="text-xs text-rose-600 mt-2">{searchError}</p>}
      {results.length > 0 && (
        <ul className="mt-2 border border-zinc-200 rounded-md divide-y divide-zinc-100 max-h-56 overflow-auto">
          {results.map((c) => (
            <li key={c.ticker}>
              <button
                type="button"
                onClick={() => onSelect(c)}
                className="w-full text-left px-3 py-2 text-sm transition-colors duration-150 hover:bg-brand-50 dark:hover:bg-brand-500/10"
              >
                <CompanyLogo ticker={c.ticker} name={c.name} size={24} decorative className="mr-2 align-middle" />
                <span className="font-mono font-semibold text-brand-700 dark:text-brand-300">{c.ticker}</span>
                <span className="ml-2 text-zinc-700">{c.name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};

// ---------------------------------------------------------------------------
// Data hook
// ---------------------------------------------------------------------------

function useFinancials(ticker: string | null) {
  const [data, setData] = useState<CompanyFinancialsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setData(null);
    setError(null);
    if (!ticker) return;
    let active = true;
    setLoading(true);
    getFinancials(ticker)
      .then((d) => active && setData(d))
      .catch((e: any) => active && setError(e?.message || `Failed to load ${ticker}`))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [ticker]);

  return { data, loading, error };
}

function useAnalysis(ticker: string | null, fy: number | null) {
  const [data, setData] = useState<AnalysisResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setData(null);
    setError(null);
    if (!ticker || fy === null) return;
    let active = true;
    setLoading(true);
    getAnalysis(ticker, fy)
      .then((d) => active && setData(d))
      .catch((e: any) => active && setError(e?.message || `Failed to load analysis for ${ticker}`))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [ticker, fy]);

  return { data, loading, error };
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

interface CompareProps {
  initialA?: CompanyResponse | null;
  initialB?: CompanyResponse | null;
  onBack?: () => void;
  className?: string;
}

export const Compare: React.FC<CompareProps> = ({
  initialA = null,
  initialB = null,
  onBack,
  className = '',
}) => {
  const chart = useChartColors();
  const [companyA, setCompanyA] = useState<CompanyResponse | null>(initialA);
  const [companyB, setCompanyB] = useState<CompanyResponse | null>(initialB);
  const [selectedFy, setSelectedFy] = useState<number | null>(null);

  const finA = useFinancials(companyA?.ticker ?? null);
  const finB = useFinancials(companyB?.ticker ?? null);

  const years =
    finA.data && finB.data ? commonYears(finA.data.fiscal_years || [], finB.data.fiscal_years || []) : [];
  const activeFy = selectedFy !== null && years.includes(selectedFy) ? selectedFy : (years[0] ?? null);

  const anaA = useAnalysis(finA.data ? companyA?.ticker ?? null : null, activeFy);
  const anaB = useAnalysis(finB.data ? companyB?.ticker ?? null : null, activeFy);

  const bothSelected = companyA !== null && companyB !== null;
  const loading = finA.loading || finB.loading;
  const loadError = finA.error || finB.error;
  const ready = !!finA.data && !!finB.data && !loading && !loadError;

  const tickerA = companyA?.ticker.toUpperCase() ?? 'A';
  const tickerB = companyB?.ticker.toUpperCase() ?? 'B';

  const renderRatios = () => {
    const ratiosA = (activeFy !== null && finA.data?.ratios?.[activeFy]) || {};
    const ratiosB = (activeFy !== null && finB.data?.ratios?.[activeFy]) || {};
    const keys = Object.keys(RATIO_DIRECTIONS).filter((k) => k in ratiosA || k in ratiosB);
    // Always show core ratios even if absent from both (as n/a).
    const rows = keys.length > 0 ? keys : Object.keys(RATIO_DIRECTIONS);

    return (
      <Card padded={false} className="overflow-hidden">
        <div className="px-5 py-3 border-b border-zinc-200">
          <h3 className="font-semibold tracking-tight text-zinc-900">Ratios — FY {activeFy}</h3>
          <p className="text-xs text-zinc-500">Highlighted value is the better one for each ratio.</p>
        </div>
        <table className="w-full text-sm" data-testid="compare-ratio-table">
          <thead className="bg-zinc-50 text-xs text-zinc-500 uppercase">
            <tr>
              <th className="text-left px-5 py-2">Ratio</th>
              <th className="text-right px-5 py-2">{tickerA}</th>
              <th className="text-right px-5 py-2">{tickerB}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {rows.map((key) => {
              const ra = ratiosA[key];
              const rb = ratiosB[key];
              const va = usableRatio(ra);
              const vb = usableRatio(rb);
              const winner = betterSide(key, va, vb);
              const hl = 'bg-emerald-50 text-emerald-800 font-semibold';
              return (
                <tr key={key} data-testid={`ratio-row-${key}`}>
                  <td className="px-5 py-2 text-zinc-700">
                    {formatRatioKey(key)}
                    <span className="ml-2 text-xs text-zinc-500">
                      ({RATIO_DIRECTIONS[key] === 'higher' ? 'higher is better' : 'lower is better'})
                    </span>
                  </td>
                  <td
                    data-testid={`ratio-${key}-a`}
                    data-better={winner === 'a' ? 'true' : 'false'}
                    className={`px-5 py-2 text-right tabular-nums ${winner === 'a' ? hl : 'text-zinc-800'}`}
                  >
                    {formatNumeric(va, ra?.unit)}
                  </td>
                  <td
                    data-testid={`ratio-${key}-b`}
                    data-better={winner === 'b' ? 'true' : 'false'}
                    className={`px-5 py-2 text-right tabular-nums ${winner === 'b' ? hl : 'text-zinc-800'}`}
                  >
                    {formatNumeric(vb, rb?.unit)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Card>
    );
  };

  const renderScores = () => {
    const analysisLoading = anaA.loading || anaB.loading;
    const analysisError = anaA.error || anaB.error;
    return (
      <div className="overflow-hidden rounded-xl border border-zinc-200 bg-surface shadow-card">
        <div className="px-5 py-3 border-b border-zinc-200">
          <h3 className="font-semibold text-zinc-900">Health Scores &amp; Red Flags — FY {activeFy}</h3>
        </div>
        {analysisLoading && <p className="px-5 py-3 text-xs text-zinc-500">Loading analysis…</p>}
        {analysisError && <p className="px-5 py-3 text-xs text-rose-600">{analysisError}</p>}
        <table className="w-full text-sm" data-testid="compare-score-table">
          <thead className="bg-zinc-50 text-xs text-zinc-500 uppercase">
            <tr>
              <th className="text-left px-5 py-2">Measure</th>
              <th className="text-right px-5 py-2">{tickerA}</th>
              <th className="text-right px-5 py-2">{tickerB}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {SCORE_ROWS.map(({ key, label, digits, pct }) => {
              const sa = anaA.data?.scores?.[key];
              const sb = anaB.data?.scores?.[key];
              return (
                <tr key={key} data-testid={`score-row-${key}`}>
                  <td className="px-5 py-2 text-zinc-700">{label}</td>
                  <td className="px-5 py-2 text-right" data-testid={`score-${key}-a`}>
                    <span className="font-semibold tabular-nums">{scoreValue(sa, digits, pct)}</span>
                    <span className="ml-2 text-xs text-zinc-500 capitalize">{scoreLabel(sa)}</span>
                  </td>
                  <td className="px-5 py-2 text-right" data-testid={`score-${key}-b`}>
                    <span className="font-semibold tabular-nums">{scoreValue(sb, digits, pct)}</span>
                    <span className="ml-2 text-xs text-zinc-500 capitalize">{scoreLabel(sb)}</span>
                  </td>
                </tr>
              );
            })}
            <tr data-testid="flag-count-row">
              <td className="px-5 py-2 text-zinc-700">Red flags</td>
              <td className="px-5 py-2 text-right font-semibold tabular-nums" data-testid="flags-a">
                {anaA.data ? anaA.data.flags.length : 'n/a'}
                {anaA.data && anaA.data.flags.some((f) => f.severity === 'high') && (
                  <span className="ml-2 text-xs text-rose-600 font-medium">
                    ({anaA.data.flags.filter((f) => f.severity === 'high').length} high)
                  </span>
                )}
              </td>
              <td className="px-5 py-2 text-right font-semibold tabular-nums" data-testid="flags-b">
                {anaB.data ? anaB.data.flags.length : 'n/a'}
                {anaB.data && anaB.data.flags.some((f) => f.severity === 'high') && (
                  <span className="ml-2 text-xs text-rose-600 font-medium">
                    ({anaB.data.flags.filter((f) => f.severity === 'high').length} high)
                  </span>
                )}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    );
  };

  const renderChart = () => {
    if (!finA.data || !finB.data) return null;
    const data = buildTrendData(finA.data, finB.data);
    return (
      <div className="rounded-2xl border border-zinc-200 bg-surface shadow-card p-5" data-testid="compare-chart">
        <h3 className="font-semibold text-zinc-900 text-base">Revenue &amp; Net Margin Over Time</h3>
        <p className="text-xs text-zinc-500 mb-4">Revenue in $ billions (left axis), net margin in % (right axis).</p>
        <div className="h-80 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 5, right: 20, bottom: 5, left: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} />
              <XAxis dataKey="year" tick={{ fontSize: 12 }} />
              <YAxis yAxisId="rev" tick={{ fontSize: 12 }} />
              <YAxis yAxisId="margin" orientation="right" tick={{ fontSize: 12 }} />
              <Tooltip />
              <Legend />
              <Line yAxisId="rev" type="monotone" dataKey="revenueA" name={`${tickerA} revenue ($B)`} stroke={chart.series[0]} strokeWidth={2.5} dot={false} activeDot={{ r: 4 }} connectNulls={false} />
              <Line yAxisId="rev" type="monotone" dataKey="revenueB" name={`${tickerB} revenue ($B)`} stroke={chart.series[1]} strokeWidth={2.5} dot={false} activeDot={{ r: 4 }} connectNulls={false} />
              <Line yAxisId="margin" type="monotone" dataKey="netMarginA" name={`${tickerA} net margin (%)`} stroke={chart.series[0]} strokeDasharray="5 4" strokeWidth={2} dot={false} activeDot={{ r: 4 }} connectNulls={false} />
              <Line yAxisId="margin" type="monotone" dataKey="netMarginB" name={`${tickerB} net margin (%)`} stroke={chart.series[1]} strokeDasharray="5 4" strokeWidth={2} dot={false} activeDot={{ r: 4 }} connectNulls={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
    );
  };

  return (
    <div className={`max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 ${className}`}>
      <div className="flex items-center justify-between mb-4">
        {onBack ? (
          <button
            type="button"
            onClick={onBack}
            className="inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-zinc-600 transition-colors duration-150 hover:text-brand-600 dark:hover:text-brand-300"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Back to Search</span>
          </button>
        ) : (
          <span />
        )}
        <Disclaimer className="hidden md:flex" />
      </div>

      <h1 className="text-xl sm:text-2xl font-semibold tracking-tight text-zinc-900 mb-4">Compare Companies</h1>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4">
        <CompanyPicker id="compare-a" label="Company A" selected={companyA} onSelect={(c) => { setCompanyA(c); setSelectedFy(null); }} />
        <CompanyPicker id="compare-b" label="Company B" selected={companyB} onSelect={(c) => { setCompanyB(c); setSelectedFy(null); }} />
      </div>

      <Disclaimer className="mb-4 md:hidden" />

      {!bothSelected && (
        <div className="p-8 text-center bg-surface rounded-xl border border-zinc-200 text-sm text-zinc-500">
          Pick two companies to compare them side by side.
        </div>
      )}

      {bothSelected && loading && (
        <div className="p-12 text-center bg-surface rounded-xl border border-zinc-200 shadow-card">
          <RefreshCw className="w-8 h-8 animate-spin text-indigo-600 mx-auto mb-3" />
          <p className="text-sm font-medium text-zinc-700">Loading financials…</p>
        </div>
      )}

      {bothSelected && loadError && !loading && (
        <div className="p-6 bg-rose-50 border border-rose-200 rounded-xl text-rose-700 text-sm" role="alert">
          <div className="flex items-center gap-2 font-semibold">
            <AlertCircle className="w-5 h-5 text-rose-600" />
            <span>Unable to load comparison data</span>
          </div>
          <p className="mt-1">{loadError}</p>
        </div>
      )}

      {bothSelected && ready && (
        <div className="space-y-6">
          {years.length === 0 ? (
            <div className="p-6 bg-amber-50 border border-amber-200 rounded-xl text-amber-800 text-sm">
              {tickerA} and {tickerB} have no fiscal years in common.
            </div>
          ) : (
            <>
              <div className="flex items-center gap-1.5 bg-surface border border-zinc-200 rounded-lg p-1.5 w-fit">
                <label htmlFor="compare-fy" className="text-xs font-semibold text-zinc-500 uppercase px-1">
                  Fiscal Year:
                </label>
                <select
                  id="compare-fy"
                  value={activeFy ?? ''}
                  onChange={(e) => setSelectedFy(Number(e.target.value))}
                  className="bg-surface border border-zinc-300 rounded-md px-2.5 py-1 text-sm font-semibold text-zinc-800 transition-[border-color,box-shadow] duration-150 hover:border-brand-300 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/40"
                >
                  {years.map((y) => (
                    <option key={y} value={y}>
                      FY {y}
                    </option>
                  ))}
                </select>
              </div>
              {renderRatios()}
              {renderScores()}
            </>
          )}
          {renderChart()}
        </div>
      )}
    </div>
  );
};

export default Compare;
