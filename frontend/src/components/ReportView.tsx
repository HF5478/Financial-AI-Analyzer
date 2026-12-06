import React, { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  Check,
  Clock,
  Copy,
  Cpu,
  Download,
  FileText,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import {
  generateFullReport,
  getSavedReport,
  Excerpt,
  CompanyFinancialsResponse,
  AnalysisResponse,
  FullReportResponse,
  FullReportSectionStat,
  MentionResponse,
} from '../api';
import { BackendType } from './BackendSelector';
import { Button, Card } from './ui';
import VerifiedText from './VerifiedText';
import Disclaimer from './Disclaimer';
import { ReportFigures } from './report/ReportFigures';
import { sectionIdForTitle } from './report/figureSections';
import CitationModal, { citationItemTitle, type CitationContext } from './CitationModal';

export interface ReportViewProps {
  ticker: string;
  fy: number;
  backend: BackendType;
  judge: boolean;
  /** Optional data used to draw charts and tables under each report section. */
  financials?: CompanyFinancialsResponse | null;
  analysis?: AnalysisResponse | null;
  className?: string;
}

/** Progress copy shown while the single LLM call runs; time-based, purely cosmetic. */
const PROGRESS_STAGES: { afterSeconds: number; text: string }[] = [
  { afterSeconds: 0, text: 'Collecting ledger facts and 10-K excerpts…' },
  { afterSeconds: 8, text: 'Writing all ten topics in a single pass…' },
  { afterSeconds: 40, text: 'Still writing. Full reports take longer than a single section…' },
  { afterSeconds: 90, text: 'Almost there. Verifying every figure against the ledger…' },
];

const VERDICT_STYLES: Record<string, string> = {
  supported: 'bg-emerald-50 text-emerald-700 ring-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:ring-emerald-900',
  contradicted: 'bg-rose-50 text-rose-700 ring-rose-200 dark:bg-rose-950/40 dark:text-rose-300 dark:ring-rose-900',
  not_verifiable: 'bg-amber-50 text-amber-700 ring-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:ring-amber-900',
};

const VERDICT_LABELS: Record<string, string> = {
  supported: 'Supported',
  contradicted: 'Contradicted',
  not_verifiable: 'Not verifiable',
};

const ITEM_LABELS: Record<string, string> = {
  '1A': 'Item 1A (Risk Factors)',
  '7': "Item 7 (MD&A)",
};

interface SourceSpan {
  text: string;
  start: number;
  end: number;
}

type Block =
  | { kind: 'paragraph'; span: SourceSpan }
  | { kind: 'list'; items: SourceSpan[] }
  | { kind: 'h3'; span: SourceSpan };

interface Group {
  /** Level-2 heading title, or null for any content before the first heading. */
  title: string | null;
  /** Index among level-2 headings (matches the backend `sections` array), or -1 for preamble. */
  index: number;
  blocks: Block[];
}

/**
 * Split the Markdown body into level-2 groups while keeping absolute character offsets,
 * so backend mention spans (computed on the full markdown) can be sliced per block.
 */
export function parseReport(md: string): Group[] {
  const groups: Group[] = [{ title: null, index: -1, blocks: [] }];
  let paragraph: SourceSpan | null = null;
  let list: SourceSpan[] | null = null;
  let offset = 0;

  const flush = () => {
    if (paragraph) {
      groups[groups.length - 1].blocks.push({ kind: 'paragraph', span: paragraph });
      paragraph = null;
    }
    if (list) {
      groups[groups.length - 1].blocks.push({ kind: 'list', items: list });
      list = null;
    }
  };

  for (const raw of md.split('\n')) {
    const lineStart = offset;
    const lineEnd = offset + raw.length;
    offset = lineEnd + 1;
    const trimmed = raw.trim();

    if (trimmed === '') {
      flush();
      continue;
    }
    if (raw.startsWith('## ')) {
      flush();
      const title = raw.slice(3).trim();
      const index = groups.filter((g) => g.title !== null).length;
      groups.push({ title, index, blocks: [] });
      continue;
    }
    if (raw.startsWith('### ')) {
      flush();
      groups[groups.length - 1].blocks.push({
        kind: 'h3',
        span: { text: raw.slice(4).trim(), start: lineStart + 4, end: lineEnd },
      });
      continue;
    }
    const bullet = /^\s*[-*]\s+/.exec(raw);
    if (bullet) {
      if (paragraph) flush();
      const itemStart = lineStart + bullet[0].length;
      if (!list) list = [];
      list.push({ text: raw.slice(bullet[0].length), start: itemStart, end: lineEnd });
      continue;
    }
    if (list) flush();
    if (!paragraph) {
      paragraph = { text: '', start: lineStart, end: lineEnd };
    }
    paragraph.end = lineEnd;
  }
  flush();

  return groups.filter((g) => g.title !== null || g.blocks.length > 0);
}

/** Mentions whose span lies fully inside [start, end), re-based to that slice. */
function mentionsWithin(mentions: MentionResponse[], start: number, end: number): MentionResponse[] {
  return mentions
    .filter((m) => m.start >= start && m.end <= end)
    .map((m) => ({ ...m, start: m.start - start, end: m.end - start }));
}

/** A piece of report text: either plain text or a citation marker that points at a known excerpt. */
export type CitationSegment = { kind: 'text'; text: string } | { kind: 'citation'; id: string };

/** Matches a bracketed citation id such as [RF1] or [MD3]. Only ids in `knownIds` become chips. */
const CITATION_PATTERN = /\[([A-Za-z0-9][A-Za-z0-9_-]{0,31})\]/g;

/**
 * Splits text into plain runs and `[ID]` citation markers. Markers whose id is not in `knownIds`
 * stay part of the surrounding plain text. Adjacent markers such as `[MD3][MD1]` stay separate.
 */
export function splitCitations(text: string, knownIds: readonly string[]): CitationSegment[] {
  const known = new Set(knownIds);
  const segments: CitationSegment[] = [];
  const pushText = (value: string) => {
    if (!value) return;
    const prev = segments[segments.length - 1];
    if (prev && prev.kind === 'text') prev.text += value;
    else segments.push({ kind: 'text', text: value });
  };

  let last = 0;
  for (const match of text.matchAll(CITATION_PATTERN)) {
    const id = match[1];
    if (id === undefined || !known.has(id)) continue;
    const index = match.index ?? 0;
    pushText(text.slice(last, index));
    segments.push({ kind: 'citation', id });
    last = index + match[0].length;
  }
  pushText(text.slice(last));
  return segments;
}

/** Heading used for any text before the first level-2 heading. */
const PREAMBLE_TITLE = 'Opening text';
/** Abbreviations whose trailing period does not end a sentence. */
const SENTENCE_BREAK =
  /(?<!\b(?:U\.S|U\.K|e\.g|i\.e|vs|Inc|Corp|Co|Ltd|No|approx|Mr|Ms|Dr|St)\.)(?<=[.!?]["”')\]]?)\s+/;
/** Markdown prefixes stripped from a line before it is split into sentences. */
const LINE_PREFIX = /^\s*(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+|>\s*)/;

/**
 * Finds every sentence of the report that contains the citation marker `[id]`, together with the
 * level-2 section it sits in. Sections are delimited by `## ` headings. Duplicate sentences within
 * one section are reported once.
 */
export function findCitationContexts(markdown: string, id: string): CitationContext[] {
  const marker = `[${id}]`;
  const results: CitationContext[] = [];
  const seen = new Set<string>();
  let section = PREAMBLE_TITLE;

  for (const raw of markdown.split(/\r?\n/)) {
    if (raw.startsWith('## ')) {
      section = raw.slice(3).trim() || PREAMBLE_TITLE;
      continue;
    }
    const line = raw.replace(LINE_PREFIX, '');
    for (const part of line.split(SENTENCE_BREAK)) {
      const sentence = part.trim();
      if (!sentence || !sentence.includes(marker)) continue;
      const key = `${section}\u0000${sentence}`;
      if (seen.has(key)) continue;
      seen.add(key);
      results.push({ section, sentence });
    }
  }
  return results;
}

function verdictLabel(verdict: string): string {
  return VERDICT_LABELS[verdict] ?? verdict;
}

function formatTimestamp(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

const Stat: React.FC<{ label: string; value: React.ReactNode; hint?: string }> = ({ label, value, hint }) => (
  <div className="min-w-0">
    <div className="text-[11px] font-medium uppercase tracking-wide text-zinc-500">{label}</div>
    <div className="mt-1 truncate text-sm font-semibold text-zinc-900" title={hint}>
      {value}
    </div>
  </div>
);

const normTitle = (t: string): string =>
  t.toLowerCase().replace(/&/g, 'and').replace(/[^a-z0-9]+/g, ' ').trim();

/** Match backend per-heading stats to a rendered heading by title, not position, so an
 * extra or missing heading from the model can't shift badges onto the wrong section. */
export const statForTitle = (
  sections: FullReportSectionStat[],
  title: string,
): FullReportSectionStat | undefined => {
  const key = normTitle(title);
  return sections.find((s) => normTitle(s.title) === key);
};

const HeadingBadge: React.FC<{ stat?: FullReportSectionStat }> = ({ stat }) => {
  if (!stat) return null;
  if (stat.numbers_cited === 0) {
    return (
      <span className="rounded-full bg-zinc-100 px-2.5 py-0.5 text-xs font-medium text-zinc-500">
        No figures
      </span>
    );
  }
  const clean = stat.unverified.length === 0;
  return (
    <span
      className={`rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${
        clean
          ? 'bg-emerald-50 text-emerald-700 ring-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:ring-emerald-900'
          : 'bg-amber-50 text-amber-700 ring-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:ring-amber-900'
      }`}
    >
      {stat.verified}/{stat.numbers_cited} figures verified
    </span>
  );
};

/** Inline `[ID]` marker rendered as a button chip that opens the citation popup. */
const CitationChip: React.FC<{ id: string; label: string; onOpen: (id: string) => void }> = ({ id, label, onOpen }) => (
  <button
    type="button"
    translate="no"
    onClick={() => onOpen(id)}
    aria-label={`Open citation ${id}: ${label}`}
    className="mx-0.5 inline-flex items-center whitespace-nowrap rounded-md bg-brand-50 px-1.5 py-px align-baseline font-mono text-[11px] font-semibold leading-5 text-brand-700 ring-1 ring-inset ring-brand-200 transition-colors duration-150 hover:bg-brand-100 hover:text-brand-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-1 focus-visible:ring-offset-surface dark:bg-brand-500/15 dark:text-brand-300 dark:ring-brand-500/30 dark:hover:bg-brand-500/25 [-webkit-tap-highlight-color:transparent]"
  >
    {`[${id}]`}
  </button>
);

/** Turn **bold** markers in model text into <strong>; unmatched markers are left alone. */
const renderBold = (text: string): React.ReactNode => {
  if (!text.includes('**')) return text;
  return text.split(/(\*\*[^*\n]+\*\*)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') && part.length > 4 ? (
      <strong key={i} className="font-semibold text-zinc-900">
        {part.slice(2, -2)}
      </strong>
    ) : (
      <Fragment key={i}>{part}</Fragment>
    ),
  );
};

export const ReportView: React.FC<ReportViewProps> = ({ ticker, fy, backend, judge, financials, analysis, className = '' }) => {
  const [report, setReport] = useState<FullReportResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [elapsed, setElapsed] = useState<number>(0);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState<boolean>(false);
  /** Id of the citation whose popup is open, or null when it is closed. */
  const [activeCitation, setActiveCitation] = useState<string | null>(null);
  const requestIdRef = useRef<number>(0);

  // Reset when the company, year or settings change so a stale report is never shown.
  // If a report for these settings is already saved on the server, show it straight away.
  useEffect(() => {
    const id = ++requestIdRef.current;
    setReport(null);
    setError(null);
    setLoading(false);
    setActiveCitation(null);
    getSavedReport(ticker, { fy, backend, judge }).then((saved) => {
      if (saved && id === requestIdRef.current) setReport(saved);
    });
  }, [ticker, fy, backend, judge]);

  // Invalidate in-flight requests on unmount.
  useEffect(() => {
    return () => {
      requestIdRef.current += 1;
    };
  }, []);

  // Elapsed-time ticker for the loading state.
  useEffect(() => {
    if (!loading) return;
    const started = Date.now();
    setElapsed(0);
    const handle = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(handle);
  }, [loading]);

  const progressText = useMemo(() => {
    let text = PROGRESS_STAGES[0].text;
    for (const stage of PROGRESS_STAGES) {
      if (elapsed >= stage.afterSeconds) text = stage.text;
    }
    return text;
  }, [elapsed]);

  const groups = useMemo(() => (report ? parseReport(report.markdown) : []), [report]);

  // Citation wiring: excerpts by id, and the order citations are visited in the popup
  // (first appearance in the report, then any excerpt that is never cited inline).
  const excerptById = useMemo(() => {
    const byId = new Map<string, Excerpt>();
    for (const e of report?.excerpts ?? []) byId.set(e.id, e);
    return byId;
  }, [report]);
  const citationIds = useMemo(() => [...excerptById.keys()], [excerptById]);
  const citationOrder = useMemo(() => {
    const order: string[] = [];
    for (const seg of splitCitations(report?.markdown ?? '', citationIds)) {
      if (seg.kind === 'citation' && !order.includes(seg.id)) order.push(seg.id);
    }
    for (const id of citationIds) {
      if (!order.includes(id)) order.push(id);
    }
    return order;
  }, [report, citationIds]);
  const activeExcerpt = activeCitation !== null ? excerptById.get(activeCitation) ?? null : null;
  const activeOrderIndex = activeCitation !== null ? citationOrder.indexOf(activeCitation) : -1;
  const activeCitedIn = useMemo(
    () => (report && activeCitation !== null ? findCitationContexts(report.markdown, activeCitation) : []),
    [report, activeCitation],
  );

  const openCitation = (id: string) => setActiveCitation(id);
  const navigateCitation = (dir: 1 | -1) => {
    const next = citationOrder[activeOrderIndex + dir];
    if (next !== undefined) setActiveCitation(next);
  };

  /** Renders the plain text of a paragraph or list item with `[ID]` markers turned into chips. */
  const renderCitationText = (text: string): React.ReactNode =>
    splitCitations(text, citationIds).map((seg, i) =>
      seg.kind === 'text' ? (
        <Fragment key={i}>{renderBold(seg.text)}</Fragment>
      ) : (
        <CitationChip
          key={i}
          id={seg.id}
          label={citationItemTitle(excerptById.get(seg.id)?.item ?? '')}
          onOpen={openCitation}
        />
      ),
    );

  const run = async (refresh: boolean) => {
    const id = ++requestIdRef.current;
    setLoading(true);
    setError(null);
    setCopied(false);
    try {
      const result = await generateFullReport(ticker, { fy, backend, judge, refresh });
      if (id === requestIdRef.current) setReport(result);
    } catch (err) {
      if (id === requestIdRef.current) {
        setError(err instanceof Error ? err.message : 'Report generation failed.');
      }
    } finally {
      if (id === requestIdRef.current) setLoading(false);
    }
  };

  const copyMarkdown = async () => {
    if (!report) return;
    try {
      await navigator.clipboard.writeText(report.markdown);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError('Could not copy to the clipboard in this browser.');
    }
  };

  const downloadMarkdown = () => {
    if (!report) return;
    try {
      const blob = new Blob([report.markdown], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `${report.ticker}-FY${report.fy}-report.md`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch {
      setError('Could not start the download.');
    }
  };

  const tocEntries = groups.filter((g) => g.title !== null);
  const totals = report?.totals;

  return (
    <div className={`mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 ${className}`}>
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="flex items-center gap-2 text-xl font-semibold tracking-tight text-zinc-900">
            <Sparkles className="h-5 w-5 text-indigo-500" aria-hidden="true" />
            Full financial report
          </h2>
          <p className="mt-1 text-sm text-zinc-500">
            One document covering all ten topics for FY{fy}, with every figure checked against the fact ledger.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {report ? (
            <>
              <Button variant="secondary" onClick={copyMarkdown}>
                {copied ? <Check className="h-4 w-4" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
                {copied ? 'Copied' : 'Copy markdown'}
              </Button>
              <Button variant="secondary" onClick={downloadMarkdown}>
                <Download className="h-4 w-4" aria-hidden="true" />
                Download .md
              </Button>
              <Button variant="primary" onClick={() => run(true)} disabled={loading}>
                <RefreshCw className="h-4 w-4" aria-hidden="true" />
                Regenerate
              </Button>
            </>
          ) : (
            <Button variant="primary" onClick={() => run(false)} disabled={loading}>
              {loading ? (
                <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden="true" />
              ) : (
                <FileText className="h-4 w-4" aria-hidden="true" />
              )}
              {loading ? 'Generating…' : 'Generate full report'}
            </Button>
          )}
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="mt-6 flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 flex-shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      {loading && (
        <Card
          padded={false}
          role="status"
          aria-live="polite"
          className="mt-6 flex flex-col items-center gap-3 px-6 py-12 text-center"
        >
          <Loader2 className="h-6 w-6 animate-spin text-zinc-500" aria-hidden="true" />
          <p className="text-sm font-medium text-zinc-800">{progressText}</p>
          <p className="text-xs text-zinc-500">Elapsed {elapsed}s</p>
        </Card>
      )}

      {!report && !loading && !error && (
        <div className="mt-6 rounded-xl border border-dashed border-zinc-300 bg-zinc-50/60 px-6 py-12 text-center">
          <p className="text-sm text-zinc-600">
            No report yet. Generating one takes a single model call, and the result is cached for seven days.
          </p>
        </div>
      )}

      {report && totals && (
        <>
          {/* Totals strip */}
          <Card padded={false} className="mt-6 grid grid-cols-2 gap-x-6 gap-y-4 px-5 py-4 sm:grid-cols-4">
            <Stat label="Figures cited" value={totals.numbers_cited} />
            <Stat
              label="Verified"
              value={
                totals.verified_pct === null ? (
                  '—'
                ) : (
                  <span className="flex items-center gap-2">
                    {totals.verified_pct.toFixed(1)}%
                    <span className="h-1.5 w-16 overflow-hidden rounded-full bg-zinc-200">
                      <span
                        className="block h-full rounded-full bg-gradient-to-r from-emerald-400 to-teal-500 transition-[width] duration-500 ease-out motion-reduce:transition-none"
                        style={{ width: `${Math.min(100, totals.verified_pct)}%` }}
                      />
                    </span>
                  </span>
                )
              }
              hint={`${totals.verified} of ${totals.numbers_cited} verified, ${totals.unverified} unverified`}
            />
            <Stat
              label="Topics"
              value={`${totals.sections_found} of ${totals.sections_expected}`}
              hint={totals.missing_sections.length ? `Missing: ${totals.missing_sections.join(', ')}` : undefined}
            />
            <Stat label="Words" value={totals.word_count.toLocaleString()} />
            <Stat
              label="Model"
              value={
                <span className="inline-flex items-center gap-1.5">
                  <Cpu className="h-3.5 w-3.5 text-zinc-400" aria-hidden="true" />
                  {report.model}
                </span>
              }
            />
            <Stat
              label="Latency"
              value={
                <span className="inline-flex items-center gap-1.5">
                  <Clock className="h-3.5 w-3.5 text-zinc-400" aria-hidden="true" />
                  {(report.latency_ms / 1000).toFixed(1)}s
                </span>
              }
            />
            <Stat label="Generated" value={formatTimestamp(report.generated_at)} />
            <Stat
              label="Source"
              value={
                report.cached ? (
                  'Cached'
                ) : (
                  <span className="inline-flex items-center gap-1.5">
                    <ShieldCheck className="h-3.5 w-3.5 text-zinc-400" aria-hidden="true" />
                    {totals.judged ? 'Fresh, judged' : 'Fresh'}
                  </span>
                )
              }
            />
          </Card>

          {totals.missing_sections.length > 0 && (
            <p className="mt-3 text-xs text-amber-700 dark:text-amber-400">
              The model left out {totals.missing_sections.length} topic
              {totals.missing_sections.length === 1 ? '' : 's'}. Regenerate to try again.
            </p>
          )}

          <div className="mt-8 lg:grid lg:grid-cols-[14rem_minmax(0,1fr)] lg:gap-10">
            {/* Mobile contents */}
            <details className="mb-6 rounded-2xl border border-zinc-200 bg-surface px-4 py-3 shadow-card lg:hidden">
              <summary className="cursor-pointer text-sm font-medium text-zinc-700">Contents</summary>
              <ol className="mt-3 space-y-2 text-sm">
                {tocEntries.map((g) => (
                  <li key={`m-${g.index}`}>
                    <a href={`#report-sec-${g.index}`} className="text-zinc-600 hover:text-zinc-900">
                      {g.title}
                    </a>
                  </li>
                ))}
              </ol>
            </details>

            {/* Sticky table of contents (wide screens) */}
            <nav aria-label="Report contents" className="hidden lg:sticky lg:top-6 lg:block lg:self-start">
              <div className="text-[11px] font-semibold uppercase tracking-wide text-zinc-500">Contents</div>
              <ol className="mt-3 space-y-1.5 border-l border-zinc-200">
                {tocEntries.map((g) => (
                  <li key={`t-${g.index}`}>
                    <a
                      href={`#report-sec-${g.index}`}
                      className="-ml-px block border-l-2 border-transparent py-0.5 pl-3 text-sm text-zinc-600 transition-colors hover:border-indigo-500 hover:text-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 rounded-r"
                    >
                      {g.title}
                    </a>
                  </li>
                ))}
              </ol>
            </nav>

            {/* Document body */}
            <article className="min-w-0 max-w-4xl rounded-2xl border border-zinc-200 bg-surface px-6 py-8 shadow-card sm:px-10">
              {groups.map((group) => {
                const stat = group.title !== null ? statForTitle(report.sections, group.title) : undefined;
                return (
                  <section
                    key={group.index < 0 ? 'preamble' : `sec-${group.index}`}
                    id={group.index >= 0 ? `report-sec-${group.index}` : undefined}
                    className="scroll-mt-24 first:pt-0 [&:not(:first-child)]:mt-12 [&:not(:first-child)]:border-t [&:not(:first-child)]:border-zinc-100 [&:not(:first-child)]:pt-10"
                  >
                    {group.title !== null && (
                      <header className="mb-4 flex flex-wrap items-center gap-3">
                        <h3 className="text-lg font-semibold tracking-tight text-balance text-zinc-900">{group.title}</h3>
                        <HeadingBadge stat={stat} />
                      </header>
                    )}
                    <div className="space-y-4">
                      {group.blocks.map((block, bi) => {
                        if (block.kind === 'h3') {
                          return (
                            <h4 key={bi} className="pt-2 text-base font-semibold text-zinc-800">
                              {block.span.text}
                            </h4>
                          );
                        }
                        if (block.kind === 'list') {
                          return (
                            <ul key={bi} className="list-disc space-y-2 pl-5 text-[15px] leading-7 text-zinc-700 marker:text-zinc-400">
                              {block.items.map((item, ii) => (
                                <li key={ii}>
                                  <VerifiedText
                                    className="leading-7"
                                    text={report.markdown.slice(item.start, item.end)}
                                    mentions={mentionsWithin(report.mentions, item.start, item.end)}
                                    renderPlain={renderCitationText}
                                  />
                                </li>
                              ))}
                            </ul>
                          );
                        }
                        const { start, end } = block.span;
                        return (
                          <VerifiedText
                            key={bi}
                            className="text-[15px] leading-7 text-zinc-700"
                            text={report.markdown.slice(start, end)}
                            mentions={mentionsWithin(report.mentions, start, end)}
                            renderPlain={renderCitationText}
                          />
                        );
                      })}
                    </div>
                    {group.title !== null && (
                      <ReportFigures
                        sectionId={sectionIdForTitle(group.title)}
                        fy={fy}
                        financials={financials}
                        analysis={analysis}
                      />
                    )}
                  </section>
                );
              })}

              {report.verdicts && report.verdicts.length > 0 && (
                <div className="mt-12 border-t border-zinc-100 pt-8">
                  <h3 className="text-lg font-semibold tracking-tight text-zinc-900">Fact checks</h3>
                  <ul className="mt-4 space-y-3">
                    {report.verdicts.map((v, i) => (
                      <li key={i} className="rounded-lg border border-zinc-200 p-3 text-sm">
                        <div className="flex flex-wrap items-start gap-2">
                          <span
                            className={`rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${
                              VERDICT_STYLES[v.verdict] ?? 'bg-zinc-100 text-zinc-700 ring-zinc-200'
                            }`}
                          >
                            {verdictLabel(v.verdict)}
                          </span>
                          <span className="text-zinc-800">{v.claim}</span>
                        </div>
                        {v.evidence.length > 0 && (
                          <ul className="mt-2 list-disc pl-5 text-xs text-zinc-500">
                            {v.evidence.map((e, ei) => (
                              <li key={ei}>{e}</li>
                            ))}
                          </ul>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {report.excerpts && report.excerpts.length > 0 && (
                <div className="mt-12 border-t border-zinc-100 pt-8">
                  <h3 className="text-lg font-semibold tracking-tight text-zinc-900">Citations</h3>
                  <p className="mt-1 text-xs text-zinc-500">
                    10-K excerpts the qualitative commentary draws on.
                  </p>
                  <ol aria-label="Cited passages" className="mt-4 space-y-2">
                    {report.excerpts.map((e) => (
                      <li key={e.id}>
                        <button
                          type="button"
                          onClick={() => openCitation(e.id)}
                          aria-label={`Open citation ${e.id}: ${citationItemTitle(e.item)}`}
                          className="group flex w-full min-w-0 gap-3 rounded-xl px-3 py-2.5 text-left text-sm transition-colors duration-150 hover:bg-brand-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand-500 dark:hover:bg-brand-500/10 [-webkit-tap-highlight-color:transparent]"
                        >
                          <span
                            translate="no"
                            className="h-fit flex-shrink-0 rounded-md bg-brand-50 px-1.5 py-0.5 font-mono text-xs font-semibold text-brand-700 ring-1 ring-inset ring-brand-200 transition-colors duration-150 group-hover:bg-brand-100 dark:bg-brand-500/15 dark:text-brand-300 dark:ring-brand-500/30 dark:group-hover:bg-brand-500/25"
                          >
                            {e.id}
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block text-xs font-medium text-zinc-500 group-hover:text-brand-700 dark:group-hover:text-brand-300">
                              {ITEM_LABELS[e.item] ?? `Item ${e.item}`}
                            </span>
                            <span className="mt-0.5 line-clamp-3 leading-6 text-zinc-700">{e.text}</span>
                          </span>
                        </button>
                      </li>
                    ))}
                  </ol>
                </div>
              )}
            </article>
          </div>
        </>
      )}

      <CitationModal
        open={activeExcerpt !== null}
        onClose={() => setActiveCitation(null)}
        excerpt={activeExcerpt}
        ticker={ticker}
        fy={fy}
        citedIn={activeCitedIn}
        onNavigate={navigateCitation}
        position={{ index: Math.max(activeOrderIndex, 0), total: citationOrder.length }}
      />

      <div className="mt-10">
        <Disclaimer />
      </div>
    </div>
  );
};

export default ReportView;
