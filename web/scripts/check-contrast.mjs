// Contrast check (Req 19.2, 25.7). No dependencies. Usage: node web/scripts/check-contrast.mjs
//
// 1. Reads the palette from web/src/styles/tokens.css and checks it equals the palette of
//    design.md "Colour tokens" (the cosmic night palette of 2026-12-02, which replaced the
//    umber palette of Req 15.1 at the owner's request).
// 2. Checks every derived rgb(... / a) token uses a palette colour.
// 3. Reads the contrast table from .kiro/specs/app/design.md ("### Contrast"), recomputes every
//    WCAG 2.x ratio from the token colours, and fails if a value differs by more than 0.01 or an
//    allowed pair falls below its threshold (4.5 normal text; 3.0 large text and non-text).
// 4. Checks the composites the design allows under text (design "Contrast"): the nebula and the
//    candle light over --c-bg, and the parchment grain (cool --c-muted, and the light on it) over
//    --c-raised.
//    --c-text and --c-text-bright must stay at or above 7:1 on each, and every other text colour
//    allowed on that background at or above 4.5:1. The stars are not checked here because they
//    never sit under text.
import fs from "node:fs";
import path from "node:path";

const WEB = path.resolve(import.meta.dirname, "..");
const DESIGN = path.resolve(WEB, "../.kiro/specs/app/design.md");
const tokens = fs.readFileSync(path.join(WEB, "src/styles/tokens.css"), "utf8");
const errors = [];
const out = [];

const PALETTE = {
  "--c-bg": "#0b0a1a", "--c-bg-darker": "#06050f", "--c-raised": "#17152e",
  "--c-text": "#dcdcf0", "--c-text-bright": "#f4f2ff", "--c-muted": "#8f8cb8",
  "--c-gold": "#c9a86c", "--c-gold-bright": "#e0c278", "--c-blood": "#d6725e",
  "--c-verdigris": "#7fb2b4", "--c-bruise": "#a98ae6", "--c-sage": "#9caa77",
};

const hexToRgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const lin = (c) => { const s = c / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; };
const lum = ([r, g, b]) => 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const blend = (fg, a, bg) => fg.map((c, i) => c * a + bg[i] * (1 - a));
const r2 = (x) => Math.round(x * 100) / 100;

// 1. palette
const tok = {};
for (const m of tokens.matchAll(/(--c-[a-z-]+):\s*(#[0-9a-f]{6})\s*;/gi)) tok[m[1]] = m[2].toLowerCase();
for (const [k, v] of Object.entries(PALETTE)) if (tok[k] !== v) errors.push(`tokens.css ${k} is ${tok[k]}, design "Colour tokens" says ${v}`);
const extraHex = Object.keys(tok).filter((k) => !(k in PALETTE));
if (extraHex.length) errors.push(`tokens.css defines hex colours outside the palette: ${extraHex.join(", ")}`);

// 2. derived alpha tokens
const paletteRgb = new Set(Object.values(PALETTE).map((h) => hexToRgb(h).join(" ")));
for (const m of tokens.matchAll(/rgb\(\s*(\d+)\s+(\d+)\s+(\d+)\s*\/\s*([0-9.]+)\s*\)/g)) {
  const rgb = `${m[1]} ${m[2]} ${m[3]}`;
  if (!paletteRgb.has(rgb)) errors.push(`tokens.css: rgb(${rgb} / ${m[4]}) is not a palette colour with alpha`);
}

// 3. the design table
const design = fs.readFileSync(DESIGN, "utf8");
const section = design.split("### Contrast")[1]?.split("\n### ")[0] ?? "";
const lines = section.split("\n").filter((l) => l.startsWith("|"));
const header = lines[0] ?? "";
const bgs = [...header.matchAll(/`(#[0-9a-f]{6})`/gi)].map((m) => m[1].toLowerCase());
if (bgs.length !== 3) errors.push(`design.md contrast table: expected 3 background columns, found ${bgs.length}`);
let pairs = 0;
for (const line of lines.slice(2)) {
  const cells = line.split("|").slice(1, -1).map((c) => c.trim());
  const fgHex = cells[0]?.match(/`(#[0-9a-f]{6})`/i)?.[1]?.toLowerCase();
  if (!fgHex) continue;
  const use = cells[4] ?? "";
  const allText = /^all text/.test(use);
  for (let j = 0; j < 3; j++) {
    const expected = Number((cells[j + 1] ?? "").replace(/\*/g, ""));
    const actual = ratio(hexToRgb(fgHex), hexToRgb(bgs[j]));
    const isRaised = bgs[j] === PALETTE["--c-raised"];
    const threshold = allText || !isRaised ? 4.5 : 3.0;
    pairs += 1;
    const diff = Math.abs(r2(actual) - expected);
    const ok = diff <= 0.01 && actual >= threshold;
    out.push(`${ok ? "  " : "✗ "}${fgHex} on ${bgs[j]}: computed ${actual.toFixed(2)}, table ${expected.toFixed(2)}, needs ≥ ${threshold}`);
    if (diff > 0.01) errors.push(`${fgHex} on ${bgs[j]}: computed ${actual.toFixed(3)}, table says ${expected}`);
    if (actual < threshold) errors.push(`${fgHex} on ${bgs[j]}: ${actual.toFixed(2)} is below ${threshold}`);
  }
}
if (pairs !== 27) errors.push(`design.md contrast table: expected 27 pairs, found ${pairs}`);

// Relative luminance list in the design text
const lumLine = section.match(/Relative luminance used:([^\n]+)/)?.[1] ?? "";
const LUM_NAMES = { bg: "--c-bg", darker: "--c-bg-darker", raised: "--c-raised", text: "--c-text", bright: "--c-text-bright", muted: "--c-muted",
  gold: "--c-gold", "gold-bright": "--c-gold-bright", blood: "--c-blood", verdigris: "--c-verdigris", bruise: "--c-bruise", sage: "--c-sage" };
for (const m of lumLine.matchAll(/([a-z-]+) ([0-9.]+)/g)) {
  const k = LUM_NAMES[m[1]];
  if (!k) continue;
  const L = lum(hexToRgb(PALETTE[k]));
  if (Math.abs(L - Number(m[2])) > 0.00005) errors.push(`relative luminance of ${m[1]}: computed ${L.toFixed(5)}, design says ${m[2]}`);
}

// 4. composites allowed under text
const alphaTok = (name) => {
  const m = tokens.match(new RegExp(`${name}:\\s*rgb\\(\\s*(\\d+)\\s+(\\d+)\\s+(\\d+)\\s*\\/\\s*([0-9.]+)\\s*\\)`));
  if (!m) { errors.push(`tokens.css: ${name} not found`); return null; }
  return { rgb: [Number(m[1]), Number(m[2]), Number(m[3])], a: Number(m[4]) };
};
const light = alphaTok("--c-light");
const nebV = alphaTok("--c-nebula-violet");
const nebB = alphaTok("--c-nebula-blue");
const grainMax = Number(tokens.match(/--grain-alpha-max:\s*([0-9.]+)/)?.[1] ?? NaN);
const bg = hexToRgb(PALETTE["--c-bg"]), raised = hexToRgb(PALETTE["--c-raised"]);
// The grain is drawn in --c-muted (make-textures.mjs reads the same token), at most --grain-alpha-max.
const grainColour = hexToRgb(PALETTE["--c-muted"]);
const over = (t, base) => (t ? blend(t.rgb, t.a, base) : base);
// [name, composite, surface] — surface decides which text colours may sit there (design "Contrast").
const composites = [];
if (light) composites.push(["candle light over --c-bg", over(light, bg), "bg"]);
if (nebV && nebB) {
  // Worst case: both nebula peaks on the same point (they are placed apart, so this is pessimistic).
  const neb = over(nebB, over(nebV, bg));
  composites.push(["nebula peaks over --c-bg", neb, "bg"]);
  if (light) composites.push(["candle light + nebula peaks over --c-bg", over(light, neb), "bg"]);
}
if (Number.isFinite(grainMax)) composites.push(["grain (max alpha) over --c-raised", blend(grainColour, grainMax, raised), "raised"]);
else errors.push("tokens.css: --grain-alpha-max not found");
// Stacked worst case: the light can fall on a raised panel with grain.
if (light && Number.isFinite(grainMax)) composites.push(["light + grain over --c-raised", over(light, blend(grainColour, grainMax, raised)), "raised"]);
const TEXT_ON = {
  bg: [["--c-text", 7], ["--c-text-bright", 7], ["--c-muted", 4.5], ["--c-gold", 4.5], ["--c-gold-bright", 4.5],
    ["--c-blood", 4.5], ["--c-verdigris", 4.5], ["--c-bruise", 4.5], ["--c-sage", 4.5]],
  // muted and blood are large text only on raised surfaces
  raised: [["--c-text", 7], ["--c-text-bright", 7], ["--c-gold", 4.5], ["--c-gold-bright", 4.5],
    ["--c-verdigris", 4.5], ["--c-bruise", 4.5], ["--c-sage", 4.5], ["--c-muted", 3], ["--c-blood", 3]],
};
for (const [name, c, surface] of composites) {
  const hex = "#" + c.map((x) => Math.round(x).toString(16).padStart(2, "0")).join("");
  for (const [fgName, min] of TEXT_ON[surface]) {
    const v = ratio(hexToRgb(PALETTE[fgName]), c.map(Math.round));
    const ok = v >= min;
    out.push(`${ok ? "  " : "✗ "}${fgName} on ${name} (${hex}): ${v.toFixed(2)}, needs ≥ ${min}`);
    if (!ok) errors.push(`${fgName} on ${name}: ${v.toFixed(2)} < ${min}`);
  }
}

for (const l of out) console.log(l);
if (errors.length) {
  for (const e of errors) console.error(`check-contrast: ${e}`);
  process.exit(1);
}
console.log(`check-contrast: ${pairs} table pairs match the design within 0.01 and meet their thresholds; ${composites.length} composites pass`);
