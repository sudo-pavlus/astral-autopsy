/**
 * The act-5 menu (menu spec, "Data contract additions"): types, guards and the picker's pure
 * model for menu/index.json (astral-autopsy/menu-index) and menu/combos/<id>.json
 * (astral-autopsy/combo). The browser selects nothing and computes nothing: availability, the
 * reasons, the pick and every number come from the files. This module only looks them up.
 */
import { isObject, type Checked, type DataError } from "./guards";
import type { Envelope } from "./types";

export const MENU_INDEX_PATH = "menu/index.json";
export const MENU_DIMENSIONS = ["sky_state", "mapping", "asset", "mode"] as const;
export type MenuDimension = (typeof MENU_DIMENSIONS)[number];

export interface MenuOption {
  id: string;
  label: string;
  group?: string;
  help_text?: string;
}
export interface MenuDimensionSpec {
  id: MenuDimension;
  label: string;
  options: MenuOption[];
}
export interface MenuComboEntry {
  id: string;
  path: string;
  twin_of: string | null;
  untestable: boolean;
}
export interface MenuUnavailable {
  code: string;
  text: string;
  same_as: string | null;
}
export interface MenuMultipleTesting {
  n: number;
  n_display: string;
  expected_display: string;
  observed: number;
  observed_display: string;
  min_p_display: string;
  n_null: number;
  n_null_display: string;
  text: string;
}
export interface MenuPick {
  key: string;
  id: string;
  heading: string;
  p_display: string;
  caveat_text: string;
  before_reveal_text: string;
  /** for a Sun-sign pick, the sentence that says the state is a calendar (season); null otherwise */
  calendar_text?: string | null;
  n_display?: string;
  expected_display?: string;
}
export interface MenuIndex extends Envelope<"astral-autopsy/menu-index"> {
  dimensions: MenuDimensionSpec[];
  groups: { id: string; label?: string }[];
  combos: Record<string, MenuComboEntry>;
  unavailable: Record<string, MenuUnavailable>;
  multiple_testing: MenuMultipleTesting;
  pick?: MenuPick | null;
  status_text?: string;
  preregistered_on?: string;
  menu_sha256?: string;
}

export interface ComboCertificate {
  heading: string;
  status: string;
  verdict: string;
  sharpe_display: string;
  p_display: string;
  beats_display?: string;
  n_null_display?: string;
  n_display?: string;
  in_family: false;
  holm_pass: null;
  alive: null;
  /** the descriptive detection limit (m = 1): headline Display string and its sentence */
  detection_display?: string | null;
  detection_kind?: string | null;
  detection_m_display?: string;
  detection_text?: string | null;
  [key: string]: unknown;
}
export interface ComboCloud {
  n_curves: number;
  of: number;
  step_days: number;
  day_index: number[];
  offsets: number[];
  curves_milli: number[][];
  oracle_milli: number[];
  buy_and_hold_milli: number[] | null;
  extent_milli: [number, number];
}
export interface ComboChance {
  method: string;
  n_null: number;
  n_admissible?: number;
  sharpes: number[];
  median_display: string | null;
  p_display: string | null;
  untestable: boolean;
  untestable_text?: string | null;
  cloud: ComboCloud | null;
}
export interface ComboDev {
  period: "dev";
  start_day: string;
  n_days: number;
  sharpe_display: string;
  spot_mapped: boolean;
  leverages: string[];
  equity: { day_index: number[]; milli: Record<string, number[]> };
  liquidation_days?: Record<string, string | null>;
  chance: ComboChance;
  certificate: ComboCertificate;
  multiple_testing: Omit<MenuMultipleTesting, "n" | "observed" | "n_null" | "n_null_display"> & Partial<MenuMultipleTesting>;
  seance_texts?: string[];
  [key: string]: unknown;
}
/** The menu's own test-period block (menu amendment, Req 14): no p-value, no verdict, by design. */
export interface ComboTestComputed {
  status: "computed";
  sharpe_display: string;
  null_median_display: string | null;
  n_null_display?: string;
  vs_median: "above" | "below" | null;
  text: string;
  untestable?: boolean;
  equity?: { day_index: number[]; milli: Record<string, number[]> };
}
export type ComboTest = { status: "sealed" } | ComboTestComputed;
export interface ComboFile extends Envelope<"astral-autopsy/combo"> {
  key: string;
  id: string;
  rule_id: string;
  labels: { state: string; state_help_text: string; state_calendar_text?: string | null; mapping: string; asset: string; mode: string; combo: string };
  twin_of: string | null;
  dev: ComboDev;
  test: ComboTest;
}

// ---------------------------------------------------------------- guards

const text = (v: unknown): v is string => typeof v === "string" && v.length > 0;
const finite = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

function fail<T>(path: string, message: string): Checked<T> {
  const error: DataError = { kind: "shape", path, message: `${path}: ${message}` };
  return { ok: false, error };
}

export function menuKey(state: string, mapping: string, asset: string, mode: string): string {
  return `${state}|${mapping}|${asset}|${mode}`;
}

/**
 * Deeper checks of menu/index.json than the loader's field list: four dimensions in contract
 * order, every grid key exactly once in `combos` or `unavailable`, every `same_as` pointing to a
 * Combo, every Combo path inside menu/combos/, the multiple-testing texts present, and the pick
 * (when there is one) naming a Combo.
 */
export function checkMenuIndex(path: string, data: unknown): Checked<MenuIndex> {
  if (!isObject(data)) return fail(path, "the file is not a JSON object.");
  const dims = data["dimensions"];
  if (!Array.isArray(dims) || dims.length !== 4) return fail(path, "expected four menu dimensions.");
  for (let i = 0; i < 4; i++) {
    const d = dims[i] as unknown;
    if (!isObject(d) || d["id"] !== MENU_DIMENSIONS[i] || !text(d["label"]) || !Array.isArray(d["options"]) || d["options"].length === 0) {
      return fail(path, `dimension ${i} is not "${MENU_DIMENSIONS[i]}" with a label and options.`);
    }
    const bad = (d["options"] as unknown[]).findIndex((o) => !isObject(o) || !text(o["id"]) || !text(o["label"]));
    if (bad >= 0) return fail(path, `option ${bad} of "${MENU_DIMENSIONS[i]}" has no id or label.`);
  }
  const combos = data["combos"];
  const unavailable = data["unavailable"];
  if (!isObject(combos) || !isObject(unavailable)) return fail(path, "combos or unavailable is missing.");
  const opts = (dims as MenuDimensionSpec[]).map((d) => d.options.map((o) => o.id));
  let grid = 0;
  for (const s of opts[0]!) for (const m of opts[1]!) for (const a of opts[2]!) for (const md of opts[3]!) {
    const k = menuKey(s, m, a, md);
    grid++;
    const inC = k in combos;
    const inU = k in unavailable;
    if (inC === inU) return fail(path, `menu key "${k}" is ${inC ? "both a Combo and unavailable" : "neither a Combo nor unavailable"}.`);
  }
  if (Object.keys(combos).length + Object.keys(unavailable).length !== grid) return fail(path, "combos and unavailable hold keys outside the menu grid.");
  for (const [k, c] of Object.entries(combos)) {
    if (!isObject(c) || !text(c["id"]) || !text(c["path"]) || !String(c["path"]).startsWith("menu/combos/") || typeof c["untestable"] !== "boolean") {
      return fail(path, `Combo "${k}" has no id, path or untestable flag.`);
    }
  }
  for (const [k, u] of Object.entries(unavailable)) {
    if (!isObject(u) || !text(u["code"]) || !text(u["text"])) return fail(path, `unavailable key "${k}" has no code or reason text.`);
    if (u["same_as"] !== null && !(typeof u["same_as"] === "string" && (u["same_as"] in combos || u["same_as"] in unavailable))) {
      return fail(path, `unavailable key "${k}" points to "${String(u["same_as"])}", which is not in the menu grid.`);
    }
  }
  const mt = data["multiple_testing"];
  if (!isObject(mt) || !text(mt["text"]) || !text(mt["n_display"]) || !text(mt["expected_display"]) || !text(mt["observed_display"])) {
    return fail(path, "the multiple-testing caveat (text and Display fields) is missing.");
  }
  const pick = data["pick"];
  if (pick !== undefined && pick !== null) {
    if (!isObject(pick) || !text(pick["key"]) || !text(pick["before_reveal_text"]) || !text(pick["caveat_text"]) || !text(pick["heading"])) {
      return fail(path, "the pick has no key, heading, caveat or before-reveal text.");
    }
    const entry = (combos as Record<string, MenuComboEntry>)[pick["key"] as string];
    if (!entry || entry.id !== pick["id"]) return fail(path, `the pick "${String(pick["key"])}" is not a Combo of this menu.`);
  }
  return { ok: true, value: data as unknown as MenuIndex };
}

/** Deeper checks of one Combo file: its key, the dev block's certificate, Chance and curves, and a known test block. */
export function checkCombo(path: string, data: unknown, expectKey?: string): Checked<ComboFile> {
  if (!isObject(data)) return fail(path, "the file is not a JSON object.");
  if (!text(data["key"]) || (expectKey !== undefined && data["key"] !== expectKey)) return fail(path, `the Combo key is "${String(data["key"])}", expected "${expectKey ?? "a key"}".`);
  const labels = data["labels"];
  if (!isObject(labels) || !text(labels["combo"])) return fail(path, "the Combo has no label.");
  const dev = data["dev"];
  if (!isObject(dev)) return fail(path, "the development block is missing.");
  const cert = dev["certificate"];
  if (!isObject(cert) || !text(cert["verdict"]) || !text(cert["heading"]) || typeof cert["sharpe_display"] !== "string" || typeof cert["p_display"] !== "string") {
    return fail(path, "the certificate has no heading, verdict, Sharpe or p Display.");
  }
  if (cert["in_family"] !== false || cert["alive"] !== null || cert["holm_pass"] !== null) return fail(path, "a menu certificate must be outside the Family, with no Holm result and no verdict.");
  const ch = dev["chance"];
  if (!isObject(ch) || typeof ch["untestable"] !== "boolean" || !Array.isArray(ch["sharpes"])) return fail(path, "the Chance block is missing.");
  const cloud = ch["cloud"];
  if (cloud !== null && cloud !== undefined) {
    if (!isObject(cloud) || !Array.isArray(cloud["day_index"]) || !Array.isArray(cloud["curves_milli"]) || !Array.isArray(cloud["oracle_milli"])) {
      return fail(path, "the Chance cloud is incomplete.");
    }
    const n = (cloud["day_index"] as unknown[]).length;
    const rows = [cloud["oracle_milli"], ...(cloud["curves_milli"] as unknown[])];
    if (!(cloud["day_index"] as unknown[]).every(finite) || rows.some((r) => !Array.isArray(r) || r.length !== n || !r.every(finite))) {
      return fail(path, "a Chance cloud curve does not match its day index.");
    }
  }
  const eq = dev["equity"];
  if (!isObject(eq) || !Array.isArray(eq["day_index"]) || !isObject(eq["milli"]) || !Array.isArray(eq["milli"]["1"])) return fail(path, "the 1x equity curve is missing.");
  const mt = dev["multiple_testing"];
  if (!isObject(mt) || !text(mt["text"])) return fail(path, "the browsing caveat is missing.");
  const t = data["test"];
  if (!isObject(t)) return fail(path, "the test block is missing.");
  if (t["status"] === "computed") {
    if (!text(t["text"]) || typeof t["sharpe_display"] !== "string" || !(t["vs_median"] === "above" || t["vs_median"] === "below" || t["vs_median"] === null)) {
      return fail(path, "the test block has no text, Sharpe or above/below.");
    }
    for (const k of ["p", "p_display", "k", "beats", "verdict", "alive", "sharpes"]) if (k in t) return fail(path, `the test block carries "${k}", which a menu test block must never hold.`);
  } else if (!(t["status"] === "sealed" && Object.keys(t).length === 1)) {
    return fail(path, `unknown test block status "${String(t["status"])}".`);
  }
  return { ok: true, value: data as unknown as ComboFile };
}

// ---------------------------------------------------------------- the picker's model

/** The plain names of the mappings, shown in the picker (the data's own labels follow on the certificate). */
export const MAPPING_PLAIN: Record<string, string> = {
  "long-in": "long while it holds",
  "short-in": "short while it holds",
  "long-in-short-out": "long while it holds, short otherwise",
  "short-in-long-out": "short while it holds, long otherwise",
};

/** Plain names of the menu groups (the index carries ids only). */
export const GROUP_PLAIN: Record<string, string> = {
  moon: "The Moon's phases",
  mercury: "Mercury",
  planets: "The planets turning backward",
  eclipses: "Eclipses",
  aspects: "Planets meeting (aspects)",
  sun_signs: "The Sun's signs",
  moon_signs: "The Moon's signs",
};

export const MARKET_PLAIN: Record<string, string> = {
  spot: "spot (buy only)",
  futures: "futures (long or short)",
};

export interface Selection {
  sky_state: string | null;
  mapping: string;
  asset: string;
  mode: string;
}

export type Lookup =
  | { kind: "none" }
  | { kind: "combo"; key: string; entry: MenuComboEntry }
  | { kind: "unavailable"; key: string; reason: MenuUnavailable; sameAsLabel: string | null }
  | { kind: "missing"; key: string };

export function optionsOf(index: MenuIndex, dim: MenuDimension): MenuOption[] {
  return index.dimensions.find((d) => d.id === dim)?.options ?? [];
}

function labelOf(index: MenuIndex, dim: MenuDimension, id: string): string {
  const o = optionsOf(index, dim).find((x) => x.id === id);
  if (!o) return id;
  if (dim === "mapping") return MAPPING_PLAIN[id] ?? o.label;
  if (dim === "mode") return MARKET_PLAIN[id] ?? o.label;
  return o.label;
}

/** A Combo key in plain words, for the "same rule as" button (labels only, no number). */
export function plainKey(index: MenuIndex, key: string): string {
  const [s, m, a, md] = key.split("|");
  return [labelOf(index, "sky_state", s ?? ""), labelOf(index, "mapping", m ?? ""), labelOf(index, "asset", a ?? ""), labelOf(index, "mode", md ?? "")].join(" · ");
}

export function lookup(index: MenuIndex, sel: Selection): Lookup {
  if (!sel.sky_state) return { kind: "none" };
  const key = menuKey(sel.sky_state, sel.mapping, sel.asset, sel.mode);
  const entry = index.combos[key];
  if (entry) return { kind: "combo", key, entry };
  const reason = index.unavailable[key];
  if (reason) return { kind: "unavailable", key, reason, sameAsLabel: reason.same_as ? plainKey(index, reason.same_as) : null };
  return { kind: "missing", key };
}

export interface PickerChoice {
  id: string;
  label: string;
  checked: boolean;
  /** true when this option, with the other current choices, is not in the menu */
  disabled: boolean;
  /** the data's reason text when disabled (or when the checked choice itself is unavailable) */
  reason: string | null;
  /** the Combo with the same daily positions, when the reason names one */
  sameAs: string | null;
}

/**
 * The radio choices of one dimension (mapping or mode) given the other current choices. An option
 * is disabled when its combination is unavailable; the checked option is never disabled (its
 * reason is shown instead of a certificate), so a visitor is never left on a disabled control.
 */
export function choices(index: MenuIndex, sel: Selection, dim: "mapping" | "mode"): PickerChoice[] {
  return optionsOf(index, dim).map((o) => {
    const trial: Selection = { ...sel, [dim]: o.id };
    const r = lookup(index, trial);
    const checked = sel[dim] === o.id;
    const unavailable = r.kind === "unavailable" ? r.reason : null;
    return {
      id: o.id,
      label: labelOf(index, dim, o.id),
      checked,
      disabled: !checked && (r.kind === "unavailable" || r.kind === "missing"),
      reason: unavailable ? unavailable.text : r.kind === "missing" ? "This combination is not in the menu's data." : null,
      sameAs: unavailable?.same_as ?? null,
    };
  });
}

/** The sky states grouped as the menu file groups them, in file order. */
export function stateGroups(index: MenuIndex): { id: string; label: string; options: MenuOption[] }[] {
  const states = optionsOf(index, "sky_state");
  const order = index.groups.map((g) => g.id);
  for (const s of states) if (s.group && !order.includes(s.group)) order.push(s.group);
  const out = order
    .map((g) => ({ id: g, label: index.groups.find((x) => x.id === g)?.label ?? GROUP_PLAIN[g] ?? g, options: states.filter((s) => s.group === g) }))
    .filter((g) => g.options.length > 0);
  const loose = states.filter((s) => !s.group);
  if (loose.length) out.push({ id: "other", label: "Other", options: loose });
  return out;
}

/** The selection that shows a given Combo key (for the "same rule as" button). */
export function selectionOf(key: string): Selection {
  const [s, m, a, md] = key.split("|");
  return { sky_state: s ?? null, mapping: m ?? "", asset: a ?? "", mode: md ?? "" };
}

export function defaultSelection(index: MenuIndex): Selection {
  const first = (d: MenuDimension): string => optionsOf(index, d)[0]?.id ?? "";
  const modes = optionsOf(index, "mode").map((o) => o.id);
  return { sky_state: null, mapping: first("mapping"), asset: first("asset"), mode: modes.includes("futures") ? "futures" : first("mode") };
}

// ---------------------------------------------------------------- the certificate's lines

export interface ComboView {
  heading: string;
  label: string;
  helpText: string;
  twin: boolean;
  dev: {
    sharpe: string;
    median: string | null;
    p: string;
    verdict: string;
    detection: string | null;
    detectionText: string | null;
    untestable: string | null;
  };
  test:
    | { kind: "sealed" }
    | { kind: "computed"; sharpe: string; median: string | null; side: "above" | "below" | null; text: string };
  caveat: string;
}

/** Every line of a Combo's certificate, taken from its Display and text fields as they are. */
export function comboView(c: ComboFile): ComboView {
  const cert = c.dev.certificate;
  const str = (x: unknown): string | null => (typeof x === "string" ? x : null);
  const t = c.test;
  return {
    heading: cert.heading,
    label: c.labels.combo,
    helpText: c.labels.state_help_text,
    twin: c.twin_of !== null,
    dev: {
      sharpe: cert.sharpe_display,
      median: c.dev.chance.median_display ?? null,
      p: cert.p_display,
      verdict: cert.verdict,
      detection: str(cert.detection_display),
      detectionText: str(cert.detection_text),
      untestable: c.dev.chance.untestable ? (c.dev.chance.untestable_text ?? null) : null,
    },
    test:
      t.status === "computed"
        ? { kind: "computed", sharpe: t.sharpe_display, median: t.null_median_display, side: t.vs_median, text: t.text }
        : { kind: "sealed" },
    caveat: c.dev.multiple_testing.text,
  };
}

/** The scene's fixed browsing caveat sentence, shown next to the menu at all times. */
export const BROWSING_CAVEAT = "A low p-value found by browsing is a reason for a new pre-registered test, not evidence.";
