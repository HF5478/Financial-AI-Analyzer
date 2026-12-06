import React, { useEffect, useState } from 'react';
import { ArrowDown, ArrowUp, Maximize2, Pin, PinOff, X, LayoutGrid } from 'lucide-react';
import { ViewRenderer } from '../views/ViewRenderer';
import type { BoardItem } from './boardState';

export interface WorkspacePaneProps {
  /** Items in display order (pinned first). */
  items: BoardItem[];
  onPin: (id: string) => void;
  onRemove: (id: string) => void;
  onMove: (id: string, direction: -1 | 1) => void;
  onClear: () => void;
}

const TYPE_LABEL: Record<string, string> = {
  compare_table: 'Compare',
  price_chart: 'Price',
  scores_panel: 'Scores',
  earnings_outlook: 'Earnings outlook',
  filing_quotes: '10-K quotes',
  web_results: 'Web',
  financials_table: 'Financials',
  screen_results: 'Screen',
  kpi: 'KPIs',
};

const iconButton =
  'inline-flex h-7 w-7 items-center justify-center rounded-md text-zinc-500 transition-colors duration-150 hover:bg-brand-50 hover:text-brand-700 focus-visible:outline-offset-1 disabled:cursor-not-allowed disabled:opacity-30 dark:hover:bg-brand-500/15 dark:hover:text-brand-300';

interface ViewCardProps {
  item: BoardItem;
  index: number;
  count: number;
  onPin: (id: string) => void;
  onRemove: (id: string) => void;
  onMove: (id: string, direction: -1 | 1) => void;
  onExpand: (id: string) => void;
}

const ViewCard: React.FC<ViewCardProps> = ({ item, index, count, onPin, onRemove, onMove, onExpand }) => {
  const { view, pinned } = item;
  return (
    <article
      aria-label={view.title}
      data-view-id={view.id}
      data-pinned={pinned ? 'true' : 'false'}
      className={`relative flex min-w-0 flex-col rounded-2xl border bg-surface shadow-card transition-shadow duration-200 hover:shadow-soft ${
        pinned ? 'border-brand-300 ring-1 ring-brand-100 dark:border-brand-500/50 dark:ring-brand-500/20' : 'border-zinc-200'
      }`}
    >
      {pinned && <span aria-hidden="true" className="absolute inset-x-6 top-0 h-0.5 rounded-full bg-brand-gradient" />}
      <header className="flex items-start justify-between gap-2 border-b border-zinc-100 px-4 pb-2 pt-3">
        <div className="min-w-0">
          <span className="text-2xs font-semibold uppercase tracking-wider text-brand-700 dark:text-brand-300">
            {TYPE_LABEL[view.type] ?? view.type}
          </span>
          <h3 className="truncate text-sm font-semibold tracking-tight text-zinc-900">{view.title}</h3>
        </div>
        <div className="flex items-center gap-0.5 shrink-0">
          <button
            type="button"
            aria-label={`${pinned ? 'Unpin' : 'Pin'} ${view.title}`}
            aria-pressed={pinned}
            onClick={() => onPin(view.id)}
            className={`${iconButton} ${pinned ? 'text-brand-600 dark:text-brand-300' : ''}`}
          >
            {pinned ? <PinOff className="w-3.5 h-3.5" aria-hidden="true" /> : <Pin className="w-3.5 h-3.5" aria-hidden="true" />}
          </button>
          <button
            type="button"
            aria-label={`Move ${view.title} up`}
            disabled={index === 0}
            onClick={() => onMove(view.id, -1)}
            className={iconButton}
          >
            <ArrowUp className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            aria-label={`Move ${view.title} down`}
            disabled={index === count - 1}
            onClick={() => onMove(view.id, 1)}
            className={iconButton}
          >
            <ArrowDown className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
          <button type="button" aria-label={`Expand ${view.title}`} onClick={() => onExpand(view.id)} className={iconButton}>
            <Maximize2 className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
          <button type="button" aria-label={`Remove ${view.title}`} onClick={() => onRemove(view.id)} className={iconButton}>
            <X className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </div>
      </header>
      <div className="px-4 py-3 flex-1 min-w-0">
        <ViewRenderer view={view} />
      </div>
      {view.source && <footer className="px-4 pb-2 text-2xs text-zinc-500 truncate">Source: {view.source}</footer>}
    </article>
  );
};

const ExpandedModal: React.FC<{ item: BoardItem; onClose: () => void }> = ({ item, onClose }) => {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex animate-fade-in items-center justify-center bg-zinc-950/60 p-4 backdrop-blur-sm" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={item.view.title}
        className="w-full max-w-4xl max-h-[90vh] animate-scale-in overflow-y-auto rounded-2xl bg-surface p-5 shadow-pop ring-1 ring-zinc-200"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-lg font-semibold text-zinc-900">{item.view.title}</h3>
          <button
            type="button"
            aria-label="Close expanded view"
            onClick={onClose}
            className="inline-flex items-center justify-center w-8 h-8 rounded-md text-zinc-500 transition-colors duration-150 hover:bg-brand-50 hover:text-brand-700 dark:hover:bg-brand-500/15 dark:hover:text-brand-300"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>
        <ViewRenderer view={item.view} anchors={false} />
      </div>
    </div>
  );
};

export const WorkspacePane: React.FC<WorkspacePaneProps> = ({ items, onPin, onRemove, onMove, onClear }) => {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const expanded = items.find((i) => i.view.id === expandedId) ?? null;
  const unpinnedCount = items.filter((i) => !i.pinned).length;

  return (
    <section aria-label="Workspace" className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-zinc-900">Workspace</h2>
          <p className="text-xs text-zinc-500">{items.length} {items.length === 1 ? 'view' : 'views'} · pinned views stay on top</p>
        </div>
        <button
          type="button"
          onClick={onClear}
          disabled={unpinnedCount === 0}
          className="text-xs px-3 py-1.5 rounded-lg bg-zinc-100 font-medium text-zinc-700 transition-colors hover:bg-zinc-200 disabled:opacity-40 disabled:cursor-not-allowed"
        >
          Clear board
        </button>
      </div>

      {items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-brand-200 bg-surface p-8 text-center dark:border-brand-500/30">
          <LayoutGrid className="w-8 h-8 text-brand-300 mx-auto mb-3 dark:text-brand-500" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-zinc-800">The board is empty</h3>
          <p className="text-xs text-zinc-500 mt-1 max-w-md mx-auto">
            Ask a question on the left and the analyst will place charts, tables and filing quotes here. Pin the views you
            want to keep; unpinned views are replaced over time.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4" data-testid="workspace-grid">
          {items.map((item, index) => (
            <ViewCard
              key={item.view.id}
              item={item}
              index={index}
              count={items.length}
              onPin={onPin}
              onRemove={onRemove}
              onMove={onMove}
              onExpand={setExpandedId}
            />
          ))}
        </div>
      )}

      {expanded && <ExpandedModal item={expanded} onClose={() => setExpandedId(null)} />}
    </section>
  );
};

export default WorkspacePane;
