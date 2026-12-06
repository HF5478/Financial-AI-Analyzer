import React from 'react';

/** Small shared caption used at the foot of view bodies. */
export const Caption: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <p className="text-2xs text-zinc-500 mt-3">{children}</p>
);

/** Empty-state line for views whose data is empty. */
export const EmptyNote: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <p className="text-sm text-zinc-500 italic">{children}</p>
);

export interface RendererProps<T> {
  data: T;
  /** False in the expanded modal so DOM ids stay unique (citation anchors are only rendered once). */
  anchors?: boolean;
}
