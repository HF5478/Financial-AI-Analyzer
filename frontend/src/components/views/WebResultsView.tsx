import React from 'react';
import { ExternalLink } from 'lucide-react';
import type { WebResultsData } from '../../api';
import { citationAnchorId, safeHref } from './format';
import { EmptyNote, RendererProps } from './ViewShell';

export const WebResultsView: React.FC<RendererProps<WebResultsData>> = ({ data, anchors = true }) => {
  if (data.results.length === 0) return <EmptyNote>No web results for “{data.query}”.</EmptyNote>;
  return (
    <div>
      <p className="text-xs text-zinc-500 mb-2">Query: <span className="italic">{data.query}</span></p>
      <ul className="space-y-3">
        {data.results.map((r, i) => {
          const href = safeHref(r.url);
          return (
            <li
              key={`${r.citation_id}-${i}`}
              id={anchors ? citationAnchorId(r.citation_id) : undefined}
              data-citation-id={r.citation_id}
              className="scroll-mt-24"
            >
              {href ? (
                <a href={href} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 rounded-sm text-sm font-semibold text-indigo-700 hover:text-indigo-900 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500">
                  {r.title}
                  <ExternalLink className="w-3 h-3" aria-hidden="true" />
                </a>
              ) : (
                <span className="text-sm font-semibold text-zinc-800">{r.title}</span>
              )}
              <p className="text-2xs text-zinc-500 truncate">{r.url}</p>
              <p className="text-xs text-zinc-700 mt-0.5">{r.snippet}</p>
            </li>
          );
        })}
      </ul>
    </div>
  );
};

export default WebResultsView;
