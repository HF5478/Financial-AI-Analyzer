import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import type { FactValueResponse, PeerStat, RatioValueResponse } from '../api';
import { KpiCards, describeRank, sparklineGeometry } from './KpiCards';

const fact = (item: string, value: number, fy = 2024): FactValueResponse => ({
  item,
  fiscal_year: fy,
  value,
  unit: 'USD',
  concept: item,
  accession: '0001',
  period_end: `${fy}-12-31`,
});

const ratio = (value: number | null, status = 'ok'): RatioValueResponse => ({
  value,
  unit: 'ratio',
  status,
  inputs: {},
});

const facts = { revenue: fact('revenue', 120_000_000), net_income: fact('net_income', 12_000_000) };
const prevFacts = { revenue: fact('revenue', 100_000_000, 2023), net_income: fact('net_income', 10_000_000, 2023) };
const ratios = { gross_margin: ratio(42.5), current_ratio: ratio(1.5) };

const HISTORY = {
  revenue: [80, 90, 100, 120],
  netIncome: [4, 6, 8, 12],
  grossMargin: [40, 41, 42, 42.5],
  currentRatio: [1.1, 1.3, 1.4, 1.5],
};

const peer = (percentile: number | null, n = 53): PeerStat => ({ value: 1, peer_median: 0.5, percentile, n });

describe('sparklineGeometry', () => {
  it('returns null when fewer than two finite points remain', () => {
    expect(sparklineGeometry([])).toBeNull();
    expect(sparklineGeometry([5])).toBeNull();
    expect(sparklineGeometry([NaN, 5, null, undefined])).toBeNull();
  });

  it('draws one segment per point, oldest on the left and newest on the right edge', () => {
    const geo = sparklineGeometry([1, 2, 3, 4], 96, 28, 2.5);
    expect(geo).not.toBeNull();
    const segments = geo!.line.match(/[ML]/g) ?? [];
    expect(segments[0]).toBe('M');
    expect(segments.length).toBe(4);
    expect(geo!.last.x).toBeCloseTo(93.5, 2);
  });

  it('places the highest value at the top and the lowest at the bottom', () => {
    const geo = sparklineGeometry([0, 10], 100, 20, 0);
    expect(geo!.line).toBe('M0.00 20.00 L100.00 0.00');
    expect(geo!.last).toEqual({ x: 100, y: 0 });
  });

  it('draws a flat series along the vertical middle', () => {
    const geo = sparklineGeometry([7, 7, 7], 96, 28, 2.5);
    expect(geo!.last.y).toBe(14);
  });

  it('ignores non-finite values', () => {
    const geo = sparklineGeometry([1, NaN, 2, null, 3]);
    expect((geo!.line.match(/[ML]/g) ?? []).length).toBe(3);
  });
});

describe('describeRank', () => {
  it('reports the top share of the cohort for high percentiles', () => {
    const info = describeRank(82, 53);
    expect(info).toEqual({ tone: 'top', text: 'Top 18% of 53 peers', position: 82 });
  });

  it('reports the bottom share for low percentiles', () => {
    const info = describeRank(30, 53);
    expect(info).toEqual({ tone: 'bottom', text: 'Bottom 30% of 53 peers', position: 30 });
  });

  it('reports mid-pack in the middle third', () => {
    expect(describeRank(50, 53)).toEqual({ tone: 'mid', text: 'Mid-pack of 53 peers', position: 50 });
  });

  it('uses the singular for a single peer', () => {
    expect(describeRank(90, 1)?.text).toBe('Top 10% of 1 peer');
  });

  it('never shows "Top 0%" or "Bottom 0%"', () => {
    expect(describeRank(100, 10)?.text).toBe('Top 1% of 10 peers');
    expect(describeRank(0, 10)?.text).toBe('Bottom 1% of 10 peers');
  });

  it('returns null without a percentile or a cohort', () => {
    expect(describeRank(null, 53)).toBeNull();
    expect(describeRank(undefined, 53)).toBeNull();
    expect(describeRank(NaN, 53)).toBeNull();
    expect(describeRank(50, 0)).toBeNull();
  });

  it('clamps out-of-range percentiles to the track', () => {
    expect(describeRank(140, 10)?.position).toBe(100);
    expect(describeRank(-5, 10)?.position).toBe(0);
  });
});

describe('KpiCards sparklines and peer rank', () => {
  it('renders exactly as before when no history or peers are given', () => {
    render(<KpiCards fy={2024} facts={facts} ratios={ratios} prevFacts={prevFacts} />);
    expect(screen.queryAllByTestId(/^kpi-sparkline-/)).toHaveLength(0);
    expect(screen.queryAllByTestId(/^kpi-rank-/)).toHaveLength(0);
    expect(screen.getAllByText('Fiscal Year 2024')).toHaveLength(4);
    expect(screen.getByText('$120.00M')).toBeInTheDocument();
    // Revenue and net income both grew 20% in these fixtures.
    expect(screen.getAllByText('+20.0% YoY')).toHaveLength(2);
  });

  it('draws one sparkline per card that has history, hidden from assistive tech', () => {
    const { container } = render(<KpiCards fy={2024} facts={facts} ratios={ratios} history={HISTORY} />);
    for (const id of ['revenue', 'net_income', 'gross_margin', 'current_ratio']) {
      const svg = screen.getByTestId(`kpi-sparkline-${id}`);
      expect(svg.tagName.toLowerCase()).toBe('svg');
      expect(svg).toHaveAttribute('aria-hidden', 'true');
      expect(svg.querySelector('path')).not.toBeNull();
      expect(svg.querySelector('circle')).not.toBeNull();
    }
    // Gradient ids must be unique per card so several KpiCards instances can coexist.
    const gradientIds = Array.from(container.querySelectorAll('linearGradient')).map((g) => g.id);
    expect(new Set(gradientIds).size).toBe(4);
  });

  it('keeps the sparkline in the same row as the fiscal-year label', () => {
    render(<KpiCards fy={2024} facts={facts} ratios={ratios} history={HISTORY} />);
    const fyLabel = screen.getAllByText('Fiscal Year 2024')[0];
    const row = fyLabel.parentElement as HTMLElement;
    expect(row.className).toMatch(/items-end/);
    expect(within(row).getByTestId('kpi-sparkline-revenue')).toBeInTheDocument();
  });

  it('skips a sparkline whose series has fewer than two values', () => {
    render(<KpiCards fy={2024} history={{ revenue: [5], netIncome: [] }} />);
    expect(screen.queryByTestId('kpi-sparkline-revenue')).toBeNull();
    expect(screen.queryByTestId('kpi-sparkline-net_income')).toBeNull();
  });

  it('keeps sparkline strokes static (no animation classes, so reduced motion needs nothing)', () => {
    render(<KpiCards fy={2024} history={HISTORY} />);
    const svg = screen.getByTestId('kpi-sparkline-revenue');
    expect(svg.getAttribute('class') ?? '').not.toMatch(/animate|transition/);
    expect(svg.querySelector('path')?.getAttribute('stroke')).toMatch(/^url\(#/);
  });

  it('maps each card to its peer ratio and shows the rank text with the cohort size', () => {
    const peers = {
      revenue_growth: peer(82, 53),
      net_margin: peer(30, 53),
      gross_margin: peer(50, 53),
      current_ratio: peer(null, 53),
    };
    render(<KpiCards fy={2024} facts={facts} ratios={ratios} prevFacts={prevFacts} peers={peers} />);

    expect(within(screen.getByTestId('kpi-rank-revenue')).getByText('Top 18% of 53 peers')).toBeInTheDocument();
    expect(within(screen.getByTestId('kpi-rank-net_income')).getByText('Bottom 30% of 53 peers')).toBeInTheDocument();
    expect(within(screen.getByTestId('kpi-rank-gross_margin')).getByText('Mid-pack of 53 peers')).toBeInTheDocument();
    // A null percentile renders no rank bar at all.
    expect(screen.queryByTestId('kpi-rank-current_ratio')).toBeNull();
  });

  it('marks the rank bar marker at the percentile and the median tick at 50', () => {
    const peers = { revenue_growth: peer(82, 53) };
    render(<KpiCards fy={2024} facts={facts} prevFacts={prevFacts} peers={peers} />);
    const bar = screen.getByTestId('kpi-rank-revenue');
    const marker = bar.querySelector('[aria-hidden="true"] > div[style]') as HTMLElement;
    expect(marker.style.left).toBe('82%');
    expect(bar.querySelector('[aria-hidden="true"] > .w-px')).not.toBeNull();
  });

  it('pairs the rank colour with text and an icon, never colour alone', () => {
    const peers = { revenue_growth: peer(82, 53), net_margin: peer(10, 53), gross_margin: peer(50, 53) };
    render(<KpiCards fy={2024} facts={facts} ratios={ratios} prevFacts={prevFacts} peers={peers} />);
    const top = screen.getByText('Top 18% of 53 peers');
    const bottom = screen.getByText('Bottom 10% of 53 peers');
    expect(top.parentElement).toHaveClass('text-emerald-700');
    expect(bottom.parentElement).toHaveClass('text-rose-700');
    expect(top.parentElement?.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
  });

  it('keeps existing text assertions valid alongside sparkline and rank', () => {
    const peers = { revenue_growth: peer(60, 20) };
    render(<KpiCards fy={2024} facts={facts} ratios={ratios} prevFacts={prevFacts} history={HISTORY} peers={peers} />);
    expect(screen.getAllByText('+20.0% YoY')).toHaveLength(2);
    expect(screen.getAllByText('Fiscal Year 2024')).toHaveLength(4);
    expect(screen.getByText('Mid-pack of 20 peers')).toBeInTheDocument();
  });
});
