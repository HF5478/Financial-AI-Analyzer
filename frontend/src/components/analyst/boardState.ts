import type { View, WorkspaceSummary } from '../../api';

/** Unpinned views kept on the board; the oldest unpinned views are dropped beyond this. */
export const MAX_UNPINNED = 12;

export interface BoardItem {
  view: View;
  pinned: boolean;
}

/** Display order: pinned views first, then unpinned; each group keeps its array order. */
export const displayOrder = (items: BoardItem[]): BoardItem[] => [
  ...items.filter((i) => i.pinned),
  ...items.filter((i) => !i.pinned),
];

/**
 * Apply an AI response to the board.
 * - A view whose id is already on the board replaces it in place (keeps its pin state).
 * - A new id is prepended to the unpinned group (response order preserved).
 * - remove_view_ids removes unpinned views only; pinned views are never auto-removed.
 */
export const applyAgentViews = (items: BoardItem[], views: View[], removeIds: string[]): BoardItem[] => {
  let next = items.map((i) => ({ ...i }));
  const fresh: BoardItem[] = [];
  for (const view of views) {
    const idx = next.findIndex((i) => i.view.id === view.id);
    if (idx >= 0) {
      next[idx] = { ...next[idx], view };
    } else {
      const existing = fresh.findIndex((i) => i.view.id === view.id);
      if (existing >= 0) fresh[existing] = { view, pinned: false };
      else fresh.push({ view, pinned: false });
    }
  }
  const removeSet = new Set(removeIds);
  next = next.filter((i) => i.pinned || !removeSet.has(i.view.id));
  next = [...fresh, ...next];
  return capUnpinned(next);
};

/** Drop the oldest (last in array order) unpinned views beyond MAX_UNPINNED. */
export const capUnpinned = (items: BoardItem[]): BoardItem[] => {
  let unpinnedSeen = 0;
  const keep = new Array<boolean>(items.length).fill(true);
  for (let i = 0; i < items.length; i++) {
    if (items[i].pinned) continue;
    unpinnedSeen++;
    if (unpinnedSeen > MAX_UNPINNED) keep[i] = false;
  }
  return items.filter((_, i) => keep[i]);
};

export const removeItem = (items: BoardItem[], id: string): BoardItem[] =>
  items.filter((i) => i.view.id !== id);

export const togglePin = (items: BoardItem[], id: string): BoardItem[] =>
  items.map((i) => (i.view.id === id ? { ...i, pinned: !i.pinned } : i));

/** Swap a view with its neighbour inside its own pin group (up = -1, down = +1). No-op at the edges. */
export const moveItem = (items: BoardItem[], id: string, direction: -1 | 1): BoardItem[] => {
  const target = items.find((i) => i.view.id === id);
  if (!target) return items;
  const groupIdx = items.map((_, i) => i).filter((i) => items[i].pinned === target.pinned);
  const pos = groupIdx.findIndex((i) => items[i].view.id === id);
  const neighbour = groupIdx[pos + direction];
  if (pos < 0 || neighbour === undefined) return items;
  const current = groupIdx[pos];
  const next = items.slice();
  [next[current], next[neighbour]] = [next[neighbour], next[current]];
  return next;
};

export const clearUnpinned = (items: BoardItem[]): BoardItem[] => items.filter((i) => i.pinned);

/** Summaries sent to the agent each turn, in display order. */
export const workspaceSummaries = (items: BoardItem[]): WorkspaceSummary[] =>
  displayOrder(items).map((i) => ({ id: i.view.id, type: i.view.type, title: i.view.title }));
