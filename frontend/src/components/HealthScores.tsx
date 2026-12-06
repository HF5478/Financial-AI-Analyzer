import React, { useId, useState } from 'react';
import { ScoreResult } from '../api';
import {
  ShieldAlert,
  ShieldCheck,
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  CheckCircle2,
  XCircle,
  HelpCircle,
} from 'lucide-react';

interface HealthScoresProps {
  scores?: Record<string, ScoreResult>;
  loading?: boolean;
  error?: string | null;
  fy?: number;
  className?: string;
}

type BadgeTone = 'green' | 'amber' | 'orange' | 'red' | 'gray';

const TONE_CLASSES: Record<BadgeTone, string> = {
  green: 'bg-emerald-100 text-emerald-800 ring-1 ring-inset ring-emerald-200',
  amber: 'bg-amber-100 text-amber-800 ring-1 ring-inset ring-amber-200',
  orange: 'bg-orange-100 text-orange-800 ring-1 ring-inset ring-orange-200',
  red: 'bg-rose-100 text-rose-800 ring-1 ring-inset ring-rose-200',
  gray: 'bg-zinc-100 text-zinc-700 ring-1 ring-inset ring-zinc-200',
};

/**
 * Stroke gradient stops for the score rings, matched to the badge tone. Hex values because SVG
 * gradient stops cannot use Tailwind classes. Same hues as the badge palette.
 */
const GAUGE_STOPS: Record<BadgeTone, [string, string]> = {
  green: ['#34d399', '#14b8a6'], // emerald-400 → teal-500
  amber: ['#fcd34d', '#fb923c'], // amber-300 → orange-400
  orange: ['#fb923c', '#f43f5e'], // orange-400 → rose-500
  red: ['#fb7185', '#c026d3'], // rose-400 → fuchsia-600
  gray: ['#d4d4d8', '#a1a1aa'], // zinc-300 → zinc-400
};

const GAUGE_RADIUS = 28;

const StatusBadge: React.FC<{ tone: BadgeTone; children: React.ReactNode; testId?: string }> = ({
  tone,
  children,
  testId,
}) => (
  <span
    data-testid={testId}
    className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold shadow-sm ${TONE_CLASSES[tone]}`}
  >
    {children}
  </span>
);

/**
 * Decorative 0–1 ring beside a score. The numeric value and badge carry the meaning, so the ring is
 * hidden from assistive tech. The sweep is a CSS animation (`.gauge-ring-fill` in index.css) that is
 * disabled under prefers-reduced-motion, where the ring renders at its final offset.
 */
const Gauge: React.FC<{ fraction: number | null; tone: BadgeTone; className?: string }> = ({
  fraction,
  tone,
  className = '',
}) => {
  const gradientId = `gauge-${useId().replace(/:/g, '')}`;
  const pct = fraction === null || !Number.isFinite(fraction) ? 0 : Math.min(1, Math.max(0, fraction));
  const [from, to] = GAUGE_STOPS[tone];
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 72 72"
      width={56}
      height={56}
      className={`shrink-0 ${className}`}
    >
      <defs>
        <linearGradient id={gradientId} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor={from} />
          <stop offset="100%" stopColor={to} />
        </linearGradient>
      </defs>
      <circle cx="36" cy="36" r={GAUGE_RADIUS} fill="none" strokeWidth="7" className="stroke-zinc-200" />
      {/* pathLength=100 makes the dash arithmetic percentage-based; keyed so each new value re-sweeps. */}
      <circle
        key={pct}
        cx="36"
        cy="36"
        r={GAUGE_RADIUS}
        fill="none"
        strokeWidth="7"
        stroke={`url(#${gradientId})`}
        strokeLinecap={pct > 0 ? 'round' : 'butt'}
        pathLength={100}
        strokeDasharray="100 100"
        strokeDashoffset={100 - pct * 100}
        transform="rotate(-90 36 36)"
        className="gauge-ring-fill"
      />
    </svg>
  );
};

const DECHOW_LABELS: Record<string, { tone: BadgeTone; text: string }> = {
  normal: { tone: 'green', text: 'Normal (< 1.0)' },
  above_normal: { tone: 'amber', text: 'Above Normal (1.0 – 1.85)' },
  substantial: { tone: 'orange', text: 'Substantial (1.85 – 2.45)' },
  high: { tone: 'red', text: 'High (≥ 2.45)' },
};

const CHS_LABELS: Record<string, { tone: BadgeTone; text: string }> = {
  low: { tone: 'green', text: 'Low (< 50th pct)' },
  moderate: { tone: 'amber', text: 'Moderate (50–90th pct)' },
  elevated: { tone: 'orange', text: 'Elevated (90–97.5th pct)' },
  high: { tone: 'red', text: 'High (≥ 97.5th pct)' },
};

/** Failure probability as a percent with enough digits to read tiny large-cap values (e.g. 0.0123%). */
export const formatProbabilityPct = (p: number): string => {
  const pct = p * 100;
  const digits = pct >= 10 ? 1 : pct >= 1 ? 2 : 4;
  return `${pct.toFixed(digits)}%`;
};

const fmtComponent = (v: number | null | undefined, digits = 4): string =>
  v === null || v === undefined ? '—' : v.toFixed(digits);

const CHS_INPUTS: Array<{ key: string; label: string; digits?: number }> = [
  { key: 'NIMTAAVG', label: 'NIMTAAVG (weighted NI / MTA)' },
  { key: 'TLMTA', label: 'TLMTA (liabilities / MTA)' },
  { key: 'EXRETAVG', label: 'EXRETAVG (weighted excess return)' },
  { key: 'SIGMA', label: 'SIGMA (3-mo daily volatility, annualised)' },
  { key: 'RSIZE', label: 'RSIZE (log size vs S&P 500)' },
  { key: 'CASHMTA', label: 'CASHMTA (cash / MTA)' },
  { key: 'MB', label: 'MB (market-to-book)', digits: 2 },
  { key: 'PRICE', label: 'PRICE (log min(price, 15))' },
  { key: 'logit_x', label: 'Logit x' },
];

const NotesList: React.FC<{ notes?: string[] }> = ({ notes }) => (
  <>
    {notes?.map((note, i) => (
      <p key={i} className="text-2xs text-zinc-500 mt-1">
        {note}
      </p>
    ))}
  </>
);

const DechowCard: React.FC<{ result?: ScoreResult; loading: boolean }> = ({ result, loading }) => {
  const [open, setOpen] = useState(false);
  const ok = !!result && result.status === 'ok' && result.value !== null;
  const meta = ok && result?.label ? DECHOW_LABELS[result.label] : undefined;
  const comps = Object.entries(result?.components ?? {}).filter(
    ([k, v]) => v !== null && !k.startsWith('defaulted_') && !k.startsWith('fallback_')
  );
  return (
    <div
      data-testid="dechow-card"
      className={`bg-surface rounded-2xl border border-zinc-200 shadow-card p-5 sm:p-6 flex flex-col justify-between transition-shadow duration-200 hover:shadow-pop ${loading ? 'animate-pulse motion-reduce:animate-none' : ''}`}
    >
      <div>
        <div className="flex items-center justify-between mb-3">
          <span className="text-xs font-semibold tracking-wider text-zinc-500 uppercase">Misstatement Risk</span>
          {ok && meta ? (
            <StatusBadge tone={meta.tone} testId="dechow-badge">{meta.text}</StatusBadge>
          ) : (
            <StatusBadge tone="gray" testId="dechow-badge">
              {result?.status === 'undefined' ? 'Undefined' : 'Missing Data'}
            </StatusBadge>
          )}
        </div>
        <h3 className="text-xl font-semibold tracking-tight text-zinc-900 mb-1">Dechow F-Score</h3>
        <p className="text-xs text-zinc-500 mb-4">
          Dechow et al. (2011) misstatement risk relative to base rate; 1.0 = average firm
        </p>
        <div className="flex items-baseline gap-2 mb-2">
          <span className="text-3xl font-semibold tracking-tight num text-zinc-900" data-testid="dechow-value">
            {ok ? result!.value!.toFixed(2) : '—'}
          </span>
          {ok && result?.label && (
            <span className="text-xs text-zinc-500 font-medium capitalize">{result.label.replace('_', ' ')}</span>
          )}
          <Gauge className="ml-auto self-center" fraction={ok ? result!.value! / 3.5 : null} tone={meta?.tone ?? 'gray'} />
        </div>
        <NotesList notes={result?.notes} />
      </div>
      <div className="pt-4 border-t border-zinc-100">
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          className="w-full inline-flex items-center justify-between rounded-md py-0.5 text-xs font-medium text-indigo-600 hover:text-indigo-800 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2"
        >
          <span>{open ? 'Hide Dechow Components' : 'View Dechow Components'}</span>
          {open ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </button>
        {open && (
          <ul className="mt-3 space-y-1" data-testid="dechow-components">
            {comps.length === 0 && <li className="text-2xs text-zinc-500">No components available.</li>}
            {comps.map(([k, v]) => (
              <li key={k} className="flex justify-between text-2xs font-mono text-zinc-700">
                <span>{k}</span>
                <span>{fmtComponent(v)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
};

const ChsCard: React.FC<{ result?: ScoreResult; loading: boolean }> = ({ result, loading }) => {
  const [open, setOpen] = useState(false);
  const ok = !!result && result.status === 'ok' && result.value !== null;
  const meta = ok && result?.label ? CHS_LABELS[result.label] : undefined;
  const pctAll = result?.components?.['percentile_all'];
  const pctPeers = result?.components?.['percentile_peers'];
  const tableN = result?.components?.['table_n'];
  const peerN = result?.components?.['peer_n'];
  return (
    <div
      data-testid="chs-card"
      className={`bg-surface rounded-2xl border border-zinc-200 shadow-card p-5 sm:p-6 flex flex-col justify-between transition-shadow duration-200 hover:shadow-pop ${loading ? 'animate-pulse motion-reduce:animate-none' : ''}`}
    >
      <div>
        <div className="flex items-center justify-between mb-3">
          <span className="text-xs font-semibold tracking-wider text-zinc-500 uppercase">Failure Probability</span>
          {ok && meta ? (
            <StatusBadge tone={meta.tone} testId="chs-badge">{meta.text}</StatusBadge>
          ) : ok ? (
            <StatusBadge tone="gray" testId="chs-badge">No Percentile Table</StatusBadge>
          ) : (
            <StatusBadge tone="gray" testId="chs-badge">
              {result?.status === 'undefined' ? 'Undefined' : 'Missing Data'}
            </StatusBadge>
          )}
        </div>
        <h3 className="text-xl font-semibold tracking-tight text-zinc-900 mb-1">CHS Distress Risk</h3>
        <p className="text-xs text-zinc-500 mb-4">
          Campbell–Hilscher–Szilagyi (2008) 12-month failure probability from accounting + market data. Absolute
          levels are tiny for large caps; compare percentiles.
        </p>
        <div className="flex items-baseline gap-2 mb-2">
          <span className="text-3xl font-semibold tracking-tight num text-zinc-900" data-testid="chs-value">
            {ok ? formatProbabilityPct(result!.value!) : '—'}
          </span>
          {ok && <span className="text-xs text-zinc-500 font-medium">12-month failure probability</span>}
          <Gauge className="ml-auto self-center" fraction={ok && typeof pctAll === 'number' ? pctAll / 100 : null} tone={meta?.tone ?? 'gray'} />
        </div>
        {ok && (pctAll !== undefined && pctAll !== null) && (
          <div className="text-xs text-zinc-700 space-y-0.5 mb-1" data-testid="chs-percentiles">
            <div>
              vs coverage: <strong>{pctAll.toFixed(1)}th percentile</strong>
              {tableN ? ` (n=${Math.round(tableN)})` : ''}
            </div>
            {pctPeers !== undefined && pctPeers !== null && (
              <div>
                vs peers: <strong>{pctPeers.toFixed(1)}th percentile</strong>
                {peerN ? ` (n=${Math.round(peerN)})` : ''}
              </div>
            )}
          </div>
        )}
        <NotesList notes={result?.notes} />
      </div>
      <div className="pt-4 border-t border-zinc-100">
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          className="w-full inline-flex items-center justify-between rounded-md py-0.5 text-xs font-medium text-indigo-600 hover:text-indigo-800 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2"
        >
          <span>{open ? 'Hide CHS Inputs' : 'View CHS Inputs'}</span>
          {open ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </button>
        {open && (
          <ul className="mt-3 space-y-1" data-testid="chs-inputs">
            {CHS_INPUTS.map(({ key, label, digits }) => (
              <li key={key} className="flex justify-between gap-2 text-2xs font-mono text-zinc-700">
                <span>{label}</span>
                <span>{fmtComponent(result?.components?.[key], digits)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
};

export const HealthScores: React.FC<HealthScoresProps> = ({
  scores = {},
  loading = false,
  error = null,
  fy,
  className = '',
}) => {
  const [expandedCards, setExpandedCards] = useState<Record<string, boolean>>({
    altman: false,
    piotroski: false,
    beneish: false,
  });

  const toggleExpand = (card: string) => {
    setExpandedCards((prev) => ({ ...prev, [card]: !prev[card] }));
  };

  const altman = scores['altman_z2'];
  const piotroski = scores['piotroski_f'];
  const beneish = scores['beneish_m'];
  const dechow = scores['dechow_f'];
  const chs = scores['chs'];

  // Gauge inputs and tones (visual only; mirror the badge logic below).
  const okNum = (r?: ScoreResult): number | null =>
    r && r.status === 'ok' && r.value !== null && Number.isFinite(r.value) ? r.value : null;
  const altmanV = okNum(altman);
  const piotroskiV = okNum(piotroski);
  const beneishV = okNum(beneish);
  const altmanTone: BadgeTone =
    altmanV === null || altman?.label === 'not_meaningful'
      ? 'gray'
      : altman?.label === 'safe'
      ? 'green'
      : altman?.label === 'grey'
      ? 'amber'
      : 'red';
  const piotroskiTone: BadgeTone =
    piotroskiV === null ? 'gray' : piotroski?.label === 'strong' ? 'green' : piotroski?.label === 'moderate' ? 'amber' : 'red';
  const beneishTone: BadgeTone = beneishV === null ? 'gray' : beneish?.label === 'possible_manipulator' ? 'red' : 'green';

  // --------------------------------------------------------------------------
  // Altman Z'' Helpers
  // --------------------------------------------------------------------------
  const getAltmanBadge = (result?: ScoreResult) => {
    if (!result || result.status !== 'ok' || result.value === null) {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-zinc-100 text-zinc-700">
          {result?.status === 'undefined' ? 'Undefined' : 'Missing Data'}
        </span>
      );
    }
    if (result.label === 'not_meaningful') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-zinc-100 text-zinc-700">
          <HelpCircle className="w-3.5 h-3.5 text-zinc-500" />
          Not Meaningful
        </span>
      );
    }
    if (result.label === 'safe') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800 ring-1 ring-inset ring-emerald-200 shadow-sm">
          <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
          Safe Zone (&gt; 2.60)
        </span>
      );
    }
    if (result.label === 'grey') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-100 text-amber-800 ring-1 ring-inset ring-amber-200 shadow-sm">
          <AlertTriangle className="w-3.5 h-3.5 text-amber-600" />
          Grey Zone (1.10 – 2.60)
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-rose-100 text-rose-800 ring-1 ring-inset ring-rose-200 shadow-sm">
        <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
        Distress Zone (&lt; 1.10)
      </span>
    );
  };

  // --------------------------------------------------------------------------
  // Piotroski F Helpers
  // --------------------------------------------------------------------------
  const getPiotroskiBadge = (result?: ScoreResult) => {
    if (!result || result.status !== 'ok' || result.value === null) {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-zinc-100 text-zinc-700">
          {result?.status === 'undefined' ? 'Undefined' : 'Missing Data'}
        </span>
      );
    }
    if (result.label === 'strong') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800 ring-1 ring-inset ring-emerald-200 shadow-sm">
          <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
          Strong (7–9)
        </span>
      );
    }
    if (result.label === 'moderate') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-100 text-amber-800 ring-1 ring-inset ring-amber-200 shadow-sm">
          <AlertTriangle className="w-3.5 h-3.5 text-amber-600" />
          Moderate (4–6)
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-rose-100 text-rose-800 ring-1 ring-inset ring-rose-200 shadow-sm">
        <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
        Weak (0–3)
      </span>
    );
  };

  // --------------------------------------------------------------------------
  // Beneish M Helpers
  // --------------------------------------------------------------------------
  const getBeneishBadge = (result?: ScoreResult) => {
    if (!result || result.status !== 'ok' || result.value === null) {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-zinc-100 text-zinc-700">
          {result?.status === 'undefined' ? 'Undefined' : 'Missing Data'}
        </span>
      );
    }
    if (result.label === 'possible_manipulator') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-rose-100 text-rose-800 ring-1 ring-inset ring-rose-200 shadow-sm">
          <AlertTriangle className="w-3.5 h-3.5 text-rose-600" />
          Possible Manipulator (&gt; −1.78)
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800 ring-1 ring-inset ring-emerald-200 shadow-sm">
        <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
        Unlikely Manipulator (≤ −1.78)
      </span>
    );
  };

  const piotroskiSignalLabels: Record<string, { label: string; desc: string; category: string }> = {
    roa: {
      category: 'Profitability',
      label: 'Positive ROA',
      desc: 'Return on Assets (Net Income / Total Assets) > 0',
    },
    cfo: {
      category: 'Profitability',
      label: 'Positive CFO',
      desc: 'Operating Cash Flow > 0',
    },
    delta_roa: {
      category: 'Profitability',
      label: 'ROA YoY Growth',
      desc: 'Current year ROA > Prior year ROA',
    },
    accrual: {
      category: 'Profitability',
      label: 'Quality of Earnings',
      desc: 'Cash Flow from Operations > Net Income',
    },
    delta_leverage: {
      category: 'Leverage & Liquidity',
      label: 'Decreasing Leverage',
      desc: 'Long-term Debt / Avg Assets < Prior year ratio (or no debt)',
    },
    delta_current_ratio: {
      category: 'Leverage & Liquidity',
      label: 'Improving Liquidity',
      desc: 'Current Ratio > Prior year Current Ratio',
    },
    no_dilution: {
      category: 'Leverage & Liquidity',
      label: 'No Share Dilution',
      desc: 'Shares Outstanding <= Prior year shares',
    },
    delta_gross_margin: {
      category: 'Efficiency',
      label: 'Gross Margin Expansion',
      desc: 'Gross Margin > Prior year Gross Margin',
    },
    delta_asset_turnover: {
      category: 'Efficiency',
      label: 'Asset Turnover Expansion',
      desc: 'Asset Turnover (Revenue / Assets) > Prior year',
    },
  };

  const beneishVarLabels: Record<string, { name: string; desc: string; weight: string }> = {
    DSRI: {
      name: 'Days Sales in Receivables Index',
      desc: 'Ratio of receivables-to-sales YoY',
      weight: '+0.920',
    },
    GMI: {
      name: 'Gross Margin Index',
      desc: 'Prior gross margin / Current gross margin',
      weight: '+0.528',
    },
    AQI: {
      name: 'Asset Quality Index',
      desc: 'Non-current, non-PPE asset proportion YoY',
      weight: '+0.404',
    },
    SGI: {
      name: 'Sales Growth Index',
      desc: 'Revenue growth YoY',
      weight: '+0.892',
    },
    DEPI: {
      name: 'Depreciation Index',
      desc: 'Prior depreciation rate / Current depreciation rate',
      weight: '+0.115',
    },
    SGAI: {
      name: 'SGA Expenses Index',
      desc: 'Sales, General & Admin expense ratio YoY',
      weight: '−0.172',
    },
    LVGI: {
      name: 'Leverage Index',
      desc: 'Total liabilities / Total assets YoY',
      weight: '−0.327',
    },
    TATA: {
      name: 'Total Accruals to Total Assets',
      desc: '(Net Income − Operating Cash Flow) / Total Assets',
      weight: '+4.679',
    },
  };

  return (
    <div className={`space-y-6 ${className}`}>
      {/* Header Banner */}
      <div className="flex items-center justify-between pb-2 border-b border-zinc-100">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-zinc-900">Health Scores</h2>
          <p className="text-xs text-zinc-500 mt-0.5">
            Composite indicators for bankruptcy risk, fundamental strength, earnings manipulation, and misstatement risk.
          </p>
        </div>
        {fy && (
          <span className="text-xs font-semibold px-2.5 py-1 rounded-md bg-gradient-to-r from-indigo-500 to-violet-500 text-white shadow-sm">
            FY {fy}
          </span>
        )}
      </div>

      {error && (
        <div className="bg-rose-50 border border-rose-200 rounded-xl p-4 text-rose-800">
          <div className="flex items-center gap-2 font-semibold text-sm mb-1">
            <AlertTriangle className="w-4 h-4 text-rose-600" />
            <span>Error loading health scores</span>
          </div>
          <p className="text-xs text-rose-600">{error}</p>
        </div>
      )}

      {/* Cards Row */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
        {/* CARD 1: Altman Z''-Score */}
        <div className={`bg-surface rounded-2xl border border-zinc-200 shadow-card p-5 sm:p-6 flex flex-col justify-between transition-shadow duration-200 hover:shadow-pop ${loading ? 'animate-pulse motion-reduce:animate-none' : ''}`}>
          <div>
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-semibold tracking-wider text-zinc-500 uppercase">
                Bankruptcy Risk
              </span>
              {getAltmanBadge(altman)}
            </div>

            <h3 className="text-xl font-semibold tracking-tight text-zinc-900 mb-1">Altman Z''-Score</h3>
            <p className="text-xs text-zinc-500 mb-4">
              Book-equity non-manufacturer model
            </p>

            <div className="flex items-baseline gap-2 mb-2">
              <span className="text-3xl font-semibold tracking-tight num text-zinc-900">
                {altman?.value !== null && altman?.value !== undefined ? altman.value.toFixed(2) : '—'}
              </span>
              {altman?.value !== null && altman?.value !== undefined && (
                <span className="text-xs text-zinc-500 font-medium">
                  {altman.label === 'not_meaningful'
                    ? 'Not Meaningful'
                    : altman.label === 'safe'
                    ? 'Safe Zone'
                    : altman.label === 'grey'
                    ? 'Grey Zone'
                    : 'Distress Zone'}
                </span>
              )}
              <Gauge className="ml-auto self-center" fraction={altmanV === null ? null : (altmanV + 2) / 10} tone={altmanTone} />
            </div>
            {altman?.notes?.map((note, i) => (
              <p key={i} className="text-2xs text-zinc-500 mt-1">{note}</p>
            ))}
          </div>

          <div className="pt-4 border-t border-zinc-100">
            <button
              type="button"
              onClick={() => toggleExpand('altman')}
              className="w-full inline-flex items-center justify-between rounded-md py-0.5 text-xs font-medium text-indigo-600 hover:text-indigo-800 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2"
            >
              <span>{expandedCards.altman ? 'Hide Components' : 'View Components & Formula'}</span>
              {expandedCards.altman ? (
                <ChevronUp className="w-4 h-4" />
              ) : (
                <ChevronDown className="w-4 h-4" />
              )}
            </button>
          </div>
        </div>

        <ChsCard result={chs} loading={loading} />

        {/* CARD 2: Piotroski F-Score */}
        <div className={`bg-surface rounded-2xl border border-zinc-200 shadow-card p-5 sm:p-6 flex flex-col justify-between transition-shadow duration-200 hover:shadow-pop ${loading ? 'animate-pulse motion-reduce:animate-none' : ''}`}>
          <div>
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-semibold tracking-wider text-zinc-500 uppercase">
                Financial Strength
              </span>
              {getPiotroskiBadge(piotroski)}
            </div>

            <h3 className="text-xl font-semibold tracking-tight text-zinc-900 mb-1">Piotroski F-Score</h3>
            <p className="text-xs text-zinc-500 mb-4">
              Fundamental strength across 9 binary signals
            </p>

            <div className="flex items-baseline gap-2 mb-2">
              <span className="text-3xl font-semibold tracking-tight num text-zinc-900">
                {piotroski?.value !== null && piotroski?.value !== undefined
                  ? `${Math.round(piotroski.value)} / 9`
                  : '—'}
              </span>
              {piotroski?.value !== null && piotroski?.value !== undefined && (
                <span className="text-xs text-zinc-500 font-medium capitalize">
                  {piotroski.label || 'Score'}
                </span>
              )}
              <Gauge className="ml-auto self-center" fraction={piotroskiV === null ? null : piotroskiV / 9} tone={piotroskiTone} />
            </div>
            {piotroski?.notes?.map((note, i) => (
              <p key={i} className="text-2xs text-zinc-500 mt-1">{note}</p>
            ))}
          </div>

          <div className="pt-4 border-t border-zinc-100">
            <button
              type="button"
              onClick={() => toggleExpand('piotroski')}
              className="w-full inline-flex items-center justify-between rounded-md py-0.5 text-xs font-medium text-indigo-600 hover:text-indigo-800 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2"
            >
              <span>{expandedCards.piotroski ? 'Hide 9 Signals' : 'View All 9 Signals'}</span>
              {expandedCards.piotroski ? (
                <ChevronUp className="w-4 h-4" />
              ) : (
                <ChevronDown className="w-4 h-4" />
              )}
            </button>
          </div>
        </div>

        {/* CARD 3: Beneish M-Score */}
        <div className={`bg-surface rounded-2xl border border-zinc-200 shadow-card p-5 sm:p-6 flex flex-col justify-between transition-shadow duration-200 hover:shadow-pop ${loading ? 'animate-pulse motion-reduce:animate-none' : ''}`}>
          <div>
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-semibold tracking-wider text-zinc-500 uppercase">
                Forensic Forewarning
              </span>
              {getBeneishBadge(beneish)}
            </div>

            <h3 className="text-xl font-semibold tracking-tight text-zinc-900 mb-1">Beneish M-Score</h3>
            <p className="text-xs text-zinc-500 mb-4">
              Earnings manipulation detection (8 variables)
            </p>

            <div className="flex items-baseline gap-2 mb-2">
              <span className="text-3xl font-semibold tracking-tight num text-zinc-900">
                {beneish?.value !== null && beneish?.value !== undefined ? beneish.value.toFixed(2) : '—'}
              </span>
              {beneish?.value !== null && beneish?.value !== undefined && (
                <span className="text-xs text-zinc-500 font-medium">
                  {beneish.label === 'possible_manipulator' ? 'Anomaly Flagged' : 'Low Manipulation Risk'}
                </span>
              )}
              <Gauge className="ml-auto self-center" fraction={beneishV === null ? null : (beneishV + 4) / 4} tone={beneishTone} />
            </div>
            {beneish?.notes?.map((note, i) => (
              <p key={i} className="text-2xs text-zinc-500 mt-1">{note}</p>
            ))}
          </div>

          <div className="pt-4 border-t border-zinc-100">
            <button
              type="button"
              onClick={() => toggleExpand('beneish')}
              className="w-full inline-flex items-center justify-between rounded-md py-0.5 text-xs font-medium text-indigo-600 hover:text-indigo-800 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2"
            >
              <span>{expandedCards.beneish ? 'Hide 8 Variables' : 'View 8 Forensic Variables'}</span>
              {expandedCards.beneish ? (
                <ChevronUp className="w-4 h-4" />
              ) : (
                <ChevronDown className="w-4 h-4" />
              )}
            </button>
          </div>
        </div>

        <DechowCard result={dechow} loading={loading} />
      </div>

      {/* Expanded Breakdown Section 1: Altman Z'' */}
      {expandedCards.altman && (
        <div className="bg-surface rounded-2xl border border-zinc-200 shadow-card p-5 sm:p-6">
          <div className="flex items-center justify-between mb-4 pb-3 border-b border-zinc-100">
            <div>
              <h4 className="text-base font-semibold tracking-tight text-zinc-900">Altman Z″ Component Breakdown</h4>
              <p className="text-xs text-zinc-500">
                Formula: <span className="font-mono font-medium">Z″ = 6.56·X1 + 3.26·X2 + 6.72·X3 + 1.05·X4</span>
              </p>
            </div>
            <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-zinc-100 text-zinc-700">
              FY {fy ?? ''}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="p-4 rounded-xl bg-gradient-to-br from-zinc-50 to-surface border border-zinc-200 shadow-card transition-shadow duration-200 hover:shadow-pop">
              <div className="text-xs font-semibold text-zinc-500 mb-1">X1: Working Capital / Assets</div>
              <div className="text-lg num font-semibold text-zinc-900 mb-1">
                {altman?.components?.['X1'] !== null && altman?.components?.['X1'] !== undefined
                  ? altman.components['X1'].toFixed(4)
                  : '—'}
              </div>
              <p className="text-2xs text-zinc-500">(Current Assets − Current Liab.) / Total Assets</p>
            </div>

            <div className="p-4 rounded-xl bg-gradient-to-br from-zinc-50 to-surface border border-zinc-200 shadow-card transition-shadow duration-200 hover:shadow-pop">
              <div className="text-xs font-semibold text-zinc-500 mb-1">X2: Retained Earnings / Assets</div>
              <div className="text-lg num font-semibold text-zinc-900 mb-1">
                {altman?.components?.['X2'] !== null && altman?.components?.['X2'] !== undefined
                  ? altman.components['X2'].toFixed(4)
                  : '—'}
              </div>
              <p className="text-2xs text-zinc-500">Cumulative profitability proxy</p>
            </div>

            <div className="p-4 rounded-xl bg-gradient-to-br from-zinc-50 to-surface border border-zinc-200 shadow-card transition-shadow duration-200 hover:shadow-pop">
              <div className="text-xs font-semibold text-zinc-500 mb-1">X3: EBIT / Assets</div>
              <div className="text-lg num font-semibold text-zinc-900 mb-1">
                {altman?.components?.['X3'] !== null && altman?.components?.['X3'] !== undefined
                  ? altman.components['X3'].toFixed(4)
                  : '—'}
              </div>
              <p className="text-2xs text-zinc-500">Operating productivity of capital</p>
            </div>

            <div className="p-4 rounded-xl bg-gradient-to-br from-zinc-50 to-surface border border-zinc-200 shadow-card transition-shadow duration-200 hover:shadow-pop">
              <div className="text-xs font-semibold text-zinc-500 mb-1">X4: Book Equity / Liabilities</div>
              <div className="text-lg num font-semibold text-zinc-900 mb-1">
                {altman?.components?.['X4'] !== null && altman?.components?.['X4'] !== undefined
                  ? altman.components['X4'].toFixed(4)
                  : '—'}
              </div>
              <p className="text-2xs text-zinc-500">Solvency buffer prior to insolvency</p>
            </div>
          </div>
        </div>
      )}

      {/* Expanded Breakdown Section 2: Piotroski F */}
      {expandedCards.piotroski && (
        <div className="bg-surface rounded-2xl border border-zinc-200 shadow-card p-5 sm:p-6">
          <div className="flex items-center justify-between mb-4 pb-3 border-b border-zinc-100">
            <div>
              <h4 className="text-base font-semibold tracking-tight text-zinc-900">Piotroski F 9-Signal Scorecard</h4>
              <p className="text-xs text-zinc-500">
                Composite sum of binary indicators (0 or 1). Score ≥ 7 indicates high financial resilience.
              </p>
            </div>
            <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-zinc-100 text-zinc-700">
              Score: {piotroski?.value !== null && piotroski?.value !== undefined ? Math.round(piotroski.value) : 0} / 9
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
            {['Profitability', 'Leverage & Liquidity', 'Efficiency'].map((cat) => {
              const catSignals = Object.entries(piotroskiSignalLabels).filter(
                ([_, meta]) => meta.category === cat
              );
              return (
                <div key={cat} className="space-y-3">
                  <h5 className="text-xs font-semibold text-zinc-700 tracking-wider uppercase">{cat}</h5>
                  <div className="space-y-2">
                    {catSignals.map(([sigKey, meta]) => {
                      const sigVal = piotroski?.components?.[sigKey];
                      const passed = sigVal === 1.0;
                      return (
                        <div
                          key={sigKey}
                          className={`p-3 rounded-lg border flex items-start gap-3 ${
                            passed
                              ? 'bg-emerald-50/50 border-emerald-200'
                              : sigVal === 0.0
                              ? 'bg-rose-50/50 border-rose-200'
                              : 'bg-zinc-50 border-zinc-200'
                          }`}
                        >
                          <div className="mt-0.5">
                            {passed ? (
                              <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                            ) : sigVal === 0.0 ? (
                              <XCircle className="w-4 h-4 text-rose-500" />
                            ) : (
                              <HelpCircle className="w-4 h-4 text-zinc-500" />
                            )}
                          </div>
                          <div>
                            <div className="text-xs font-semibold text-zinc-900">{meta.label}</div>
                            <div className="text-2xs text-zinc-500">{meta.desc}</div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Expanded Breakdown Section 3: Beneish M */}
      {expandedCards.beneish && (
        <div className="bg-surface rounded-2xl border border-zinc-200 shadow-card p-5 sm:p-6">
          <div className="flex items-center justify-between mb-4 pb-3 border-b border-zinc-100">
            <div>
              <h4 className="text-base font-semibold tracking-tight text-zinc-900">Beneish M-Score Variables</h4>
              <p className="text-xs text-zinc-500 font-mono">
                M = −4.84 + 0.920·DSRI + 0.528·GMI + 0.404·AQI + 0.892·SGI + 0.115·DEPI − 0.172·SGAI + 4.679·TATA − 0.327·LVGI
              </p>
            </div>
            <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-zinc-100 text-zinc-700">
              Threshold: &gt; −1.78
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {Object.entries(beneishVarLabels).map(([varKey, meta]) => {
              const val = beneish?.components?.[varKey];
              return (
                <div key={varKey} className="p-4 rounded-xl bg-gradient-to-br from-zinc-50 to-surface border border-zinc-200 shadow-card transition-shadow duration-200 hover:shadow-pop">
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-xs font-semibold text-zinc-900">{varKey}</span>
                    <span className="text-2xs font-mono font-medium text-zinc-500">
                      Weight: {meta.weight}
                    </span>
                  </div>
                  <div className="text-lg num font-semibold text-zinc-900 mb-1">
                    {val !== null && val !== undefined ? val.toFixed(4) : '—'}
                  </div>
                  <div className="text-xs font-medium text-zinc-700">{meta.name}</div>
                  <div className="text-2xs text-zinc-500 mt-0.5">{meta.desc}</div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};

export default HealthScores;
