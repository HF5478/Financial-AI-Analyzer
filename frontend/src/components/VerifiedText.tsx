import React from 'react';
import { MentionResponse } from '../api';

export interface VerifiedTextProps {
  text: string;
  mentions?: MentionResponse[];
  className?: string;
  /**
   * Optional renderer for the plain (non-figure) text between mentions, e.g. to turn citation
   * markers into chips. Figure highlighting is unaffected.
   */
  renderPlain?: (text: string) => React.ReactNode;
}

export const VerifiedText: React.FC<VerifiedTextProps> = ({
  text,
  mentions,
  className = '',
  renderPlain,
}) => {
  if (!text) {
    return <div className={className} />;
  }

  if (!mentions || mentions.length === 0) {
    return (
      <div className={`whitespace-pre-wrap leading-relaxed ${className}`.trim()}>
        {renderPlain ? renderPlain(text) : text}
      </div>
    );
  }

  // Sanitize, reconcile offsets if mention.text is provided, and clamp bounds
  const processedMentions = (mentions || [])
    .filter(
      (m) =>
        m &&
        typeof m.start === 'number' &&
        typeof m.end === 'number'
    )
    .map((m) => {
      // If inverted range, ignore
      if (m.start > m.end) return null;

      let start = m.start;
      let end = m.end;

      // Reconcile start/end if mention.text doesn't match slice at start..end
      if (m.text && text.slice(start, end) !== m.text) {
        const windowStart = Math.max(0, start - 15);
        const matchIndex = text.indexOf(m.text, windowStart);
        if (matchIndex !== -1 && Math.abs(matchIndex - start) <= 15) {
          start = matchIndex;
          end = matchIndex + m.text.length;
        }
      }

      const clampedStart = Math.max(0, Math.min(start, text.length));
      const clampedEnd = Math.max(clampedStart, Math.min(end, text.length));

      if (clampedEnd <= clampedStart) return null;

      return {
        ...m,
        start: clampedStart,
        end: clampedEnd,
      };
    })
    .filter((m): m is MentionResponse => m !== null)
    .sort((a, b) => a.start - b.start || a.end - b.end);

  const nodes: React.ReactNode[] = [];
  let lastIndex = 0;

  const pushPlain = (value: string) => {
    if (!value) return;
    nodes.push(
      renderPlain ? <React.Fragment key={`plain-${nodes.length}`}>{renderPlain(value)}</React.Fragment> : value,
    );
  };

  for (let i = 0; i < processedMentions.length; i++) {
    const mention = processedMentions[i];
    const { start, end, status, entry_id } = mention;

    // Ignore overlapping mentions
    if (start < lastIndex) {
      continue;
    }

    // Append preceding plain text
    if (start > lastIndex) {
      pushPlain(text.slice(lastIndex, start));
    }

    const mentionSlice = text.slice(start, end);

    if (status === 'verified') {
      nodes.push(
        <span
          key={`verified-${start}-${end}-${i}`}
          data-status="verified"
          className="bg-emerald-100 text-emerald-900 border-b-2 border-emerald-500 rounded-md px-1 font-semibold text-xs sm:text-sm inline-block transition-colors hover:bg-emerald-200"
          title={entry_id || 'Verified fact'}
        >
          {mentionSlice}
        </span>
      );
    } else if (status === 'unverified') {
      nodes.push(
        <span
          key={`unverified-${start}-${end}-${i}`}
          data-status="unverified"
          className="bg-amber-100 text-amber-900 border-b-2 border-dashed border-amber-500 rounded-md px-1 font-semibold text-xs sm:text-sm inline-block transition-colors hover:bg-amber-200"
          title="Not found in computed data"
        >
          {mentionSlice}
        </span>
      );
    } else {
      // status === 'ignored' or unknown: rendered as plain text (no wrapping data-status element)
      pushPlain(mentionSlice);
    }

    lastIndex = end;
  }

  // Append any remaining text after the final mention
  if (lastIndex < text.length) {
    pushPlain(text.slice(lastIndex));
  }

  return (
    <div className={`whitespace-pre-wrap leading-relaxed ${className}`.trim()}>
      {nodes}
    </div>
  );
};

export default VerifiedText;
