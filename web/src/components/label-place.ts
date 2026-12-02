/**
 * Placement of direct labels in clear space (Rendering operations only: screen coordinates).
 * A label is a box of height h; the curves near it occupy vertical spans of the plot. The label
 * goes into the free gap whose centre is closest to the preferred position.
 */

export interface Span {
  /** top (smaller screen y) */
  lo: number;
  /** bottom (larger screen y) */
  hi: number;
}

/**
 * Centre y of a box of height h inside [top, bottom] that overlaps no occupied span, as close to
 * `prefer` as possible; null when no gap is tall enough.
 */
export function clearY(occupied: readonly Span[], h: number, top: number, bottom: number, prefer: number): number | null {
  const spans = occupied
    .map((s) => ({ lo: Math.max(top, Math.min(s.lo, s.hi)), hi: Math.min(bottom, Math.max(s.lo, s.hi)) }))
    .filter((s) => s.hi > s.lo)
    .sort((a, b) => a.lo - b.lo);
  const gaps: Span[] = [];
  let cursor = top;
  for (const s of spans) {
    if (s.lo > cursor) gaps.push({ lo: cursor, hi: s.lo });
    cursor = Math.max(cursor, s.hi);
  }
  if (bottom > cursor) gaps.push({ lo: cursor, hi: bottom });
  let best: number | null = null;
  for (const g of gaps) {
    if (g.hi - g.lo < h) continue;
    const c = Math.min(g.hi - h / 2, Math.max(g.lo + h / 2, prefer));
    if (best === null || Math.abs(c - prefer) < Math.abs(best - prefer)) best = c;
  }
  return best;
}

/**
 * Vertical screen span of a series over the indices i0..i1 (inclusive), padded by `pad`; values
 * that are not positive are skipped (they are not drawn on a log scale). Null when none is drawn.
 */
export function seriesSpan(values: readonly number[], i0: number, i1: number, y: (v: number) => number, pad: number): Span | null {
  let lo = Infinity;
  let hi = -Infinity;
  const a = Math.max(0, Math.floor(Math.min(i0, i1)));
  const b = Math.min(values.length - 1, Math.ceil(Math.max(i0, i1)));
  for (let i = a; i <= b; i++) {
    const v = values[i];
    if (v === undefined || !(v > 0)) continue;
    const yy = y(v);
    if (yy < lo) lo = yy;
    if (yy > hi) hi = yy;
  }
  return Number.isFinite(lo) ? { lo: lo - pad, hi: hi + pad } : null;
}
