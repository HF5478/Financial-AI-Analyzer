import React, { useId } from 'react';
import { SOURCE_CAPTION } from './reportData';

export interface FigureFrameProps {
  /** Short name. Rendered as "Figure · {title}". */
  title: string;
  children: React.ReactNode;
  /** Muted source line under the figure. Defaults to the SEC/XBRL source caption. */
  caption?: string;
  /**
   * Skip the card chrome when the child already draws its own card (e.g. MarginLadder,
   * PeerRadar). The title and caption still frame the child.
   */
  bare?: boolean;
  className?: string;
}

/** Wraps a data visual with a small title and a muted source caption so it reads as data, not model text. */
export const FigureFrame: React.FC<FigureFrameProps> = ({
  title,
  children,
  caption = SOURCE_CAPTION,
  bare = false,
  className = '',
}) => {
  const headingId = useId();
  const shell = bare
    ? 'space-y-3'
    : 'space-y-4 rounded-2xl border border-zinc-200 bg-surface p-4 shadow-card sm:p-5';

  return (
    <figure aria-labelledby={headingId} className={`${shell} ${className}`} data-testid="report-figure">
      <h3 id={headingId} className="text-xs font-semibold uppercase tracking-wide text-zinc-600">
        Figure · {title}
      </h3>
      {children}
      <figcaption className="text-xs text-zinc-500">{caption}</figcaption>
    </figure>
  );
};

export default FigureFrame;
