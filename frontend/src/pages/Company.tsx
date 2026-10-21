import React, { useState, useEffect } from 'react';
import { ArrowLeft, RefreshCw, AlertCircle, FileText, Activity, Users, ShieldAlert, BarChart3, HelpCircle } from 'lucide-react';
import { CompanyFinancialsResponse, CompanyResponse, getFinancials } from '../api';
import Disclaimer from '../components/Disclaimer';
import BackendSelector, { BackendType } from '../components/BackendSelector';
import KpiCards from '../components/KpiCards';
import TrendChart from '../components/TrendChart';
import RatioTable from '../components/RatioTable';

interface CompanyProps {
  ticker: string;
  initialCompany?: CompanyResponse | null;
  onBackToSearch: () => void;
  className?: string;
}

type TabKey = 'overview' | 'ratios' | 'health' | 'peers' | 'flags' | 'report';

export const Company: React.FC<CompanyProps> = ({
  ticker,
  initialCompany,
  onBackToSearch,
  className = '',
}) => {
  const [financials, setFinancials] = useState<CompanyFinancialsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedFy, setSelectedFy] = useState<number | null>(null);
  const [backend, setBackend] = useState<BackendType>('local');
  const [judge, setJudge] = useState<boolean>(false);
  const [activeTab, setActiveTab] = useState<TabKey>('overview');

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

  const tabs: Array<{ key: TabKey; label: string; icon: React.ComponentType<{ className?: string }> }> = [
    { key: 'overview', label: 'Overview', icon: BarChart3 },
    { key: 'ratios', label: 'Ratios', icon: Activity },
    { key: 'health', label: 'Health Scores', icon: ShieldAlert },
    { key: 'peers', label: 'Peers', icon: Users },
    { key: 'flags', label: 'Red Flags', icon: AlertCircle },
    { key: 'report', label: 'AI Report', icon: FileText },
  ];

  return (
    <div className={`max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 ${className}`}>
      {/* Top Bar Navigation */}
      <div className="flex items-center justify-between mb-4">
        <button
          type="button"
          onClick={onBackToSearch}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-gray-600 hover:text-indigo-600 transition-colors"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Search</span>
        </button>

        <Disclaimer className="hidden md:flex" />
      </div>

      {/* Header Banner */}
      <div className="bg-white rounded-xl border border-gray-200 shadow-sm p-6 mb-6">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-3">
              <span className="font-mono font-extrabold text-xl sm:text-2xl bg-indigo-600 text-white px-3 py-1 rounded-lg shadow-xs">
                {ticker.toUpperCase()}
              </span>
              <h1 className="text-xl sm:text-2xl font-bold text-gray-900">{companyName}</h1>
            </div>

            <div className="mt-2 text-xs sm:text-sm text-gray-500 flex flex-wrap items-center gap-x-4 gap-y-1">
              {sic && <span>SIC: <strong className="text-gray-700">{sic}</strong></span>}
              {sicDesc && <span>Sector: <strong className="text-gray-700">{sicDesc}</strong></span>}
              {cik && <span>CIK: <strong className="text-gray-700">{cik}</strong></span>}
              <span className="text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded font-medium">
                10-K Audited Facts
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {/* Fiscal Year Selector */}
            {fiscalYears.length > 0 && (
              <div className="flex items-center gap-1.5 bg-gray-50 border border-gray-200 rounded-lg p-1.5">
                <label htmlFor="fy-selector" className="text-xs font-semibold text-gray-500 uppercase px-1">
                  Fiscal Year:
                </label>
                <select
                  id="fy-selector"
                  value={activeFy}
                  onChange={(e) => setSelectedFy(Number(e.target.value))}
                  className="bg-white border border-gray-300 rounded px-2.5 py-1 text-sm font-bold text-gray-800 focus:outline-none focus:ring-2 focus:ring-indigo-500"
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
      <div className="border-b border-gray-200 mb-6">
        <nav className="flex space-x-2 sm:space-x-6 overflow-x-auto" aria-label="Tabs">
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => setActiveTab(tab.key)}
                className={`flex items-center gap-2 py-3 px-3 border-b-2 font-medium text-sm whitespace-nowrap transition-colors ${
                  isActive
                    ? 'border-indigo-600 text-indigo-600 font-semibold'
                    : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
                }`}
              >
                <Icon className={`w-4 h-4 ${isActive ? 'text-indigo-600' : 'text-gray-400'}`} />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      {/* Loading & Error States */}
      {loading && (
        <div className="p-12 text-center bg-white rounded-xl border border-gray-200 shadow-sm">
          <RefreshCw className="w-8 h-8 animate-spin text-indigo-600 mx-auto mb-3" />
          <p className="text-sm font-medium text-gray-700">Loading aligned financial facts and ratios...</p>
        </div>
      )}

      {error && !loading && (
        <div className="p-6 bg-rose-50 border border-rose-200 rounded-xl text-rose-700 text-sm">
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
              <KpiCards
                fy={activeFy}
                facts={currentFacts}
                ratios={currentRatios}
                prevFacts={prevFacts}
              />

              <TrendChart
                fiscalYears={fiscalYears}
                facts={financials.facts}
                ratios={financials.ratios}
              />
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

          {/* TAB 3: Health (Placeholder for Task 12) */}
          {activeTab === 'health' && (
            <div className="bg-white rounded-xl border border-gray-200 shadow-sm p-8 text-center">
              <ShieldAlert className="w-12 h-12 text-indigo-400 mx-auto mb-3" />
              <h3 className="text-lg font-semibold text-gray-900">Health Scores</h3>
              <p className="text-sm text-gray-500 max-w-md mx-auto mt-2">
                Altman Z''-Score (bankruptcy risk), Piotroski F-Score (financial strength), and Beneish M-Score (earnings manipulation detection).
              </p>
              <div className="mt-6 inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-indigo-50 text-indigo-700 text-xs font-medium">
                <HelpCircle className="w-4 h-4" />
                Integration scheduled for Task 12
              </div>
            </div>
          )}

          {/* TAB 4: Peers (Placeholder for Task 14) */}
          {activeTab === 'peers' && (
            <div className="bg-white rounded-xl border border-gray-200 shadow-sm p-8 text-center">
              <Users className="w-12 h-12 text-indigo-400 mx-auto mb-3" />
              <h3 className="text-lg font-semibold text-gray-900">Peer Benchmarking</h3>
              <p className="text-sm text-gray-500 max-w-md mx-auto mt-2">
                Cross-sectional percentile ranking and median comparisons across peer companies sharing SIC {sic || 'industry'}.
              </p>
              <div className="mt-6 inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-indigo-50 text-indigo-700 text-xs font-medium">
                <HelpCircle className="w-4 h-4" />
                Integration scheduled for Task 14
              </div>
            </div>
          )}

          {/* TAB 5: Red Flags (Placeholder for Task 13) */}
          {activeTab === 'flags' && (
            <div className="bg-white rounded-xl border border-gray-200 shadow-sm p-8 text-center">
              <AlertCircle className="w-12 h-12 text-indigo-400 mx-auto mb-3" />
              <h3 className="text-lg font-semibold text-gray-900">Red Flags & Forensics</h3>
              <p className="text-sm text-gray-500 max-w-md mx-auto mt-2">
                Automated detection of accounting anomalies, receivables outstripping revenue, inventory buildup, and divergence between net income and cash flow.
              </p>
              <div className="mt-6 inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-indigo-50 text-indigo-700 text-xs font-medium">
                <HelpCircle className="w-4 h-4" />
                Integration scheduled for Task 13
              </div>
            </div>
          )}

          {/* TAB 6: AI Report (Placeholder for Task 11) */}
          {activeTab === 'report' && (
            <div className="bg-white rounded-xl border border-gray-200 shadow-sm p-8 text-center">
              <FileText className="w-12 h-12 text-indigo-400 mx-auto mb-3" />
              <h3 className="text-lg font-semibold text-gray-900">AI Report View</h3>
              <p className="text-sm text-gray-500 max-w-md mx-auto mt-2">
                Grounded per-section commentary with live numerical verification highlighting and qualitative LLM-as-a-judge verdicts.
              </p>
              <div className="mt-6 inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-indigo-50 text-indigo-700 text-xs font-medium">
                <HelpCircle className="w-4 h-4" />
                Integration scheduled for Task 11 (MVP Gate)
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default Company;
