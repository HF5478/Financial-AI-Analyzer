import React, { useState, useEffect, useRef } from 'react';
import {
  FileText,
  RefreshCw,
  AlertCircle,
  AlertTriangle,
  CheckCircle,
  HelpCircle,
  ShieldCheck,
  Cpu,
  Clock,
  Sparkles,
  BookOpen,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import {
  getSections,
  generateSection,
  SectionItemResponse,
  SectionReportResponse,
} from '../api';
import { BackendType } from './BackendSelector';
import VerifiedText from './VerifiedText';

export interface ReportViewProps {
  ticker: string;
  fy: number;
  backend: BackendType;
  judge: boolean;
  className?: string;
}

export const ReportView: React.FC<ReportViewProps> = ({
  ticker,
  fy,
  backend,
  judge,
  className = '',
}) => {
  const [sections, setSections] = useState<SectionItemResponse[]>([]);
  const [sectionsLoading, setSectionsLoading] = useState<boolean>(true);
  const [sectionsError, setSectionsError] = useState<string | null>(null);

  const [sectionReports, setSectionReports] = useState<
    Record<string, SectionReportResponse>
  >({});
  const [sectionErrors, setSectionErrors] = useState<Record<string, string>>({});
  const [sectionLoading, setSectionLoading] = useState<Record<string, boolean>>({});

  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [currentGeneratingIndex, setCurrentGeneratingIndex] = useState<number>(0);
  const [expandedExcerpts, setExpandedExcerpts] = useState<Record<string, boolean>>({});

  const toggleExcerpts = (sectionId: string) => {
    setExpandedExcerpts((prev) => ({
      ...prev,
      [sectionId]: prev[sectionId] === false ? true : false,
    }));
  };

  const activeRunRef = useRef<number>(0);
  const sectionsCacheRef = useRef<SectionItemResponse[]>([]);

  // Sequential generation run
  const runGeneration = async (
    targetTicker: string,
    targetFy: number,
    targetBackend: BackendType,
    targetJudge: boolean
  ) => {
    const currentRunId = ++activeRunRef.current;
    setIsGenerating(true);
    setSectionErrors({});
    setSectionReports({});
    setSectionLoading({});

    let currentSections = sectionsCacheRef.current;
    if (!currentSections || currentSections.length === 0) {
      setSectionsLoading(true);
      setSectionsError(null);
      try {
        currentSections = await getSections();
        if (activeRunRef.current !== currentRunId) return;
        sectionsCacheRef.current = currentSections;
        setSections(currentSections);
      } catch (err: any) {
        if (activeRunRef.current !== currentRunId) return;
        setSectionsError(err.message || 'Failed to fetch report sections');
        setIsGenerating(false);
        setSectionsLoading(false);
        return;
      } finally {
        if (activeRunRef.current === currentRunId) {
          setSectionsLoading(false);
        }
      }
    }

    if (!currentSections || currentSections.length === 0) {
      setIsGenerating(false);
      return;
    }

    for (let i = 0; i < currentSections.length; i++) {
      if (activeRunRef.current !== currentRunId) return;
      const sec = currentSections[i];
      setCurrentGeneratingIndex(i + 1);
      setSectionLoading((prev) => ({ ...prev, [sec.id]: true }));

      try {
        const report = await generateSection(targetTicker, sec.id, {
          fy: targetFy,
          backend: targetBackend,
          judge: targetJudge,
        });
        if (activeRunRef.current !== currentRunId) return;
        setSectionReports((prev) => ({ ...prev, [sec.id]: report }));
      } catch (err: any) {
        if (activeRunRef.current !== currentRunId) return;
        setSectionErrors((prev) => ({
          ...prev,
          [sec.id]: err.message || `Failed to generate section ${sec.title}`,
        }));
      } finally {
        if (activeRunRef.current === currentRunId) {
          setSectionLoading((prev) => ({ ...prev, [sec.id]: false }));
        }
      }
    }

    if (activeRunRef.current === currentRunId) {
      setIsGenerating(false);
    }
  };

  useEffect(() => {
    runGeneration(ticker, fy, backend, judge);
    return () => {
      activeRunRef.current++;
    };
  }, [ticker, fy, backend, judge]);

  // Retry an individual failed section
  const retrySection = async (sectionId: string) => {
    setSectionLoading((prev) => ({ ...prev, [sectionId]: true }));
    setSectionErrors((prev) => {
      const next = { ...prev };
      delete next[sectionId];
      return next;
    });

    try {
      const report = await generateSection(ticker, sectionId, {
        fy,
        backend,
        judge,
      });
      setSectionReports((prev) => ({ ...prev, [sectionId]: report }));
    } catch (err: any) {
      setSectionErrors((prev) => ({
        ...prev,
        [sectionId]: err.message || `Failed to generate section`,
      }));
    } finally {
      setSectionLoading((prev) => ({ ...prev, [sectionId]: false }));
    }
  };

  // Metrics computation
  const completedReports = Object.values(sectionReports).filter(
    (r): r is SectionReportResponse => Boolean(r)
  );

  const totalMentions = completedReports.reduce(
    (acc, r) => acc + (r.mentions?.length || 0),
    0
  );

  const verifiedCount = completedReports.reduce(
    (acc, r) =>
      acc + (r.mentions?.filter((m) => m.status === 'verified').length || 0),
    0
  );

  const unverifiedCount = completedReports.reduce(
    (acc, r) =>
      acc + (r.mentions?.filter((m) => m.status === 'unverified').length || 0),
    0
  );

  const checkableCount = verifiedCount + unverifiedCount;
  const overallUnsupportedRate =
    checkableCount > 0
      ? `${((unverifiedCount / checkableCount) * 100).toFixed(1)}%`
      : '0.0%';

  const totalLatency = completedReports.reduce(
    (acc, r) => acc + (typeof r.latency_s === 'number' ? r.latency_s : 0),
    0
  );

  const activeModel =
    completedReports.find((r) => r.model)?.model ||
    (backend === 'local' ? 'Local LLM' : 'OpenRouter');

  return (
    <div className={`space-y-6 ${className}`}>
      {/* Summary Banner */}
      <div className="bg-white rounded-xl border border-gray-200 shadow-sm p-6">
        {/* Prominent Disclaimer Banner */}
        <div className="flex items-center gap-2 bg-amber-50 border border-amber-200 text-amber-800 px-3.5 py-2.5 rounded-lg text-xs font-medium mb-6">
          <AlertCircle className="w-4 h-4 text-amber-600 shrink-0" />
          <span>
            Educational analysis generated with AI assistance. Not investment advice.
          </span>
        </div>

        {/* Top Header & Trigger Action */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
          <div>
            <div className="flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-indigo-600" />
              <h2 className="text-lg font-bold text-gray-900">
                AI Report — {ticker.toUpperCase()} (FY {fy})
              </h2>
            </div>
            <p className="text-xs text-gray-500 mt-1">
              Grounded commentary with numerical fact-checking against SEC 10-K XBRL data.
            </p>
          </div>

          <button
            type="button"
            onClick={() => runGeneration(ticker, fy, backend, judge)}
            disabled={isGenerating}
            className="inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-600 text-white text-xs font-semibold rounded-lg hover:bg-indigo-700 disabled:opacity-50 transition shadow-xs select-none"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isGenerating ? 'animate-spin' : ''}`} />
            <span>{isGenerating ? 'Generating...' : 'Regenerate Report'}</span>
          </button>
        </div>

        {/* Overall Metrics Cards */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          <div className="bg-gray-50 border border-gray-200 rounded-lg p-3">
            <div className="text-xs font-medium text-gray-500">Numbers Cited</div>
            <div className="text-xl font-bold text-gray-900 mt-1">{totalMentions}</div>
          </div>

          <div className="bg-emerald-50 border border-emerald-200 rounded-lg p-3">
            <div className="text-xs font-medium text-emerald-700">Verified Facts</div>
            <div className="text-xl font-bold text-emerald-800 mt-1">{verifiedCount}</div>
          </div>

          <div className="bg-amber-50 border border-amber-200 rounded-lg p-3">
            <div className="text-xs font-medium text-amber-700">Unverified Facts</div>
            <div className="text-xl font-bold text-amber-800 mt-1">{unverifiedCount}</div>
          </div>

          <div className="bg-gray-50 border border-gray-200 rounded-lg p-3">
            <div className="text-xs font-medium text-gray-500">Unverified Rate</div>
            <div className="text-xl font-bold text-gray-900 mt-1">{overallUnsupportedRate}</div>
          </div>

          <div className="bg-indigo-50 border border-indigo-200 rounded-lg p-3">
            <div className="text-xs font-medium text-indigo-700">Active Model</div>
            <div className="text-xs font-bold text-indigo-950 mt-1 truncate" title={activeModel}>
              {activeModel}
            </div>
            <div className="text-[10px] text-indigo-600 uppercase font-semibold mt-0.5">
              {backend === 'local' ? 'Local' : 'OpenRouter'}
            </div>
          </div>

          <div className="bg-gray-50 border border-gray-200 rounded-lg p-3">
            <div className="text-xs font-medium text-gray-500">Total Latency</div>
            <div className="text-xl font-bold text-gray-900 mt-1">
              {totalLatency.toFixed(1)}s
            </div>
          </div>
        </div>

        {/* Active Generation Progress Indicator */}
        {isGenerating && (
          <div className="mt-4 bg-indigo-50/70 border border-indigo-200 rounded-lg p-3.5 flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <RefreshCw className="w-4 h-4 text-indigo-600 animate-spin" />
              <span className="text-xs font-semibold text-indigo-900">
                Generating section {currentGeneratingIndex} of {sections.length}...
              </span>
            </div>
            <span className="text-xs font-mono font-medium text-indigo-700">
              {Math.round(
                (currentGeneratingIndex / Math.max(sections.length, 1)) * 100
              )}
              %
            </span>
          </div>
        )}
      </div>

      {/* Sections List View */}
      {sectionsLoading && sections.length === 0 && (
        <div className="p-10 text-center bg-white rounded-xl border border-gray-200 shadow-sm">
          <RefreshCw className="w-6 h-6 animate-spin text-indigo-600 mx-auto mb-2" />
          <p className="text-sm font-medium text-gray-600">
            Loading available report sections...
          </p>
        </div>
      )}

      {sectionsError && (
        <div className="p-4 bg-rose-50 border border-rose-200 rounded-xl text-rose-800 text-sm flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertCircle className="w-5 h-5 text-rose-600" />
            <span>{sectionsError}</span>
          </div>
          <button
            type="button"
            onClick={() => runGeneration(ticker, fy, backend, judge)}
            className="px-3 py-1 bg-rose-600 text-white text-xs font-semibold rounded-md hover:bg-rose-700"
          >
            Retry
          </button>
        </div>
      )}

      {sections.length > 0 && (
        <div className="space-y-6">
          {sections.map((sec) => {
            const report = sectionReports[sec.id];
            const error = sectionErrors[sec.id];
            const loading = sectionLoading[sec.id];

            return (
              <div
                key={sec.id}
                data-testid={`section-card-${sec.id}`}
                className="bg-white rounded-xl border border-gray-200 shadow-sm overflow-hidden"
              >
                {/* Section Header */}
                <div className="px-6 py-4 border-b border-gray-100 flex flex-col sm:flex-row sm:items-center justify-between gap-2 bg-gray-50/50">
                  <div className="flex items-center gap-2">
                    <FileText className="w-4 h-4 text-indigo-600" />
                    <h3 className="text-base font-bold text-gray-900">{sec.title}</h3>
                  </div>

                  {report && (
                    <div className="flex flex-wrap items-center gap-2">
                      {/* Unsupported rate badge */}
                      <span
                        data-testid="unsupported-rate-badge"
                        className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-semibold ${
                          (report.unsupported_rate ?? 0) === 0
                            ? 'bg-emerald-100 text-emerald-800'
                            : 'bg-amber-100 text-amber-800'
                        }`}
                      >
                        {report.unsupported_rate !== null
                          ? `${(report.unsupported_rate * 100).toFixed(1)}% unverified`
                          : '0.0% unverified'}
                      </span>

                      {/* Cited Excerpts Count badge */}
                      {report.excerpts && report.excerpts.length > 0 && (
                        <span
                          data-testid="cited-excerpts-badge"
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200"
                        >
                          <BookOpen className="w-3 h-3 text-indigo-600" />
                          <span>
                            {report.excerpts.length} Excerpt{report.excerpts.length > 1 ? 's' : ''}
                          </span>
                        </span>
                      )}

                      {/* Model & Latency badge */}
                      <span
                        data-testid="model-latency-badge"
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-gray-100 text-gray-700"
                      >
                        <Cpu className="w-3 h-3 text-gray-500" />
                        <span>{report.model}</span>
                        <Clock className="w-3 h-3 ml-1 text-gray-400" />
                        <span>({report.latency_s.toFixed(1)}s)</span>
                      </span>
                    </div>
                  )}
                </div>

                {/* Section Card Body */}
                <div className="p-6">
                  {/* Successfully Generated Section */}
                  {report && (
                    <div>
                      <VerifiedText text={report.text} mentions={report.mentions} />

                      {/* Qualitative LLM-as-a-Judge Verdicts */}
                      {report.judged &&
                        report.verdicts &&
                        report.verdicts.length > 0 && (
                          <div className="mt-5 pt-4 border-t border-gray-100">
                            <div className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2.5 flex items-center gap-1.5">
                              <ShieldCheck className="w-3.5 h-3.5 text-indigo-600" />
                              <span>
                                LLM-as-a-Judge Fact Checks ({report.verdicts.length})
                              </span>
                            </div>
                            <div className="space-y-2">
                              {report.verdicts.map((v, idx) => {
                                const isSupported = v.verdict === 'supported';
                                const isContradicted = v.verdict === 'contradicted';
                                const isNotVerifiable =
                                  v.verdict === 'not_verifiable';

                                return (
                                  <div
                                    key={idx}
                                    data-verdict={v.verdict}
                                    className={`p-3 rounded-lg border text-xs ${
                                      isSupported
                                        ? 'bg-emerald-50/70 border-emerald-200 text-emerald-900'
                                        : isContradicted
                                        ? 'bg-rose-50/70 border-rose-200 text-rose-900'
                                        : 'bg-gray-50 border-gray-200 text-gray-800'
                                    }`}
                                  >
                                    <div className="flex items-start gap-2">
                                      {isSupported && (
                                        <CheckCircle className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                                      )}
                                      {isContradicted && (
                                        <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
                                      )}
                                      {isNotVerifiable && (
                                        <HelpCircle className="w-4 h-4 text-gray-500 shrink-0 mt-0.5" />
                                      )}
                                      <div className="flex-1 min-w-0">
                                        <div className="flex items-center gap-2 mb-1 flex-wrap">
                                          <span
                                            className={`inline-block px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider ${
                                              isSupported
                                                ? 'bg-emerald-100 text-emerald-800'
                                                : isContradicted
                                                ? 'bg-rose-100 text-rose-800'
                                                : 'bg-gray-200 text-gray-700'
                                            }`}
                                          >
                                            {isSupported
                                              ? 'Supported'
                                              : isContradicted
                                              ? 'Contradicted'
                                              : 'Not Verifiable'}
                                          </span>
                                          <span className="font-semibold text-gray-900">
                                            {v.claim}
                                          </span>
                                        </div>
                                        {v.evidence && v.evidence.length > 0 && (
                                          <div className="text-[11px] text-gray-600 mt-1.5 flex items-center gap-1.5 flex-wrap">
                                            <span className="font-semibold text-gray-700">
                                              Evidence:
                                            </span>
                                            {v.evidence.map((ev, eIdx) => (
                                              <span
                                                key={eIdx}
                                                className="bg-white border border-gray-200 rounded px-1.5 py-0.5 font-mono text-[10px] text-gray-700 shadow-2xs"
                                              >
                                                {ev}
                                              </span>
                                            ))}
                                          </div>
                                        )}
                                      </div>
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          </div>
                        )}

                      {/* 10-K Qualitative Excerpts (RAG) */}
                      {report.excerpts && report.excerpts.length > 0 && (
                        <div
                          className="mt-5 pt-4 border-t border-gray-100"
                          data-testid={`excerpts-section-${sec.id}`}
                        >
                          <button
                            type="button"
                            onClick={() => toggleExcerpts(sec.id)}
                            data-testid={`toggle-excerpts-${sec.id}`}
                            className="w-full flex items-center justify-between text-left text-xs font-semibold text-gray-700 hover:text-indigo-600 transition group select-none"
                          >
                            <div className="flex items-center gap-1.5">
                              <BookOpen className="w-3.5 h-3.5 text-indigo-600" />
                              <span className="uppercase tracking-wider text-[11px] text-gray-500 font-semibold group-hover:text-indigo-600">
                                10-K Qualitative Excerpts ({report.excerpts.length})
                              </span>
                            </div>
                            <div className="flex items-center gap-2">
                              <div className="flex items-center gap-1 flex-wrap">
                                {report.excerpts.map((exc) => (
                                  <span
                                    key={exc.id}
                                    data-testid={`cited-pill-${exc.id}`}
                                    className="bg-indigo-100 text-indigo-800 text-[10px] font-mono font-bold px-1.5 py-0.5 rounded border border-indigo-200"
                                  >
                                    [{exc.id}]
                                  </span>
                                ))}
                              </div>
                              {expandedExcerpts[sec.id] !== false ? (
                                <ChevronUp className="w-4 h-4 text-gray-400 group-hover:text-indigo-600" />
                              ) : (
                                <ChevronDown className="w-4 h-4 text-gray-400 group-hover:text-indigo-600" />
                              )}
                            </div>
                          </button>

                          {expandedExcerpts[sec.id] !== false && (
                            <div
                              data-testid={`excerpts-drawer-${sec.id}`}
                              className="mt-3 space-y-2.5"
                            >
                              {report.excerpts.map((exc) => (
                                <div
                                  key={exc.id}
                                  data-testid={`excerpt-card-${exc.id}`}
                                  className="bg-indigo-50/40 border border-indigo-100 rounded-lg p-3 text-xs"
                                >
                                  <div className="flex items-center justify-between gap-2 mb-1.5">
                                    <div className="flex items-center gap-2">
                                      <span
                                        data-testid={`excerpt-id-${exc.id}`}
                                        className="bg-indigo-600 text-white text-[10px] font-mono font-bold px-1.5 py-0.5 rounded shadow-2xs"
                                      >
                                        [{exc.id}]
                                      </span>
                                      <span className="text-[11px] font-semibold text-gray-700">
                                        {exc.item === '1A'
                                          ? 'Item 1A (Risk Factors)'
                                          : exc.item === '7'
                                          ? "Item 7 (Management's Discussion & Analysis)"
                                          : `Item ${exc.item}`}
                                      </span>
                                    </div>
                                  </div>
                                  <p className="text-gray-700 leading-relaxed text-[11px] italic pl-2.5 border-l-2 border-indigo-400 bg-white/70 py-1.5 px-2 rounded-r">
                                    "{exc.text}"
                                  </p>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}

                  {/* Section Error State */}
                  {error && !loading && (
                    <div className="bg-rose-50 border border-rose-200 rounded-lg p-4 text-rose-800 text-xs">
                      <div className="flex items-center gap-2 font-semibold text-rose-900 text-sm">
                        <AlertCircle className="w-4 h-4 text-rose-600" />
                        <span>Section Generation Warning:</span>
                      </div>
                      <p className="mt-1 font-mono text-[11px] text-rose-700">{error}</p>
                      <button
                        type="button"
                        onClick={() => retrySection(sec.id)}
                        className="mt-3 inline-flex items-center gap-1.5 px-3 py-1.5 bg-rose-600 text-white text-xs font-semibold rounded-lg hover:bg-rose-700 transition"
                      >
                        <RefreshCw className="w-3.5 h-3.5" />
                        <span>Retry Section</span>
                      </button>
                    </div>
                  )}

                  {/* Section In-Progress State */}
                  {loading && (
                    <div className="py-8 text-center">
                      <RefreshCw className="w-5 h-5 text-indigo-600 animate-spin mx-auto mb-2" />
                      <p className="text-xs text-gray-500 font-medium">
                        Generating {sec.title}...
                      </p>
                    </div>
                  )}

                  {/* Pending State */}
                  {!report && !error && !loading && (
                    <div className="py-6 text-center text-xs text-gray-400">
                      Pending generation...
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default ReportView;
