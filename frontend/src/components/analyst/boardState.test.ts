import { describe, it, expect } from 'vitest';
import type { View } from '../../api';
import {
  MAX_UNPINNED,
  applyAgentViews,
  capUnpinned,
  clearUnpinned,
  moveItem,
  togglePin,
  workspaceSummaries,
  type BoardItem,
} from './boardState';

const kpi = (id: string, title = id): View => ({
  id,
  type: 'kpi',
  title,
  source: 'test',
  data: { ticker: 'AAPL', items: [] },
});

const ids = (items: BoardItem[]) => items.map((i) => i.view.id);

describe('applyAgentViews', () => {
  it('prepends new ids to the unpinned group in response order', () => {
    const out = applyAgentViews([], [kpi('a'), kpi('b')], []);
    expect(ids(out)).toEqual(['a', 'b']);
    const next = applyAgentViews(out, [kpi('c')], []);
    expect(ids(next)).toEqual(['c', 'a', 'b']);
  });

  it('replaces a view with the same id in place and keeps its pin state', () => {
    const base: BoardItem[] = [
      { view: kpi('a', 'old'), pinned: false },
      { view: kpi('b'), pinned: true },
    ];
    const out = applyAgentViews(base, [kpi('b', 'new title')], []);
    expect(ids(out)).toEqual(['a', 'b']);
    expect(out[1].pinned).toBe(true);
    expect(out[1].view.title).toBe('new title');
  });

  it('removes unpinned views listed in remove_view_ids but never pinned ones', () => {
    const base: BoardItem[] = [
      { view: kpi('a'), pinned: false },
      { view: kpi('p'), pinned: true },
    ];
    const out = applyAgentViews(base, [], ['a', 'p']);
    expect(ids(out)).toEqual(['p']);
  });

  it('caps unpinned views and drops the oldest', () => {
    const many: BoardItem[] = Array.from({ length: MAX_UNPINNED + 2 }, (_, i) => ({
      view: kpi(`v${i}`),
      pinned: false,
    }));
    const out = capUnpinned(many);
    expect(out).toHaveLength(MAX_UNPINNED);
    expect(out[0].view.id).toBe('v0');
  });
});

describe('board actions', () => {
  const base: BoardItem[] = [
    { view: kpi('u1'), pinned: false },
    { view: kpi('p1'), pinned: true },
    { view: kpi('u2'), pinned: false },
    { view: kpi('p2'), pinned: true },
  ];

  it('moveItem swaps only inside the same pin group and is a no-op at the edge', () => {
    expect(ids(moveItem(base, 'u2', -1))).toEqual(['u2', 'p1', 'u1', 'p2']);
    expect(ids(moveItem(base, 'u1', -1))).toEqual(['u1', 'p1', 'u2', 'p2']);
    expect(ids(moveItem(base, 'p2', 1))).toEqual(['u1', 'p1', 'u2', 'p2']);
    expect(ids(moveItem(base, 'p1', -1))).toEqual(['u1', 'p1', 'u2', 'p2']);
  });

  it('togglePin flips one view', () => {
    const out = togglePin(base, 'u1');
    expect(out[0].pinned).toBe(true);
    expect(out[2].pinned).toBe(false);
  });

  it('clearUnpinned keeps only pinned views', () => {
    expect(ids(clearUnpinned(base))).toEqual(['p1', 'p2']);
  });

  it('workspaceSummaries lists pinned first with id, type and title', () => {
    expect(workspaceSummaries(base)[0]).toEqual({ id: 'p1', type: 'kpi', title: 'p1' });
    expect(workspaceSummaries(base).map((s) => s.id)).toEqual(['p1', 'p2', 'u1', 'u2']);
  });
});
