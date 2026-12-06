import { useEffect, useId, useRef, useState } from 'react';
import type { MouseEvent as ReactMouseEvent, ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { Check, ChevronLeft, ChevronRight, Copy, X } from 'lucide-react';
import { Button } from './ui/Button';

const DIALOG_MS = 150;
const COPY_RESET_MS = 2000;
/** Passages shorter than this are almost always a bare heading, so the modal says so. */
const SHORT_PASSAGE_WORDS = 8;
/** A first line up to this length is styled as a heading when the passage has more lines. */
const HEADING_MAX_CHARS = 80;
const FOCUSABLE_SELECTOR = 'button:not([disabled]), [tabindex="0"]';
const PASSAGE_SELECTOR = '[data-passage-scroll]';

const ITEM_TITLES: Record<string, string> = {
  '1A': 'Item 1A — Risk Factors',
  '7': 'Item 7 — MD&A',
};

/** Human title for a 10-K item code such as '1A' or '7'. */
export function citationItemTitle(item: string): string {
  return ITEM_TITLES[item] ?? `Item ${item}`;
}

/** One sentence of the report that cites a passage, with the section it sits in. */
export interface CitationContext {
  section: string;
  sentence: string;
}

export interface CitationExcerpt {
  id: string;
  item: string;
  text: string;
}

export interface CitationModalProps {
  open: boolean;
  onClose: () => void;
  excerpt: CitationExcerpt | null;
  ticker: string;
  fy: number;
  citedIn: CitationContext[];
  /** Moves to the previous (-1) or next (1) citation. Omit to hide the navigation controls. */
  onNavigate?: (dir: 1 | -1) => void;
  /** Zero-based position of the excerpt among all citations, and the total count. */
  position?: { index: number; total: number };
}

const countWords = (text: string): number => text.split(/\s+/).filter(Boolean).length;

/**
 * 10-K tables are extracted one cell per line ("$", "120,810", "$", "106,820"), which reads badly.
 * When most lines are only a word or two, flow the text into a paragraph and tidy currency spacing.
 * Prose paragraphs (longer lines) are returned unchanged.
 */
export function tidyPassageBody(body: string): string {
  const lines = body.split(/\r?\n/).filter((l) => l.trim().length > 0);
  if (lines.length < 6) return body;
  const avgWords = lines.reduce((n, l) => n + l.trim().split(/\s+/).length, 0) / lines.length;
  if (avgWords >= 4) return body;
  return lines
    .map((l) => l.trim())
    .join(' ')
    .replace(/\$\s+(?=\d)/g, '$')
    .replace(/(\d)\s+%/g, '$1%')
    .replace(/\s{2,}/g, ' ');
}

/** Splits a passage into an optional short heading line and the remaining body. */
export function splitPassage(text: string): { heading: string | null; body: string } {
  const trimmed = text.trim();
  const lines = trimmed.split(/\r?\n/);
  const first = (lines[0] ?? '').trim();
  if (lines.length > 1 && first.length > 0 && first.length <= HEADING_MAX_CHARS) {
    return { heading: first, body: lines.slice(1).join('\n').replace(/^\s+/, '') };
  }
  return { heading: null, body: trimmed };
}

/** Renders a sentence with every occurrence of its own [ID] marker shown as a highlighted chip. */
function renderSentence(sentence: string, id: string): ReactNode[] {
  const marker = `[${id}]`;
  const parts = sentence.split(marker);
  const nodes: ReactNode[] = [];
  parts.forEach((part, i) => {
    if (i > 0) {
      nodes.push(
        <span
          key={`chip-${i}`}
          translate="no"
          className="mx-0.5 whitespace-nowrap rounded-md bg-brand-50 px-1.5 py-px font-mono text-xs font-semibold text-brand-700 ring-1 ring-inset ring-brand-200 dark:bg-brand-500/15 dark:text-brand-300 dark:ring-brand-500/30"
        >
          {marker}
        </span>,
      );
    }
    if (part) nodes.push(<span key={`text-${i}`}>{part}</span>);
  });
  return nodes;
}

/**
 * Popup that shows one cited 10-K passage in full, where the report cites it, and lets the reader
 * move through all citations. Accessible modal: rendered through a portal into document.body,
 * focus is trapped while open and returned to the trigger on close, Escape and a backdrop press
 * close it, and body scroll is locked.
 */
export function CitationModal({
  open,
  onClose,
  excerpt,
  ticker,
  fy,
  citedIn,
  onNavigate,
  position,
}: CitationModalProps) {
  const titleId = useId();
  const citedTitleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const pressedOnBackdrop = useRef(false);
  const [copyResult, setCopyResult] = useState<{ id: string; ok: boolean } | null>(null);

  const index = position?.index ?? -1;
  const total = position?.total ?? 0;
  const navigable = onNavigate !== undefined && position !== undefined;
  const canPrev = navigable && index > 0;
  const canNext = navigable && index < total - 1;

  // Lock body scroll and focus the close button on open. Restore both on close.
  useEffect(() => {
    if (!open) return;
    const returnFocusTo = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    closeRef.current?.focus();
    return () => {
      document.body.style.overflow = previousOverflow;
      if (returnFocusTo?.isConnected) returnFocusTo.focus();
    };
  }, [open]);

  // Escape closes. Left/Right move between citations (unless the reader is scrolling the passage).
  // Tab and Shift+Tab wrap inside the dialog.
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
        const target = event.target instanceof Element ? event.target : null;
        if (target?.closest(PASSAGE_SELECTOR)) return;
        if (!onNavigate || index < 0) return;
        const dir = event.key === 'ArrowLeft' ? -1 : 1;
        const next = index + dir;
        if (next < 0 || next >= total) return;
        event.preventDefault();
        onNavigate(dir);
        return;
      }
      if (event.key !== 'Tab') return;
      const dialog = dialogRef.current;
      if (!dialog) return;
      const focusables = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR));
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (!first || !last) {
        event.preventDefault();
        return;
      }
      const active = document.activeElement;
      const outside = !dialog.contains(active);
      if (event.shiftKey) {
        if (active === first || outside) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || outside) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [open, onClose, onNavigate, index, total]);

  // The "Copied" label falls back to the default after a short delay.
  useEffect(() => {
    if (!copyResult) return;
    const handle = window.setTimeout(() => setCopyResult(null), COPY_RESET_MS);
    return () => window.clearTimeout(handle);
  }, [copyResult]);

  if (!open || !excerpt) return null;

  const copyStatus: 'idle' | 'copied' | 'failed' =
    copyResult?.id === excerpt.id ? (copyResult.ok ? 'copied' : 'failed') : 'idle';

  const copyPassage = async () => {
    try {
      await navigator.clipboard.writeText(excerpt.text);
      setCopyResult({ id: excerpt.id, ok: true });
    } catch {
      setCopyResult({ id: excerpt.id, ok: false });
    }
  };

  // Close on a backdrop click only when the press also started on the backdrop, so a text-selection
  // drag that ends outside the panel does not dismiss the dialog.
  const handleBackdropMouseDown = (event: ReactMouseEvent<HTMLDivElement>) => {
    pressedOnBackdrop.current = event.target === event.currentTarget;
  };
  const handleBackdropClick = (event: ReactMouseEvent<HTMLDivElement>) => {
    if (pressedOnBackdrop.current && event.target === event.currentTarget) onClose();
    pressedOnBackdrop.current = false;
  };
  const passage = splitPassage(excerpt.text);
  const itemTitle = citationItemTitle(excerpt.item);
  const shortPassage = countWords(excerpt.text) < SHORT_PASSAGE_WORDS;

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-center justify-center overscroll-contain bg-black/60 p-4 backdrop-blur-sm animate-fade-in motion-reduce:animate-none sm:p-6"
      style={{ animationDuration: `${DIALOG_MS}ms` }}
      onMouseDown={handleBackdropMouseDown}
      onClick={handleBackdropClick}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="flex max-h-[85vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-zinc-200 bg-surface shadow-pop animate-scale-in motion-reduce:animate-none"
        style={{ animationDuration: `${DIALOG_MS}ms` }}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-4 px-5 pb-4 pt-5 sm:px-6">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span
                translate="no"
                className="rounded-md bg-brand-50 px-2 py-0.5 font-mono text-xs font-semibold text-brand-700 ring-1 ring-inset ring-brand-200 dark:bg-brand-500/15 dark:text-brand-300 dark:ring-brand-500/30"
              >
                {excerpt.id}
              </span>
              <span translate="no" className="text-xs text-zinc-500">
                {`Form 10-K · ${ticker} · FY${fy}`}
              </span>
            </div>
            <h2 id={titleId} className="mt-2 text-lg font-semibold tracking-tight text-zinc-900 text-balance">
              {itemTitle}
            </h2>
          </div>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            aria-label="Close citation"
            className="shrink-0 rounded-lg p-1.5 text-zinc-500 transition-colors duration-150 hover:bg-zinc-100 hover:text-zinc-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
          >
            <X aria-hidden="true" className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 pb-5 sm:px-6">
          <div
            role="region"
            aria-label="Passage text"
            tabIndex={0}
            data-passage-scroll
            className="max-h-[40vh] overflow-y-auto overscroll-contain rounded-xl border border-zinc-200 border-l-4 border-l-brand-500 bg-zinc-50/70 px-4 py-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
          >
            <blockquote className="m-0 whitespace-pre-line break-words text-[15px] leading-7 text-zinc-800">
              {passage.heading && <span className="block font-semibold text-zinc-900">{passage.heading}</span>}
              {tidyPassageBody(passage.body)}
            </blockquote>
          </div>
          {shortPassage && <p className="mt-2 text-xs text-zinc-500">This passage is a heading only.</p>}

          <section aria-labelledby={citedTitleId} className="mt-6">
            <h3 id={citedTitleId} className="text-xs font-semibold uppercase tracking-wide text-zinc-500">
              Where it is cited in this report
            </h3>
            {citedIn.length === 0 ? (
              <p className="mt-2 text-sm text-zinc-500">No sentence in the report cites this passage.</p>
            ) : (
              <ol className="mt-3 space-y-3">
                {citedIn.map((ctx, i) => (
                  <li key={`${i}-${ctx.section}`} className="rounded-xl border border-zinc-200 px-4 py-3">
                    <div className="text-xs font-medium text-zinc-500">{ctx.section}</div>
                    <p className="mt-1 text-sm leading-6 text-zinc-800">{renderSentence(ctx.sentence, excerpt.id)}</p>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-zinc-200 px-5 py-3 sm:px-6">
          <div className="flex min-w-0 flex-wrap items-center gap-3">
            <Button size="sm" variant="secondary" onClick={copyPassage}>
              {copyStatus === 'copied' ? (
                <Check className="h-4 w-4" aria-hidden="true" />
              ) : (
                <Copy className="h-4 w-4" aria-hidden="true" />
              )}
              {copyStatus === 'copied' ? 'Copied' : 'Copy passage'}
            </Button>
            <span role="status" aria-live="polite" className="text-xs text-rose-700 dark:text-rose-300">
              {copyStatus === 'failed' ? 'Could not copy here. Select the passage and copy it manually.' : ''}
            </span>
          </div>

          {navigable && (
            <nav aria-label="Browse citations" className="flex items-center gap-2">
              <Button
                size="sm"
                variant="ghost"
                aria-label="Previous citation"
                disabled={!canPrev}
                onClick={() => onNavigate?.(-1)}
              >
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
              </Button>
              <span className="min-w-[4.5rem] text-center text-xs tabular-nums text-zinc-600">
                {`${index + 1} of ${total}`}
              </span>
              <Button
                size="sm"
                variant="ghost"
                aria-label="Next citation"
                disabled={!canNext}
                onClick={() => onNavigate?.(1)}
              >
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </nav>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}

export default CitationModal;
