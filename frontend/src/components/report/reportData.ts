/**
 * Pure helpers shared by the report figures. No React here, so every rule can be unit tested.
 * Values come from CompanyFinancialsResponse (facts[fy][item].value, ratios[fy][key]) and
 * are read only when the backend status is "ok" (or the fact is a finite number).
 */
import type { CompanyFinancialsResponse, RatioValueResponse } from '../../api';
import { formatCompactCurrency } from '../KpiCards';
import { formatRatioValue } from '../RatioTable';

export const SOURCE_CAPTION = 'Source: SEC filings (XBRL) · computed ratios';
export const TREND_YEARS = 5;

export type Financials = CompanyFinancialsResponse | null | undefined;
export type Direction = 'up' | 'down' | 'flat';
/** Which direction of change is favourable. 'neutral' means no judgement (no colour). */
export type GoodWhen = 'higher' | 'lower' | 'neutral';
export type Tone = 'good' | 'bad' | 'neutral';

export const finiteOrNull = (v: unknown): number | null =>
  typeof v === 'number' && Number.isFinite(v) ? v : null;

export const fyLabel = (fy: number): string => `FY${fy}`;

/** Up to `count` fiscal years ending at `fy` (inclusive), ascending. */
export function recentYears(financials: Financials, fy: number, count: number = TREND_YEARS): number[] {
  const years = Array.from(new Set(financials?.fiscal_years ?? []))
    .filter((y) => y <= fy)
    .sort((a, b) => a - b);
  return years.slice(Math.max(0, years.length - count));
}

/** Ratio value for a fiscal year, or null when missing, not `ok`, or non-finite. */
export function ratioValue(financials: Financials, fy: number, key: string): number | null {
  const rv: RatioValueResponse | undefined = financials?.ratios?.[fy]?.[key];
  if (!rv || rv.status !== 'ok') return null;
  return finiteOrNull(rv.value);
}

/** Statement fact value (raw units, USD for money items), or null. */
export function factValue(financials: Financials, fy: number, item: string): number | null {
  return finiteOrNull(financials?.facts?.[fy]?.[item]?.value);
}

export function ratioSeries(financials: Financials, years: readonly number[], key: string): Array<number | null> {
  return years.map((fy) => ratioValue(financials, fy, key));
}

export function factSeries(financials: Financials, years: readonly number[], item: string): Array<number | null> {
  return years.map((fy) => factValue(financials, fy, item));
}

export function hasAnyValue(values: ReadonlyArray<number | null | undefined>): boolean {
  return values.some((v) => finiteOrNull(v) !== null);
}

/** True when any of the given ratio keys has a value in any of the years. */
export function anyRatioValue(financials: Financials, years: readonly number[], keys: readonly string[]): boolean {
  return keys.some((key) => hasAnyValue(ratioSeries(financials, years, key)));
}

/**
 * Display string for a value. USD is compact ($1.23B), pct gets a percent sign,
 * x a multiple, days a day count. Null or non-finite renders as an em dash.
 */
export function formatValue(value: number | null | undefined, unit: string): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  const u = unit.toLowerCase();
  if (u === 'usd' || u === '$') return formatCompactCurrency(value);
  if (u === 'num') return value.toFixed(2);
  return formatRatioValue(value, unit);
}

/** Direction between two values, or null when either is missing. */
export function directionOf(cur: number | null, prev: number | null): Direction | null {
  if (cur === null || prev === null) return null;
  if (cur > prev) return 'up';
  if (cur < prev) return 'down';
  return 'flat';
}

/** Favourable, unfavourable or neutral reading of a change. */
export function toneFor(direction: Direction, goodWhen: GoodWhen): Tone {
  if (direction === 'flat' || goodWhen === 'neutral') return 'neutral';
  return (direction === 'up') === (goodWhen === 'higher') ? 'good' : 'bad';
}

const signed = (n: number, digits: number): string =>
  `${n > 0 ? '+' : n < 0 ? '-' : ''}${Math.abs(n).toFixed(digits)}`;

export interface DeltaInfo {
  /** Chip text, e.g. "+12.3% YoY", "+1.2 pp YoY", "+0.10x YoY". */
  text: string;
  direction: Direction;
}

/**
 * Year-over-year change for a chip. USD is a percent change, pct is percentage points,
 * x and days are absolute. Returns null when the comparison is undefined.
 */
export function deltaInfo(cur: number | null, prev: number | null, unit: string): DeltaInfo | null {
  const direction = directionOf(cur, prev);
  if (cur === null || prev === null || direction === null) return null;
  const diff = cur - prev;
  const u = unit.toLowerCase();
  let text: string;
  if (u === 'usd' || u === '$') {
    if (prev === 0) return null;
    text = `${signed((diff / Math.abs(prev)) * 100, 1)}% YoY`;
  } else if (u === 'pct') {
    text = `${signed(diff, 1)} pp YoY`;
  } else if (u === 'x') {
    text = `${signed(diff, 2)}x YoY`;
  } else if (u === 'days') {
    text = `${signed(diff, 1)} days YoY`;
  } else {
    text = `${signed(diff, 2)} YoY`;
  }
  return { text, direction };
}

/** Chip colour classes per tone. Colour is always paired with an arrow or sign in the text. */
export const TONE_CHIP: Record<Tone, string> = {
  good: 'bg-emerald-50 text-emerald-700 ring-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:ring-emerald-500/30',
  bad: 'bg-rose-50 text-rose-700 ring-rose-200 dark:bg-rose-500/15 dark:text-rose-300 dark:ring-rose-500/30',
  neutral: 'bg-zinc-100 text-zinc-700 ring-zinc-200',
};

/** Icon text colour per tone (used beside table values). */
export const TONE_TEXT: Record<Tone, string> = {
  good: 'text-emerald-700 dark:text-emerald-300',
  bad: 'text-rose-700 dark:text-rose-300',
  neutral: 'text-zinc-600',
};

/**
 * Bar heights (percent of the row maximum) for sparkline-style mini bars.
 * Null entries render no bar. Uses absolute magnitudes so the scale is comparable.
 */
export function barHeights(values: ReadonlyArray<number | null>): Array<number | null> {
  const magnitudes = values.map((v) => finiteOrNull(v));
  const max = Math.max(0, ...magnitudes.filter((m): m is number => m !== null).map((m) => Math.abs(m)));
  return magnitudes.map((m) => {
    if (m === null || max === 0) return null;
    return Math.max(6, Math.round((Math.abs(m) / max) * 100));
  });
}
