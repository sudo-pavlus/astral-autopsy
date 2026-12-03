// Writes SYNTHETIC fixture data into web/tests/fixtures/data/ (Req 25.1, 25.2).
//
// - Seeded and deterministic: the same script writes the same bytes (no clock, no network).
//   `npm test` and `npm run build` run it first (pretest / prebuild), so the committed fixtures
//   always match this generator.
// - Every manifest says fixture: true, and every `test` block is exactly {"status": "sealed"}.
// - Nothing here is a result. The sky comes from a toy model of circular, coplanar orbits
//   (plausible motion, retrograde loops, NOT the JPL ephemeris); prices are a seeded random
//   walk; Sharpe values, p-values and texts are placeholders shaped like the export's
//   (.kiro/specs/export/design.md: schema names, availability, methods, caveat_text, ...).
// - Serialisation mirrors the export contract: sorted keys, compact separators, trailing newline.
//
// Coverage (Req 25.2 and the web task): a liquidated 3x futures run, a spot run with spot_mapped
// that never trades, an untestable Chance file, a run with no Chance file, a synthetic aspect
// window as a trade reason, a complete Family with Machine certificates, descriptive spot
// certificates, the Machine's runs and Chance on BTCUSDT (none on ETHUSDT: the missing state) and a
// synthetic machine/act3.json.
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
  return Object.is(r, -0) || r === 0 ? 0 : r;
};
const dayNum = (s) => Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10)) / DAY_MS;
const dayStr = (n) => new Date(n * DAY_MS).toISOString().slice(0, 10);
const tsStr = (dayN, frac) => {
  const ms = Math.round(((dayN + frac) * DAY_MS) / 1000) * 1000;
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

// Display formatters shaped like the export's (design "Display formats"); U+2212 for minus.
const MINUS = "\u2212";
const fmtNum = (x, n) => {
  const r = round(x, n);
  return (r < 0 ? MINUS : "") + Math.abs(r).toFixed(n);
};
const fmtSignedPct = (x, n = 2) => {
  const v = round(x * 100, n);
  return v === 0 ? (0).toFixed(n) + "%" : (v > 0 ? "+" : MINUS) + Math.abs(v).toFixed(n) + "%";
};
const fmtPct = (x) => round(Math.abs(x) * 100, 2).toFixed(2) + "%";
const fmtMultiple = (m) => fmtNum(m, 4) + "×";
const fmtPrice = (x) => x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmtP = (k, n) => ((k + 1) / (n + 1)).toFixed(4) + ` (${k + 1} in ${n + 1})`;
const fmtP4 = (x) => x.toFixed(4);
const fmtDetection = (x) => fmtNum(100 * x, 2) + "% per active day";

const SEALED = { status: "sealed" };
const CLOUD_N = 75;
const N_NULL = 1000;
const BUILD_ID = crypto.createHash("sha256").update("astral-autopsy fixture build, contract 1, seed 20201231, v2").digest("hex");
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

// Start from an empty fixture directory so that no stale file survives a change of this script.
fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(OUT, { recursive: true });

// ---------------------------------------------------------------- constants

const DEV = { start_day: "2020-01-01", end_day: "2023-12-31", n_days: 1461 };
const TEST = { start_day: "2024-01-01", end_day: "2026-10-31", n_days: 1035 };
const COVER_START = "2020-01-01";
const COVER_END = "2027-12-31";
const T = DEV.n_days;

const SIGNS = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"];
const BODIES = [
  ["sun", "Sun"], ["moon", "Moon"], ["mercury", "Mercury"], ["venus", "Venus"], ["mars", "Mars"],
  ["jupiter", "Jupiter"], ["saturn", "Saturn"], ["uranus", "Uranus"], ["neptune", "Neptune"], ["pluto", "Pluto"],
];
const BODY_NAME = Object.fromEntries(BODIES);
const PHASE_NAMES = [
  ["new", "New Moon"], ["waxing_crescent", "Waxing crescent"], ["first_quarter", "First quarter"], ["waxing_gibbous", "Waxing gibbous"],
  ["full", "Full Moon"], ["waning_gibbous", "Waning gibbous"], ["last_quarter", "Last quarter"], ["waning_crescent", "Waning crescent"],
];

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
    phaseName.push(Math.floor((2 * ph + 45) / 90) % 8); // export R19
  }
  const rel = `sky/${y}.json`;
  write(rel, "astral-autopsy/sky-year", {
    year: y, start_day: start, n_days: n, instant_utc: "00:00:00Z",
    sign, deg10, retro, moon_phase_deg: phaseDeg, moon_phase_name: phaseName,
  });
  years.push({ year: y, path: rel, start_day: start, n_days: n });
}
write("sky/index.json", "astral-autopsy/sky-index", {
  bodies: BODIES.map(([id, name]) => ({ id, name, glyph: `body-${id}` })),
  signs: SIGNS.map((name) => ({ id: name.toLowerCase(), name, glyph: `sign-${name.toLowerCase()}` })),
  moon_phase_names: PHASE_NAMES.map(([id, name]) => ({ id, name })),
  years,
});

// ---------------------------------------------------------------- sky/chart.json (a small toy chart)

// Synthetic: a few seeded stars, three made-up stick figures and labels; NOT the d3-celestial catalogue.
// Latitudes of the bodies are toy sine waves (the Moon within ±5.1°, the planets within ±3°) over the
// development period only, as in the export.
{
  const crand = mulberry32(20221231); // its own stream: the rest of the fixtures keep their values
  const lon10Of = (x) => ((Math.round(x * 10) % 3600) + 3600) % 3600;
  const stars = [];
  for (let i = 0; i < 160; i++) {
    const lon = crand() * 360;
    const lat = -40 + 130 * Math.sqrt(crand());
    const mag = round(-1 + 5.5 * crand() ** 0.6, 1);
    const bv = crand() < 0.1 ? null : Math.round(-30 + 200 * crand());
    stars.push([lon10Of(lon), Math.round(Math.min(lat, 89.9) * 10), Math.round(mag * 10), bv]);
  }
  stars.sort((a, b) => a[2] - b[2] || a[0] - b[0] || a[1] - b[1]);
  const fig = (id, name, lon0, lat0) => ({
    id, name,
    segments: [[0, 1, 2, 3].map((k) => [lon10Of(lon0 + 6 * k), Math.round((lat0 + (k % 2 ? 4 : -3)) * 10)])],
  });
  const lines = [fig("Fxa", "Fixture Lantern", 20, 12), fig("Fxb", "Fixture Scalpel", 150, -20), fig("Fxc", "Fixture Crow", 260, 45)];
  const labels = lines.map((l, i) => ({ id: l.id, name: l.name, lon10: l.segments[0][1][0], lat10: l.segments[0][1][1] + 40, rank: i === 2 ? 2 : 1 }));
  const lat10 = {};
  const amp = { moon: 5.1, mercury: 3, venus: 3, mars: 1.8, jupiter: 1.3, saturn: 2.5, uranus: 0.8, neptune: 1.8, pluto: 3 };
  for (const [b, a] of Object.entries(amp)) {
    const ph = crand() * 2 * Math.PI;
    const period = b === "moon" ? 27.2122 : 400 + 300 * crand();
    lat10[b] = Array.from({ length: T }, (_, t) => Math.round(10 * a * Math.sin(ph + (2 * Math.PI * t) / period)));
  }
  write("sky/chart.json", "astral-autopsy/sky-chart", {
    frame: "geocentric apparent ecliptic of date", star_epoch: "2022-01-01T00:00:00Z",
    notes: "FIXTURE: synthetic stars and lines, not the d3-celestial catalogue; toy latitudes.",
    source: { name: "fixture", licence: "fixture", licence_path: "sky/LICENSE-d3-celestial.txt" },
    limits: { mag_max: 4.5, lat_min_deg: -40 },
    stars, lines, labels,
    bodies: { start_day: DEV.start_day, n_days: T, instant_utc: "00:00:00Z", lat10 },
  });
  const text = "FIXTURE: the real build copies the d3-celestial BSD-3-Clause licence here.\n";
  const rel = "sky/LICENSE-d3-celestial.txt";
  fs.writeFileSync(path.join(OUT, rel), text);
  const buf = Buffer.from(text, "utf8");
  written.push({ path: rel, schema: "astral-autopsy/licence-text", schema_version: 1, bytes: buf.length, sha256: crypto.createHash("sha256").update(buf).digest("hex") });
}

// ---------------------------------------------------------------- events/dev.json

const PHASE_LABEL = { new: "New Moon", first_quarter: "First-quarter Moon", full: "Full Moon", last_quarter: "Last-quarter Moon" };
const ECLIPSE_LABEL = { penumbral: "Penumbral lunar eclipse", partial: "Partial lunar eclipse", total: "Total lunar eclipse" };
const events = [];
function addEvent(kind, subtype, bodies, t, extra = {}) {
  const dayN = Math.floor(t);
  const ts = tsStr(T0 + dayN, t - dayN);
  const id = extra.synthetic
    ? `aspect_window:${subtype}:${bodies.join("+")}:${idTs(ts)}`
    : `${kind}:${subtype}:${bodies.join("+")}:${idTs(ts)}`;
  const l10 = Object.fromEntries(bodies.map((b) => [b, lon10(b, t)]));
  let label = extra.label;
  if (!label) {
    if (kind === "moon_phase") label = PHASE_LABEL[subtype];
    else if (kind === "mercury_retrograde") label = subtype === "start" ? "Mercury stations retrograde" : "Mercury stations direct";
    else if (kind === "lunar_eclipse") label = ECLIPSE_LABEL[subtype];
    else label = `${BODY_NAME[bodies[0]]}–${BODY_NAME[bodies[1]]} ${subtype}, exact`;
  }
  const e = { id, synthetic: !!extra.synthetic, ts_utc: ts, day: dayN, kind, subtype, bodies, lon10: l10, label_text: label };
  events.push(e);
  return e;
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
for (let i = 0; i < T; i++) {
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
// Lunar eclipses: two of every six full moons, seeded type (the toy model has no latitudes).
const ECL = ["penumbral", "partial", "total"];
fullMoons.forEach((t, k) => {
  if (k % 6 === 2 || k % 6 === 5) addEvent("lunar_eclipse", ECL[Math.floor(rand() * 3)], ["moon", "sun"], t + 0.01);
});
// Aspects of one pair: exact crossings of 0/90/180 of Mars - Saturn.
const ms = (t) => (((lonAt("mars", t) - lonAt("saturn", t)) % 360) + 360) % 360;
for (let i = 0; i < T; i++) {
  for (const [deg, sub] of [[0, "conjunction"], [90, "square"], [180, "opposition"], [270, "square"]]) {
    const ga = wrap180(ms(i) - deg), gb = wrap180(ms(i + 1) - deg);
    if (Math.sign(ga) !== Math.sign(gb) && Math.abs(ga - gb) < 90) addEvent("aspect", sub, ["mars", "saturn"], crossing(ms, deg, i, i + 1));
  }
}
// One synthetic aspect window (no exact crossing inside the window): the trine rule's reason.
const TRINE_START = 400;
const TRINE_LEN = 34;
const trineWindow = addEvent("aspect", "trine", ["jupiter", "saturn"], TRINE_START + 0.999988, {
  synthetic: true,
  label: "Jupiter–Saturn within 3.0° of a trine; no exact trine occurred in this window",
});
events.sort((a, b) => (a.ts_utc < b.ts_utc ? -1 : a.ts_utc > b.ts_utc ? 1 : a.kind < b.kind ? -1 : 1));
write("events/dev.json", "astral-autopsy/events", { period: "dev", start_day: DEV.start_day, events });

// ---------------------------------------------------------------- market/dev.json

function walk(p0, sd, drift) {
  const out = [p0];
  for (let i = 1; i < T; i++) out.push(out[i - 1] * Math.exp(drift + sd * gauss()));
  return out.map((x) => round(x, 2));
}
// Driftless walks: the fixture's null curves then spread on both sides of 1.0x (keeps the Chance
// files under their budget; web/DECISIONS.md, "Budget finding").
const close = { BTCUSDT: walk(7200, 0.036, 0), ETHUSDT: walk(130, 0.047, 0) };
const ASSET_NAME = { BTCUSDT: "Bitcoin (BTCUSDT)", ETHUSDT: "Ether (ETHUSDT)" };
const posExtent = (vals) => {
  const p = vals.filter((v) => v > 0);
  return [Math.min(...p), Math.max(...p)];
};

const bah = {};
const BAH_LIQ = { BTCUSDT: 900 }; // the fixture's futures buy-and-hold of BTCUSDT is liquidated, like the real one
for (const a of Object.keys(close)) {
  for (const mode of ["spot", "futures"]) {
    const liqAt = mode === "futures" ? BAH_LIQ[a] ?? -1 : -1;
    const drag = mode === "futures" ? 0.00012 : 0; // funding drag on a fixed-units long (synthetic)
    const equity = close[a].map((c, i) => (liqAt >= 0 && i >= liqAt ? 0 : round(Math.max(0, (c / close[a][0]) * (1 - drag * i)), 4)));
    const fundingPaid = mode === "futures" ? fmtPct(drag * (liqAt >= 0 ? liqAt : T)) : null;
    const liq = liqAt >= 0 ? { day: dayStr(T0 + liqAt), text: `The futures buy-and-hold reference was liquidated on ${dayStr(T0 + liqAt)}.` } : null;
    bah[`${a}|${mode}`] = {
      sample: "dev", period: "dev", label: "reference_only", equity, extent: posExtent(equity),
      sharpe_display: fmtNum(0.2 + rand() * 0.6, 2), total_return_display: fmtSignedPct(equity[T - 1] - 1),
      liquidation: liq, funding_paid_display: fundingPaid,
      caveat_text: mode === "futures"
        ? `Reference only, not part of any verdict. This futures buy-and-hold buys a fixed number of units on the first day and never rebalances, so it is 1x only at entry. Holding the long, it paid ${fundingPaid} of the stake in funding${liq ? `, and it was liquidated on ${liq.day}` : ""}. Spot buy-and-hold has no funding.`
        : null,
    };
  }
}
const extentByAsset = Object.fromEntries(Object.entries(close).map(([a, c]) => [a, [Math.min(...c), Math.max(...c)]]));
write("market/dev.json", "astral-autopsy/market", {
  period: "dev", start_day: DEV.start_day, n_days: T,
  assets: Object.fromEntries(Object.entries(close).map(([a, c]) => [a, { close: c, extent: extentByAsset[a] }])),
  buy_and_hold: bah,
  extent: extentByAsset,
});

// ---------------------------------------------------------------- astrologer/rules.json

const RULES = [
  { id: "fixture-waxing-moon-long", claim: "Synthetic fixture rule: the waxing Moon lifts prices, so hold LONG from new Moon to full Moon.",
    windows_text: "LONG from each new Moon until the next full Moon. FLAT otherwise.", declared_positions: ["LONG", "FLAT"] },
  { id: "fixture-mercury-retrograde-short", claim: "Synthetic fixture rule: Mercury retrograde brings confusion, so hold SHORT while it lasts.",
    windows_text: "SHORT from each Mercury station retrograde until the next Mercury station direct. FLAT otherwise.", declared_positions: ["FLAT", "SHORT"] },
  { id: "fixture-jupiter-saturn-trine-long", claim: "Synthetic fixture rule: a Jupiter–Saturn trine is a harmonious sky, so hold LONG while it is in orb.",
    windows_text: "LONG while Jupiter and Saturn are within 3.0° of a trine (120°), checked at each day's close. FLAT otherwise.", declared_positions: ["LONG", "FLAT"] },
];
const RULE_NAME = {
  "fixture-waxing-moon-long": "Waxing Moon long (fixture)",
  "fixture-mercury-retrograde-short": "Mercury retrograde short (fixture)",
  "fixture-jupiter-saturn-trine-long": "Jupiter–Saturn trine long (fixture)",
};
write("astrologer/rules.json", "astral-autopsy/astrologer-rules", {
  preregistered_on: "2026-12-01", rules_sha256: crypto.createHash("sha256").update("fixture rules").digest("hex"),
  rules: RULES.map((r) => ({ ...r, rule_name: RULE_NAME[r.id], source_text: "Fixture: no source, made up for frontend tests. Long link for wrapping tests: https://example.org/a/very/long/path/that/should/wrap/inside/its/card/on/a/narrow/phone/screen", source_ref: "fixture" })),
});

// ---------------------------------------------------------------- rule decisions (synthetic)

const ev = (kind, sub) => events.filter((e) => e.kind === kind && e.subtype === sub && !e.synthetic);
function windows(startEvents, endEvents, code) {
  const d = new Array(T).fill(0);
  const reasons = new Map(); // first decision day of a window -> [start event, end event]
  for (const s of startEvents) {
    const e = endEvents.find((x) => x.day > s.day);
    const from = Math.max(0, s.day);
    const to = e ? Math.min(T, e.day) : T;
    for (let i = from; i < to; i++) d[i] = code;
    reasons.set(from, [s, e ?? null]);
  }
  return { decisions: d, reasons };
}
const DECISIONS = {
  "fixture-waxing-moon-long": windows(ev("moon_phase", "new"), ev("moon_phase", "full"), 1),
  "fixture-mercury-retrograde-short": windows(ev("mercury_retrograde", "start"), ev("mercury_retrograde", "end"), -1),
  "fixture-jupiter-saturn-trine-long": (() => {
    const d = new Array(T).fill(0);
    for (let i = TRINE_START; i < TRINE_START + TRINE_LEN; i++) d[i] = 1;
    return { decisions: d, reasons: new Map([[TRINE_START, [trineWindow, null]]]) };
  })(),
  // The Machine (export R27): FLAT through the warm-up year, then seeded LONG/SHORT blocks of 3..20 days.
  machine: (() => {
    const mrand = mulberry32(20211231); // its own stream: the other fixtures keep their values
    const d = new Array(T).fill(0);
    let i = 366;
    while (i < T) {
      const len = 3 + Math.floor(mrand() * 18);
      const code = mrand() < 0.55 ? 1 : -1;
      for (let j = i; j < Math.min(T, i + len); j++) d[j] = code;
      i += len;
    }
    return { decisions: d, reasons: new Map() };
  })(),
};
RULE_NAME.machine = "The Machine";

const runLength = (codes) => {
  const out = [];
  for (let i = 0; i < codes.length; i++) {
    const last = out[out.length - 1];
    if (last && last[2] === codes[i]) last[1] += 1; else out.push([i, 1, codes[i]]);
  }
  return out;
};
const heldOf = (codes) => [0, ...codes.slice(0, T - 1)]; // next-open shift (export R5)
const COST = 0.0015; // commission + slippage per fill, synthetic

/** Daily equity of held codes at leverage L; `forceLiq` makes the run die on that day (if held). */
function simulate(asset, held, L, forceLiq = -1) {
  const c = close[asset];
  const e = new Array(T).fill(0);
  e[0] = 1;
  let dead = -1;
  for (let i = 1; i < T; i++) {
    if (dead >= 0) continue;
    const r = c[i] / c[i - 1] - 1;
    let v = e[i - 1] * (1 + L * held[i] * r);
    if (held[i] !== held[i - 1]) v -= e[i - 1] * COST * L;
    if ((forceLiq >= 0 && i >= forceLiq && held[i] !== 0) || v <= 0) {
      dead = i;
      v = 0;
    }
    e[i] = v;
  }
  return { equity: e.map((x) => round(Math.max(0, x), 4)), liq: dead };
}

function maxDrawdown(e) {
  let peak = e[0], mdd = 0;
  for (const v of e) {
    peak = Math.max(peak, v);
    if (peak > 0) mdd = Math.max(mdd, 1 - v / peak);
  }
  return mdd;
}

const SEANCE = {
  "moon_phase:new:LONG": "The Moon turns to its new face… the spirits counsel buying.",
  "mercury_retrograde:start:SHORT": "Mercury halts and walks backward across the sky… the spirits counsel selling.",
  "aspect_window:LONG": "Jupiter and Saturn lean toward a trine but never touch… still the spirits counsel buying.",
};

/** One run file, shaped like the export's "Run files" section (synthetic values). */
function buildRun(ruleId, asset, mode, opts = {}) {
  const { decisions, reasons } = DECISIONS[ruleId];
  const codes = mode === "spot" ? decisions.map((x) => (x < 0 ? 0 : x)) : decisions;
  const held = heldOf(codes);
  const levs = mode === "spot" ? ["1"] : ["1", "2", "3"];
  const sims = Object.fromEntries(levs.map((L) => [L, simulate(asset, held, +L, L === "3" ? opts.liq3 ?? -1 : -1)]));
  // canonical trades: maximal runs of equal non-zero held codes
  const segs = runLength(held).filter(([, , c]) => c !== 0);
  const trades = [];
  for (const [s, len, code] of segs) {
    const e = s + len - 1;
    const pos = code > 0 ? "LONG" : "SHORT";
    const [startEv, endEv] = reasons.get(s - 1) ?? [null, null];
    const by = {};
    for (const L of levs) {
      const liq = sims[L].liq;
      if (liq >= 0 && s > liq) { by[L] = { exists: false }; continue; }
      const liqHere = liq >= 0 && liq <= e + 1;
      const exitIdx = liqHere ? liq : Math.min(e + 1, T - 1);
      const eq = sims[L].equity;
      const pnl = eq[s - 1] > 0 ? eq[exitIdx] / eq[s - 1] - 1 : 0;
      by[L] = {
        exists: true,
        exit_reason: liqHere ? "liquidation" : e === T - 1 ? "open_at_end" : "signal",
        pnl: round(pnl, 4), pnl_display: fmtSignedPct(pnl) + " of equity",
        funding_display: mode === "spot" ? null : fmtSignedPct(-0.00008 * len * +L * (code > 0 ? 1 : -0.4)) + " of equity",
        costs_display: fmtSignedPct(-2 * COST * +L) + " of equity",
        ...(liqHere ? { liquidation_day: dayStr(T0 + liq) } : {}),
      };
    }
    const kindKey = startEv ? (startEv.synthetic ? `aspect_window:${pos}` : `${startEv.kind}:${startEv.subtype}:${pos}`) : "";
    const isMachine = ruleId === "machine";
    const machineMonth = dayStr(T0 + s - 1).slice(0, 7);
    trades.push({
      trade_id: trades.length, position: pos,
      entry_decision_day: dayStr(T0 + s - 1), entry_day: dayStr(T0 + s),
      exit_decision_day: e === T - 1 ? null : dayStr(T0 + e), exit_day: e === T - 1 ? null : dayStr(T0 + e + 1),
      entry_fill_price_display: fmtPrice(close[asset][s - 1] * (code > 0 ? 1.0005 : 0.9995)),
      exit_fill_price_display: e === T - 1 ? null : fmtPrice(close[asset][e] * (code > 0 ? 0.9995 : 1.0005)),
      reason_event_id: startEv ? startEv.id : null,
      exit_reason_event_id: endEv && e !== T - 1 ? endEv.id : null,
      ...(isMachine ? { reason_rule: { model_id: `wf-${machineMonth}`, leaf: code > 0 ? 3 : 4 } } : {}),
      seance_text: isMachine
        ? `The Machine reads its own horoscope in the sky… the spirits counsel ${pos === "LONG" ? "buying" : "selling"}.`
        : SEANCE[kindKey] ?? (pos === "LONG" ? "Something stirs in the heavens… the spirits counsel buying." : "Something stirs in the heavens… the spirits counsel selling."),
      by_leverage: by,
    });
  }
  const equity = {}, extent = {}, liquidation = {}, summary = {}, alt = {};
  for (const L of levs) {
    const { equity: eq, liq } = sims[L];
    equity[L] = eq;
    extent[L] = posExtent(eq);
    const tradeCount = trades.filter((t) => t.by_leverage[L].exists).length;
    const liqTrade = liq >= 0 ? trades.find((t) => t.by_leverage[L].liquidation_day === dayStr(T0 + liq)) : null;
    liquidation[L] = liq >= 0
      ? { day: dayStr(T0 + liq), price_display: fmtPrice(close[asset][liq]), gapped: false, position: liqTrade?.position ?? "LONG", trade_id: liqTrade?.trade_id ?? 0,
          text: `Liquidated on ${dayStr(T0 + liq)} at ${L}x: the ${liqTrade?.position ?? "LONG"} position's equity reached zero at ${fmtPrice(close[asset][liq])} USDT within the day's range. Equity stays at zero from that day on.` }
      : null;
    const S = opts.flat ? "0.00" : fmtNum((opts.sharpe ?? 0.3) - 0.05 * (+L - 1), 2);
    const final = fmtMultiple(eq[T - 1]);
    const tr = fmtSignedPct(eq[T - 1] - 1);
    const mdd = fmtPct(maxDrawdown(eq));
    summary[L] = {
      sharpe_display: S, total_return_display: tr, max_drawdown_display: mdd, final_equity_display: final, trade_count: tradeCount,
      text: `At ${L}x the account ends at ${final} (total return ${tr}), with a Sharpe of ${S}, a worst drawdown of ${mdd} and ${tradeCount} trades.`
        + (liq >= 0 ? ` It was liquidated on ${dayStr(T0 + liq)}.` : "")
        + (+L > 1 ? " Leverage changes risk and can trigger liquidation; verdicts use 1x." : ""),
    };
    alt[L] = `Equity of ${ruleId} on ${ASSET_NAME[asset]} (${mode}, ${L}x), 2020–2023, log scale: starts at 1.0000× and ends at ${final}; lowest ${fmtMultiple(extent[L][0])}, highest ${fmtMultiple(extent[L][1])}.`
      + (liquidation[L] ? " " + liquidation[L].text : "");
  }
  const spotMapped = mode === "spot" && decisions.some((x) => x < 0);
  const untestable = held.every((x) => x === held[0]);
  const isMachine = ruleId === "machine";
  const run = {
    oracle: isMachine ? "machine" : "astrologer", rule_id: ruleId, rule_name: RULE_NAME[ruleId], asset, mode,
    dev: {
      period: "dev", sample: isMachine ? "walk_forward" : "dev", start_day: DEV.start_day, n_days: T,
      rule_positions: runLength(decisions), held: runLength(held), spot_mapped: spotMapped, leverages: levs,
      equity, extent, liquidation, summary, trades, alt_text: alt,
      untestable, untestable_text: untestable ? "Untestable: the rule held the same position on every day in this mode, so shifting its calendar changes nothing and Chance cannot be measured." : null,
    },
    test: SEALED,
  };
  write(isMachine ? `runs/machine/${asset}-${mode}.json` : `runs/astrologer/${ruleId}/${asset}-${mode}.json`, "astral-autopsy/run", run);
  return { run, codes, held, untestable };
}

// ---------------------------------------------------------------- chance files (synthetic null)

const median = (xs) => {
  const s = [...xs].sort((a, b) => a - b);
  return s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2;
};

function histogram(values, real, bins = 40) {
  const V = [...values, real];
  const lo = Math.floor(Math.min(...V) * 100) / 100;
  const hi = Math.ceil(Math.max(...V) * 100) / 100;
  const step = Math.max(0.001, Math.ceil(((hi - lo) / bins) * 1000) / 1000);
  const edges = Array.from({ length: bins + 1 }, (_, i) => round(lo + i * step, 3));
  const counts = new Array(bins).fill(0);
  for (const s of values) counts[Math.min(bins - 1, Math.floor((s - lo) / step + 1e-9))] += 1;
  return { edges, counts, real_x: round(real, 3) };
}

function buildChance(ruleId, asset, mode, built, realSharpe) {
  const testKey = `astrologer|${ruleId}|${asset}|${mode}|1|dev|direction`;
  const futures = mode === "futures";
  const methodText = `Chance is the same rule on ${N_NULL} shifted calendars: its daily positions are moved by a random number of days (at least 30, wrapping around the period), skipping shifts that stay too similar to the original, and run through the same prices and costs.`
    + (futures ? " Futures are simulated on spot candles with the perpetual's historical funding." : "");
  if (built.untestable) {
    write(`chance/astrologer/${ruleId}/${asset}-${mode}.json`, "astral-autopsy/chance", {
      test_key: testKey, rule_name: RULE_NAME[ruleId],
      dev: { period: "dev", method: "circular_shift", method_text: methodText, n_null: 0, n_admissible: 0, untestable: true,
        untestable_text: "Untestable: the rule held the same position on every day in this mode, so shifting its calendar changes nothing and Chance cannot be measured.",
        sharpes: [], histogram: null, real_sharpe_display: null, median_display: null, p_display: null, rank_text: null, cloud: null,
        alt_text: `No Chance comparison for ${ruleId} on ${ASSET_NAME[asset]} (${mode}, 1x): the rule never changes position.` },
      test: SEALED,
    });
    return null;
  }
  const sharpes = Array.from({ length: N_NULL }, () => round(gauss() * 0.55, 3));
  const real = round(realSharpe, 3);
  const k = sharpes.filter((s) => s >= real).length;
  const beats = sharpes.filter((s) => s < real).length;
  const med = median(sharpes);
  const dayIdx = [];
  for (let i = 0; i < T; i += 7) dayIdx.push(i);
  if (dayIdx[dayIdx.length - 1] !== T - 1) dayIdx.push(T - 1);
  const offsets = Array.from({ length: CLOUD_N }, () => 30 + Math.floor(rand() * (T - 60)));
  const curves = offsets.map((off) => {
    const shifted = built.codes.map((_, i) => built.codes[(i - off + T) % T]);
    const { equity } = simulate(asset, heldOf(shifted), 1);
    return dayIdx.map((i) => Math.round(equity[i] * 1000));
  });
  const oracle = dayIdx.map((i) => Math.round(built.run.dev.equity["1"][i] * 1000));
  const bhm = dayIdx.map((i) => Math.round(bah[`${asset}|${mode}`].equity[i] * 1000));
  const all = curves.flat().concat(oracle, bhm).filter((v) => v > 0);
  const S = fmtNum(real, 2);
  write(`chance/astrologer/${ruleId}/${asset}-${mode}.json`, "astral-autopsy/chance", {
    test_key: testKey, rule_name: RULE_NAME[ruleId],
    dev: {
      period: "dev", method: "circular_shift", method_text: methodText, n_null: N_NULL, n_admissible: 1300, untestable: false, untestable_text: null,
      sharpes, histogram: histogram(sharpes, real), real_sharpe_display: S, median_display: fmtNum(med, 2), p_display: fmtP(k, N_NULL),
      buy_and_hold_liquidation_day: futures ? bah[`${asset}|${mode}`].liquidation?.day ?? null : null,
      rank_text: `Its development Sharpe of ${S} beats ${beats} of ${N_NULL} shifted calendars; Chance's median is ${fmtNum(med, 2)}.`,
      cloud: { sample: "dev", n_curves: CLOUD_N, of: N_NULL, step_days: 7, day_index: dayIdx, curves_milli: curves, oracle_milli: oracle,
        buy_and_hold_milli: bhm, extent_milli: [Math.min(...all), Math.max(...all)], offsets,
        buy_and_hold_caveat_text: futures ? bah[`${asset}|${mode}`].caveat_text : null },
      alt_text: `${CLOUD_N} of ${N_NULL} shifted-calendar equity curves for ${ruleId} on ${ASSET_NAME[asset]} (${mode}, 1x), one point per 7 days, log scale. The rule's own curve ends at ${fmtMultiple(built.run.dev.equity["1"][T - 1])}; its Sharpe beats ${beats} of ${N_NULL}.`,
    },
    test: SEALED,
  });
  return { k, beats, med, real, S, nActive: built.held.filter((x) => x !== 0).length, sharpes };
}

// ---------------------------------------------------------------- runs and chance files

/** The Machine's Chance file (export R27), shaped like the export's: label-rotation null, numerators as offsets. */
function buildMachineChance(asset, mode, built, realSharpe) {
  const mrand = mulberry32(mode === "futures" ? 7101 : 7102);
  const futures = mode === "futures";
  const sharpes = Array.from({ length: N_NULL }, () => round((mrand() + mrand() + mrand() - 1.5) * 0.9, 3));
  const real = round(realSharpe, 3);
  const k = sharpes.filter((s) => s >= real).length;
  const beats = N_NULL - k;
  const med = median(sharpes);
  const dayIdx = [];
  for (let i = 0; i < T; i += 7) dayIdx.push(i);
  if (dayIdx[dayIdx.length - 1] !== T - 1) dayIdx.push(T - 1);
  const offsets = Array.from({ length: CLOUD_N }, () => 82192 + Math.floor(mrand() * (917808 - 82192 + 1)));
  const curves = offsets.map((u) => {
    const off = 30 + (u % (T - 60)); // a stand-in for a retrained Machine: its codes on another calendar
    const shifted = built.codes.map((_, i) => built.codes[(i - off + T) % T]);
    const { equity } = simulate(asset, heldOf(shifted), 1);
    return dayIdx.map((i) => Math.round(equity[i] * 1000));
  });
  const oracle = dayIdx.map((i) => Math.round(built.run.dev.equity["1"][i] * 1000));
  const bhm = dayIdx.map((i) => Math.round(bah[`${asset}|${mode}`].equity[i] * 1000));
  const all = curves.flat().concat(oracle, bhm).filter((v) => v > 0);
  const S = fmtNum(real, 2);
  const nLiq = futures ? 3 : 0;
  write(`chance/machine/${asset}-${mode}.json`, "astral-autopsy/chance", {
    test_key: `machine|machine|${asset}|${mode}|1|dev|direction`, oracle: "machine", rule_name: "The Machine",
    dev: {
      period: "dev", method: "label_shuffle",
      method_text: `Chance for the Machine is the same Machine retrained ${N_NULL} times from scratch, each time with the up-or-down labels of every monthly training window rotated by a random number of days (at least 30, wrapping around the window), so that they no longer line up with the sky. Each fake machine trades the same prices with the same costs.`
        + (futures ? " Futures are simulated on spot candles with the perpetual's historical funding." : "")
        + (nLiq ? ` ${nLiq} of the ${N_NULL} fake machines were liquidated at 1x.` : ""),
      n_null: N_NULL, n_admissible: 835617, n_liquidated: nLiq, beats, untestable: false, untestable_text: null,
      sharpes, histogram: histogram(sharpes, real), real_sharpe_display: S, median_display: fmtNum(med, 2), p_display: fmtP(k, N_NULL),
      buy_and_hold_caveat_text: futures ? bah[`${asset}|${mode}`].caveat_text : null,
      buy_and_hold_funding_paid_display: futures ? bah[`${asset}|${mode}`].funding_paid_display : null,
      buy_and_hold_liquidation_day: futures ? bah[`${asset}|${mode}`].liquidation?.day ?? null : null,
      rank_text: `Its score for steady gains (Sharpe ratio) of ${S} beats ${beats} of ${N_NULL} fake machines (the same training on rotated price moves); the middle fake machine scores ${fmtNum(med, 2)}.`,
      cloud: { sample: "dev", n_curves: CLOUD_N, of: N_NULL, step_days: 7, day_index: dayIdx, curves_milli: curves, oracle_milli: oracle,
        buy_and_hold_milli: bhm, extent_milli: [Math.min(...all), Math.max(...all)], offsets, offsets_kind: "rotation_numerator",
        oracle_final_display: fmtMultiple(built.run.dev.equity["1"][T - 1]) },
      alt_text: `${CLOUD_N} of ${N_NULL} fake-machine equity curves for the Machine on ${ASSET_NAME[asset]} (${mode}, 1x), one point per 7 days, log scale. The Machine's own curve ends at ${fmtMultiple(built.run.dev.equity["1"][T - 1])}; its Sharpe beats ${beats} of ${N_NULL}.`,
    },
    test: SEALED,
  });
  return { k, beats, med, real, S, nActive: built.held.filter((x) => x !== 0).length, sharpes };
}

const LIQ3 = 803;
const waxF = buildRun("fixture-waxing-moon-long", "BTCUSDT", "futures", { liq3: LIQ3, sharpe: 0.31 });
const waxS = buildRun("fixture-waxing-moon-long", "BTCUSDT", "spot", { sharpe: 0.27 });
const merF = buildRun("fixture-mercury-retrograde-short", "BTCUSDT", "futures", { sharpe: -0.12 });
const merS = buildRun("fixture-mercury-retrograde-short", "BTCUSDT", "spot", { flat: true });
const triF = buildRun("fixture-jupiter-saturn-trine-long", "BTCUSDT", "futures", { sharpe: 0.08 });
// No Chance file for the trine rule: act 4 shows the "missing" state for it.
const cWaxF = buildChance("fixture-waxing-moon-long", "BTCUSDT", "futures", waxF, 0.31);
const cWaxS = buildChance("fixture-waxing-moon-long", "BTCUSDT", "spot", waxS, 0.27);
const cMerF = buildChance("fixture-mercury-retrograde-short", "BTCUSDT", "futures", merF, -0.12);
buildChance("fixture-mercury-retrograde-short", "BTCUSDT", "spot", merS, 0);
void triF;
// The Machine on BTCUSDT only: ETHUSDT has a certificate but no run or Chance file (the missing state).
const macF = buildRun("machine", "BTCUSDT", "futures", { sharpe: -0.21 });
const macS = buildRun("machine", "BTCUSDT", "spot", { sharpe: 0.05 });
const cMacF = buildMachineChance("BTCUSDT", "futures", macF, -0.21);
const cMacS = buildMachineChance("BTCUSDT", "spot", macS, 0.05);

// ---------------------------------------------------------------- verdicts.json

const key = (oracle, rule, asset, mode) => `${oracle}|${rule}|${asset}|${mode}|1|dev|direction`;
const familyKeys = [
  key("astrologer", "fixture-waxing-moon-long", "BTCUSDT", "futures"),
  key("astrologer", "fixture-mercury-retrograde-short", "BTCUSDT", "futures"),
  key("astrologer", "fixture-jupiter-saturn-trine-long", "BTCUSDT", "futures"),
  key("machine", "machine", "BTCUSDT", "futures"),
  key("machine", "machine", "ETHUSDT", "futures"),
];
const M = familyKeys.length;
const N_ASTRO = 3;
const N_PENDING = 0;
const N_MACHINE = 2;
// The ETHUSDT Machine Test has no Chance file in the fixtures; its certificate carries synthetic numbers.
const cMacE = { k: 870, beats: 130, med: -0.02, real: -0.3, S: fmtNum(-0.3, 2), nActive: 1095 };
const holm = [cWaxF.k, cMerF.k, 455, cMacF.k, cMacE.k].map((k) => Math.min(1, ((k + 1) / (N_NULL + 1)) * M));

// export Req 19.3 (fixture version): the lowest null value that would clear m (k + 1) / (n + 1) < 0.05.
function holmBar(sharpes) {
  if (!sharpes || sharpes.length === 0) return null;
  const n = sharpes.length;
  let bar = null;
  for (const v of [...new Set(sharpes)].sort((a, b) => b - a)) {
    const k = sharpes.filter((s) => s >= v).length;
    if ((M * (k + 1)) / (n + 1) < 0.05) bar = v;
    else break;
  }
  return bar;
}

// export R28 (fixture version): the Chance band of an in-family certificate. A synthetic band around
// the fixture's median, so the line-up has the export's shape; q50 is the certificate's own median.
function fixtureBand(c) {
  const v = { q05: round(c.med - 0.62, 3), q50: round(c.med, 3), q95: round(c.med + 0.64, 3) };
  return { values: v, display: { q05: fmtNum(v.q05, 2), q50: fmtNum(v.q50, 2), q95: fmtNum(v.q95, 2) } };
}

function cert(testKey, c, extra) {
  const [oracle, rule_id, asset, mode] = testKey.split("|");
  const inFamily = extra.in_family ?? true;
  const band = inFamily ? fixtureBand(c) : null;
  const status = extra.status ?? "dev_fail";
  const d = 0.0061;
  const p = fmtP(c.k, N_NULL);
  const pHolm = extra.p_holm;
  const bar = inFamily ? (extra.bar !== undefined ? extra.bar : holmBar(c.sharpes)) : null;
  const fakes = oracle === "machine" ? "fake machines" : "shifted calendars";
  const texts = status === "descriptive"
    ? {
        heading: `Autopsy notes: ${RULE_NAME[rule_id]}, ${ASSET_NAME[asset]}, ${mode}, 1x`, cause_label: "Status", cause: "not in the pre-registered family; no verdict",
        verdict: `Not in the pre-registered family, so it receives no verdict. Its one-sided p against Chance, uncorrected, is ${p}.`,
      }
    : {
        heading: `Certificate of death: ${RULE_NAME[rule_id]}, ${ASSET_NAME[asset]}, ${mode}, 1x`, cause_label: "Cause of death", cause: "chance",
        verdict: `Cause of death: chance. From 2020 to 2023 its one-sided p against Chance is ${p}. After the Holm correction across the ${M} pre-registered tests, p = ${fmtP4(pHolm)}, which is not below 0.05. A rule that fails the development stage cannot be alive, whatever the sealed test period shows.`,
      };
  return {
    test_key: testKey, oracle, rule_id, rule_name: RULE_NAME[rule_id], asset, mode, leverage: 1, question: "direction", in_family: inFamily,
    status, untestable: false, holm_pass: inFamily ? false : null, alive: null,
    holm_bar_sharpe: bar === null ? null : round(bar, 3), holm_bar_sharpe_display: bar === null ? null : fmtNum(bar, 2),
    dev_sharpe_value: band ? round(c.real, 3) : null,
    chance_band: band ? band.values : null,
    chance_band_display: band ? band.display : null,
    lines: { dev_sharpe: c.S, chance_median: fmtNum(c.med, 2), p, p_holm: inFamily ? fmtP4(pHolm) : null, m: String(M), detection: fmtDetection(d), detection_kind: "permutation" },
    texts: {
      ...texts,
      detection: `This autopsy cannot see wounds smaller than ${fmtDetection(d)}: with ${c.nActive} active days and this Chance spread, a smaller true edge would on average fall short of the Holm bar for ${M} tests.`,
      rank: `Its development Sharpe of ${c.S} beats ${c.beats} of ${N_NULL} ${fakes}; Chance's median is ${fmtNum(c.med, 2)}.`,
      short: inFamily
        ? `It beat ${c.beats} of ${N_NULL} ${fakes}: p = ${p.split(" ")[0]} before the correction, ${fmtP4(pHolm)} after it.`
        : `It beat ${c.beats} of ${N_NULL} ${fakes}: p = ${p.split(" ")[0]}, uncorrected; no verdict.`,
    },
    notes: { k: c.k, n_null: N_NULL, n_admissible: oracle === "machine" ? 835617 : 1300, n_active: c.nActive, n_liquidated: 0, method: oracle === "machine" ? "label_shuffle" : "circular_shift", warnings: [], detection_fraction: d },
    test: SEALED,
  };
}
// The trine Test has no Chance file in the fixtures; its certificate carries synthetic numbers.
const cTri = { k: 455, beats: 544, med: 0.01, real: 0.08, S: "0.08", nActive: TRINE_LEN };
const flatCert = {
  test_key: key("astrologer", "fixture-mercury-retrograde-short", "BTCUSDT", "spot"), oracle: "astrologer", rule_id: "fixture-mercury-retrograde-short",
  rule_name: RULE_NAME["fixture-mercury-retrograde-short"],
  asset: "BTCUSDT", mode: "spot", leverage: 1, question: "direction", in_family: false, status: "descriptive", untestable: true, holm_pass: null, alive: null,
  holm_bar_sharpe: null, holm_bar_sharpe_display: null,
  lines: { dev_sharpe: "0.00", chance_median: null, p: null, p_holm: null, m: String(M), detection: null, detection_kind: null },
  texts: {
    heading: "Autopsy notes: Mercury retrograde short (fixture), Bitcoin (BTCUSDT), spot, 1x", cause_label: "Status", cause: "untestable in this mode",
    verdict: "Not in the pre-registered family, and untestable: in spot mode this rule never holds a position (its SHORT windows are held FLAT), so there is nothing to compare with Chance.",
    detection: "No detection limit: the rule never held a position in this mode.",
    rank: "No rank: Chance cannot be measured for a rule that never changes position.",
    short: "Its positions never change in this mode, so Chance cannot be measured.",
  },
  notes: { k: null, n_null: 0, n_admissible: 0, n_active: 0, n_liquidated: 0, method: "circular_shift", warnings: ["fixture: the spot run is always FLAT"], detection_fraction: null },
  test: SEALED,
};
const minHolm = Math.min(holm[0], holm[1], holm[2]);
const minMacP = ((Math.min(cMacF.k, cMacE.k) + 1) / (N_NULL + 1)).toFixed(4);
const minMacHolm = Math.min(holm[3], holm[4]);
// smallest raw p among the testable in-family Astrologer certificates (k is the count at or above)
const minRawK = Math.min(cWaxF.k, cMerF.k, cTri.k);
const minRawP = ((minRawK + 1) / (N_NULL + 1)).toFixed(4);

// export Req 19.1, 19.2 (fixture version): the Holm walk in rank order, pending members at p = 1.
function holmSteps() {
  const kOf = { [familyKeys[0]]: cWaxF.k, [familyKeys[1]]: cMerF.k, [familyKeys[2]]: cTri.k, [familyKeys[3]]: cMacF.k, [familyKeys[4]]: cMacE.k };
  const items = familyKeys
    .map((tk) => {
      const pending = !(tk in kOf);
      const p = pending ? 1 : (kOf[tk] + 1) / (N_NULL + 1);
      return { tk, pending, p, pDisplay: pending ? "1.0000" : fmtP(kOf[tk], N_NULL).split(" ")[0] };
    })
    .sort((a, b) => a.p - b.p || (a.tk < b.tk ? -1 : 1));
  let running = 0;
  let stopped = false;
  return items.map((it, i) => {
    const rank = i + 1;
    const divisor = M - rank + 1;
    running = Math.max(running, divisor * it.p);
    const passes = Math.min(1, running) < 0.05;
    const stops = !passes && !stopped;
    stopped = stopped || stops;
    const [oracle, rid, asset] = it.tk.split("|");
    return {
      test_key: it.tk, rank, oracle, rule_name: oracle === "machine" ? "The Machine" : RULE_NAME[rid], asset,
      p: round(it.p, 4), p_display: it.pDisplay, divisor, threshold: round(0.05 / divisor, 6),
      threshold_display: (Math.round((0.05 / divisor) * 1e4 + 1e-9) / 1e4).toFixed(4),
      passes, stops_here: stops, pending: it.pending,
    };
  });
}
write("verdicts.json", "astral-autopsy/verdicts", {
  family: {
    keys: familyKeys, m: M, alpha_display: "0.05", family_complete: true, pending: [], pending_owner: false,
    n_astrologer: N_ASTRO, n_pending: N_PENDING, n_machine: N_MACHINE, holm_steps: holmSteps(),
    text: `${M} pre-registered tests share one Holm correction at 0.05: ${N_ASTRO} Astrologer tests and ${N_MACHINE} Machine tests.`,
  },
  oracle_summary_text: {
    astrologer: `None of the ${N_ASTRO} pre-registered Astrologer tests passes the development stage. Even before the correction for ${M} tests, the smallest p is ${minRawP}; after it, ${fmtP4(minHolm) === "1.0000" ? "every p is" : "the smallest is"} ${fmtP4(minHolm)}.`,
    machine: `Neither Machine test written down before testing clears the bar. The smallest p (the chance a fake machine does as well) is ${minMacP}; with the higher bar for ${M} tests (Holm), the lowest is ${fmtP4(minMacHolm)}. To pass, the corrected p must be under 0.05.`,
  },
  oracle_summary_display: {
    astrologer: { min_p_raw_display: minRawP, min_p_holm_display: fmtP4(minHolm) },
    machine: { min_p_raw_display: minMacP, min_p_holm_display: fmtP4(minMacHolm) },
  },
  lineup_axis: {
    min: -1, max: 1, min_display: fmtNum(-1, 2), max_display: fmtNum(1, 2),
    ticks: [-1, -0.5, 0, 0.5, 1], ticks_display: [-1, -0.5, 0, 0.5, 1].map((t) => fmtNum(t, 2)),
    label_text: "score for steady gains (Sharpe ratio)",
    quantile_method: "fixture: synthetic bands, not quantiles",
  },
  certificates: [
    cert(familyKeys[0], cWaxF, { p_holm: holm[0] }),
    cert(familyKeys[1], cMerF, { p_holm: holm[1] }),
    cert(familyKeys[2], cTri, { p_holm: holm[2], bar: 1.104 }),
    cert(familyKeys[3], cMacF, { p_holm: holm[3] }),
    cert(familyKeys[4], cMacE, { p_holm: holm[4], bar: 1.152 }),
    cert(key("astrologer", "fixture-waxing-moon-long", "BTCUSDT", "spot"), cWaxS, { in_family: false, status: "descriptive" }),
    flatCert,
    cert(key("machine", "machine", "BTCUSDT", "spot"), cMacS, { in_family: false, status: "descriptive" }),
  ],
});

// ---------------------------------------------------------------- machine/act3.json (synthetic, BTCUSDT only)

{
  const arand = mulberry32(20231231);
  const cellsOf = (bump) => {
    const out = [];
    const bodies = ["sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn"];
    for (const b of bodies) for (const s of SIGNS) out.push(`${b}:${s.toLowerCase()}`);
    for (const [p] of PHASE_NAMES) out.push(`moon_phase:${p}`);
    return out.map((cell, i) => {
      const n = Math.floor(arand() * 160);
      if (n < 20) return { cell, n, mean_display: n === 0 ? null : fmtSignedPct((arand() - 0.5) * 0.01), label: "silent", strong: false };
      const mean = (arand() - 0.5) * 0.01 + (i < bump ? 0.01 : 0);
      const t = (mean / 0.03) * Math.sqrt(n);
      return { cell, n, mean_display: fmtSignedPct(mean), label: mean > 0 ? "benefic" : "malefic", strong: Math.abs(t) >= 2, t };
    });
  };
  const bookOf = (num, bump) => {
    const cells = cellsOf(bump);
    const strong = cells.filter((c) => c.strong).sort((a, b) => Math.abs(b.t) - Math.abs(a.t)).slice(0, 7);
    return {
      book_number: num, n_strong: cells.filter((c) => c.strong).length, t_threshold_display: "2",
      cells: cells.map(({ t, ...c }) => c),
      doctrine: strong.map((c) => ({ cell: c.cell, n: c.n, mean_display: c.mean_display, t_display: fmtNum(c.t, 2),
        sentence_text: `When the fixture's cell ${c.cell} holds, Bitcoin ${c.label === "benefic" ? "rises" : "bleeds"}: on those ${c.n} days it moved ${c.mean_display} a day on average (t = ${fmtNum(c.t, 2)}).` })),
      doctrine_empty_text: strong.length ? null : "No cell reaches |t| of at least 2: this Book declares no doctrine.",
    };
  };
  const ins = waxF.run.dev.equity["1"].map((v, i) => round(v * (1 + i / 4000), 4));
  const months = [];
  for (let y = 2021; y <= 2023; y++) for (let m = 1; m <= 12; m++) months.push(`${y}-${String(m).padStart(2, "0")}`);
  const rule = (txt, pos, s, fired, up, train) => ({
    leaf: 3 + fired % 5, position: pos, strength: s, strength_max: 3, n_fired: fired, n_dev_days: T, n_training_days: train,
    n_up: up, n_not_up: train - up, sun_sign: false, conditions_display: ["251.4°", "288.6°"],
    rule_text: `When ${txt}, the Machine ${pos === "LONG" ? "bets on a rise (LONG)" : "bets on a fall (SHORT)"}, with strength ${s} of 3. It held on ${fired} of the ${T} development days; of its ${train} training days, ${up} went up.`,
  });
  write("machine/act3.json", "astral-autopsy/machine-act3", {
    label_text: "FIXTURE: synthetic act-3 data, not results. In-sample and descriptive unless a line says it was tested.",
    search_text: "Any search through enough combinations of sky and price finds an astrology. The Chance Books and the 2022–2023 check show whether this one is more than that.",
    check_display: "2022–2023",
    model_text: "The Machine is a decision tree three levels deep that sees only the sky: 20 sky features at each day's close. It is retrained once a month from 2021-01 on every label known by then, and it stays FLAT through its warm-up year 2020.",
    n_features: 20, first_month_display: "2021-01",
    moon_angle_text: "The Moon's angle from the Sun (its elongation) is 0° at new Moon, 90° at first quarter, 180° at full Moon and 270° at last quarter: from 0° to 180° the Moon waxes, from 180° to 360° it wanes.",
    moon_angle_display: ["0°", "90°", "180°", "270°", "360°"],
    sun_sign_text: "A rule on the Sun's sign is a rule on the calendar: the Sun enters each sign on nearly the same date every year, so it names a season, not an astrological effect.",
    probability_text: "A rule's strength comes from the class-balanced share of up days among its training days, not from a calibrated probability: strength 1 below 55%, 2 from 55% to 60%, 3 from 60%.",
    probability_display: ["1", "2", "3", "55%", "60%"],
    books_text: "Each coin has three Books, in a fixed order: one written on the real prices and two written the same way on prices shifted against the sky. Which one is real is stored apart and shown only on request.",
    assets: {
      BTCUSDT: {
        asset_name: ASSET_NAME.BTCUSDT,
        horoscope: {
          model_id: "final-dev", n_rows: T - 2, n_rules: 2,
          intro_text: `The tree fitted on all ${T - 2} development days with a known label writes 2 rules. They are in-sample, descriptive and untested.`,
          rules: [
            rule("the Moon wanes, 251.4° to 288.6° from the Sun (waning gibbous to waning crescent)", "LONG", 3, 154, 94, 154),
            rule("the Moon is anywhere except 251.4° to 288.6° from the Sun (it waxes, or it wanes outside that stretch)", "SHORT", 1, 1307, 640, 1305),
          ],
        },
        in_sample: {
          sample: "in_sample", label: "in_sample", mode: "futures", leverage: "1", start_day: DEV.start_day, n_days: T,
          equity: ins, extent: posExtent(ins), extent_display: posExtent(ins).map(fmtMultiple),
          final_equity_display: fmtMultiple(ins[T - 1]), total_return_display: fmtSignedPct(ins[T - 1] - 1), sharpe_display: "0.61",
          walk_forward_sharpe_display: fmtNum(-0.21, 2),
          caption_text: "In-sample: fitted and scored on the same days. It is not a test and never feeds a verdict.",
          note_text: `Fitted on every development day with a known label and scored on those same days, the final tree ends at ${fmtMultiple(ins[T - 1])} with a Sharpe of 0.61. Walk-forward, the Machine scores ${fmtNum(-0.21, 2)} (futures, 1x).`,
        },
        walk_forward: {
          n_models: 36, first_month_display: "2021-01", last_month_display: "2023-12", min_rules: 4, max_rules: 7,
          months: months.map((m, i) => ({ month_display: m, n_rules: 4 + (i % 4), n_long: 2, n_short: 2 + (i % 4), bodies: i % 3 ? ["moon"] : ["sun", "moon"], eclipse: i % 2 === 0 })),
          body_counts: [{ body: "sun", n_months: 12 }, { body: "moon", n_months: 36 }], n_eclipse_months: 18, counts_display: ["12", "36"],
          summary_text: "From 2021-01 to 2023-12 the Machine rewrote its horoscope 36 times, once a month, each time on every label known by then. Each version had 4 to 7 rules.",
          bodies_text: "How many of the 36 versions name each part of the sky: the Sun in 12, the Moon in 36, the lunar eclipse calendar in 18.",
          timeline: { n_models: 36, n_events: 2, timeline_text: "Over the 36 monthly versions the doctrine changed 2 times.", events: [
            { month_display: "2021-03", body: "moon", from: "benefic", to: "malefic", kind: "direction_change", event_text: "The Moon went from benefic to malefic in 2021-03." },
            { month_display: "2022-06", body: "sun", from: "absent", to: "malefic", kind: "appears", event_text: "The Sun entered the Machine's rules in 2022-06, as malefic." },
          ] },
        },
        book: {
          books: [bookOf(1, 0), bookOf(2, 4), bookOf(3, 0)],
          strong_cells: { real_count: 6, k_plus_one: 410, n_plus_one: 1001, n_chance: 1000, median_display: "5", share_display: "0.41", t_threshold_display: "2",
            comparison_text: "The real Book has 6 strong cells (|t| of at least 2). Books written the same way on prices shifted against the sky have a median of 5; 410 in 1001 reach at least as many, a share of 0.41. By this count the real Book is ordinary among Books written on shifted dates." },
        },
        prophecy: {
          family_text: "A separate pre-registered test, one per coin, never part of the twelve-test Holm family.",
          learn_display: "2020–2021", apply_display: "2022–2023", mode: "futures", leverage: "1",
          sharpe_display: "0.12", median_display: fmtNum(-0.05, 2), p_display: fmtP(250, 671), p_value_display: fmtP(250, 671).split(" ")[0],
          k: 250, n_null: 671, n_plus_one: 672, n_planned: 1000, n_admissible: 671, min_shift: 30, max_shift: 700, method: "circular_shift_exhaustive", held: false,
          n_long_days: 600, n_short_days: 50, n_flat_days: 80, n_apply_days: 730, n_benefic_learn: 50, n_labelled_learn: 70,
          n_kept: 37, n_flipped: 30, n_silent_late: 3, n_labelled: 70, shares_display: ["15.0%", "40.0%", "35.0%", "10.0%"], largest_group: "moon",
          prophecy_text: `Learned on 2020–2021 and applied to 2022–2023 (futures, 1x), the Book's votes on Bitcoin score a Sharpe of 0.12; the middle fake prophecy scores ${fmtNum(-0.05, 2)}. The chance that a fake does at least as well is p = ${fmtP(250, 671).split(" ")[0]}.`,
          held_text: "It did not hold: p needed to be below 0.05. So no test-period prophecy is added for Bitcoin; its 2022–2023 result is what Chance also produces.",
          days_text: "It bet on a rise (LONG) on 600 days, on a fall (SHORT) on 50 and stayed out (FLAT) on 80 of the 730 days; 50 of the 70 cells the 2020–2021 Book labelled were benefic.",
          keep_text: "Of the 70 cells that the 2020–2021 Book labelled, 37 kept their label in a Book learned on 2022–2023 alone, 30 flipped and 3 fell silent: they kept it about as often as a coin flip would.",
          drivers_text: "Share of the 2022–2023 votes: the Sun 15.0%, the Moon 40.0%, the fast inner planets (Mercury, Venus, Mars) 35.0%, the slow planets (Jupiter, Saturn) 10.0%. The Moon's cells drive it most. Neither the slow planets nor the Sun drive it.",
          null_text: "Chance here has 671 fake prophecies, not 1000: a series of 730 days admits only 671 circular shifts of 30 to 700 days, and each is used once, so the smallest possible p is 1/672.",
        },
      },
    },
    book_reveal: { BTCUSDT: { real_book_number: 2, chance_offsets_display: ["412", "905"], reveal_text: "Book 2 is the real one. The other two were written the same way on prices shifted against the sky by 412 and 905 days." } },
    test: SEALED,
  });
}

// ---------------------------------------------------------------- act 6: the Vigil (app R29)

// Before go-live (what the real export writes now): live/index.json says not_started and names
// live/detection.json by its hash; the detection numbers below are PLACEHOLDERS shaped like the export's.
{
  const claimRule = (id, name, share, annual, perDay, assets) => ({
    rule_id: id, rule_name: name, active_share: share, active_share_display: `${(share * 100).toFixed(1)}%`,
    claim: { annual, annual_display: `${(annual * 100).toFixed(2)}% a year`, per_day: perDay, per_day_display: `${(perDay * 100).toFixed(4)}% a day`, source_text: "FIXTURE: placeholder source" },
    assets: Object.fromEntries(Object.entries(assets).map(([a, [n, ya, yc]]) => [a, {
      n_star: n, n_star_display: n.toLocaleString("en-US"), years_active: ya, years_active_display: Math.round(ya).toLocaleString("en-US"),
      years_calendar: yc, years_calendar_display: Math.round(yc).toLocaleString("en-US"),
      label_text: `${n.toLocaleString("en-US")} days: about ${Math.round(ya).toLocaleString("en-US")} years in the fixture rule's window` + (yc !== ya ? `, about ${Math.round(yc).toLocaleString("en-US")} calendar years` : ""),
      text: `FIXTURE: the placeholder claim for ${id} would need at least ${n.toLocaleString("en-US")} days in the rule's window.`,
    }])),
    text: null,
  });
  const NO_CLAIM = "No published effect size exists for this rule; the vigil can only report its detection limit.";
  const det = {
    status: "not_started", power_z: 2.8, trading_days_per_year: 252,
    sigma: { BTCUSDT: { value: 0.036, display: "3.60% a day", source_text: "FIXTURE: placeholder spread" }, ETHUSDT: { value: 0.047, display: "4.70% a day", source_text: "FIXTURE: placeholder spread" } },
    formula_text: "FIXTURE: Days needed = (2.8 × the coin's daily spread / the claimed daily edge)², counted in days the rule holds a position.",
    few_weeks_text: "A few weeks of new days prove nothing about an effect as small as the studies claim.",
    few_weeks: {
      BTCUSDT: { n: 28, mde: 0.019, mde_display: "1.90% a day", text: "FIXTURE: after 28 days with an open position, the smallest edge this kind of test could see on Bitcoin is about 1.90% a day." },
      ETHUSDT: { n: 28, mde: 0.0249, mde_display: "2.49% a day", text: "FIXTURE: after 28 days with an open position, the smallest edge this kind of test could see on Ether is about 2.49% a day." },
    },
    axis: { scale: "log10", min: 10, max: 1000000, ticks: [10, 100, 1000, 10000, 100000, 1000000], ticks_display: ["10", "100", "1,000", "10,000", "100,000", "1,000,000"], label_text: "days needed (log scale)",
      markers: [{ n: 28, label_text: "four weeks" }, { n: 365, label_text: "one year" }] },
    rules: [
      claimRule("fixture-waxing-moon-long", RULE_NAME["fixture-waxing-moon-long"], 0.5, 0.05, 0.00019841, { BTCUSDT: [258000, 706.85, 1413.7], ETHUSDT: [440000, 1205.48, 2410.96] }),
      claimRule("fixture-mercury-retrograde-short", RULE_NAME["fixture-mercury-retrograde-short"], 0.2, 0.0333, 0.00013214, { BTCUSDT: [580000, 1589.04, 7945.2], ETHUSDT: [990000, 2712.33, 13561.64] }),
      { rule_id: "fixture-jupiter-saturn-trine-long", rule_name: RULE_NAME["fixture-jupiter-saturn-trine-long"], active_share: 0.0233, active_share_display: "2.3%", claim: null, assets: null, text: NO_CLAIM },
    ],
    machine_text: "The Machine has no published effect size either; the Vigil can only report its detection limit.",
    disclaimer: { full: DISCLAIMER, short: "Entertainment only. Not financial advice. Paper trading only." },
  };
  write("live/detection.json", "astral-autopsy/live-detection", det);
  const detEntry = written.find((w) => w.path === "live/detection.json");
  write("live/index.json", "astral-autopsy/live-index", {
    status: "not_started", text: "The Vigil has not begun. It begins after the sealed years are opened.",
    players_text: "FIXTURE: three players, the Astrologer's rules, the Machine, and Chance with one twin each.",
    files: [{ path: "detection.json", sha256: detEntry.sha256, size: detEntry.bytes }],
    disclaimer: { full: DISCLAIMER, short: "Entertainment only. Not financial advice. Paper trading only." },
  });
}

// Live (only for tests and the dev-server fixture view, ?vigil-fixture): SYNTHETIC files shaped like
// src/astral_autopsy/vigil.py's exports, every one stamped fixture: true. Days are made-up dates after
// 2026-11-01; equity is a seeded walk, not a result. Covers: a Provisional tail, a pending Machine
// decision on one coin, a liquidated 3x account, a Twin with its coin message, and the detection line.
{
  const LIVE_OUT = path.join(WEB, "tests/fixtures/live-on");
  fs.rmSync(LIVE_OUT, { recursive: true, force: true });
  fs.mkdirSync(LIVE_OUT, { recursive: true });
  const lrand = mulberry32(20261205);
  const lg = () => {
    const u = Math.max(lrand(), 1e-12);
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * lrand());
  };
  const G = "2026-12-05";
  const N = 41; // Day G (Day 0) .. G + 40
  const days = Array.from({ length: N }, (_, i) => dayStr(dayNum(G) + i));
  const nFinal = 27; // Days 1..26 Final, 27..40 Provisional (their funding month is not published)
  const provisional = days.map((_, i) => i > 0 && i >= nFinal);
  const STAMP = "FIXTURE DATA — not results";
  const ids = ["astrologer|fixture-waxing-moon-long", "astrologer|fixture-mercury-retrograde-short", "machine|machine",
    "chance|fixture-waxing-moon-long", "chance|fixture-mercury-retrograde-short", "chance|machine", "reference|buy-and-hold"];
  const kindOf = (id) => {
    const [o, r] = id.split("|");
    return { kind: o, twin_of: o === "chance" ? (r === "machine" ? "machine|machine" : `astrologer|${r}`) : null };
  };
  const common = { schema_version: 1, live_build_id: crypto.createHash("sha256").update("fixture live build").digest("hex"), fixture: true, fixture_text: STAMP, disclaimer: DISCLAIMER.join(" ") };
  const files = [];
  const writeLive = (rel, obj) => {
    const text = canonical(obj) + "\n";
    fs.mkdirSync(path.dirname(path.join(LIVE_OUT, rel)), { recursive: true });
    fs.writeFileSync(path.join(LIVE_OUT, rel), text);
    const buf = Buffer.from(text, "utf8");
    return { path: rel, sha256: crypto.createHash("sha256").update(buf).digest("hex"), size: buf.length };
  };
  const assetsIdx = {};
  const det = { ...common, schema: "live-detection", power_z: 2.8, trading_days_per_year: 252,
    sigma: { BTCUSDT: { value: 0.036, source: "fixture" }, ETHUSDT: { value: 0.047, source: "fixture" } }, assets: {}, claims: [] };
  const tom = { ...common, schema: "live-tomorrow", assets: {} };
  for (const a of ["BTCUSDT", "ETHUSDT"]) {
    const players = ids.map((id) => {
      const held = days.map((_, i) => (i === 0 ? "FLAT" : id.includes("mercury") ? (i % 13 < 4 ? (id.startsWith("chance") ? "LONG" : "SHORT") : "FLAT") : (Math.floor(i / 7) % 2 ? "SHORT" : "LONG")));
      if (id === "reference|buy-and-hold") held.fill("LONG", 1);
      const equity = {}, liquidation = {}, latest = {}, trades = {};
      for (const L of ["1", "2", "3"]) {
        const eq = [10000];
        let dead = -1;
        for (let i = 1; i < N; i++) {
          const r = held[i] === "FLAT" ? 0 : (held[i] === "LONG" ? 1 : -1) * +L * 0.03 * lg();
          let v = dead >= 0 ? 0 : eq[i - 1] * (1 + r);
          // one liquidated 3x account on BTCUSDT (the Machine), on Day 18
          if (a === "BTCUSDT" && id === "machine|machine" && L === "3" && i >= 18) { v = 0; if (dead < 0) dead = i; }
          eq.push(round(Math.max(0, v), 4));
        }
        equity[L] = eq;
        liquidation[L] = dead >= 0 ? { day_utc: days[dead], position: held[dead], text: `FIXTURE: liquidated on ${days[dead]} at 3x; the account stays at zero.` } : null;
        latest[L] = { equity: eq[N - 1], display: `${(eq[N - 1] / 10000).toFixed(3)}x` };
        trades[L] = [];
      }
      return { id, ...kindOf(id), equity, liquidation, latest, trades, held };
    });
    const doc = { ...common, schema: "live-asset", asset: a, days, provisional, last_candle_day: days[N - 1], last_final_day: days[nFinal - 1],
      equity_unit: "account equity in USDT-equivalent paper units; starting stake 10000", players };
    files.push(writeLive(`${a}.json`, doc));
    const tip = crypto.createHash("sha256").update(`fixture tip ${a}`).digest("hex");
    assetsIdx[a] = { entries: 400 + (a === "BTCUSDT" ? 1 : 0), chain_tip: tip, last_candle_day: days[N - 1], last_final_day: days[nFinal - 1],
      ledger: { path: `ledger/${a}.jsonl`, sha256: tip, size: 123456 } };
    const finalDays = days.slice(1, nFinal);
    det.assets[a] = { players: ids.filter((id) => id !== "reference|buy-and-hold").map((id) => {
      const n = finalDays.map((_, i) => (id.includes("mercury") ? Math.floor((i + 1) * 0.3) : i + 1));
      const sig = a === "BTCUSDT" ? 0.036 : 0.047;
      const mde = n.map((k) => (k === 0 ? null : round((2.8 * sig * 100) / Math.sqrt(k), 6)));
      const last = mde[mde.length - 1];
      return { id, days: finalDays, n, mde_pct: mde, current: { n: n[n.length - 1], mde_pct: last, display: last == null ? "none yet" : `${last.toFixed(2)}%`,
        text: `FIXTURE: after ${n[n.length - 1]} final days with an open position, this vigil cannot see an edge smaller than ${last == null ? "any" : last.toFixed(2) + "%"} per day for this account. A few weeks of trading cannot show an effect of the size claimed in the literature.` } };
    }) };
    const next = dayStr(dayNum(days[N - 1]) + 1);
    const sky = { day_utc: next, sign: {}, deg10: {}, retro: {}, moon_phase_deg: Math.round(elong(dayNum(next) - T0)) % 360 };
    for (const [id] of BODIES) {
      const l = lon10(id, dayNum(next) - T0);
      sky.sign[id] = Math.floor(l / 300);
      sky.deg10[id] = l % 300;
      if (id !== "sun" && id !== "moon") sky.retro[id] = isRetro(id, dayNum(next) - T0) ? 1 : 0;
    }
    sky.moon_phase_name = Math.floor((2 * sky.moon_phase_deg + 45) / 90) % 8;
    tom.assets[a] = { decision_day_utc: next, decision_instant_utc: `${dayStr(dayNum(next) + 1)}T00:00:00Z`, fill: `open of ${dayStr(dayNum(next) + 1)}`, sky,
      players: ids.filter((id) => id !== "reference|buy-and-hold").map((id) => {
        if (id.includes("machine") && a === "ETHUSDT") return { id, status: "pending", waits_for: `${a}-1d-2027-01-01.zip` };
        if (id === "chance|fixture-mercury-retrograde-short") {
          const message = `fixture-salt|${a}|fixture-mercury-retrograde-short|${next}`;
          const digest = crypto.createHash("sha256").update(message).digest("hex");
          const pos = digest.slice(0, 2) >= "80" ? "LONG" : "SHORT";
          return { id, status: "decided", position: pos, source: "astrologer|fixture-mercury-retrograde-short", coin: { message, digest },
            text: `FIXTURE: for ${next} a window of astrologer|fixture-mercury-retrograde-short opens; the coin decides the twin's side: sha256 of "${message}" is ${digest}, so the twin holds ${pos}.` };
        }
        const pos = id.includes("mercury") ? "SHORT" : id.startsWith("chance") ? "SHORT" : "LONG";
        return { id, status: "decided", position: pos, text: `FIXTURE: for ${next} ${id} holds ${pos}, a placeholder reason.` };
      }) };
  }
  det.claims = [
    { rule_id: "fixture-waxing-moon-long", claim: { annual: 0.05, source: "fixture", per_day: 0.00019841, per_day_display: "0.0198%" }, active_share: 0.5, assets: {} },
    { rule_id: "fixture-mercury-retrograde-short", claim: null, text: "No published effect size exists for this rule; the vigil can only report its detection limit." },
  ];
  files.push(writeLive("tomorrow.json", tom));
  files.push(writeLive("detection.json", det));
  files.sort((x, y) => (x.path < y.path ? -1 : 1));
  writeLive("index.json", { ...common, schema: "live-index", status: "live", goes_live_on: G, live_start: days[1], ends_on: null,
    prereg: { path: "rules/vigil.yaml", sha256: crypto.createHash("sha256").update("fixture prereg").digest("hex") }, assets: assetsIdx, files });
  console.log(`make-fixtures: wrote ${files.length + 1} live fixture files to tests/fixtures/live-on (fixture: true)`);
}

// ---------------------------------------------------------------- menu (act 5b, menu spec)
// A small SYNTHETIC menu shaped like menu/index.json and menu/combos/<id>.json: three states (one
// complement, so the same_as reasons appear), the four mappings, both coins and markets, the spot
// reasons, a twin of a pre-registered fixture rule, and a pick. Placeholder numbers, sealed tests.
{
  const MENU_STATES = [
    { id: "fixture-waxing", group: "moon", label: "FIXTURE waxing Moon", help_text: "FIXTURE: from each New Moon until the next Full Moon." },
    { id: "fixture-waning", group: "moon", label: "FIXTURE waning Moon", help_text: "FIXTURE: from each Full Moon until the next New Moon.", complement: "fixture-waxing" },
    { id: "fixture-mercury-rx", group: "mercury", label: "FIXTURE Mercury retrograde", help_text: "FIXTURE: while Mercury appears to move backward." },
  ];
  const MAPS = [
    ["long-in", "LONG while it lasts, FLAT otherwise"], ["short-in", "SHORT while it lasts, FLAT otherwise"],
    ["long-in-short-out", "LONG while it lasts, SHORT otherwise"], ["short-in-long-out", "SHORT while it lasts, LONG otherwise"],
  ];
  const MASSETS = [["BTCUSDT", "Bitcoin (BTCUSDT)"], ["ETHUSDT", "Ether (ETHUSDT)"]];
  const MMODES = ["spot", "futures"];
  const key = (s, m, a, md) => `${s}|${m}|${a}|${md}`;
  const label = (s, m, a, md) => `${MENU_STATES.find((x) => x.id === s).label} · ${MAPS.find((x) => x[0] === m)[1]} · ${MASSETS.find((x) => x[0] === a)[1]} · ${md}`;
  const combos = {};
  const unavailable = {};
  const order = [];
  for (const st of MENU_STATES) for (const [m] of MAPS) for (const [a] of MASSETS) for (const md of MMODES) {
    const k = key(st.id, m, a, md);
    const flip = { "long-in-short-out": "short-in-long-out", "short-in-long-out": "long-in-short-out" };
    if (md === "spot" && m === "short-in") unavailable[k] = { code: "spot_never_holds", same_as: null, text: "Spot mode cannot hold SHORT: every SHORT day is held FLAT, so this rule would never hold a position." };
    else if (md === "spot" && m === "long-in-short-out") { const o = key(st.id, "long-in", a, md); unavailable[k] = { code: "spot_same_as", same_as: o, text: `In spot mode SHORT is held FLAT, so this is the same rule as "${label(st.id, "long-in", a, md)}".` }; }
    else if (st.complement && (flip[m] || (md === "spot" && m === "long-in"))) {
      const om = md === "spot" ? (m === "long-in" ? "short-in-long-out" : "long-in") : flip[m];
      unavailable[k] = { code: "same_as", same_as: key(st.complement, om, a, md), text: `This gives exactly the same daily positions as "${label(st.complement, om, a, md)}".` };
    } else order.push(k);
  }
  const N_MENU = 50;
  order.forEach((k, i) => {
    const [s, m, a, md] = k.split("|");
    const id = `c${String(i + 1).padStart(3, "0")}`;
    const twin = s === "fixture-waxing" && m === "long-in-short-out" && a === "BTCUSDT" && md === "futures" ? "astrologer|fixture-waxing-moon-long|BTCUSDT|futures|1|dev|direction" : null;
    combos[k] = { id, path: `menu/combos/${id}.json`, twin_of: twin, untestable: false };
  });
  const pickKey = key("fixture-mercury-rx", "short-in", "BTCUSDT", "futures");
  const n = order.length;
  const expected = fmtNum(n * 0.0499, 1);
  const mt = {
    n, n_display: String(n), expected_display: expected, observed: 2, observed_display: "2", min_p_display: fmtP(0, N_MENU), n_null: N_MENU, n_null_display: String(N_MENU),
    text: `FIXTURE: This menu holds ${n} rules you can test. None was pre-registered, none is in the Holm family, and none receives a verdict. If no sky state carried any information about prices, about ${expected} of these ${n} rules would still show a p-value below 0.05 in 2020–2023 by chance alone; 2 do. A low p-value found by browsing is a reason for a new pre-registered test, not evidence.`,
  };
  const menuRand = mulberry32(31121);
  for (const k of order) {
    const [s, m, a, md] = k.split("|");
    const c = combos[k];
    const kk = Math.floor(menuRand() * N_MENU);
    const sharpe = round(menuRand() * 2 - 1, 2);
    const steps = Array.from({ length: Math.ceil(T / 14) + 1 }, (_, i) => Math.min(i * 14, T - 1));
    const walk = (seed) => { const r = mulberry32(seed); let v = 1000; return steps.map((_, i) => (i === 0 ? 1000 : (v = Math.max(1, Math.round(v * (1 + (r() - 0.5) * 0.12)))))); };
    const curves = Array.from({ length: 8 }, (_, j) => walk(1000 + j + order.indexOf(k) * 10));
    const oracle = walk(77 + order.indexOf(k));
    const all = [...curves.flat(), ...oracle];
    const weekly = Array.from({ length: Math.ceil(T / 7) }, (_, i) => Math.min(i * 7, T - 1));
    if (weekly[weekly.length - 1] !== T - 1) weekly.push(T - 1);
    const twinNote = c.twin_of ? ' These are exactly the positions of the pre-registered rule "FIXTURE waxing moon"; the numbers shown are that rule\'s, and its certificate in the Autopsy is the one that counts.' : "";
    write(c.path, "astral-autopsy/combo", {
      key: k, id: c.id, rule_id: `menu-${s}-${m}`, twin_of: c.twin_of,
      labels: { state: MENU_STATES.find((x) => x.id === s).label, state_help_text: MENU_STATES.find((x) => x.id === s).help_text, mapping: MAPS.find((x) => x[0] === m)[1], asset: MASSETS.find((x) => x[0] === a)[1], mode: md, combo: label(s, m, a, md) },
      dev: {
        period: "dev", sample: "dev", start_day: DEV.start_day, n_days: T, spot_mapped: md === "spot" && m === "short-in-long-out",
        rule_positions: [[0, T, 1]], held: [[0, T, 1]], leverages: md === "futures" ? ["1", "2", "3"] : ["1"],
        equity: { day_index: weekly, milli: { 1: weekly.map((_, i) => 1000 + i) } },
        liquidation_days: { 1: null }, sharpe_display: fmtNum(sharpe, 2), seance_texts: ["FIXTURE: the spirits counsel buying."],
        chance: {
          method: "circular_shift", n_null: N_MENU, n_admissible: 1300, sharpes: Array.from({ length: N_MENU }, () => round(menuRand() * 2 - 1, 3)),
          median_display: fmtNum(0.01, 2), p_display: k === pickKey ? fmtP(0, N_MENU) : fmtP(kk, N_MENU), untestable: false,
          cloud: { n_curves: curves.length, of: N_MENU, step_days: 14, day_index: steps, offsets: curves.map((_, j) => 100 + j), curves_milli: curves, oracle_milli: oracle, buy_and_hold_milli: walk(5), extent_milli: [Math.min(...all), Math.max(...all)] },
        },
        certificate: {
          heading: `Autopsy notes: ${label(s, m, a, md)}, 1x`, status: "descriptive", in_family: false, holm_pass: null, alive: null, p_holm: null,
          sharpe_display: fmtNum(sharpe, 2), p_display: k === pickKey ? fmtP(0, N_MENU) : fmtP(kk, N_MENU), beats_display: String(N_MENU - kk), n_display: String(n), n_null_display: String(N_MENU),
          verdict: `FIXTURE: Chosen from a menu of ${n} rules; not pre-registered and not in the Holm family, so it receives no verdict. Placeholder Sharpe ${fmtNum(sharpe, 2)}.${twinNote}`,
        },
        multiple_testing: { expected_display: mt.expected_display, min_p_display: mt.min_p_display, n_display: mt.n_display, observed_display: mt.observed_display, text: mt.text },
      },
      test: SEALED,
    });
  }
  write("menu/index.json", "astral-autopsy/menu-index", {
    dimensions: [
      { id: "sky_state", label: "Sky state", options: MENU_STATES.map(({ complement, ...o }) => o) },
      { id: "mapping", label: "Position while the state lasts", options: MAPS.map(([id, l]) => ({ id, label: l })) },
      { id: "asset", label: "Asset", options: MASSETS.map(([id, l]) => ({ id, label: l })) },
      { id: "mode", label: "Mode", options: MMODES.map((id) => ({ id, label: id })) },
    ],
    groups: [{ id: "moon" }, { id: "mercury" }],
    combos, unavailable, multiple_testing: mt, n_null_display: String(N_MENU),
    pick: {
      key: pickKey, id: combos[pickKey].id, heading: "The menu's smallest p-value", p_display: fmtP(0, N_MENU), n_display: String(n), expected_display: expected,
      caveat_text: "A low p-value found by browsing is a reason for a new pre-registered test, not evidence.",
      before_reveal_text: `FIXTURE: This rule was not chosen by its stars. It was found by browsing ${n} menu rules for the smallest p-value in 2020–2023, and about ${expected} of those ${n} rules would show a p-value below 0.05 by chance alone. A low p-value found by browsing is a reason for a new pre-registered test, not evidence. Its unseen years, 2024 to 2026, follow.`,
    },
    preregistered_on: "fixture", menu_sha256: "fixture",
    status_text: `FIXTURE: Autopsy notes, not verdicts: each rule here is compared with ${N_MENU} shifted calendars of itself on 2020–2023 prices.`,
  });
}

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
  availability: { astrologer: "built", chance_astrologer: "built", verdicts: "built", machine: "built", chance_machine: "built", machine_act3: "built", menu: "built", conviction: "not_built" },
  methods: {
    fills_text: "Each day's position is decided at the day's close (00:00 UTC of the next day) and filled at the next day's open.",
    costs_text: "Every fill pays 0.1% commission and 0.05% slippage.",
    futures_text: "Fixture: futures are simulated on the fixture's synthetic daily candles with a synthetic funding drag. A futures position buys a fixed number of units at entry and is not rebalanced.",
    funding_text: "The funding events of each UTC day are summed and charged on that day to the position held that day; a positive rate is paid by longs and received by shorts. Charging a whole day's events on that day is a documented approximation.",
    leverage_text: "Leverage changes risk and can trigger liquidation: a position is liquidated when its equity reaches zero, checked against the day's low for a long and the day's high for a short. Verdicts use 1x.",
  },
  files: written,
};
fs.writeFileSync(path.join(OUT, "manifest.json"), canonical(manifest) + "\n");
for (const w of written) console.log(`  ${String(w.bytes).padStart(7)}  ${w.path}`);
console.log(`make-fixtures: wrote ${written.length + 1} files to ${path.relative(WEB, OUT)} (fixture: true, all test blocks sealed)`);
