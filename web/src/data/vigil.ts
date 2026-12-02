/**
 * Act 6, the Vigil (app R29): types, guards and Lookups for web/data/live/.
 *
 * Two states, chosen only by what live/index.json says:
 * - "not_started": written by the export before go-live (schema "astral-autopsy/live-index", status
 *   "not_started"); it names live/detection.json, the pre-live detection limits.
 * - "live": written by the Vigil's live-update (schema "live-index"); it lists every live file by its
 *   sha256. Its index has no status field yet, so a "live-index" document counts as live.
 * Everything here is a Lookup or a Rendering operation (value -> screen position); no number shown
 * as a result is computed in the browser.
 */

export type VigilState = "not_started" | "live" | "invalid";

export interface LiveFileEntry {
  path: string;
  sha256: string;
  size: number;
}

export interface PreliveIndex {
  schema: "astral-autopsy/live-index";
  status: "not_started";
  text: string;
  players_text: string;
  files: LiveFileEntry[];
}

export interface DetectionBar {
  n_star: number;
  n_star_display: string;
  years_active_display: string;
  years_calendar_display: string | null;
  label_text: string;
  text: string;
}

export interface DetectionRule {
  rule_id: string;
  rule_name: string;
  active_share_display: string;
  claim: { annual_display: string; per_day_display: string; source_text: string } | null;
  assets: Record<string, DetectionBar> | null;
  text: string | null;
}

export interface PreliveDetection {
  schema: "astral-autopsy/live-detection";
  status: "not_started";
  sigma: Record<string, { display: string; source_text: string }>;
  formula_text: string;
  few_weeks_text: string;
  few_weeks: Record<string, { n: number; mde_display: string; text: string }>;
  axis: { scale: "log10"; min: number; max: number; ticks: number[]; ticks_display: string[]; label_text: string; markers: { n: number; label_text: string }[] };
  rules: DetectionRule[];
  machine_text: string;
}

export interface LiveIndex {
  schema: "live-index";
  status?: string;
  fixture?: boolean;
  goes_live_on: string;
  live_start: string;
  assets: Record<string, { entries: number; chain_tip: string | null; last_candle_day: string | null; last_final_day: string | null; ledger: LiveFileEntry }>;
  files: LiveFileEntry[];
}

export interface LivePlayer {
  id: string;
  kind: string;
  twin_of: string | null;
  equity: Record<string, number[]>;
  liquidation: Record<string, { text?: string } | null>;
  latest: Record<string, { display: string } | null>;
  held: string[];
}

export interface LiveAsset {
  schema: "live-asset";
  fixture?: boolean;
  asset: string;
  days: string[];
  provisional: boolean[];
  last_candle_day: string | null;
  last_final_day: string | null;
  players: LivePlayer[];
}

export interface TomorrowPlayer {
  id: string;
  status: "decided" | "pending" | "ended";
  position?: string;
  text?: string;
  waits_for?: string;
}

export interface TomorrowSky {
  day_utc?: string;
  sign: Record<string, number>;
  deg10: Record<string, number>;
  retro: Record<string, number>;
  moon_phase_deg: number;
  moon_phase_name: number;
}

export interface LiveTomorrow {
  schema: "live-tomorrow";
  fixture?: boolean;
  assets: Record<string, { decision_day_utc: string; fill: string; sky: TomorrowSky | null; players: TomorrowPlayer[] }>;
}

export interface LiveDetection {
  schema: "live-detection";
  fixture?: boolean;
  assets: Record<string, { players: { id: string; days: string[]; n: number[]; mde_pct: (number | null)[]; current: { display: string; text: string } }[] }>;
}

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const isStr = (v: unknown): v is string => typeof v === "string" && v.length > 0;
const HEX64 = /^[0-9a-f]{64}$/;

export function isFileEntry(v: unknown): v is LiveFileEntry {
  return isObj(v) && isStr(v["path"]) && !/(^|\/)\.\.(\/|$)|^\/|:/.test(v["path"]) && isStr(v["sha256"]) && HEX64.test(v["sha256"]) && typeof v["size"] === "number";
}

/** Which state the act is in; anything unexpected is "invalid" and shows the not-begun copy without numbers. */
export function vigilState(index: unknown): VigilState {
  if (!isObj(index) || !Array.isArray(index["files"]) || !index["files"].every(isFileEntry)) return "invalid";
  if (index["schema"] === "astral-autopsy/live-index" && index["status"] === "not_started" && isStr(index["text"])) return "not_started";
  if (index["schema"] === "live-index" && (index["status"] === undefined || index["status"] === "live") && isObj(index["assets"])) return "live";
  return "invalid";
}

/** URL of a live file, keyed by its content hash (vigil Req 16.8). */
export function liveUrl(base: string, entry: LiveFileEntry): string {
  return `${base}${entry.path}?v=${entry.sha256.slice(0, 12)}`;
}

export function fileEntry(index: { files: LiveFileEntry[] }, path: string): LiveFileEntry | null {
  return index.files.find((f) => f.path === path) ?? null;
}

export function checkPreliveDetection(v: unknown): PreliveDetection | null {
  if (!isObj(v) || v["schema"] !== "astral-autopsy/live-detection" || v["status"] !== "not_started") return null;
  const ax = v["axis"];
  if (!isObj(ax) || ax["scale"] !== "log10" || typeof ax["min"] !== "number" || typeof ax["max"] !== "number" || !(ax["min"] > 0 && ax["max"] > ax["min"])) return null;
  if (!Array.isArray(ax["ticks"]) || !Array.isArray(ax["ticks_display"]) || ax["ticks"].length !== ax["ticks_display"].length) return null;
  if (!Array.isArray(v["rules"]) || !isStr(v["few_weeks_text"]) || !isStr(v["formula_text"])) return null;
  return v as unknown as PreliveDetection;
}

export function checkLiveAsset(v: unknown): LiveAsset | null {
  if (!isObj(v) || v["schema"] !== "live-asset" || !Array.isArray(v["days"]) || !Array.isArray(v["provisional"]) || !Array.isArray(v["players"])) return null;
  const n = v["days"].length;
  if (v["provisional"].length !== n) return null;
  for (const p of v["players"] as unknown[]) {
    if (!isObj(p) || !isStr(p["id"]) || !isObj(p["equity"])) return null;
    for (const eq of Object.values(p["equity"])) if (!Array.isArray(eq) || eq.length !== n || !eq.every((x) => typeof x === "number" && Number.isFinite(x) && x >= 0)) return null;
  }
  return v as unknown as LiveAsset;
}

export function checkTomorrow(v: unknown): LiveTomorrow | null {
  return isObj(v) && v["schema"] === "live-tomorrow" && isObj(v["assets"]) ? (v as unknown as LiveTomorrow) : null;
}

export function checkLiveDetection(v: unknown): LiveDetection | null {
  return isObj(v) && v["schema"] === "live-detection" && isObj(v["assets"]) ? (v as unknown as LiveDetection) : null;
}

/** x position (0..1) of `n` days on the exported log axis: a Rendering operation, clamped. */
export function logX(axis: { min: number; max: number }, n: number): number {
  const lo = Math.log10(axis.min), hi = Math.log10(axis.max);
  const t = (Math.log10(Math.max(n, axis.min)) - lo) / (hi - lo);
  return Math.min(1, Math.max(0, t));
}

/** Detection bars in file order (rules, then coins): never sorted by value (app Req 1.6). */
export function detectionBars(det: PreliveDetection): { rule: DetectionRule; asset: string; bar: DetectionBar }[] {
  const out: { rule: DetectionRule; asset: string; bar: DetectionBar }[] = [];
  for (const r of det.rules) {
    if (!r.assets) continue;
    for (const [asset, bar] of Object.entries(r.assets)) out.push({ rule: r, asset, bar });
  }
  return out;
}

/**
 * Split a daily series at the first Provisional day: the Final part is drawn solid, the tail dashed.
 * The tail starts at the last Final day so the two lines join. Indices only; no value changes.
 */
export function splitProvisional(provisional: readonly boolean[]): { final: [number, number] | null; tail: [number, number] | null } {
  const n = provisional.length;
  if (n === 0) return { final: null, tail: null };
  const first = provisional.indexOf(true);
  if (first < 0) return { final: [0, n - 1], tail: null };
  const lastFinal = Math.max(0, first - 1);
  return { final: first > 0 ? [0, lastFinal] : null, tail: [lastFinal, n - 1] };
}

/** The accounts shown for one rule, in a fixed order that never depends on results. */
export function chartPlayers(asset: LiveAsset, ruleId: string): LivePlayer[] {
  const want = [`astrologer|${ruleId}`, `chance|${ruleId}`, "machine|machine", "chance|machine", "reference|buy-and-hold"];
  return want.map((id) => asset.players.find((p) => p.id === id)).filter((p): p is LivePlayer => !!p);
}

/** Rule ids of the Astrologer accounts, in file order. */
export function liveRuleIds(asset: LiveAsset): string[] {
  return asset.players.filter((p) => p.kind === "astrologer").map((p) => p.id.slice("astrologer|".length));
}

export const PLAYER_NAMES: Record<string, string> = {
  astrologer: "The Astrologer",
  machine: "The Machine",
  chance: "Chance",
  reference: "Just holding the coin",
};

export function playerName(id: string): string {
  const [kind, rid] = id.split("|");
  if (kind === "reference") return "Just holding the coin (reference)";
  if (kind === "machine") return "The Machine";
  if (kind === "chance") return rid === "machine" ? "Chance, the Machine's twin" : `Chance, twin of ${rid}`;
  return `The Astrologer: ${rid}`;
}

/** True when any loaded live file says it is a fixture. */
export function isFixture(...docs: ({ fixture?: boolean } | null | undefined)[]): boolean {
  return docs.some((d) => d?.fixture === true);
}

/** The words the Vigil's texts must never contain (vigil Req 15.2), matched as whole words. */
export const FORBIDDEN_WORDS = ["winner", "winning", "wins", "leads", "leader", "ahead", "beats", "beating", "outperform", "best", "worst", "alive", ["cause", "of", "death"].join(" ")];

export function forbiddenWordsIn(text: string): string[] {
  return FORBIDDEN_WORDS.filter((w) => new RegExp(`(?<![a-z])${w}(?![a-z])`, "i").test(text));
}
