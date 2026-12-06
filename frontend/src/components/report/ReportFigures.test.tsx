import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import './chartTestSupport';
import { FIGURE_SECTION_IDS, ReportFigures } from './ReportFigures';
import { FY, makeAnalysis, makeEmptyAnalysis, makeEmptyFinancials, makeFinancials } from './testData';

/** Figure title each section id is expected to render with full data. */
const EXPECTED_FIGURE: Record<(typeof FIGURE_SECTION_IDS)[number], string> = {
  summary: 'Figure · Headline KPIs, FY2024',
  overview: 'Figure · Headline KPIs, FY2024',
  profitability: 'Figure · Margin ladder',
  liquidity: 'Figure · Liquidity ratios by year',
  leverage: 'Figure · Debt to equity by year',
  efficiency: 'Figure · Turnover and DSO by year',
  cash_flow: 'Figure · Operating and free cash flow by year',
  health_scores: 'Figure · Health and distress scores, FY2024',
  peers: 'Figure · Peer position',
  red_flags: 'Figure · Flags by severity',
  bottom_line: 'Figure · Scorecard',
};

describe('ReportFigures', () => {
  it.each(FIGURE_SECTION_IDS.map((id) => [id, EXPECTED_FIGURE[id]] as const))(
    'section "%s" renders the %s figure with full data',
    (sectionId, title) => {
      render(<ReportFigures sectionId={sectionId} fy={FY} financials={makeFinancials()} analysis={makeAnalysis()} />);
      expect(screen.getByTestId('report-figures')).toHaveAttribute('data-section-id', sectionId);
      expect(screen.getAllByText(title).length).toBeGreaterThan(0);
    },
  );

  it('renders nothing for risks and unknown section ids', () => {
    const { container: a } = render(
      <ReportFigures sectionId="risks" fy={FY} financials={makeFinancials()} analysis={makeAnalysis()} />,
    );
    expect(a).toBeEmptyDOMElement();
    const { container: b } = render(
      <ReportFigures sectionId="made_up" fy={FY} financials={makeFinancials()} analysis={makeAnalysis()} />,
    );
    expect(b).toBeEmptyDOMElement();
  });

  it('renders nothing when the section has no underlying data', () => {
    const { container } = render(
      <ReportFigures
        sectionId="profitability"
        fy={FY}
        financials={makeEmptyFinancials()}
        analysis={makeEmptyAnalysis()}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('renders nothing when financials and analysis are not provided', () => {
    const { container } = render(<ReportFigures sectionId="overview" fy={FY} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('shows the red flags healthy state for a section with an empty analysis but a present flag list', () => {
    render(<ReportFigures sectionId="red_flags" fy={FY} analysis={makeAnalysis({ flags: [] })} />);
    expect(screen.getByText('No red flags')).toBeInTheDocument();
  });
});
