/**
 * Checks applied to every loaded Data file before any number from it is rendered
 * (Req 2.3, 2.4, 2.7, 3.1). Pure functions, unit-tested.
 */
import { SUPPORTED, type ChanceBand, type ChanceBandDisplay, type ChanceTestOpened, type LineupAxis, type RunTestOpened, type SchemaMap, type SchemaName, type TestBlock } from "./types";

export type DataErrorKind = "network" | "parse" | "schema" | "version" | "build_id" | "shape" | "unsealed" | "missing";

export interface DataError {
  kind: DataErrorKind;
  path: string;
  /** Plain-text message for the in-place error; names the file and what was found. */
  message: string;
}

export type Checked<T> = { ok: true; value: T } | { ok: false; error: DataError };

/**
 * Fields a component reads, per schema. A missing one fails the file (minimal shape check).
 * Dotted paths walk objects; only presence and basic type are checked.
 */
const REQUIRED: { [S in SchemaName]: [string, "string" | "number" | "boolean" | "object" | "array"][] } = {
  "astral-autopsy/manifest": [
    ["fixture", "boolean"],
    ["disclaimer.full", "array"],
    ["disclaimer.short", "string"],
    ["periods.dev.start_day", "string"],
    ["periods.dev.end_day", "string"],
    ["test_period.status", "string"],
    ["sky.covered_start_day", "string"],
    ["sky.covered_end_day", "string"],
    ["sky.frame", "string"],
    ["files", "array"],
  ],
  "astral-autopsy/sky-index": [
    ["bodies", "array"],
    ["signs", "array"],
    ["moon_phase_names", "array"],
    ["years", "array"],
  ],
  "astral-autopsy/sky-year": [
    ["year", "number"],
    ["start_day", "string"],
    ["n_days", "number"],
    ["sign", "object"],
    ["deg10", "object"],
    ["retro", "object"],
    ["moon_phase_deg", "array"],
    ["moon_phase_name", "array"],
  ],
  "astral-autopsy/events": [
    ["start_day", "string"],
    ["events", "array"],
  ],
  "astral-autopsy/market": [
    ["start_day", "string"],
    ["assets", "object"],
    ["buy_and_hold", "object"],
  ],
  "astral-autopsy/astrologer-rules": [["rules", "array"]],
  "astral-autopsy/live-index": [
    ["status", "string"],
    ["text", "string"],
    ["files", "array"],
  ],
  "astral-autopsy/live-detection": [
    ["status", "string"],
    ["axis", "object"],
    ["rules", "array"],
    ["few_weeks_text", "string"],
  ],
  "astral-autopsy/menu-index": [
    ["dimensions", "array"],
    ["groups", "array"],
    ["combos", "object"],
    ["unavailable", "object"],
    ["multiple_testing", "object"],
    ["multiple_testing.text", "string"],
  ],
  "astral-autopsy/combo": [
    ["key", "string"],
    ["labels", "object"],
    ["dev.certificate", "object"],
    ["dev.chance", "object"],
    ["dev.equity", "object"],
    ["dev.multiple_testing", "object"],
    ["test.status", "string"],
  ],
  "astral-autopsy/machine-act3": [
    ["label_text", "string"],
    ["search_text", "string"],
    ["model_text", "string"],
    ["moon_angle_text", "string"],
    ["assets", "object"],
    ["book_reveal", "object"],
    ["test.status", "string"],
  ],
  "astral-autopsy/sky-chart": [
    ["frame", "string"],
    ["star_epoch", "string"],
    ["stars", "array"],
    ["lines", "array"],
    ["labels", "array"],
    ["bodies.start_day", "string"],
    ["bodies.n_days", "number"],
    ["bodies.lat10", "object"],
  ],
  "astral-autopsy/run": [
    ["rule_id", "string"],
    ["rule_name", "string"],
    ["asset", "string"],
    ["mode", "string"],
    ["dev.start_day", "string"],
    ["dev.n_days", "number"],
    ["dev.held", "array"],
    ["dev.rule_positions", "array"],
    ["dev.spot_mapped", "boolean"],
    ["dev.leverages", "array"],
    ["dev.equity", "object"],
    ["dev.extent", "object"],
    ["dev.liquidation", "object"],
    ["dev.summary", "object"],
    ["dev.trades", "array"],
    ["test.status", "string"],
  ],
  "astral-autopsy/chance": [
    ["test_key", "string"],
    ["rule_name", "string"],
    ["dev.method", "string"],
    ["dev.method_text", "string"],
    ["dev.untestable", "boolean"],
    ["dev.sharpes", "array"],
    ["test.status", "string"],
  ],
  "astral-autopsy/verdicts": [
    ["family.keys", "array"],
    ["family.m", "number"],
    ["family.family_complete", "boolean"],
    ["family.pending", "array"],
    ["family.pending_owner", "boolean"],
    ["family.text", "string"],
    ["family.holm_steps", "array"],
    ["oracle_summary_text", "object"],
    ["oracle_summary_display", "object"],
    ["certificates", "array"],
  ],
};

export function isObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function typeOf(v: unknown): string {
  if (Array.isArray(v)) return "array";
  if (v === null) return "null";
  return typeof v;
}

function getPath(obj: unknown, dotted: string): unknown {
  let cur: unknown = obj;
  for (const key of dotted.split(".")) {
    if (!isObject(cur) || !(key in cur)) return undefined;
    cur = cur[key];
  }
  return cur;
}

/** True only for the exact object {"status": "sealed"} (Req 3.1). */
export function isSealed(block: unknown): boolean {
  return isObject(block) && Object.keys(block).length === 1 && block["status"] === "sealed";
}

export function isTestBlock(block: unknown): block is TestBlock {
  return isObject(block) && (block["status"] === "sealed" || block["status"] === "evaluated");
}

export interface TestBlockLines {
  sharpe: string | null;
  median: string | null;
  /** Generated texts of the block, in reading order: verdict (or text), cause, 1x run summary, Chance rank. */
  texts: string[];
}

/**
 * The exported test-period lines of an evaluated block (certificate, run or Chance file), or null while
 * sealed. Only exported Display strings and Generated texts are returned; nothing is computed.
 */
export function testBlockLines(block: unknown): TestBlockLines | null {
  if (!isObject(block) || block["status"] !== "evaluated") return null;
  const s = (v: unknown): string | null => (typeof v === "string" && v.length > 0 ? v : null);
  const summary = isObject(block["summary"]) && isObject(block["summary"]["1"]) ? block["summary"]["1"] : null;
  const texts = [s(block["verdict_text"]) ?? s(block["text"]), summary ? s(summary["text"]) : null, s(block["rank_text"]), s(block["leverage_text"])];
  return {
    sharpe: s(block["sharpe_display"]) ?? s(block["real_sharpe_display"]) ?? (summary ? s(summary["sharpe_display"]) : null),
    median: s(block["chance_median_display"]) ?? s(block["median_display"]),
    texts: texts.filter((t): t is string => t !== null),
  };
}

export function supportedVersions(schema: SchemaName): readonly number[] {
  return SUPPORTED[schema];
}

/**
 * Validates one parsed file.
 * - `expected`: the schema the caller asked for (from the manifest entry).
 * - `buildId`: the manifest's build_id; null when checking the manifest itself.
 * - `sealed`: the manifest's test_period status is "sealed"; then every `test` block must be exactly sealed.
 */
export function checkFile<S extends SchemaName>(
  path: string,
  data: unknown,
  expected: S,
  buildId: string | null,
  sealed: boolean,
): Checked<SchemaMap[S]> {
  const fail = (kind: DataErrorKind, message: string): Checked<SchemaMap[S]> => ({
    ok: false,
    error: { kind, path, message },
  });
  if (!isObject(data)) return fail("shape", `${path}: the file is not a JSON object.`);
  const schema = data["schema"];
  if (schema !== expected) {
    return fail("schema", `${path}: expected schema "${expected}", found "${String(schema)}".`);
  }
  const version = data["schema_version"];
  const supported = SUPPORTED[expected] as readonly number[];
  if (typeof version !== "number" || !supported.includes(version)) {
    return fail(
      "version",
      `${path}: schema version ${String(version)} is not supported; this site reads version ${supported.join(", ")}.`,
    );
  }
  const fileBuild = data["build_id"];
  if (typeof fileBuild !== "string" || fileBuild.length === 0) {
    return fail("shape", `${path}: build_id is missing.`);
  }
  if (buildId !== null && fileBuild !== buildId) {
    return fail("build_id", `${path}: the file belongs to another build (${fileBuild.slice(0, 12)}…, expected ${buildId.slice(0, 12)}…).`);
  }
  for (const [field, kind] of REQUIRED[expected]) {
    const v = getPath(data, field);
    if (typeOf(v) !== kind) {
      return fail("shape", `${path}: field "${field}" is missing or not of type ${kind}.`);
    }
  }
  if (expected === "astral-autopsy/verdicts") {
    const certs = getPath(data, "certificates") as unknown[];
    const bad = certs.findIndex((c) => !isObject(c) || !isObject(c["texts"]) || typeof c["texts"]["short"] !== "string");
    if (bad >= 0) return fail("shape", `${path}: certificate ${bad} has no texts.short line.`);
  }
  if (expected === "astral-autopsy/machine-act3") {
    const assets = getPath(data, "assets") as Record<string, unknown>;
    for (const [a, blk] of Object.entries(assets)) {
      const ok =
        isObject(blk) &&
        isObject(blk["in_sample"]) &&
        blk["in_sample"]["sample"] === "in_sample" &&
        Array.isArray(blk["in_sample"]["equity"]) &&
        typeof blk["in_sample"]["caption_text"] === "string" &&
        isObject(blk["horoscope"]) &&
        Array.isArray(blk["horoscope"]["rules"]) &&
        isObject(blk["book"]) &&
        Array.isArray(blk["book"]["books"]) &&
        isObject(blk["prophecy"]);
      if (!ok) return fail("shape", `${path}: the act-3 block of ${a} is incomplete (in-sample curve, horoscope, Books or prophecy).`);
      const books = (blk as Record<string, Record<string, unknown>>)["book"]!["books"] as unknown[];
      const badBook = books.findIndex(
        (b) => !isObject(b) || typeof b["book_number"] !== "number" || !Array.isArray(b["cells"]) || !Array.isArray(b["doctrine"]) || Object.keys(b).some((k) => /real|reveal/i.test(k)),
      );
      if (badBook >= 0) return fail("shape", `${path}: Book ${badBook} of ${a} is incomplete or carries the answer (the reveal must be stored apart).`);
      const reveal = (getPath(data, "book_reveal") as Record<string, unknown>)[a];
      if (!isObject(reveal) || typeof reveal["real_book_number"] !== "number" || typeof reveal["reveal_text"] !== "string") {
        return fail("shape", `${path}: no Book reveal is stored for ${a}.`);
      }
    }
  }
  if (sealed && "test" in data && !isSealed(data["test"])) {
    return fail("unsealed", `${path}: the test period is sealed, but this file carries a test block that is not sealed.`);
  }
  return { ok: true, value: data as unknown as SchemaMap[S] };
}

/** The manifest is checked against itself: no build_id to compare, sealed state read from it. */
export function checkManifest(data: unknown): Checked<SchemaMap["astral-autopsy/manifest"]> {
  const sealed = isObject(data) && isObject(data["test_period"]) && data["test_period"]["status"] === "sealed";
  return checkFile("manifest.json", data, "astral-autopsy/manifest", null, sealed);
}

const finite = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const text = (v: unknown): v is string => typeof v === "string" && v.length > 0;

export interface CheckedBand {
  values: ChanceBand;
  display: ChanceBandDisplay;
  /** the Test's own development Sharpe (export dev_sharpe_value) */
  dot: number;
  dotDisplay: string;
}

/**
 * The act-5 band guard (export R28): a certificate's Chance band is drawn only when its three
 * quantiles and its own Sharpe are finite numbers, the quantiles are in order, and each has a
 * Display string. Anything else draws no band (the row says so); nothing is filled in.
 */
export function checkBand(c: unknown): CheckedBand | null {
  if (!isObject(c)) return null;
  const b = c["chance_band"];
  const d = c["chance_band_display"];
  const dot = c["dev_sharpe_value"];
  const lines = c["lines"];
  const dotDisplay = isObject(lines) ? lines["dev_sharpe"] : undefined;
  if (!isObject(b) || !isObject(d) || !finite(dot) || !text(dotDisplay)) return null;
  const { q05, q50, q95 } = b;
  if (!finite(q05) || !finite(q50) || !finite(q95) || !(q05 <= q50 && q50 <= q95)) return null;
  if (!text(d["q05"]) || !text(d["q50"]) || !text(d["q95"])) return null;
  return { values: { q05, q50, q95 }, display: { q05: d["q05"], q50: d["q50"], q95: d["q95"] }, dot, dotDisplay };
}

/** The line-up's shared axis (export R28): finite, min < max, one Display string per tick. */
export function checkLineupAxis(a: unknown): LineupAxis | null {
  if (!isObject(a)) return null;
  const { min, max, ticks, ticks_display: td, label_text: label } = a;
  if (!finite(min) || !finite(max) || !(min < max) || !text(label)) return null;
  if (!Array.isArray(ticks) || !Array.isArray(td) || ticks.length !== td.length) return null;
  if (!ticks.every(finite) || !td.every(text)) return null;
  return a as unknown as LineupAxis;
}

/** A certificate's opened test-period point (export R30): its score and Chance median, numbers with Display strings. */
export interface TestPoint {
  sharpe: number;
  sharpeDisplay: string;
  median: number | null;
  medianDisplay: string | null;
}

export function certTestPoint(c: unknown): TestPoint | null {
  if (!isObject(c) || !isObject(c["test"]) || c["test"]["status"] !== "evaluated") return null;
  const t = c["test"];
  if (!finite(t["sharpe_value"]) || !text(t["sharpe_display"])) return null;
  const hasMedian = finite(t["chance_median_value"]) && text(t["chance_median_display"]);
  return {
    sharpe: t["sharpe_value"],
    sharpeDisplay: t["sharpe_display"],
    median: hasMedian ? (t["chance_median_value"] as number) : null,
    medianDisplay: hasMedian ? (t["chance_median_display"] as string) : null,
  };
}

/** The opened test block of a run file, or null (sealed, or without its curves). */
export function openedRunTest(block: unknown): RunTestOpened | null {
  if (!isObject(block) || block["status"] !== "evaluated" || !text(block["start_day"])) return null;
  if (!isObject(block["equity"]) || !Array.isArray(block["equity"]["1"]) || !isObject(block["summary"])) return null;
  return block as unknown as RunTestOpened;
}

/** The opened test block of a Chance file, or null. */
export function openedChanceTest(block: unknown): ChanceTestOpened | null {
  if (!isObject(block) || block["status"] !== "evaluated" || !text(block["rank_text"])) return null;
  const c = block["cloud"];
  if (c !== null && !(isObject(c) && Array.isArray(c["day_index"]) && Array.isArray(c["curves_milli"]) && Array.isArray(c["oracle_milli"]))) return null;
  return block as unknown as ChanceTestOpened;
}
