/**
 * Axis and mark planning for the engraved charts. Pure functions (unit-tested); Rendering
 * operations only: they choose where to draw tick marks and how large to draw marks, from the
 * exported extents and the available pixels. Nothing here is shown as a result.
 */
import { scaleLinear } from "d3-scale";
import { dayIndex } from "../data/dates";

const pow10 = (e: number): number => Number(Math.pow(10, e).toPrecision(12));

/** m × 10^e for every decade touching [lo, hi]; decades not divisible by `every` are skipped. */
function decadeTicks(lo: number, hi: number, mults: readonly number[], every: number): number[] {
  const out: number[] = [];
  const e0 = Math.floor(Math.log10(lo));
  const e1 = Math.ceil(Math.log10(hi));
  for (let e = e0; e <= e1; e++) {
    if (((e % every) + every) % every !== 0) continue;
    for (const m of mults) {
      const t = Number((m * pow10(e)).toPrecision(12));
      if (t >= lo && t <= hi) out.push(t);
    }
  }
  return out;
}

function minGap(positions: readonly number[]): number {
  let g = Infinity;
  for (let i = 1; i < positions.length; i++) g = Math.min(g, Math.abs(positions[i]! - positions[i - 1]!));
  return g;
}

/**
 * Tick values for a log axis over [lo, hi] drawn on `lengthPx` pixels, so that neighbouring
 * labels are at least `minGapPx` apart. Tries denser sets first (1–9, 1-2-5, 1-3, 1 per decade,
 * then every second and third decade); narrow domains (less than 4×) try linear ticks first.
 */
export function logTicks(lo: number, hi: number, lengthPx: number, minGapPx: number): number[] {
  if (!(lo > 0) || !(hi > lo) || !(lengthPx > 0)) return [];
  const span = Math.log(hi) - Math.log(lo);
  const pos = (t: number): number => (lengthPx * (Math.log(t) - Math.log(lo))) / span;
  const candidates: number[][] = [];
  if (hi / lo < 4) {
    for (const n of [8, 5, 3, 2]) candidates.push(scaleLinear().domain([lo, hi]).ticks(n).filter((t) => t > 0));
  }
  for (const mults of [[1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 5], [1, 3], [1]]) candidates.push(decadeTicks(lo, hi, mults, 1));
  candidates.push(decadeTicks(lo, hi, [1], 2), decadeTicks(lo, hi, [1], 3));
  let sparsest: number[] = [];
  for (const c of candidates) {
    if (c.length === 0) continue;
    if (c.length >= 2 && minGap(c.map(pos)) >= minGapPx) return c;
    sparsest = c;
  }
  // Nothing with two well-spaced labels: one label is still better than a collision.
  return sparsest.slice(0, 1);
}

/** Linear ticks over [lo, hi] with labels at least `minGapPx` apart on `lengthPx` pixels. */
export function linearTicks(lo: number, hi: number, lengthPx: number, minGapPx: number): number[] {
  if (!(hi > lo) || !(lengthPx > 0)) return [];
  for (const n of [10, 8, 6, 5, 4, 3, 2]) {
    const t = scaleLinear().domain([lo, hi]).ticks(n);
    const pos = t.map((v) => (lengthPx * (v - lo)) / (hi - lo));
    if (t.length >= 2 && minGap(pos) >= minGapPx) return t;
  }
  return scaleLinear().domain([lo, hi]).ticks(1).slice(0, 2);
}

const TICK_FMT = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 6 });

/** Axis label for a tick value (axis text, not a result). Negative values use U+2212. */
export function tickLabel(t: number): string {
  const s = TICK_FMT.format(Math.abs(t));
  return t < 0 ? "\u2212" + s : s;
}

/** Approximate length of a lunation in days; only sizes the moon marks, never shown. */
const LUNATION_DAYS = 29.53;

export interface MoonMarkPlan {
  /** radius of a new/full moon mark in px */
  r: number;
  /** draw full moons as open circles (otherwise only new moons, as dots) */
  showFull: boolean;
  /** draw quarter moons as short ticks */
  showQuarter: boolean;
}

/**
 * How to draw the moon-phase row for `pxPerDay`: at narrow widths full moons and quarters are
 * dropped and the dots shrink, so that the row never fuses into a solid bar.
 */
export function moonMarkPlan(pxPerDay: number, markerPx: number): MoonMarkPlan {
  const spacing = pxPerDay * LUNATION_DAYS; // new moon to new moon
  const half = spacing / 2; // new moon to full moon
  const showFull = half >= 6;
  const showQuarter = spacing / 4 >= 6;
  const r = Math.max(1, Math.min(markerPx, showFull ? half * 0.4 : spacing * 0.25));
  return { r, showFull, showQuarter };
}

export interface YearTick {
  year: number;
  /** day index of 1 January (clamped to the period) */
  start: number;
  /** day index of the next 1 January (clamped to the last day) */
  end: number;
}

/** Year spans of a daily period that starts on `startDay` and has `nDays` days. */
export function yearTicks(startDay: string, nDays: number): YearTick[] {
  const out: YearTick[] = [];
  const first = Number(startDay.slice(0, 4));
  for (let y = first; ; y++) {
    const i0 = dayIndex(`${y}-01-01`, startDay);
    if (i0 > nDays - 1) break;
    const i1 = Math.min(nDays - 1, dayIndex(`${y + 1}-01-01`, startDay));
    out.push({ year: y, start: Math.max(0, i0), end: i1 });
  }
  return out;
}
