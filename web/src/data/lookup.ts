/**
 * Lookups into loaded Data files. Pure functions, unit-tested.
 *
 * Nothing here computes a result: paths come from the contract's file patterns and are checked
 * against the manifest by the caller; grouping keeps file order; extents are axis extents
 * (a Rendering operation in the Glossary of the app requirements).
 */
import { addDays, dayIndex } from "./dates";
import { checkBand, type CheckedBand } from "./guards";
import type {
  Asset,
  Availability,
  BuyAndHold,
  Certificate,
  LeverageKey,
  LineupAxis,
  Manifest,
  MarketFile,
  Mode,
  MoonPhaseName,
  RunFile,
  RunLength,
  SkyEventEntry,
  Trade,
  TradeAtLeverage,
  VerdictsFile,
} from "./types";

/** Run file of a featured Test (app design "File list"). The caller checks `loader.has()`. */
export function runPath(ruleId: string, asset: Asset, mode: Mode): string {
  return `runs/astrologer/${ruleId}/${asset}-${mode}.json`;
}

/** Chance file of a featured Test at 1x. The caller checks `loader.has()`. */
export function chancePath(ruleId: string, asset: Asset, mode: Mode): string {
  return `chance/astrologer/${ruleId}/${asset}-${mode}.json`;
}

/** The Machine's walk-forward run file (export R27). The caller checks `loader.has()`. */
export function machineRunPath(asset: Asset, mode: Mode): string {
  return `runs/machine/${asset}-${mode}.json`;
}

/** The Machine's Chance file at 1x (export R27). The caller checks `loader.has()`. */
export function machineChancePath(asset: Asset, mode: Mode): string {
  return `chance/machine/${asset}-${mode}.json`;
}

/** The act-3 file of the Machine (export R27). */
export const MACHINE_ACT3_PATH = "machine/act3.json";

/** Chance file of a certificate's Test, by its oracle. */
export function chancePathFor(c: Pick<Certificate, "oracle" | "rule_id" | "asset" | "mode">): string {
  return c.oracle === "machine" ? machineChancePath(c.asset, c.mode) : chancePath(c.rule_id, c.asset, c.mode);
}

/** A moon phase name from sky/index.json, which may be an `{id, name}` object or a string. */
export function phaseLabel(entry: MoonPhaseName | undefined): string | undefined {
  if (entry === undefined) return undefined;
  return typeof entry === "string" ? entry : entry.name;
}

export type BlockState = "built" | "not_built";

/**
 * Availability of an optional block (export R3). Absent from the manifest counts as not built,
 * so an older manifest without `availability` shows the neutral placeholder (Req 2.8).
 */
export function availability(manifest: Pick<Manifest, "availability">, block: string): BlockState {
  const a: Availability | undefined = manifest.availability;
  return a?.[block] === "built" ? "built" : "not_built";
}

/** Price-axis extent of an asset: `assets[a].extent` (export) or the app example's top-level `extent`. */
export function marketExtent(market: MarketFile, asset: string): [number, number] | undefined {
  return market.assets[asset]?.extent ?? market.extent?.[asset];
}

/**
 * Axis extent over the positive values of a series (for a log axis), used only when a file
 * carries no exported extent. Returns null when no value is positive.
 */
export function positiveExtent(values: readonly number[]): [number, number] | null {
  let lo = Infinity;
  let hi = -Infinity;
  for (const v of values) {
    if (v > 0) {
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    }
  }
  return lo <= hi ? [lo, hi] : null;
}

/** The axis extent that holds two exported extents (either may be missing). */
export function unionExtent(
  a: readonly [number, number] | null | undefined,
  b: readonly [number, number] | null | undefined,
): [number, number] | null {
  if (!a && !b) return null;
  if (!a) return [b![0], b![1]];
  if (!b) return [a[0], a[1]];
  return [Math.min(a[0], b[0]), Math.max(a[1], b[1])];
}

/** A log axis needs lo < hi; widen a flat extent (an always-FLAT run sits at 1.0×) around its value. */
export function logDomain(ext: readonly [number, number]): [number, number] {
  const [lo, hi] = ext;
  if (!(lo > 0) || !(hi > 0)) return [0.5, 2];
  if (hi > lo) return [lo, hi];
  return [lo / 1.25, hi * 1.25];
}

export function buyAndHold(market: MarketFile, asset: Asset, mode: Mode): BuyAndHold | undefined {
  return market.buy_and_hold[`${asset}|${mode}`];
}

/**
 * Events grouped by their index in a daily array that starts `offset` days after the events'
 * own start_day (usually 0). Order inside a day is file order. Days outside [0, nDays) are
 * dropped (export R8: they may lie just before or after the period).
 */
export function eventsByDay(events: readonly SkyEventEntry[], offset: number, nDays: number): Map<number, SkyEventEntry[]> {
  const out = new Map<number, SkyEventEntry[]>();
  for (const e of events) {
    const d = e.day + offset;
    if (d < 0 || d >= nDays) continue;
    const list = out.get(d);
    if (list) list.push(e);
    else out.set(d, [e]);
  }
  return out;
}

/** The days that carry events, ascending (keys of eventsByDay, which are day indices). */
export function eventDays(byDay: ReadonlyMap<number, unknown>): number[] {
  return [...byDay.keys()].sort((a, b) => a - b);
}

/** The last event day at or before `day` in an ascending list, by binary search; -1 if none. */
export function lastDayAtOrBefore(days: readonly number[], day: number): number {
  let lo = 0;
  let hi = days.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const v = days[mid]!;
    if (v <= day) {
      found = v;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return found;
}

export function eventById(events: readonly SkyEventEntry[]): Map<string, SkyEventEntry> {
  return new Map(events.map((e) => [e.id, e]));
}

/** The per-leverage block of a trade, or null when the trade did not open at that leverage. */
export function tradeAt(trade: Trade, lev: LeverageKey): TradeAtLeverage | null {
  const t = trade.by_leverage[lev];
  return t && t.exists ? t : null;
}

/** Runs of one position code as [start_index, length] pairs, in file order. */
export function segmentsOf(runs: readonly RunLength[], code: -1 | 1): [number, number][] {
  const out: [number, number][] = [];
  for (const [start, len, c] of runs) if (c === code && len > 0) out.push([start, len]);
  return out;
}

export interface TestKey {
  oracle: string;
  ruleId: string;
  asset: string;
  mode: string;
  leverage: string;
  period: string;
  question: string;
}

/** Splits the report spec's key "{oracle}|{rule_id}|{asset}|{mode}|{leverage}|{period}|{question}". */
export function parseTestKey(key: string): TestKey | null {
  const p = key.split("|");
  if (p.length !== 7 || p.some((x) => x.length === 0)) return null;
  const [oracle, ruleId, asset, mode, leverage, period, question] = p as [string, string, string, string, string, string, string];
  return { oracle, ruleId, asset, mode, leverage, period, question };
}

export interface CertificateGroups {
  astrologer: Certificate[];
  machine: Certificate[];
  descriptive: Certificate[];
  conviction: Certificate[];
}

/**
 * Certificates in Family order, grouped by oracle (Req 10.1), then the descriptive Tests that are
 * not in the Family (export R22 order), then the conviction list. Filtering keeps file order.
 */
export function certificateGroups(v: Pick<VerdictsFile, "certificates" | "conviction_certificates">): CertificateGroups {
  const fam = v.certificates.filter((c) => c.in_family);
  return {
    astrologer: fam.filter((c) => c.oracle === "astrologer"),
    machine: fam.filter((c) => c.oracle === "machine"),
    descriptive: v.certificates.filter((c) => !c.in_family),
    conviction: v.conviction_certificates ?? [],
  };
}

export interface LineupRow {
  cert: Certificate;
  /** "The Machine" for the Machine, else the rule's name */
  name: string;
  coin: string;
  band: CheckedBand | null;
}

/**
 * The act-5 line-up (export R28): one row per in-family certificate in Family order, the
 * Astrologer's rows first, then the Machine's (both keep file order). The band is the exported
 * one, checked by `checkBand`; nothing is ranked or sorted by value.
 */
export function lineupRows(v: Pick<VerdictsFile, "certificates" | "conviction_certificates">): { astrologer: LineupRow[]; machine: LineupRow[] } {
  const g = certificateGroups(v);
  const row = (c: Certificate): LineupRow => ({
    cert: c,
    name: c.oracle === "machine" ? "The Machine" : c.rule_name || c.rule_id,
    coin: assetPlain(c.asset),
    band: checkBand(c),
  });
  return { astrologer: g.astrologer.map(row), machine: g.machine.map(row) };
}

/** Position of a Sharpe value on the line-up's axis, as a percentage of its width, clamped to [0, 100]. */
export function axisPercent(axis: Pick<LineupAxis, "min" | "max">, x: number): number {
  const p = ((x - axis.min) / (axis.max - axis.min)) * 100;
  return Math.min(100, Math.max(0, Math.round(p * 100) / 100));
}

/** Plain words for the engine's exit reasons (labels, not results). */
export const EXIT_REASON_TEXT: Record<string, string> = {
  signal: "the rule's window closed",
  liquidation: "liquidation",
  open_at_end: "still open on the last day of the period",
};

export function exitReasonText(reason: string | undefined): string {
  if (reason === undefined) return "not recorded";
  return EXIT_REASON_TEXT[reason] ?? reason.replace(/_/g, " ");
}

/** Runs of non-zero codes clipped to the day window [from, to), in file order. */
export function clipRuns(runs: readonly RunLength[], from: number, to: number): RunLength[] {
  const out: RunLength[] = [];
  for (const [start, len, c] of runs) {
    if (c === 0 || len <= 0) continue;
    const a = Math.max(start, from);
    const b = Math.min(start + len, to);
    if (b > a) out.push([a, b - a, c]);
  }
  return out;
}

export interface PlateWindow {
  /** first day index of the window (relative to the run's start_day) */
  from: number;
  /** one past the last day index */
  to: number;
  /** the trades whose entry decision falls inside the window, in file order */
  trades: Trade[];
}

/**
 * The month the Astrologer plate shows: it starts a few days before the first trade, in file
 * order, that opens LONG on a sky event inside the period (the first trade of any side when the
 * rule never goes LONG), and lasts `days` days, or longer when that window needs it. A choice of
 * dates by position in the file, never by result.
 */
export function plateWindow(
  run: Pick<RunFile, "dev">,
  eventDay: (id: string) => number | undefined,
  days = 36,
  lead = 5,
): PlateWindow | null {
  const dev = run.dev;
  const idx = (t: Trade): number => dayIndex(t.entry_decision_day, dev.start_day);
  const opensOnEvent = (t: Trade): boolean => {
    const d = t.reason_event_id ? eventDay(t.reason_event_id) : undefined;
    return d !== undefined && d >= lead && idx(t) >= lead;
  };
  const first = dev.trades.find((t) => t.position === "LONG" && opensOnEvent(t)) ?? dev.trades.find(opensOnEvent) ?? dev.trades[0];
  if (!first) return null;
  const from = Math.max(0, idx(first) - lead);
  let to = Math.min(dev.n_days, from + days);
  // a window longer than the month is shown whole (a slow retrograde, a long aspect orb)
  for (const [s, len, c] of dev.rule_positions) {
    if (c !== 0 && s <= idx(first) && idx(first) < s + len) to = Math.min(dev.n_days, Math.max(to, s + len + lead));
  }
  const trades = dev.trades.filter((t) => {
    const i = idx(t);
    return i >= from && i < to;
  });
  return { from, to, trades };
}

export const ASSET_NAME: Record<string, string> = {
  BTCUSDT: "Bitcoin (BTCUSDT)",
  ETHUSDT: "Ether (ETHUSDT)",
};

export function assetName(asset: string): string {
  return ASSET_NAME[asset] ?? asset;
}

/** The coin's everyday name for chart titles and labels ("Bitcoin"). A label, not a result. */
export const ASSET_PLAIN: Record<string, string> = {
  BTCUSDT: "Bitcoin",
  ETHUSDT: "Ether",
};

export function assetPlain(asset: string): string {
  return ASSET_PLAIN[asset] ?? asset;
}

/** Plain words for the two markets (labels, not results). */
export const MODE_PLAIN: Record<string, string> = {
  futures: "Futures (can bet down)",
  spot: "Spot (buy only)",
};

export function modePlain(mode: string): string {
  return MODE_PLAIN[mode] ?? mode;
}

/** Plain words for a position (labels, not results). */
export const POSITION_PLAIN: Record<string, string> = {
  LONG: "Betting up (LONG)",
  SHORT: "Betting down (SHORT)",
  FLAT: "Out of the market (FLAT)",
};

export function positionPlain(position: string): string {
  return POSITION_PLAIN[position] ?? position;
}

/** "2020–2023": the first and last calendar year of a daily span (a date label). */
export function yearSpan(startDay: string, nDays: number): string {
  const y0 = startDay.slice(0, 4);
  const y1 = addDays(startDay, Math.max(0, nDays - 1)).slice(0, 4);
  return y0 === y1 ? y0 : `${y0}–${y1}`;
}
