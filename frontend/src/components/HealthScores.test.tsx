import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { HealthScores } from './HealthScores';
import { ScoreResult } from '../api';

describe('HealthScores Component', () => {
  const sampleScores: Record<string, ScoreResult> = {
    altman_z2: {
      name: 'altman_z2',
      value: 7.052,
      label: 'safe',
      components: {
        X1: 0.3,
        X2: 0.4,
        X3: 0.25,
        X4: 2.0,
      },
      status: 'ok',
    },
    piotroski_f: {
      name: 'piotroski_f',
      value: 9.0,
      label: 'strong',
      components: {
        roa: 1.0,
        cfo: 1.0,
        delta_roa: 1.0,
        accrual: 1.0,
        delta_leverage: 1.0,
        delta_current_ratio: 1.0,
        no_dilution: 1.0,
        delta_gross_margin: 1.0,
        delta_asset_turnover: 1.0,
      },
      status: 'ok',
    },
    beneish_m: {
      name: 'beneish_m',
      value: -2.48,
      label: 'non_manipulator',
      components: {
        DSRI: 1.0,
        GMI: 1.0,
        AQI: 1.0,
        SGI: 1.0,
        DEPI: 1.0,
        SGAI: 1.0,
        LVGI: 1.0,
        TATA: 0.0,
      },
      status: 'ok',
    },
  };

  it('renders loading skeleton when loading=true', () => {
    const { container } = render(<HealthScores loading={true} />);
    expect(container.querySelectorAll('.animate-pulse').length).toBe(5);
  });

  it('renders error message when error is provided', () => {
    render(<HealthScores error="Network error connecting to SEC EDGAR" />);
    expect(screen.getByText('Error loading health scores')).toBeInTheDocument();
    expect(screen.getByText('Network error connecting to SEC EDGAR')).toBeInTheDocument();
  });

  it('renders all 3 cards with correct values and badges', () => {
    render(<HealthScores scores={sampleScores} fy={2024} />);

    // Altman
    expect(screen.getByText("Altman Z''-Score")).toBeInTheDocument();
    expect(screen.getByText('7.05')).toBeInTheDocument();
    expect(screen.getByText('Safe Zone (> 2.60)')).toBeInTheDocument();

    // Piotroski
    expect(screen.getByText('Piotroski F-Score')).toBeInTheDocument();
    expect(screen.getByText('9 / 9')).toBeInTheDocument();
    expect(screen.getByText('Strong (7–9)')).toBeInTheDocument();

    // Beneish
    expect(screen.getByText('Beneish M-Score')).toBeInTheDocument();
    expect(screen.getByText('-2.48')).toBeInTheDocument();
    expect(screen.getByText('Unlikely Manipulator (≤ −1.78)')).toBeInTheDocument();
  });

  it('renders distress and grey zones for Altman Z″', () => {
    const distressScores: Record<string, ScoreResult> = {
      altman_z2: {
        name: 'altman_z2',
        value: 0.95,
        label: 'distress',
        components: { X1: 0.1, X2: -0.2, X3: 0.05, X4: 0.5 },
        status: 'ok',
      },
    };
    const { rerender } = render(<HealthScores scores={distressScores} />);
    expect(screen.getByText('Distress Zone (< 1.10)')).toBeInTheDocument();

    const greyScores: Record<string, ScoreResult> = {
      altman_z2: {
        name: 'altman_z2',
        value: 1.85,
        label: 'grey',
        components: { X1: 0.2, X2: 0.1, X3: 0.1, X4: 0.9 },
        status: 'ok',
      },
    };
    rerender(<HealthScores scores={greyScores} />);
    expect(screen.getByText('Grey Zone (1.10 – 2.60)')).toBeInTheDocument();
  });

  it('renders weak and moderate labels for Piotroski F', () => {
    const weakScores: Record<string, ScoreResult> = {
      piotroski_f: {
        name: 'piotroski_f',
        value: 2.0,
        label: 'weak',
        components: { roa: 1.0, cfo: 1.0 },
        status: 'ok',
      },
    };
    const { rerender } = render(<HealthScores scores={weakScores} />);
    expect(screen.getByText('Weak (0–3)')).toBeInTheDocument();

    const moderateScores: Record<string, ScoreResult> = {
      piotroski_f: {
        name: 'piotroski_f',
        value: 5.0,
        label: 'moderate',
        components: {},
        status: 'ok',
      },
    };
    rerender(<HealthScores scores={moderateScores} />);
    expect(screen.getByText('Moderate (4–6)')).toBeInTheDocument();
  });

  it('renders anomaly flag for Beneish M possible manipulator', () => {
    const manipulatorScores: Record<string, ScoreResult> = {
      beneish_m: {
        name: 'beneish_m',
        value: -1.45,
        label: 'possible_manipulator',
        components: {},
        status: 'ok',
      },
    };
    render(<HealthScores scores={manipulatorScores} />);
    expect(screen.getByText('Possible Manipulator (> −1.78)')).toBeInTheDocument();
    expect(screen.getByText('Anomaly Flagged')).toBeInTheDocument();
  });

  it('renders missing data and undefined badges gracefully', () => {
    const incompleteScores: Record<string, ScoreResult> = {
      altman_z2: {
        name: 'altman_z2',
        value: null,
        label: null,
        components: {},
        status: 'missing_input',
      },
      piotroski_f: {
        name: 'piotroski_f',
        value: null,
        label: null,
        components: {},
        status: 'undefined',
      },
    };
    render(<HealthScores scores={incompleteScores} />);
    expect(screen.getAllByText('Missing Data').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Undefined')).toBeInTheDocument();
  });

  it('expands Altman components when clicked', () => {
    render(<HealthScores scores={sampleScores} fy={2024} />);

    expect(screen.queryByText('Altman Z″ Component Breakdown')).not.toBeInTheDocument();
    const btn = screen.getByText('View Components & Formula');
    fireEvent.click(btn);

    expect(screen.getByText('Altman Z″ Component Breakdown')).toBeInTheDocument();
    expect(screen.getByText('X1: Working Capital / Assets')).toBeInTheDocument();
    expect(screen.getByText('0.3000')).toBeInTheDocument();
    expect(screen.getByText('X4: Book Equity / Liabilities')).toBeInTheDocument();
    expect(screen.getByText('2.0000')).toBeInTheDocument();

    // Toggle hide
    fireEvent.click(screen.getByText('Hide Components'));
    expect(screen.queryByText('Altman Z″ Component Breakdown')).not.toBeInTheDocument();
  });

  it('expands Piotroski 9 signals when clicked', () => {
    render(<HealthScores scores={sampleScores} fy={2024} />);

    expect(screen.queryByText('Piotroski F 9-Signal Scorecard')).not.toBeInTheDocument();
    const btn = screen.getByText('View All 9 Signals');
    fireEvent.click(btn);

    expect(screen.getByText('Piotroski F 9-Signal Scorecard')).toBeInTheDocument();
    expect(screen.getByText('Positive ROA')).toBeInTheDocument();
    expect(screen.getByText('No Share Dilution')).toBeInTheDocument();
    expect(screen.getByText('Gross Margin Expansion')).toBeInTheDocument();

    // Toggle hide
    fireEvent.click(screen.getByText('Hide 9 Signals'));
    expect(screen.queryByText('Piotroski F 9-Signal Scorecard')).not.toBeInTheDocument();
  });

  it('expands Beneish 8 variables when clicked', () => {
    render(<HealthScores scores={sampleScores} fy={2024} />);

    expect(screen.queryByText('Beneish M-Score Variables')).not.toBeInTheDocument();
    const btn = screen.getByText('View 8 Forensic Variables');
    fireEvent.click(btn);

    expect(screen.getByText('Beneish M-Score Variables')).toBeInTheDocument();
    expect(screen.getByText('DSRI')).toBeInTheDocument();
    expect(screen.getByText('Days Sales in Receivables Index')).toBeInTheDocument();
    expect(screen.getByText('TATA')).toBeInTheDocument();

    // Toggle hide
    fireEvent.click(screen.getByText('Hide 8 Variables'));
    expect(screen.queryByText('Beneish M-Score Variables')).not.toBeInTheDocument();
  });

  describe('Dechow F and CHS cards', () => {
    const dechow: ScoreResult = {
      name: 'dechow_f',
      value: 1.234,
      label: 'above_normal',
      components: { RSST_ACC: 0.05, PROB: 0.0046, defaulted_inventory: 1.0 },
      status: 'ok',
      notes: ['Fallback used'],
    };
    const chs: ScoreResult = {
      name: 'chs',
      value: 0.000123,
      label: 'elevated',
      components: {
        NIMTAAVG: 0.01, TLMTA: 0.3, EXRETAVG: 0.0, SIGMA: 0.25, RSIZE: -2.5, CASHMTA: 0.1, MB: 5.2, PRICE: 2.7,
        logit_x: -9.0, percentile_all: 93.2, percentile_peers: 71.5, table_n: 405, peer_n: 12,
      },
      status: 'ok',
      notes: ['Quarterly net income approximated'],
    };

    it('renders Dechow value, amber badge, explainer and notes', () => {
      render(<HealthScores scores={{ ...sampleScores, dechow_f: dechow }} />);
      expect(screen.getByTestId('dechow-value')).toHaveTextContent('1.23');
      expect(screen.getByTestId('dechow-badge')).toHaveTextContent('Above Normal');
      expect(screen.getByTestId('dechow-badge').className).toContain('amber');
      expect(
        screen.getByText('Dechow et al. (2011) misstatement risk relative to base rate; 1.0 = average firm'),
      ).toBeInTheDocument();
      expect(screen.getByText('Fallback used')).toBeInTheDocument();
      fireEvent.click(screen.getByText('View Dechow Components'));
      expect(screen.getByTestId('dechow-components')).toHaveTextContent('RSST_ACC');
      expect(screen.getByTestId('dechow-components')).not.toHaveTextContent('defaulted_inventory');
    });

    it.each([
      ['normal', 'emerald'],
      ['above_normal', 'amber'],
      ['substantial', 'orange'],
      ['high', 'rose'],
    ])('colors Dechow label %s with %s', (label, cls) => {
      render(<HealthScores scores={{ dechow_f: { ...dechow, label } }} />);
      expect(screen.getByTestId('dechow-badge').className).toContain(cls);
    });

    it('renders CHS probability with precision, percentiles, badge and inputs', () => {
      render(<HealthScores scores={{ ...sampleScores, chs }} />);
      expect(screen.getByTestId('chs-value')).toHaveTextContent('0.0123%');
      expect(screen.getByTestId('chs-badge')).toHaveTextContent('Elevated');
      expect(screen.getByTestId('chs-badge').className).toContain('orange');
      expect(screen.getByTestId('chs-percentiles')).toHaveTextContent('93.2th percentile');
      expect(screen.getByTestId('chs-percentiles')).toHaveTextContent('71.5th percentile');
      expect(screen.getByText(/Absolute levels are tiny for large caps; compare percentiles\./)).toBeInTheDocument();
      fireEvent.click(screen.getByText('View CHS Inputs'));
      expect(screen.getByTestId('chs-inputs')).toHaveTextContent('SIGMA');
      expect(screen.getByTestId('chs-inputs')).toHaveTextContent('0.2500');
    });

    it('handles CHS missing_input and absent percentile table gracefully', () => {
      const { rerender } = render(
        <HealthScores
          scores={{
            chs: { name: 'chs', value: null, label: null, components: {}, status: 'missing_input', notes: ['Price history unavailable'] },
          }}
        />,
      );
      expect(screen.getByTestId('chs-value')).toHaveTextContent('—');
      expect(screen.getByTestId('chs-badge')).toHaveTextContent('Missing Data');
      expect(screen.getByText('Price history unavailable')).toBeInTheDocument();
      rerender(<HealthScores scores={{ chs: { ...chs, label: null, components: { SIGMA: 0.2 } } }} />);
      expect(screen.getByTestId('chs-badge')).toHaveTextContent('No Percentile Table');
      expect(screen.queryByTestId('chs-percentiles')).not.toBeInTheDocument();
    });
  });
});
