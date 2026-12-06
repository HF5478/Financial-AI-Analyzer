import React from 'react';
import type { Citation } from '../../api';

/**
 * Minimal, safe markdown for assistant prose: paragraphs, headings, bullet and numbered lists, fenced code,
 * **bold**, *italic*, `code`, [links](https://...) (http/https only) and [n] citation chips.
 * No raw HTML is ever injected.
 */

export interface MarkdownProps {
  text: string;
  citations?: Citation[];
  onCitation?: (c: Citation) => void;
}

/** Resolve a [token] to a citation: matching id first, otherwise 1-based position. */
export const resolveCitation = (citations: Citation[] | undefined, token: string): Citation | null => {
  if (!citations || citations.length === 0) return null;
  const byId = citations.find((c) => c.id === token);
  if (byId) return byId;
  const n = Number(token);
  return Number.isInteger(n) && n >= 1 && n <= citations.length ? citations[n - 1] : null;
};

const INLINE = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(\*[^*\s][^*\n]*\*)|(\[[^\]\n]+\]\(https?:\/\/[^\s)]+\))|(\[\d+\])/g;

export const renderInline = (
  text: string,
  citations: Citation[] | undefined,
  onCitation: ((c: Citation) => void) | undefined,
  keyPrefix = 'i'
): React.ReactNode[] => {
  const nodes: React.ReactNode[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  let k = 0;
  INLINE.lastIndex = 0;
  while ((m = INLINE.exec(text)) !== null) {
    if (m.index > last) nodes.push(text.slice(last, m.index));
    const key = `${keyPrefix}-${k++}`;
    const token = m[0];
    if (m[1]) {
      nodes.push(<code key={key} className="px-1 py-0.5 rounded bg-zinc-100 text-[0.85em] font-mono">{token.slice(1, -1)}</code>);
    } else if (m[2]) {
      nodes.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    } else if (m[3]) {
      nodes.push(<em key={key}>{token.slice(1, -1)}</em>);
    } else if (m[4]) {
      const close = token.indexOf('](');
      const label = token.slice(1, close);
      const href = token.slice(close + 2, -1);
      nodes.push(
        <a key={key} href={href} target="_blank" rel="noopener noreferrer" className="font-medium text-brand-700 underline underline-offset-2 decoration-brand-300 transition-colors hover:text-brand-900 dark:text-brand-300 dark:hover:text-brand-200">
          {label}
        </a>
      );
    } else if (m[5]) {
      const token2 = token.slice(1, -1);
      const cit = resolveCitation(citations, token2);
      if (cit && onCitation) {
        nodes.push(
          <button
            key={key}
            type="button"
            onClick={() => onCitation(cit)}
            title={cit.title}
            aria-label={`Citation ${token2}: ${cit.title}`}
            className="mx-0.5 inline-flex items-center px-1.5 py-0 rounded-md bg-brand-50 text-brand-700 border border-brand-200 text-[0.75em] font-semibold align-baseline transition-colors duration-150 hover:bg-brand-100 hover:border-brand-300 dark:bg-brand-500/15 dark:text-brand-300 dark:border-brand-500/30 dark:hover:bg-brand-500/25"
          >
            [{token2}]
          </button>
        );
      } else {
        nodes.push(token);
      }
    }
    last = m.index + token.length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
};

type Block =
  | { kind: 'p'; lines: string[] }
  | { kind: 'h'; level: number; text: string }
  | { kind: 'ul' | 'ol'; items: string[] }
  | { kind: 'code'; text: string };

export const parseBlocks = (src: string): Block[] => {
  const lines = src.replace(/\r\n?/g, '\n').split('\n');
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.trim() === '') {
      i++;
      continue;
    }
    if (line.trimStart().startsWith('```')) {
      const body: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trimStart().startsWith('```')) body.push(lines[i++]);
      i++; // closing fence (or EOF)
      blocks.push({ kind: 'code', text: body.join('\n') });
      continue;
    }
    const h = /^(#{1,4})\s+(.*)$/.exec(line.trim());
    if (h) {
      blocks.push({ kind: 'h', level: h[1].length, text: h[2] });
      i++;
      continue;
    }
    if (/^\s*[-*]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*[-*]\s+/, ''));
      blocks.push({ kind: 'ul', items });
      continue;
    }
    if (/^\s*\d+[.)]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*\d+[.)]\s+/, ''));
      blocks.push({ kind: 'ol', items });
      continue;
    }
    const para: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() !== '' &&
      !/^(#{1,4}\s|\s*[-*]\s+|\s*\d+[.)]\s+|```)/.test(lines[i])
    ) {
      para.push(lines[i++]);
    }
    blocks.push({ kind: 'p', lines: para });
  }
  return blocks;
};

export const Markdown: React.FC<MarkdownProps> = ({ text, citations, onCitation }) => {
  const blocks = parseBlocks(text);
  return (
    <div className="space-y-2 text-sm text-zinc-800 leading-relaxed break-words">
      {blocks.map((b, idx) => {
        const key = `b-${idx}`;
        switch (b.kind) {
          case 'p':
            return (
              <p key={key}>
                {b.lines.map((ln, li) => (
                  <React.Fragment key={li}>
                    {li > 0 && <br />}
                    {renderInline(ln, citations, onCitation, `${key}-${li}`)}
                  </React.Fragment>
                ))}
              </p>
            );
          case 'h': {
            const cls = b.level <= 2 ? 'text-base font-semibold tracking-tight text-zinc-900' : 'text-sm font-semibold text-zinc-900';
            return (
              <p key={key} className={cls}>
                {renderInline(b.text, citations, onCitation, key)}
              </p>
            );
          }
          case 'ul':
            return (
              <ul key={key} className="list-disc pl-5 space-y-0.5">
                {b.items.map((it, ii) => (
                  <li key={ii}>{renderInline(it, citations, onCitation, `${key}-${ii}`)}</li>
                ))}
              </ul>
            );
          case 'ol':
            return (
              <ol key={key} className="list-decimal pl-5 space-y-0.5">
                {b.items.map((it, ii) => (
                  <li key={ii}>{renderInline(it, citations, onCitation, `${key}-${ii}`)}</li>
                ))}
              </ol>
            );
          case 'code':
            return (
              <pre key={key} className="text-xs font-mono bg-zinc-50 border border-zinc-200 rounded p-2 overflow-x-auto whitespace-pre">
                {b.text}
              </pre>
            );
        }
      })}
    </div>
  );
};

export default Markdown;
