import React from 'react';
import type { AnalysisResponse, CompanyFinancialsResponse } from '../../api';
import { CashFlowFigures } from './CashFlowFigures';
import { EfficiencyFigures } from './EfficiencyFigures';
import { HealthScoresFigure } from './HealthScoresFigure';
import { LeverageFigures } from './LeverageFigures';
import { LiquidityFigures } from './LiquidityFigures';
import { PeersFigure } from './PeersFigure';
import { ProfitabilityFigures } from './ProfitabilityFigures';
import { RedFlagsFigure } from './RedFlagsFigure';
import { ScorecardFigure } from './ScorecardFigure';
import { SummaryFigures } from './SummaryFigures';
import { figureKindFor, kindHasData, type FigureKind } from './figureSections';

export { FIGURE_SECTION_IDS, sectionIdForTitle } from './figureSections';
export type { FigureSectionId, FigureKind } from './figureSections';

export interface ReportFiguresProps {
  /** Backend section id, e.g. 'profitability'. Unknown ids and 'risks' render nothing. */
  sectionId: string;
  /** Selected fiscal year. */
  fy: number;
  financials?: CompanyFinancialsResponse | null;
  analysis?: AnalysisResponse | null;
  className?: string;
}

function renderKind(
  kind: FigureKind,
  fy: number,
  financials: CompanyFinancialsResponse | null | undefined,
  analysis: AnalysisResponse | null | undefined,
): React.ReactNode {
  switch (kind) {
    case 'overview':
      return <SummaryFigures fy={fy} financials={financials} />;
    case 'profitability':
      return <ProfitabilityFigures fy={fy} financials={financials} />;
    case 'liquidity':
      return <LiquidityFigures fy={fy} financials={financials} />;
    case 'leverage':
      return <LeverageFigures fy={fy} financials={financials} />;
    case 'efficiency':
      return <EfficiencyFigures fy={fy} financials={financials} />;
    case 'cash_flow':
      return <CashFlowFigures fy={fy} financials={financials} />;
    case 'health_scores':
      return <HealthScoresFigure fy={fy} analysis={analysis} />;
    case 'peers':
      return <PeersFigure peers={analysis?.peers ?? null} />;
    case 'red_flags':
      return <RedFlagsFigure fy={fy} analysis={analysis} />;
    case 'scorecard':
      return <ScorecardFigure fy={fy} financials={financials} analysis={analysis} />;
    default:
      return null;
  }
}

/**
 * Data visuals (charts and tables) for one report section, built from the Company page's
 * financials and analysis. Renders nothing for unknown sections, `risks`, or when the
 * section has no underlying data.
 */
export const ReportFigures: React.FC<ReportFiguresProps> = ({
  sectionId,
  fy,
  financials = null,
  analysis = null,
  className = '',
}) => {
  const kind = figureKindFor(sectionId);
  if (!kind) return null;
  if (!kindHasData(kind, fy, financials, analysis)) return null;

  return (
    <div className={`mt-4 space-y-4 ${className}`} data-testid="report-figures" data-section-id={sectionId}>
      {renderKind(kind, fy, financials, analysis)}
    </div>
  );
};

export default ReportFigures;
