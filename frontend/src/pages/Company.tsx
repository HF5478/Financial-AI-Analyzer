import React, { useState, useEffect } from 'react';
import { ArrowLeft, RefreshCw, AlertCircle, FileText, Activity, Users, ShieldAlert, BarChart3, MessageSquare, BrainCircuit } from 'lucide-react';
import { CompanyFinancialsResponse, CompanyResponse, getFinancials, getAnalysis, AnalysisResponse, getModels, ModelsResponse } from '../api';
import Disclaimer from '../components/Disclaimer';
import BackendSelector, { BackendType } from '../components/BackendSelector';
import KpiCards from '../components/KpiCards';
import TrendChart from '../components/TrendChart';
import RatioTable from '../components/RatioTable';
import HealthScores from '../components/HealthScores';
import PeerBenchmarking from '../components/PeerBenchmarking';
import RedFlags from '../components/RedFlags';
import ReportView from '../components/ReportView';
import ChatPanel from '../components/ChatPanel';
import PriceChart from '../components/PriceChart';
import ModelSignals from '../components/ModelSignals';
import MarginLadder from '../components/overview/MarginLadder';
import GrowthChart from '../components/overview/GrowthChart';
import PeerRadar from '../components/overview/PeerRadar';
import StrengthStrip from '../components/overview/StrengthStrip';
import PeerPriceChart from '../components/overview/PeerPriceChart';
import PriceEarningsOverlay from '../components/overview/PriceEarningsOverlay';
import { Badge } from '../components/ui/Badge';
import { Card } from '../components/ui/Card';
import { CompanyLogo } from '../components/ui/CompanyLogo';

interface CompanyProps {
  ticker: string;
  initialCompany?: CompanyResponse | null;
  onBackToSearch: () => void;
  onCompare?: (company: CompanyResponse) => void;
  className?: string;
}

type TabKey = 'overview' | 'ratios' | 'health' | 'peers' | 'flags' | 'models' | 'report' | 'chat';

export const Company: React.FC<CompanyProps> = ({
  ticker,
  initialCompany,
  onBackToSearch,
  onCompare,
  className = '',
}) => {
  const [financials, setFinancials] = useState<CompanyFinancialsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedFy, setSelectedFy] = useState<number | null>(null);
  const [backend, setBackend] = useState<BackendType>('local');
  const [judge, setJudge] = useState<boolean>(false);
  const [activeTab, setActiveTab] = useState<TabKey>('overview');

  const [analysis, setAnalysis] = useState<AnalysisResponse | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState<boolean>(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);

  useEffect(() => {
    let isMounted = true;
    setLoading(true);
    setError(null);

    getFinancials(ticker)
      .then((data) => {
        if (!isMounted) return;
        setFinancials(data);
        if (data.fiscal_years && data.fiscal_years.length > 0) {
          // Sort descending and select latest
          const sorted = [...data.fiscal_years].sort((a, b) => b - a);
          setSelectedFy(sorted[0]);
        }
      })
      .catch((err: any) => {
        if (!isMounted) return;
        setError(err.message || `Failed to fetch financial data for ${ticker}`);
      })
      .finally(() => {
        if (isMounted) setLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [ticker]);

  const companyName = initialCompany?.name || ticker.toUpperCase();
  const sic = initialCompany?.sic;
  const sicDesc = initialCompany?.sic_description;
  const cik = initialCompany?.cik;

  const fiscalYears = financials?.fiscal_years ? [...financials.fiscal_years].sort((a, b) => a - b) : [];
  const activeFy = selectedFy ?? (fiscalYears.length > 0 ? fiscalYears[fiscalYears.length - 1] : 2024);

  // Previous year for YoY calculations
  const prevFy = activeFy ? activeFy - 1 : null;
  const currentFacts = (financials?.facts && financials.facts[activeFy]) || {};
  const prevFacts = (prevFy && financials?.facts && financials.facts[prevFy]) || {};
  const currentRatios = (financials?.ratios && financials.ratios[activeFy]) || {};
  // Oldest -> newest series for the KPI card sparklines (fiscal years up to the selected one).
  const series = (pick: (y: number) => number | null | undefined): number[] =>
    fiscalYears
      .filter((y) => y <= activeFy)
      .map(pick)
      .filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
  const kpiHistory = {
    revenue: series((y) => financials?.facts?.[y]?.revenue?.value),
    netIncome: series((y) => financials?.facts?.[y]?.net_income?.value),
    grossMargin: series((y) => financials?.ratios?.[y]?.gross_margin?.value),
    currentRatio: series((y) => financials?.ratios?.[y]?.current_ratio?.value),
  };

  useEffect(() => {
    if (!ticker) return;
    let isMounted = true;
    setAnalysisLoading(true);
    setAnalysisError(null);

    getAnalysis(ticker, activeFy)
      .then((data) => {
        if (!isMounted) return;
        setAnalysis(data);
      })
      .catch((err: any) => {
        if (!isMounted) return;
        setAnalysisError(err.message || `Failed to fetch analysis for ${ticker}`);
      })
      .finally(() => {
        if (isMounted) setAnalysisLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [ticker, activeFy]);

  const [models, setModels] = useState<ModelsResponse | null>(null);
  const [modelsLoading, setModelsLoading] = useState<boolean>(false);
  const [modelsError, setModelsError] = useState<string | null>(null);

  useEffect(() => {
    if (!ticker) return;
    let isMounted = true;
    setModelsLoading(true);
    setModelsError(null);

    getModels(ticker)
      .then((data) => {
        if (!isMounted) return;
        setModels(data);
      })
      .catch((err: any) => {
        if (!isMounted) return;
        setModelsError(err.message || `Failed to fetch model signals for ${ticker}`);
      })
      .finally(() => {
        if (isMounted) setModelsLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [ticker]);

  const tabs: Array<{ key: TabKey; label: string; icon: React.ComponentType<{ className?: string }> }> = [
    { key: 'overview', label: 'Overview', icon: BarChart3 },
    { key: 'ratios', label: 'Ratios', icon: Activity },
    { key: 'health', label: 'Health Scores', icon: ShieldAlert },
    { key: 'peers', label: 'Peers', icon: Users },
    { key: 'flags', label: 'Red Flags', icon: AlertCircle },
    { key: 'models', label: 'Models', icon: BrainCircuit },
    { key: 'report', label: 'AI Report', icon: FileText },
    { key: 'chat', label: 'Chat', icon: MessageSquare },
  ];

  return (
    <div className={`mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8 ${className}`}>
      {/* Top Bar Navigation */}
      <div className="flex items-center justify-between mb-4">
        <button
          type="button"
          onClick={onBackToSearch}
          className="inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-zinc-600 transition-colors duration-150 hover:text-brand-600 dark:hover:text-brand-300"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Search</span>
        </button>

        <Disclaimer className="hidden md:flex" />
      </div>

      {/* Header Banner */}
      <div className="relative mb-6 overflow-hidden rounded-2xl border border-zinc-200 bg-surface p-5 shadow-card sm:p-6">
        <span aria-hidden="true" className="absolute inset-x-0 top-0 h-1 bg-brand-gradient" />
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-3">
              <CompanyLogo ticker={ticker} name={companyName} size={44} decorative />
              <span className="font-mono font-semibold tracking-tight text-xl sm:text-2xl bg-action-gradient text-white px-3 py-1 rounded-lg shadow-glow-sm">
                {ticker.toUpperCase()}
              </span>
              <h1 className="text-xl font-semibold tracking-tight text-zinc-900 sm:text-2xl">{companyName}</h1>
            </div>

            <div className="mt-2 text-xs sm:text-sm text-zinc-500 flex flex-wrap items-center gap-x-4 gap-y-1">
              {sic && <span>SIC: <strong className="text-zinc-700">{sic}</strong></span>}
              {sicDesc && <span>Sector: <strong className="text-zinc-700">{sicDesc}</strong></span>}
              {cik && <span>CIK: <strong className="text-zinc-700">{cik}</strong></span>}
              <Badge tone="emerald">10-K Audited Facts</Badge>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {onCompare && (
              <button
                type="button"
                onClick={() =>
                  onCompare(
                    initialCompany ?? { ticker, name: companyName, cik: 0, sic: 0, sic_description: '' },
                  )
                }
                className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-action-gradient px-3.5 text-xs font-semibold text-white shadow-glow-sm transition-[box-shadow,filter,transform] duration-200 ease-smooth hover:shadow-glow hover:brightness-110 active:brightness-95 motion-safe:hover:-translate-y-px focus-visible:outline-offset-2"
              >
                Compare with…
              </button>
            )}

            {/* Fiscal Year Selector */}
            {fiscalYears.length > 0 && (
              <div className="flex items-center gap-1.5 bg-zinc-50 border border-zinc-200 rounded-lg p-1.5">
                <label htmlFor="fy-selector" className="text-xs font-semibold text-zinc-500 uppercase px-1">
                  Fiscal Year:
                </label>
                <select
                  id="fy-selector"
                  value={activeFy}
                  onChange={(e) => setSelectedFy(Number(e.target.value))}
                  className="bg-surface border border-zinc-300 rounded-md px-2.5 py-1 text-sm font-semibold text-zinc-800 transition-[border-color,box-shadow] duration-150 hover:border-brand-300 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/40"
                >
                  {fiscalYears.map((y) => (
                    <option key={y} value={y}>
                      FY {y}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {/* Backend Selector */}
            <BackendSelector
              backend={backend}
              onBackendChange={setBackend}
              judge={judge}
              onJudgeChange={setJudge}
            />
          </div>
        </div>

        {/* Mobile Disclaimer */}
        <Disclaimer className="mt-4 md:hidden" />
      </div>

      {/* Tabs Navigation */}
      <div className="sticky top-16 z-20 -mx-4 mb-6 border-b border-zinc-200 bg-zinc-50/90 px-4 backdrop-blur sm:-mx-6 sm:px-6 lg:-mx-8 lg:px-8">
        <nav className="-mb-px flex gap-1 overflow-x-auto sm:gap-4" aria-label="Tabs">
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                aria-current={isActive ? 'true' : undefined}
                onClick={() => setActiveTab(tab.key)}
                className={`group flex items-center gap-2 whitespace-nowrap border-b-2 px-2.5 py-3 text-sm font-medium transition-[color,border-color] duration-200 ease-smooth focus-visible:outline-offset-[-2px] ${
                  isActive
                    ? 'border-brand-600 text-brand-700 dark:border-brand-400 dark:text-brand-300'
                    : 'border-transparent text-zinc-500 hover:border-zinc-300 hover:text-zinc-900'
                }`}
              >
                <Icon className={`h-4 w-4 transition-colors duration-200 ${isActive ? 'text-brand-600 dark:text-brand-300' : 'text-zinc-400 group-hover:text-zinc-600'}`} aria-hidden="true" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      {/* Loading & Error States */}
      {loading && (
        <Card className="p-12 text-center">
          <RefreshCw className="w-8 h-8 animate-spin text-indigo-600 mx-auto mb-3" />
          <p className="text-sm font-medium text-zinc-700">Loading aligned financial facts and ratios…</p>
        </Card>
      )}

      {error && !loading && (
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300">
          <div className="flex items-center gap-2 font-semibold">
            <AlertCircle className="w-5 h-5 text-rose-600" />
            <span>Unable to load company data</span>
          </div>
          <p className="mt-1">{error}</p>
        </div>
      )}

      {/* Tab Contents */}
      {!loading && !error && financials && (
        <div>
          {/* TAB 1: Overview */}
          {activeTab === 'overview' && (
            <div className="space-y-6">
              <PriceChart ticker={ticker} />

              <KpiCards
                fy={activeFy}
                facts={currentFacts}
                ratios={currentRatios}
                prevFacts={prevFacts}
                history={kpiHistory}
                peers={analysis?.peers}
              />

              <StrengthStrip ratios={currentRatios} peers={analysis?.peers} loading={analysisLoading} />

              <PeerPriceChart ticker={ticker} sic={initialCompany?.sic} />

              <PriceEarningsOverlay ticker={ticker} />

              <TrendChart
                fiscalYears={fiscalYears}
                facts={financials.facts}
                ratios={financials.ratios}
              />

              <div className="grid gap-6 lg:grid-cols-2">
                <MarginLadder fiscalYears={fiscalYears} ratios={financials.ratios} />
                <GrowthChart fiscalYears={fiscalYears} facts={financials.facts} ratios={financials.ratios} />
              </div>

              <PeerRadar peers={analysis?.peers} loading={analysisLoading} error={analysisError} />
            </div>
          )}

          {/* TAB 2: Ratios */}
          {activeTab === 'ratios' && (
            <div className="space-y-6">
              <RatioTable
                ratios={currentRatios}
                title={`Computed Ratios for FY ${activeFy}`}
              />
            </div>
          )}

          {/* TAB 3: Health */}
          {activeTab === 'health' && (
            <HealthScores
              scores={analysis?.scores}
              loading={analysisLoading}
              error={analysisError}
              fy={activeFy}
            />
          )}

          {/* TAB 4: Peers */}
          {activeTab === 'peers' && (
            <PeerBenchmarking
              peers={analysis?.peers}
              loading={analysisLoading}
              error={analysisError}
              fy={activeFy}
              ticker={ticker}
            />
          )}

          {/* TAB 5: Red Flags */}
          {activeTab === 'flags' && (
            <RedFlags
              flags={analysis?.flags}
              loading={analysisLoading}
              error={analysisError}
              fy={activeFy}
            />
          )}

          {/* TAB 6: Models (trained-model signals) */}
          {activeTab === 'models' && (
            <ModelSignals
              models={models}
              loading={modelsLoading}
              error={modelsError}
            />
          )}

          {/* TAB 7: AI Report */}
          {activeTab === 'report' && (
            <ReportView
              ticker={ticker}
              fy={activeFy}
              backend={backend}
              judge={judge}
              financials={financials}
              analysis={analysis}
            />
          )}

          {/* TAB 8: Chat */}
          {activeTab === 'chat' && (
            <ChatPanel ticker={ticker} fy={activeFy} backend={backend} />
          )}
        </div>
      )}
    </div>
  );
};

export default Company;
