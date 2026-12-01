/**
 * UTC calendar days as "YYYY-MM-DD" strings (Req 6.11). Pure functions, unit-tested.
 *
 * Never parse a day into a local-time Date: `new Date(2026, 11, 3)` is local time and
 * `toLocaleDateString` gives the visitor's local date. Everything here is Date.UTC
 * integer-day arithmetic, so the result is the same in every time zone.
 */

export type DayString = string;

const DAY_MS = 86_400_000;
const DAY_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

export interface DayParts {
  y: number;
  m: number;
  d: number;
}

export function isLeapYear(y: number): boolean {
  return (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;
}

export function daysInMonth(y: number, m: number): number {
  if (m === 2) return isLeapYear(y) ? 29 : 28;
  return [4, 6, 9, 11].includes(m) ? 30 : 31;
}

/** Strict parse: zero-padded, a real calendar day, years 1000..9999. Otherwise null. */
export function parseDay(s: string): DayParts | null {
  const m = DAY_RE.exec(s);
  if (!m) return null;
  const y = Number(m[1]);
  const mo = Number(m[2]);
  const d = Number(m[3]);
  if (y < 1000 || mo < 1 || mo > 12 || d < 1 || d > daysInMonth(y, mo)) return null;
  return { y, m: mo, d };
}

export function isDay(s: unknown): s is DayString {
  return typeof s === "string" && parseDay(s) !== null;
}

/** Days since 1970-01-01 (UTC). Throws on an invalid day string. */
export function dayNumber(s: DayString): number {
  const p = parseDay(s);
  if (!p) throw new RangeError(`not a YYYY-MM-DD day: ${JSON.stringify(s)}`);
  return Date.UTC(p.y, p.m - 1, p.d) / DAY_MS;
}

export function dayFromNumber(n: number): DayString {
  if (!Number.isInteger(n)) throw new RangeError(`not an integer day number: ${n}`);
  return new Date(n * DAY_MS).toISOString().slice(0, 10);
}

/** Index of `day` in a daily array that starts at `start` (exact integer; may be negative). */
export function dayIndex(day: DayString, start: DayString): number {
  return dayNumber(day) - dayNumber(start);
}

export function addDays(day: DayString, n: number): DayString {
  return dayFromNumber(dayNumber(day) + n);
}

/** The visitor's current UTC calendar day. `now` is injected so tests do not use the clock. */
export function todayUtc(now: Date): DayString {
  return now.toISOString().slice(0, 10);
}

export function yearOf(day: DayString): number {
  const p = parseDay(day);
  if (!p) throw new RangeError(`not a YYYY-MM-DD day: ${JSON.stringify(day)}`);
  return p.y;
}

export interface Clamped {
  /** The covered day that is shown. */
  day: DayString;
  /** The day that was asked for. */
  requested: DayString;
  /** Which side of the covered range the request fell on, or null when inside it. */
  clamped: "before" | "after" | null;
}

/**
 * Clamp to the covered range [first, last] (Req 6.6). Zero-padded ISO strings compare
 * correctly as strings; the inputs are validated first so that rule holds.
 */
export function clampDay(day: DayString, first: DayString, last: DayString): Clamped {
  if (!isDay(day) || !isDay(first) || !isDay(last)) throw new RangeError("clampDay needs YYYY-MM-DD days");
  if (first > last) throw new RangeError(`empty covered range ${first}..${last}`);
  if (day < first) return { day: first, requested: day, clamped: "before" };
  if (day > last) return { day: last, requested: day, clamped: "after" };
  return { day, requested: day, clamped: null };
}
