import React from 'react';
import type { FilingQuotesData } from '../../api';
import { citationAnchorId } from './format';
import { EmptyNote, RendererProps } from './ViewShell';

export const FilingQuotesView: React.FC<RendererProps<FilingQuotesData>> = ({ data, anchors = true }) => {
  if (data.quotes.length === 0) return <EmptyNote>No matching passages in the filings.</EmptyNote>;
  return (
    <ul className="space-y-3">
      {data.quotes.map((q, i) => (
        <li
          key={`${q.citation_id}-${i}`}
          id={anchors ? citationAnchorId(q.citation_id) : undefined}
          data-citation-id={q.citation_id}
          className="rounded-xl border border-zinc-200 bg-gradient-to-br from-zinc-50 to-surface p-3 shadow-card scroll-mt-24"
        >
          <div className="flex flex-wrap items-center gap-2 text-xs text-zinc-500 mb-1.5">
            <span className="font-semibold text-zinc-800">{q.ticker}</span>
            <span>FY{q.fy}</span>
            <span className="px-2 py-0.5 rounded-full bg-surface border border-zinc-200">{q.section}</span>
          </div>
          <blockquote className="text-sm text-zinc-800 border-l-[3px] border-indigo-400 pl-3 italic">“{q.text}”</blockquote>
        </li>
      ))}
    </ul>
  );
};

export default FilingQuotesView;
