import { describe, it, expect } from 'vitest';
import {
  barHeights,
  deltaInfo,
  directionOf,
  factValue,
  formatValue,
  ratioValue,
  recentYears,
  toneFor,
} from './reportData';
import { makeEmptyFinancials, makeFinancials } from './testData';

describe('recentYears', () => {
  it('returns up to five years ending at fy, ascending', () => {
    const f = makeFinancials([2018, 2019, 2020, 2021, 2022, 2023, 2024]);
    expect(recentYears(f, 2024)).toEqual([2020, 2021, 2022, 2023, 2024]);
    expect(recentYears(f, 2022)).toEqual([2018, 2019, 2020, 2021, 2022]);
  });

  it('returns an empty list when there are no financials', () => {
    expect(recentYears(null, 2024)).toEqual([]);
    expect(recentYears(makeEmptyFinancials(), 2024)).toEqual([]);
  });
});

describe('ratioValue and factValue', () => {
  it('reads ok ratios and ignores missing or non-ok status', () => {
    const f = makeFinancials();
    expect(ratioValue(f, 2024, 'gross_margin')).toBe(44);
    expect(ratioValue(f, 2024, 'does_not_exist')).toBeNull();
    const broken = makeFinancials();
    broken.ratios[2024] = { ...broken.ratios[2024], dso: { value: 10, unit: 'days', status: 'missing_input', inputs: {} } };
    expect(ratioValue(broken, 2024, 'dso')).toBeNull();
  });

  it('reads facts and returns null for absent years', () => {
    const f = makeFinancials();
    expect(factValue(f, 2024, 'revenue')).toBe(1e9 * 140);
    expect(factValue(f, 1999, 'revenue')).toBeNull();
  });
});

describe('directionOf and toneFor', () => {
  it('derives direction and favourability', () => {
    expect(directionOf(2, 1)).toBe('up');
    expect(directionOf(1, 2)).toBe('down');
    expect(directionOf(1, 1)).toBe('flat');
    expect(directionOf(null, 1)).toBeNull();
    expect(toneFor('up', 'higher')).toBe('good');
    expect(toneFor('down', 'higher')).toBe('bad');
    expect(toneFor('down', 'lower')).toBe('good');
    expect(toneFor('up', 'neutral')).toBe('neutral');
    expect(toneFor('flat', 'higher')).toBe('neutral');
  });
});

describe('formatValue', () => {
  it('formats each unit and renders an em dash for missing values', () => {
    expect(formatValue(44.04, 'pct')).toBe('44.0%');
    expect(formatValue(1.5, 'x')).toBe('1.50x');
    expect(formatValue(36.5, 'days')).toBe('36.5 days');
    expect(formatValue(2_500_000_000, 'usd')).toBe('$2.50B');
    expect(formatValue(1.234, 'num')).toBe('1.23');
    expect(formatValue(null, 'pct')).toBe('—');
    expect(formatValue(Number.NaN, 'x')).toBe('—');
  });
});

describe('deltaInfo', () => {
  it('uses percent change for USD, points for pct, and absolute change otherwise', () => {
    expect(deltaInfo(110, 100, 'usd')).toEqual({ text: '+10.0% YoY', direction: 'up' });
    expect(deltaInfo(44, 43, 'pct')).toEqual({ text: '+1.0 pp YoY', direction: 'up' });
    expect(deltaInfo(1.4, 1.5, 'x')).toEqual({ text: '-0.10x YoY', direction: 'down' });
    expect(deltaInfo(40, 42, 'days')).toEqual({ text: '-2.0 days YoY', direction: 'down' });
  });

  it('returns null when a comparison is undefined', () => {
    expect(deltaInfo(null, 1, 'x')).toBeNull();
    expect(deltaInfo(5, 0, 'usd')).toBeNull();
  });
});

describe('barHeights', () => {
  it('scales to the row maximum and leaves gaps for missing values', () => {
    expect(barHeights([50, 100, null])).toEqual([50, 100, null]);
    expect(barHeights([1, 10])).toEqual([10, 100]);
    expect(barHeights([null, null])).toEqual([null, null]);
    expect(barHeights([0, 0])).toEqual([null, null]);
  });
});
