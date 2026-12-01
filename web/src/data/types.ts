/**
 * TypeScript mirror of the Data contract (.kiro/specs/app/design.md, "Data contract").
 * The Python `export` module writes these files; the Site only reads them.
 * Shapes marked provisional follow the design and may change with the `machine` spec.
 */

/** Schema versions this Site can render (Req 2.2, 2.3). Python and TS change together. */
export const SUPPORTED = {
  "astral-autopsy/manifest": [1],
  "astral-autopsy/sky-index": [1],
  "astral-autopsy/sky-year": [1],
  "astral-autopsy/events": [1],
  "astral-autopsy/market": [1],
  "astral-autopsy/rules": [1],
  "astral-autopsy/run": [1],
  "astral-autopsy/chance": [1],
  "astral-autopsy/verdicts": [1],
} as const satisfies Record<string, readonly number[]>;

export type SchemaName = keyof typeof SUPPORTED;

/** A calendar day in UTC, "YYYY-MM-DD". */
export type DayString = string;
/** Position codes: 1 LONG, 0 FLAT, -1 SHORT. */
export type PositionCode = -1 | 0 | 1;
export type LeverageKey = "1" | "2" | "3";
export type Asset = "BTCUSDT" | "ETHUSDT";
export type Mode = "spot" | "futures";
export type Sample = "in_sample" | "walk_forward" | "dev" | "test";

export interface Envelope<S extends SchemaName = SchemaName> {
  schema: S;
  schema_version: number;
  build_id: string;
}

/** Exactly {"status": "sealed"} while the test period is sealed (Req 3.1). */
export interface Sealed {
  status: "sealed";
}
/** Evaluated test blocks carry the same fields as their dev sibling; not rendered in this run. */
export interface EvaluatedBlock {
  status: "evaluated";
  [key: string]: unknown;
}
export type TestBlock = Sealed | EvaluatedBlock;

// ---------- manifest.json ----------

export interface ManifestFile {
  path: string;
  schema: SchemaName;
  schema_version: number;
  bytes: number;
  sha256: string;
}

export interface PeriodSpan {
  start_day: DayString;
  end_day: DayString;
  n_days: number;
}

export interface Manifest extends Envelope<"astral-autopsy/manifest"> {
  contract_version: number;
  package_version: string;
  fixture: boolean;
  inputs: Record<string, string>;
  disclaimer: { full: string[]; short: string };
  periods: { dev: PeriodSpan; test: PeriodSpan };
  test_period: { status: "sealed" | "evaluated" };
  stake: { value: number; unit: string; display: string };
  costs: { commission: number; slippage: number; display: string };
  sky: {
    covered_start_day: DayString;
    covered_end_day: DayString;
    instant_utc: string;
    frame: string;
  };
  files: ManifestFile[];
}

// ---------- sky/index.json ----------

export interface SkyBody {
  id: string;
  name: string;
  glyph: string;
}
export interface SkySign {
  id: string;
  name: string;
  glyph: string;
}
export interface SkyIndex extends Envelope<"astral-autopsy/sky-index"> {
  bodies: SkyBody[];
  signs: SkySign[];
  moon_phase_names: string[];
  years: { year: number; path: string }[];
}

// ---------- sky/<year>.json ----------

export interface SkyYear extends Envelope<"astral-autopsy/sky-year"> {
  year: number;
  start_day: DayString;
  n_days: number;
  instant_utc: string;
  /** body id -> sign index 0..11 per day */
  sign: Record<string, number[]>;
  /** body id -> tenths of a degree within the sign, 0..299 per day */
  deg10: Record<string, number[]>;
  /** body id -> 0/1 per day; Sun and Moon absent */
  retro: Record<string, number[]>;
  moon_phase_deg: number[];
  moon_phase_name: number[];
}

// ---------- events/dev.json ----------

export interface SkyEventEntry {
  id: string;
  synthetic: boolean;
  ts_utc: string;
  /** day index into the period, from start_day */
  day: number;
  kind: string;
  subtype: string;
  bodies: string[];
  /** body id -> longitude in tenths of a degree, 0..3599, at the event instant */
  lon10: Record<string, number>;
  label_text: string;
}
export interface EventsFile extends Envelope<"astral-autopsy/events"> {
  period: "dev";
  start_day: DayString;
  events: SkyEventEntry[];
}

// ---------- market/dev.json ----------

export interface BuyAndHold {
  sample: Sample;
  label: "reference_only";
  equity: number[];
  sharpe_display: string;
  total_return_display: string;
}
export interface MarketFile extends Envelope<"astral-autopsy/market"> {
  period?: "dev";
  start_day: DayString;
  n_days?: number;
  assets: Record<string, { close: number[] }>;
  buy_and_hold: Record<string, BuyAndHold>;
  extent: Record<string, [number, number]>;
}

// ---------- astrologer/rules.json ----------

export interface RuleEntry {
  id: string;
  claim: string;
  source_text: string;
  source_ref: string;
  windows_text: string;
  declared_positions: string[];
}
export interface RulesFile extends Envelope<"astral-autopsy/rules"> {
  preregistered_on: string;
  rules_sha256: string;
  rules: RuleEntry[];
}

// ---------- runs/astrologer/<rule>/<asset>-<mode>.json ----------

/** Run-length triple [start_index, length, code]. */
export type RunLength = [number, number, PositionCode];

export interface Liquidation {
  day: DayString;
  price_display: string;
  gapped: boolean;
  text: string;
}
export interface RunSummary {
  sharpe_display: string;
  total_return_display: string;
  max_drawdown_display: string;
  trade_count: number;
  text: string;
}
export interface TradeAtLeverage {
  exists: boolean;
  exit_reason?: string;
  pnl?: number;
  pnl_display?: string;
  funding_display?: string;
  costs_display?: string;
}
export interface Trade {
  trade_id: number;
  position: "LONG" | "SHORT";
  entry_decision_day: DayString;
  entry_day: DayString;
  exit_decision_day: DayString;
  exit_day: DayString;
  entry_fill_price_display: string;
  exit_fill_price_display: string;
  reason_event_id: string | null;
  exit_reason_event_id: string | null;
  seance_text: string;
  by_leverage: Partial<Record<LeverageKey, TradeAtLeverage>>;
}
export interface RunDev {
  period: "dev";
  sample: Sample;
  start_day: DayString;
  n_days: number;
  rule_positions: RunLength[];
  held: RunLength[];
  spot_mapped: boolean;
  leverages: LeverageKey[];
  equity: Partial<Record<LeverageKey, number[]>>;
  extent: Partial<Record<LeverageKey, [number, number]>>;
  liquidation: Partial<Record<LeverageKey, Liquidation | null>>;
  summary: Partial<Record<LeverageKey, RunSummary>>;
  trades: Trade[];
  alt_text: Partial<Record<LeverageKey, string>>;
  untestable: boolean;
  untestable_text: string | null;
}
export interface RunFile extends Envelope<"astral-autopsy/run"> {
  oracle: "astrologer" | "machine";
  rule_id: string;
  asset: Asset;
  mode: Mode;
  dev: RunDev;
  test: TestBlock;
}

// ---------- chance/astrologer/<rule>/<asset>-<mode>.json ----------

export interface Cloud {
  sample: Sample;
  n_curves: number;
  of: number;
  step_days: number;
  day_index: number[];
  curves_milli: number[][];
  oracle_milli: number[];
  buy_and_hold_milli: number[];
  extent_milli: [number, number];
}
export interface ChanceDev {
  period: "dev";
  method: string;
  method_text: string;
  n_null: number;
  n_admissible: number;
  untestable: boolean;
  untestable_text: string | null;
  sharpes: number[];
  histogram: { edges: number[]; counts: number[]; real_x: number } | null;
  real_sharpe_display: string | null;
  median_display: string | null;
  p_display: string | null;
  rank_text: string | null;
  cloud: Cloud | null;
  alt_text: string;
}
export interface ChanceFile extends Envelope<"astral-autopsy/chance"> {
  test_key: string;
  dev: ChanceDev;
  test: TestBlock;
}

// ---------- verdicts.json ----------

export interface Certificate {
  test_key: string;
  oracle: "astrologer" | "machine";
  rule_id: string;
  asset: Asset;
  mode: Mode;
  leverage: number;
  question: "direction" | "conviction";
  in_family: boolean;
  status: string;
  untestable: boolean;
  holm_pass: boolean | null;
  alive: boolean | null;
  lines: Record<string, string>;
  texts: Record<string, string | null>;
  notes: {
    k: number | null;
    n_null: number | null;
    n_admissible: number | null;
    n_active: number | null;
    method: string | null;
    warnings: string[];
  };
  test: TestBlock;
}
export interface VerdictsFile extends Envelope<"astral-autopsy/verdicts"> {
  family: {
    keys: string[];
    m: number;
    alpha_display: string;
    family_complete: boolean;
    pending: string[];
    pending_owner: boolean;
    text: string;
  };
  oracle_summary_text: Record<string, string | null>;
  certificates: Certificate[];
  conviction_certificates?: Certificate[];
}

export interface SchemaMap {
  "astral-autopsy/manifest": Manifest;
  "astral-autopsy/sky-index": SkyIndex;
  "astral-autopsy/sky-year": SkyYear;
  "astral-autopsy/events": EventsFile;
  "astral-autopsy/market": MarketFile;
  "astral-autopsy/rules": RulesFile;
  "astral-autopsy/run": RunFile;
  "astral-autopsy/chance": ChanceFile;
  "astral-autopsy/verdicts": VerdictsFile;
}
