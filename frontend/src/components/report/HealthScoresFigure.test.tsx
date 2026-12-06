import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { HealthScoresFigure, formatScoreValue, zoneFor } from './HealthScoresFigure';
import { FY, makeAnalysis, makeEmptyAnalysis } from './testData';

describe('HealthScoresFigure', () => {
  it('renders a table of the five scores with value, zone chip and interpretation', () => {
    render(<HealthScoresFigure fy={FY} analysis={makeAnalysis()} />);
    expect(screen.getByText('Figure · Health and distress scores, FY2024')).toBeInTheDocument();
    const table = screen.getByRole('table', { name: 'Financial health and distress scores for FY2024' });
    expect(within(table).getAllByRole('rowheader')).toHaveLength(5);
    expect(within(table).getByText('2.10')).toBeInTheDocument();
    expect(within(table).getByText('7 / 9')).toBeInTheDocument();
    expect(within(table).getByText('-2.30')).toBeInTheDocument();
    expect(within(table).getByText('2.00%')).toBeInTheDocument();
    expect(within(table).getByText('Grey zone')).toBeInTheDocument();
    expect(within(table).getByText('Strong')).toBeInTheDocument();
    expect(within(table).getByText('Low risk')).toBeInTheDocument();
    expect(within(table).getByText(/Z'' from 1.10 to 2.60/)).toBeInTheDocument();
  });

  it('shows a Not rated chip when a score is missing', () => {
    const analysis = makeAnalysis();
    analysis.scores.dechow_f = { name: 'dechow_f', value: null, label: null, components: {}, status: 'missing_input' };
    render(<HealthScoresFigure fy={FY} analysis={analysis} />);
    const table = screen.getByRole('table', { name: /Financial health/ });
    expect(within(table).getByText('Not rated')).toBeInTheDocument();
  });

  it('renders nothing without analysis or without any score values', () => {
    const { container: a } = render(<HealthScoresFigure fy={FY} analysis={null} />);
    expect(a).toBeEmptyDOMElement();
    const { container: b } = render(<HealthScoresFigure fy={FY} analysis={makeEmptyAnalysis()} />);
    expect(b).toBeEmptyDOMElement();
  });
});

describe('zoneFor', () => {
  it('maps backend labels to chip text and tone', () => {
    expect(zoneFor('altman_z2', { name: '', value: 1, label: 'distress', components: {}, status: 'ok' })).toMatchObject({
      text: 'Distress',
      tone: 'rose',
    });
    expect(zoneFor('piotroski_f', { name: '', value: 3, label: 'weak', components: {}, status: 'ok' })).toMatchObject({
      text: 'Weak',
      tone: 'rose',
    });
  });

  it('falls back to the raw label for unknown labels and "Not rated" when absent', () => {
    expect(zoneFor('chs', { name: '', value: 1, label: 'custom_zone', components: {}, status: 'ok' })).toMatchObject({
      text: 'custom zone',
      tone: 'neutral',
    });
    expect(zoneFor('chs', undefined).text).toBe('Not rated');
  });
});

describe('formatScoreValue', () => {
  it('formats Piotroski out of nine, CHS as a probability and the rest to two decimals', () => {
    expect(formatScoreValue('piotroski_f', 7)).toBe('7 / 9');
    expect(formatScoreValue('chs', 0.0123)).toBe('1.23%');
    expect(formatScoreValue('chs', 0.00012)).toBe('0.0120%');
    expect(formatScoreValue('altman_z2', 2.456)).toBe('2.46');
    expect(formatScoreValue('altman_z2', null)).toBe('—');
  });
});
