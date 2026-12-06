import React from 'react';
import type { View } from '../../api';
import { CompareTableView } from './CompareTableView';
import { PriceChartView } from './PriceChartView';
import { ScoresPanelView } from './ScoresPanelView';
import { EarningsOutlookView } from './EarningsOutlookView';
import { FilingQuotesView } from './FilingQuotesView';
import { WebResultsView } from './WebResultsView';
import { FinancialsTableView } from './FinancialsTableView';
import { ScreenResultsView } from './ScreenResultsView';
import { KpiView } from './KpiView';

export interface ViewRendererProps {
  view: View;
  /** Render citation anchor ids (false inside the expanded modal to keep ids unique). */
  anchors?: boolean;
}

/** Dispatches a view to its renderer. Unknown view types fall back to a JSON dump so nothing is hidden. */
export const ViewRenderer: React.FC<ViewRendererProps> = ({ view, anchors = true }) => {
  switch (view.type) {
    case 'compare_table':
      return <CompareTableView data={view.data} />;
    case 'price_chart':
      return <PriceChartView data={view.data} />;
    case 'scores_panel':
      return <ScoresPanelView data={view.data} />;
    case 'earnings_outlook':
      return <EarningsOutlookView data={view.data} />;
    case 'filing_quotes':
      return <FilingQuotesView data={view.data} anchors={anchors} />;
    case 'web_results':
      return <WebResultsView data={view.data} anchors={anchors} />;
    case 'financials_table':
      return <FinancialsTableView data={view.data} />;
    case 'screen_results':
      return <ScreenResultsView data={view.data} />;
    case 'kpi':
      return <KpiView data={view.data} />;
    default: {
      const unknown = view as { type?: unknown; data?: unknown };
      return (
        <div data-testid="view-json-fallback">
          <p className="text-xs text-zinc-500 mb-1">Unrecognised view type “{String(unknown.type)}”. Raw data:</p>
          <pre className="text-2xs font-mono bg-zinc-50 border border-zinc-100 rounded p-2 max-h-72 overflow-auto whitespace-pre-wrap break-all">
            {JSON.stringify(unknown.data ?? null, null, 2)}
          </pre>
        </div>
      );
    }
  }
};

export default ViewRenderer;
