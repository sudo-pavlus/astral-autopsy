// Writes SYNTHETIC fixture data into web/tests/fixtures/data/ (Req 25.1, 25.2).
//
// - Seeded and deterministic: the same script writes the same bytes (no clock, no network).
// - Every manifest says fixture: true, and every `test` block is exactly {"status": "sealed"}.
// - Nothing here is a result. The sky comes from a toy model of circular, coplanar orbits
//   (plausible motion, retrograde loops, NOT the JPL ephemeris); prices are a seeded random
//   walk; Sharpe values, p-values and texts are placeholders.
// - Serialisation mirrors the export contract: sorted keys, compact separators, trailing newline.
//
// Run: node web/scripts/make-fixtures.mjs
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

const WEB = path.resolve(import.meta.dirname, "..");
const OUT = path.join(WEB, "tests/fixtures/data");
const DAY_MS = 86_400_000;

// ---------------------------------------------------------------- helpers

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const rand = mulberry32(20201231);
function gauss() {
  // Box-Muller on the seeded generator
  const u = Math.max(rand(), 1e-12);
  const v = rand();
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
}
const round = (x, dp) => {
  const f = 10 ** dp;
  const r = Math.round(x * f) / f;
  return Object.is(r, -0) ? 0 : r;
};
const dayNum = (s) => Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10)) / DAY_MS;
const dayStr = (n) => new Date(n * DAY_MS).toISOString().slice(0, 10);
const tsStr = (dayN, frac) => {
  const ms = Math.round((dayN + frac) * DAY_MS / 1000) * 1000;
  return new Date(ms).toISOString().replace(".000Z", "Z");
};
const idTs = (ts) => ts.replace(/[-:]/g, "").replace(".000", "");

/** Python-compatible canonical JSON: sorted keys, (",", ":"), ensure_ascii=False, newline. */
function canonical(v) {
  if (v === null || typeof v === "boolean") return JSON.stringify(v);
  if (typeof v === "number") {
    if (!Number.isFinite(v)) throw new Error("non-finite number in fixture");
    return Number.isInteger(v) && !Object.is(v, -0) ? String(v) : JSON.stringify(Object.is(v, -0) ? 0 : v);
  }
  if (typeof v === "string") return JSON.stringify(v);
  if (Array.isArray(v)) return "[" + v.map(canonical).join(",") + "]";
  const keys = Object.keys(v).filter((k) => v[k] !== undefined).sort();
  return "{" + keys.map((k) => JSON.stringify(k) + ":" + canonical(v[k])).join(",") + "}";
}

const SEALED = { status: "sealed" };
const CLOUD_N = 75;
const BUILD_ID = crypto.createHash("sha256").update("astral-autopsy fixture build, contract 1, seed 20201231").digest("hex");
const written = [];
function write(rel, schema, body) {
  const obj = { schema, schema_version: 1, build_id: BUILD_ID, ...body };
  const text = canonical(obj) + "\n";
  const file = path.join(OUT, rel);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
  const buf = Buffer.from(text, "utf8");
  written.push({ path: rel, schema, schema_version: 1, bytes: buf.length, sha256: crypto.createHash("sha256").update(buf).digest("hex") });
}

// ---------------------------------------------------------------- constants

const DEV = { start_day: "2020-01-01", end_day: "2023-12-31", n_days: 1461 };
const TEST = { start_day: "2024-01-01", end_day: "2026-10-31", n_days: 1035 };
const COVER_START = "2020-01-01";
const COVER_END = "2027-12-31";

const SIGNS = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"];
const BODIES = [
  ["sun", "Sun"], ["moon", "Moon"], ["mercury", "Mercury"], ["venus", "Venus"], ["mars", "Mars"],
  ["jupiter", "Jupiter"], ["saturn", "Saturn"], ["uranus", "Uranus"], ["neptune", "Neptune"], ["pluto", "Pluto"],
];
const PHASE_NAMES = ["new", "waxing crescent", "first quarter", "waxing gibbous", "full", "waning gibbous", "last quarter", "waning crescent"];

// The disclaimer, word for word from product.md (plain text; the HTML adds emphasis only).
const DISCLAIMER = [
  "Entertainment and educational project. Not financial advice.",
  "There is no scientific evidence that astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde effects in equities (usually explained by investor beliefs, not causation). Crypto evidence is weak.",
  "Paper trading only. No exchange accounts, no API keys, no order endpoints. Shorts, leverage and funding are simulated from public historical data.",
];

// ---------------------------------------------------------------- toy sky model

// Circular coplanar orbits: [semi-major axis in AU, period in days]. Phases are seeded,
// so positions are plausible in motion but deliberately not the real sky.
const ORBITS = {
  mercury: [0.387, 87.969], venus: [0.723, 224.701], mars: [1.524, 686.98],
  jupiter: [5.203, 4332.59], saturn: [9.537, 10759.22], uranus: [19.19, 30688.5],
  neptune: [30.07, 60182], pluto: [39.48, 90560],
};
const PHASE0 = Object.fromEntries(Object.keys(ORBITS).map((k) => [k, rand() * 2 * Math.PI]));
const EARTH0 = rand() * 2 * Math.PI;
const MOON0 = rand() * 360;
const T0 = dayNum(COVER_START);

function lonAt(body, t) {
  // t: days since 2020-01-01 00:00 UTC (may be fractional). Degrees in [0, 360).
  const e = EARTH0 + (2 * Math.PI * t) / 365.256;
  const ex = Math.cos(e), ey = Math.sin(e);
  let deg;
  if (body === "sun") deg = (Math.atan2(-ey, -ex) * 180) / Math.PI;
  else if (body === "moon") deg = MOON0 + (360 * t) / 27.3217 + 5.0 * Math.sin((2 * Math.PI * t) / 27.5546);
  else {
    const [a, p] = ORBITS[body];
    const th = PHASE0[body] + (2 * Math.PI * t) / p;
    deg = (Math.atan2(a * Math.sin(th) - ey, a * Math.cos(th) - ex) * 180) / Math.PI;
  }
  return ((deg % 360) + 360) % 360;
}
const wrap180 = (d) => ((((d + 180) % 360) + 360) % 360) - 180;
const elong = (t) => (((lonAt("moon", t) - lonAt("sun", t)) % 360) + 360) % 360;
const lon10 = (body, t) => Math.round(lonAt(body, t) * 10) % 3600; // round the full longitude first
const isRetro = (body, t) => wrap180(lonAt(body, t + 1) - lonAt(body, t)) < 0;

// ---------------------------------------------------------------- sky/<year>.json, sky/index.json

const years = [];
for (let y = 2020; y <= 2027; y++) {
  const start = `${y}-01-01`;
  const n = dayNum(`${y + 1}-01-01`) - dayNum(start);
  const sign = {}, deg10 = {}, retro = {};
  for (const [id] of BODIES) {
    sign[id] = []; deg10[id] = [];
    if (id !== "sun" && id !== "moon") retro[id] = [];
  }
  const phaseDeg = [], phaseName = [];
  for (let i = 0; i < n; i++) {
    const t = dayNum(start) - T0 + i;
    for (const [id] of BODIES) {
      const l = lon10(id, t);
      sign[id].push(Math.floor(l / 300));
      deg10[id].push(l % 300);
      if (retro[id]) retro[id].push(isRetro(id, t) ? 1 : 0);
    }
    const ph = Math.round(elong(t)) % 360;
    phaseDeg.push(ph);
    phaseName.push(Math.floor((ph + 22.5) / 45) % 8);
  }
  const rel = `sky/${y}.json`;
  write(rel, "astral-autopsy/sky-year", {
    year: y, start_day: start, n_days: n, instant_utc: "00:00:00Z",
    sign, deg10, retro, moon_phase_deg: phaseDeg, moon_phase_name: phaseName,
  });
  years.push({ year: y, path: rel });
}
write("sky/index.json", "astral-autopsy/sky-index", {
  bodies: BODIES.map(([id, name]) => ({ id, name, glyph: `body-${id}` })),
  signs: SIGNS.map((name) => ({ id: name.toLowerCase(), name, glyph: `sign-${name.toLowerCase()}` })),
  moon_phase_names: PHASE_NAMES,
  years,
});

// ---------------------------------------------------------------- events/dev.json

const events = [];
function addEvent(kind, subtype, bodies, t, extra = {}) {
  const dayN = Math.floor(t);
  const ts = tsStr(T0 + dayN, t - dayN);
  const id = extra.synthetic
    ? `aspect_window:${subtype}:${bodies.join("+")}:${idTs(ts)}`
    : `${kind}:${subtype}:${bodies.join("+")}:${idTs(ts)}`;
  const l10 = Object.fromEntries(bodies.map((b) => [b, lon10(b, t)]));
  events.push({
    id, synthetic: !!extra.synthetic, ts_utc: ts, day: dayN, kind, subtype, bodies, lon10: l10,
    label_text: extra.label ?? `Fixture event: ${kind.replace(/_/g, " ")}, ${subtype.replace(/_/g, " ")} (synthetic sky).`,
  });
}
// Moon phases: crossings of the elongation targets, refined by bisection on the toy model.
const TARGETS = [[0, "new"], [90, "first_quarter"], [180, "full"], [270, "last_quarter"]];
function crossing(f, target, a, b) {
  const g = (t) => wrap180(f(t) - target);
  for (let k = 0; k < 40; k++) {
    const m = (a + b) / 2;
    if (g(a) * g(m) <= 0) b = m; else a = m;
  }
  return (a + b) / 2;
}
const fullMoons = [];
for (let i = 0; i < DEV.n_days; i++) {
  for (const [deg, sub] of TARGETS) {
    const ga = wrap180(elong(i) - deg), gb = wrap180(elong(i + 1) - deg);
    if (ga < 0 && gb >= 0) {
      const t = crossing(elong, deg, i, i + 1);
      addEvent("moon_phase", sub, ["moon", "sun"], t);
      if (sub === "full") fullMoons.push(t);
    }
  }
  // Mercury stations
  const r0 = isRetro("mercury", i - 1), r1 = isRetro("mercury", i);
  if (!r0 && r1) addEvent("mercury_retrograde", "start", ["mercury"], i + 0.5);
  if (r0 && !r1) addEvent("mercury_retrograde", "end", ["mercury"], i + 0.5);
}
// Lunar eclipses: every sixth full moon, seeded type (the toy model has no latitudes).
const ECL = ["penumbral", "partial", "total"];
fullMoons.forEach((t, k) => {
  if (k % 6 === 2 || k % 6 === 5) addEvent("lunar_eclipse", ECL[Math.floor(rand() * 3)], ["moon", "sun"], t + 0.01);
});
// Aspects of one pair: exact crossings of 0/90/180 of Mars - Saturn.
const ms = (t) => (((lonAt("mars", t) - lonAt("saturn", t)) % 360) + 360) % 360;
for (let i = 0; i < DEV.n_days; i++) {
  for (const [deg, sub] of [[0, "conjunction"], [90, "square"], [180, "opposition"], [270, "square"]]) {
    const ga = wrap180(ms(i) - deg), gb = wrap180(ms(i + 1) - deg);
    if (Math.sign(ga) !== Math.sign(gb) && Math.abs(ga - gb) < 90) addEvent("aspect", sub, ["mars", "saturn"], crossing(ms, deg, i, i + 1));
  }
}
// One synthetic aspect window (no exact crossing inside the window).
addEvent("aspect", "trine", ["jupiter", "saturn"], 400.25, {
  synthetic: true,
  label: "Fixture: Jupiter and Saturn within the trine orb for this window; no exact aspect occurred (synthetic window).",
});
events.sort((a, b) => (a.ts_utc < b.ts_utc ? -1 : a.ts_utc > b.ts_utc ? 1 : a.kind < b.kind ? -1 : 1));
write("events/dev.json", "astral-autopsy/events", { period: "dev", start_day: DEV.start_day, events });

// ---------------------------------------------------------------- market/dev.json

function walk(p0, sd, drift) {
  const out = [p0];
  for (let i = 1; i < DEV.n_days; i++) out.push(out[i - 1] * Math.exp(drift + sd * gauss()));
  return out.map((x) => round(x, 2));
}
// Driftless walks: the fixture's null curves then spread on both sides of 1.0x. (With a strong
// upward drift most cloud values have 4 digits and a 100-curve Chance file exceeds its 100 KB
// budget; see web/DECISIONS.md, "Budget finding".)
const close = { BTCUSDT: walk(7200, 0.036, 0), ETHUSDT: walk(130, 0.047, 0) };
const bah = {};
for (const a of Object.keys(close)) {
  for (const mode of ["spot", "futures"]) {
    bah[`${a}|${mode}`] = {
      sample: "dev", label: "reference_only",
      equity: close[a].map((c) => round(c / close[a][0], 4)),
      sharpe_display: (0.4 + rand()).toFixed(2), total_return_display: `+${Math.round(rand() * 900)}%`,
    };
  }
}
write("market/dev.json", "astral-autopsy/market", {
  period: "dev", start_day: DEV.start_day, n_days: DEV.n_days,
  assets: { BTCUSDT: { close: close.BTCUSDT }, ETHUSDT: { close: close.ETHUSDT } },
  buy_and_hold: bah,
  extent: Object.fromEntries(Object.entries(close).map(([a, c]) => [a, [Math.min(...c), Math.max(...c)]])),
});

// ---------------------------------------------------------------- astrologer/rules.json

const RULES = [
  { id: "fixture-waxing-moon-long", claim: "Synthetic fixture rule: LONG from new moon to full moon, FLAT otherwise.", windows_text: "new moon → full moon: LONG", declared_positions: ["LONG", "FLAT"] },
  { id: "fixture-mercury-retrograde-short", claim: "Synthetic fixture rule: SHORT while Mercury is retrograde, FLAT otherwise.", windows_text: "Mercury retrograde: SHORT", declared_positions: ["SHORT", "FLAT"] },
  { id: "fixture-eclipse-week-long", claim: "Synthetic fixture rule: LONG in the week after a lunar eclipse.", windows_text: "7 days after a lunar eclipse: LONG", declared_positions: ["LONG", "FLAT"] },
];
write("astrologer/rules.json", "astral-autopsy/rules", {
  preregistered_on: "2026-12-01", rules_sha256: crypto.createHash("sha256").update("fixture rules").digest("hex"),
  rules: RULES.map((r) => ({ ...r, source_text: "Fixture: no source, made up for frontend tests.", source_ref: "fixture" })),
});

// ---------------------------------------------------------------- runs

const runLength = (codes) => {
  const out = [];
  for (let i = 0; i < codes.length; i++) {
    const last = out[out.length - 1];
    if (last && last[2] === codes[i]) last[1] += 1; else out.push([i, 1, codes[i]]);
  }
  return out;
};
const ev = (kind, sub) => events.filter((e) => e.kind === kind && e.subtype === sub && !e.synthetic);

// Waxing-moon rule, futures: LONG from each new moon to the next full moon.
{
  const T = DEV.n_days;
  const decisions = new Array(T).fill(0);
  const news = ev("moon_phase", "new"), fulls = ev("moon_phase", "full");
  const windows = [];
  for (const n of news) {
    const f = fulls.find((x) => x.day > n.day);
    if (!f) continue;
    for (let d = n.day; d < f.day && d < T; d++) decisions[d] = 1;
    windows.push([n, f]);
  }
  const held = [0, ...decisions.slice(0, T - 1)]; // next-open shift
  const equity = {}, extent = {}, liquidation = {}, summary = {}, alt = {};
  const LIQ_DAY = 803;
  for (const lev of ["1", "2", "3"]) {
    const L = +lev;
    const e = [1];
    for (let i = 1; i < T; i++) {
      const r = held[i] ? Math.log(close.BTCUSDT[i] / close.BTCUSDT[i - 1]) : 0;
      e.push(Math.max(0, e[i - 1] * (1 + L * r)));
    }
    if (lev === "3") for (let i = LIQ_DAY; i < T; i++) e[i] = 0;
    equity[lev] = e.map((x) => round(x, 4));
    extent[lev] = [Math.min(...equity[lev]), Math.max(...equity[lev])];
    liquidation[lev] = lev === "3"
      ? { day: dayStr(T0 + LIQ_DAY), price_display: close.BTCUSDT[LIQ_DAY].toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }), gapped: false,
          text: "Fixture: the 3x account was liquidated on " + dayStr(T0 + LIQ_DAY) + " (synthetic)." }
      : null;
    summary[lev] = { sharpe_display: (rand() - 0.3).toFixed(2), total_return_display: `${rand() > 0.5 ? "+" : "−"}${Math.round(rand() * 80)}%`,
      max_drawdown_display: `−${Math.round(20 + rand() * 60)}%`, trade_count: windows.length, text: `Fixture summary at ${lev}x (synthetic).` };
    alt[lev] = `Fixture chart text at ${lev}x (synthetic).`;
  }
  const trades = windows.slice(0, 60).map(([n, f], k) => {
    const by = {};
    for (const lev of ["1", "2", "3"]) {
      const exists = !(lev === "3" && n.day + 1 > LIQ_DAY);
      const liqHere = lev === "3" && n.day + 1 <= LIQ_DAY && f.day + 1 > LIQ_DAY;
      const pnl = round((rand() - 0.48) * 0.08 * +lev, 4);
      by[lev] = exists
        ? { exists: true, exit_reason: liqHere ? "liquidation" : "signal", pnl, pnl_display: `${pnl >= 0 ? "+" : "−"}${Math.abs(pnl * 100).toFixed(2)}% of equity`,
            funding_display: `−${(rand() * 0.2).toFixed(2)}%`, costs_display: `−${(0.3 * +lev).toFixed(2)}%` }
        : { exists: false };
    }
    return {
      trade_id: k, position: "LONG",
      entry_decision_day: dayStr(T0 + n.day), entry_day: dayStr(T0 + n.day + 1),
      exit_decision_day: dayStr(T0 + f.day), exit_day: dayStr(T0 + f.day + 1),
      entry_fill_price_display: close.BTCUSDT[n.day + 1].toFixed(2), exit_fill_price_display: close.BTCUSDT[Math.min(f.day + 1, T - 1)].toFixed(2),
      reason_event_id: n.id, exit_reason_event_id: f.id,
      seance_text: "Fixture séance text: the synthetic Moon is new; the fixture spirits counsel buying.",
      by_leverage: by,
    };
  });
  write("runs/astrologer/fixture-waxing-moon-long/BTCUSDT-futures.json", "astral-autopsy/run", {
    oracle: "astrologer", rule_id: "fixture-waxing-moon-long", asset: "BTCUSDT", mode: "futures",
    dev: { period: "dev", sample: "dev", start_day: DEV.start_day, n_days: T,
      rule_positions: runLength(decisions), held: runLength(held), spot_mapped: false, leverages: ["1", "2", "3"],
      equity, extent, liquidation, summary, trades, alt_text: alt, untestable: false, untestable_text: null },
    test: SEALED,
  });

  // ---------------- chance for the same Test (1x, direction)
  const sharpes = Array.from({ length: 1000 }, () => round(gauss() * 0.55, 3));
  const lo = -2, hi = 2, bins = 40;
  const edges = Array.from({ length: bins + 1 }, (_, i) => round(lo + ((hi - lo) * i) / bins, 3));
  const counts = new Array(bins).fill(0);
  for (const s of sharpes) counts[Math.min(bins - 1, Math.max(0, Math.floor(((s - lo) / (hi - lo)) * bins)))] += 1;
  const dayIdx = [];
  for (let i = 0; i < T; i += 7) dayIdx.push(i);
  if (dayIdx[dayIdx.length - 1] !== T - 1) dayIdx.push(T - 1);
  // Shifted-calendar curves on the synthetic prices: the rule's decisions circularly shifted by
  // seeded offsets, held from the next open, 1x, no costs. Synthetic, like everything here.
  const rets = close.BTCUSDT.map((c, i) => (i === 0 ? 0 : c / close.BTCUSDT[i - 1] - 1));
  // 75 curves, not the report spec's 100: with 100 curves x 210 weekly points this file measured
  // about 107 KB raw / 41 KB gz, over its 100 / 35 KB budget (web/DECISIONS.md, "Budget finding").
  const curves = Array.from({ length: CLOUD_N }, () => {
    const k = 1 + Math.floor(rand() * (T - 2));
    const daily = [1];
    for (let i = 1; i < T; i++) {
      const pos = decisions[(i - 1 - k + T) % T];
      daily.push(daily[i - 1] * (1 + pos * rets[i]));
    }
    return dayIdx.map((i) => Math.round(daily[i] * 1000));
  });
  const oracle = dayIdx.map((i) => Math.round(equity["1"][i] * 1000));
  const bhm = dayIdx.map((i) => Math.round(bah["BTCUSDT|futures"].equity[i] * 1000));
  const all = curves.flat().concat(oracle, bhm);
  write("chance/astrologer/fixture-waxing-moon-long/BTCUSDT-futures.json", "astral-autopsy/chance", {
    test_key: "astrologer|fixture-waxing-moon-long|BTCUSDT|futures|1|dev|direction",
    dev: { period: "dev", method: "circular_shift", method_text: "Fixture: the same rule on 1000 shifted calendars (synthetic).",
      n_null: 1000, n_admissible: 1300, untestable: false, untestable_text: null, sharpes,
      histogram: { edges, counts, real_x: 0.31 }, real_sharpe_display: "0.31", median_display: "0.02",
      p_display: "0.2957 (296 in 1001)", rank_text: "Fixture rank text (synthetic).",
      cloud: { sample: "dev", n_curves: CLOUD_N, of: 1000, step_days: 7, day_index: dayIdx, curves_milli: curves,
        oracle_milli: oracle, buy_and_hold_milli: bhm, extent_milli: [Math.min(...all), Math.max(...all)] },
      alt_text: "Fixture chance chart text (synthetic)." },
    test: SEALED,
  });
}

// Mercury-retrograde SHORT rule in spot mode: SHORT becomes FLAT, so the run is always FLAT.
{
  const T = DEV.n_days;
  const decisions = new Array(T).fill(0);
  const starts = ev("mercury_retrograde", "start"), ends = ev("mercury_retrograde", "end");
  for (const s of starts) {
    const e = ends.find((x) => x.day > s.day);
    for (let d = s.day; d < (e ? e.day : T); d++) decisions[d] = -1;
  }
  const flat = new Array(T).fill(0);
  write("runs/astrologer/fixture-mercury-retrograde-short/BTCUSDT-spot.json", "astral-autopsy/run", {
    oracle: "astrologer", rule_id: "fixture-mercury-retrograde-short", asset: "BTCUSDT", mode: "spot",
    dev: { period: "dev", sample: "dev", start_day: DEV.start_day, n_days: T,
      rule_positions: runLength(decisions), held: runLength(flat), spot_mapped: true, leverages: ["1"],
      equity: { "1": flat.map(() => 1) }, extent: { "1": [1, 1] }, liquidation: { "1": null },
      summary: { "1": { sharpe_display: "0.00", total_return_display: "0%", max_drawdown_display: "0%", trade_count: 0,
        text: "Fixture: in spot mode every SHORT window is held FLAT, so this run never trades (synthetic)." } },
      trades: [], alt_text: { "1": "Fixture flat chart text (synthetic)." },
      untestable: true, untestable_text: "Fixture: an always-FLAT run has no variance to test (synthetic)." },
    test: SEALED,
  });
  write("chance/astrologer/fixture-mercury-retrograde-short/BTCUSDT-spot.json", "astral-autopsy/chance", {
    test_key: "astrologer|fixture-mercury-retrograde-short|BTCUSDT|spot|1|dev|direction",
    dev: { period: "dev", method: "circular_shift", method_text: "Fixture: the same rule on shifted calendars (synthetic).",
      n_null: 0, n_admissible: 0, untestable: true,
      untestable_text: "Fixture: this Test is untestable because the run is constant (synthetic).",
      sharpes: [], histogram: null, real_sharpe_display: null, median_display: null, p_display: null, rank_text: null,
      cloud: null, alt_text: "Fixture: no chance chart for an untestable Test (synthetic)." },
    test: SEALED,
  });
}

// ---------------------------------------------------------------- verdicts.json

const key = (oracle, rule, asset, mode) => `${oracle}|${rule}|${asset}|${mode}|1|dev|direction`;
const familyKeys = [
  key("astrologer", "fixture-waxing-moon-long", "BTCUSDT", "futures"),
  key("astrologer", "fixture-mercury-retrograde-short", "BTCUSDT", "futures"),
  key("astrologer", "fixture-eclipse-week-long", "BTCUSDT", "futures"),
  key("machine", "machine", "BTCUSDT", "futures"),
  key("machine", "machine", "ETHUSDT", "futures"),
];
function cert(testKey, extra) {
  const [oracle, rule_id, asset, mode] = testKey.split("|");
  return {
    test_key: testKey, oracle, rule_id, asset, mode, leverage: 1, question: "direction", in_family: true,
    status: "dev_fail", untestable: false, holm_pass: false, alive: null,
    lines: { dev_sharpe: (rand() - 0.2).toFixed(2), chance_median: "0.01", p: "0.4126 (413 in 1001)", p_holm: "1.0000", m: "5",
      detection: "0.61% per day", detection_kind: "permutation" },
    texts: { heading: `Fixture certificate: ${rule_id} on ${asset} (${mode})`, cause_label: "Fixture cause label",
      cause: "Fixture cause text (synthetic).", verdict: "Fixture verdict text (synthetic).",
      detection: "Fixture detection-limit text: 0.61% per day (synthetic).", rank: "Fixture rank text (synthetic)." },
    notes: { k: 412, n_null: 1000, n_admissible: 1300, n_active: 640, method: "circular_shift", warnings: [] },
    test: SEALED,
    ...extra,
  };
}
write("verdicts.json", "astral-autopsy/verdicts", {
  family: { keys: familyKeys, m: 5, alpha_display: "0.05", family_complete: false,
    pending: familyKeys.slice(3), pending_owner: true, text: "Fixture: the family is incomplete; the Machine's members are pending (synthetic)." },
  oracle_summary_text: { astrologer: "Fixture summary for the Astrologer (synthetic).", machine: null },
  certificates: [
    cert(familyKeys[0], {}),
    cert(familyKeys[1], {}),
    cert(familyKeys[2], { status: "untestable", untestable: true, holm_pass: null,
      lines: { dev_sharpe: "—", chance_median: "—", p: "—", p_holm: "—", m: "5", detection: "—", detection_kind: "none" },
      notes: { k: null, n_null: 0, n_admissible: 0, n_active: 0, method: "circular_shift", warnings: ["fixture: no admissible offsets"] } }),
    cert(key("astrologer", "fixture-mercury-retrograde-short", "BTCUSDT", "spot"), { in_family: false, status: "descriptive", holm_pass: null }),
  ],
});

// ---------------------------------------------------------------- manifest.json (last)

written.sort((a, b) => (a.path < b.path ? -1 : 1));
const manifest = {
  schema: "astral-autopsy/manifest", schema_version: 1, build_id: BUILD_ID,
  contract_version: 1, package_version: "0.0.0-fixture", fixture: true,
  inputs: { rules_path: "fixture", rules_sha256: "fixture", config_sha256: "fixture", generator: "web/scripts/make-fixtures.mjs", seed: "20201231" },
  disclaimer: { full: DISCLAIMER, short: "Entertainment only. Not financial advice. Paper trading only." },
  periods: { dev: DEV, test: TEST },
  test_period: SEALED,
  stake: { value: 10000, unit: "USDT", display: "10,000 paper USDT" },
  costs: { commission: 0.001, slippage: 0.0005, display: "0.1% commission + 0.05% slippage per fill" },
  sky: { covered_start_day: COVER_START, covered_end_day: COVER_END, instant_utc: "00:00:00Z",
    frame: "geocentric, tropical ecliptic of date (FIXTURE: toy circular orbits, not the ephemeris)" },
  files: written,
};
fs.writeFileSync(path.join(OUT, "manifest.json"), canonical(manifest) + "\n");
for (const w of written) console.log(`  ${String(w.bytes).padStart(7)}  ${w.path}`);
console.log(`make-fixtures: wrote ${written.length + 1} files to ${path.relative(WEB, OUT)} (fixture: true, all test blocks sealed)`);
