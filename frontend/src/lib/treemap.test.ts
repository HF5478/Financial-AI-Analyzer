import { describe, it, expect } from 'vitest';
import { squarify, type Rect } from './treemap';

const EPS = 1e-6;

const area = (r: Rect) => r.w * r.h;

function expectInside(rects: Rect[], W: number, H: number) {
  for (const r of rects) {
    expect(r.x).toBeGreaterThanOrEqual(-EPS);
    expect(r.y).toBeGreaterThanOrEqual(-EPS);
    expect(r.x + r.w).toBeLessThanOrEqual(W + EPS);
    expect(r.y + r.h).toBeLessThanOrEqual(H + EPS);
  }
}

function overlapArea(a: Rect, b: Rect): number {
  const ox = Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x));
  const oy = Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
  return ox * oy;
}

describe('squarify', () => {
  it('returns an empty array for empty input', () => {
    expect(squarify([], 100, 100)).toEqual([]);
  });

  it('fills the whole box with a single value', () => {
    const [r] = squarify([42], 300, 200);
    expect(r.x).toBeCloseTo(0);
    expect(r.y).toBeCloseTo(0);
    expect(r.w).toBeCloseTo(300);
    expect(r.h).toBeCloseTo(200);
  });

  it('makes each area proportional to its value and fills the box exactly', () => {
    const values = [5, 3, 2, 1, 1, 8, 13];
    const W = 800;
    const H = 500;
    const rects = squarify(values, W, H);
    const total = values.reduce((s, v) => s + v, 0);

    const sumArea = rects.reduce((s, r) => s + area(r), 0);
    expect(sumArea).toBeCloseTo(W * H, 4);

    values.forEach((v, i) => {
      expect(area(rects[i])).toBeCloseTo((v / total) * W * H, 4);
    });
  });

  it('keeps rectangles inside the box and non-overlapping', () => {
    const values = [9, 7, 7, 4, 3, 3, 2, 2, 1, 1, 1];
    const W = 640;
    const H = 380;
    const rects = squarify(values, W, H);

    expectInside(rects, W, H);
    for (let i = 0; i < rects.length; i++) {
      for (let j = i + 1; j < rects.length; j++) {
        expect(overlapArea(rects[i], rects[j])).toBeLessThan(EPS);
      }
    }
  });

  it('returns results aligned with input order, not sorted order', () => {
    const rects = squarify([1, 10, 4], 100, 100);
    // Index 1 holds the largest value, so it must carry the largest area.
    expect(area(rects[1])).toBeGreaterThan(area(rects[2]));
    expect(area(rects[2])).toBeGreaterThan(area(rects[0]));
  });

  it('keeps tiles reasonably square for many similar values', () => {
    const values = Array.from({ length: 20 }, (_, i) => 20 - i);
    const W = 900;
    const H = 500;
    const rects = squarify(values, W, H);
    for (const r of rects) {
      const aspect = Math.max(r.w / r.h, r.h / r.w);
      expect(aspect).toBeLessThan(4);
    }
  });

  it('gives zero-size rectangles to non-positive, NaN and infinite values', () => {
    const values = [4, 0, -3, Number.NaN, Number.POSITIVE_INFINITY, 4];
    const rects = squarify(values, 200, 100);

    expect(rects).toHaveLength(values.length);
    for (const i of [1, 2, 3, 4]) {
      expect(rects[i]).toEqual({ x: 0, y: 0, w: 0, h: 0 });
    }
    expect(area(rects[0]) + area(rects[5])).toBeCloseTo(200 * 100, 4);
    expect(area(rects[0])).toBeCloseTo(area(rects[5]), 4);
  });

  it('returns zero-size rectangles when the box or the total is empty', () => {
    expect(squarify([1, 2, 3], 0, 100).every((r) => area(r) === 0)).toBe(true);
    expect(squarify([1, 2, 3], 100, -5).every((r) => area(r) === 0)).toBe(true);
    expect(squarify([0, 0], 100, 100)).toEqual([
      { x: 0, y: 0, w: 0, h: 0 },
      { x: 0, y: 0, w: 0, h: 0 },
    ]);
  });

  it('is deterministic for identical input', () => {
    const values = [3, 1, 4, 1, 5, 9, 2, 6];
    expect(squarify(values, 500, 300)).toEqual(squarify(values, 500, 300));
  });
});
