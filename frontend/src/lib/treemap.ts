/**
 * Squarified treemap layout (Bruls, Huizing & van Wijk, 2000).
 *
 * Pure function: no DOM access, no dependencies. Given non-negative weights and
 * a bounding box, it returns one rectangle per weight, in input order, whose
 * area is proportional to the weight and whose aspect ratios stay close to 1.
 */

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface Item {
  index: number;
  area: number;
}

/** Worst (largest) aspect ratio of a row laid along a side of length `side`. */
function worstAspect(areas: readonly number[], side: number): number {
  if (areas.length === 0 || side <= 0) return Infinity;
  let sum = 0;
  let min = Infinity;
  let max = 0;
  for (const a of areas) {
    sum += a;
    if (a < min) min = a;
    if (a > max) max = a;
  }
  if (sum <= 0 || min <= 0) return Infinity;
  const s2 = side * side;
  const sum2 = sum * sum;
  return Math.max((s2 * max) / sum2, sum2 / (s2 * min));
}

/**
 * Lay out `values` inside a `width` x `height` box.
 *
 * - Result is aligned with `values` (`result[i]` is the rectangle for `values[i]`).
 * - Values that are not finite or are <= 0 get a zero-size rectangle at the origin.
 * - Areas of positive values sum to `width * height` (up to floating-point error).
 * - A non-positive box or an all-zero input yields zero-size rectangles throughout.
 */
export function squarify(values: readonly number[], width: number, height: number): Rect[] {
  const rects: Rect[] = values.map(() => ({ x: 0, y: 0, w: 0, h: 0 }));
  if (!(width > 0) || !(height > 0)) return rects;

  // Largest first is what the algorithm needs; ties keep input order for stability.
  const ordered = values
    .map((value, index) => ({ value, index }))
    .filter(({ value }) => Number.isFinite(value) && value > 0)
    .sort((a, b) => b.value - a.value || a.index - b.index);

  const total = ordered.reduce((sum, item) => sum + item.value, 0);
  if (!(total > 0)) return rects;

  const scale = (width * height) / total;
  const items: Item[] = ordered.map(({ value, index }) => ({ index, area: value * scale }));

  // Remaining free rectangle.
  let x = 0;
  let y = 0;
  let w = width;
  let h = height;
  let row: Item[] = [];

  const layoutRow = (): void => {
    if (row.length === 0) return;
    const sum = row.reduce((acc, item) => acc + item.area, 0);

    if (w >= h) {
      // Lay the row as a column along the left edge, stacked top to bottom.
      const colW = Math.min(w, sum / h);
      let cy = y;
      for (const item of row) {
        const itemH = colW > 0 ? item.area / colW : 0;
        rects[item.index] = { x, y: cy, w: colW, h: itemH };
        cy += itemH;
      }
      x += colW;
      w = Math.max(0, w - colW);
    } else {
      // Lay the row along the top edge, left to right.
      const rowH = Math.min(h, sum / w);
      let cx = x;
      for (const item of row) {
        const itemW = rowH > 0 ? item.area / rowH : 0;
        rects[item.index] = { x: cx, y, w: itemW, h: rowH };
        cx += itemW;
      }
      y += rowH;
      h = Math.max(0, h - rowH);
    }
    row = [];
  };

  for (const item of items) {
    const side = Math.min(w, h);
    const current = row.map((r) => r.area);
    const extended = [...current, item.area];
    // Keep adding to the row while that does not make its worst aspect ratio worse.
    if (row.length === 0 || worstAspect(extended, side) <= worstAspect(current, side)) {
      row.push(item);
    } else {
      layoutRow();
      row.push(item);
    }
  }
  layoutRow();

  return rects;
}
