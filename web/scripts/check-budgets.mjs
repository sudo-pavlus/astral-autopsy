// Size budgets from design.md "File list and size budgets" (Req 22.1, 22.2). Fails the build
// when a budget is exceeded. KB = 1024 bytes. gzip at level 6, the level the Python export uses
// for its own BUDGETS check, so both checks measure the same bytes (GitHub Pages may use a
// different level; treat the gz numbers as estimates). Manifest and Chance budgets were raised
// after the first real export (design.md: 17/6 KB and 142/55 KB).
// No dependencies. Usage: node web/scripts/check-budgets.mjs
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";

const WEB = path.resolve(import.meta.dirname, "..");
const DIST = path.join(WEB, "dist");
const KB = 1024;
const gz = (buf) => zlib.gzipSync(buf, { level: 6 }).length;
const kb = (n) => `${(n / KB).toFixed(1)} KB`;
const failures = [];
const rows = [];

function files(dir, rel = "") {
  if (!fs.existsSync(dir)) return [];
  const out = [];
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const r = rel ? `${rel}/${e.name}` : e.name;
    if (e.isDirectory()) out.push(...files(path.join(dir, e.name), r));
    else out.push(r);
  }
  return out;
}
const all = files(DIST);
const read = (r) => fs.readFileSync(path.join(DIST, r));

function budget(label, list, maxRaw, maxGz) {
  let raw = 0, z = 0;
  for (const r of list) { const b = read(r); raw += b.length; z += gz(b); }
  const okRaw = maxRaw == null || raw <= maxRaw;
  const okGz = maxGz == null || z <= maxGz;
  rows.push(`${okRaw && okGz ? "  " : "✗ "}${label.padEnd(40)} ${String(list.length).padStart(3)} file(s)  raw ${kb(raw).padStart(10)}${maxRaw != null ? " / " + kb(maxRaw) : ""}  gz ${kb(z).padStart(9)}${maxGz != null ? " / " + kb(maxGz) : ""}`);
  if (!okRaw || !okGz) failures.push(label);
  return { raw, z };
}

// ---- code and assets (outside dist/data)
const code = all.filter((r) => !r.startsWith("data/"));
const js = budget("JavaScript (total)", code.filter((r) => r.endsWith(".js")), null, 90 * KB);
const css = budget("CSS (total)", code.filter((r) => r.endsWith(".css")), null, 20 * KB);
const html = budget("HTML", code.filter((r) => r.endsWith(".html")), null, 15 * KB);
const fonts = code.filter((r) => /\.(woff2?|ttf|otf)$/.test(r));
const f = budget("Fonts (raw, at most 4 files)", fonts, 160 * KB, null);
if (fonts.length > 4) failures.push(`fonts: ${fonts.length} files, budget 4`);
const nonLatin = fonts.filter((r) => /(cyrillic|greek|vietnamese|latin-ext|math|symbols)/.test(r));
if (nonLatin.length) failures.push(`fonts: non-latin subsets in the build: ${nonLatin.join(", ")}`);
const tex = budget("Textures and images", code.filter((r) => /\.(png|webp|jpe?g|avif)$/.test(r) && !r.startsWith("houses/")), 250 * KB, null);
// The houses (visual-novel front end): illustrations supplied by the owner. The night map is on the
// hub, so it is part of the first view; the interiors load when their room is entered and the
// portraits when a master speaks. Per-file and total budgets, set at the first real files + ~25 %.
const houseImages = code.filter((r) => r.startsWith("houses/") && /\.(png|webp|jpe?g|avif)$/.test(r));
budget("House illustrations (total)", houseImages, 2.5 * KB * KB, null);
for (const r of houseImages) budget(`  ${r}`, [r], r === "houses/map.jpg" ? 360 * KB : 300 * KB, null);
const hubMap = houseImages.includes("houses/map.jpg") ? read("houses/map.jpg").length : 0;
budget("glyphs.svg", code.filter((r) => r === "glyphs.svg"), 20 * KB, null);
// The narrator (design "Sound"): pre-rendered MP3s and their caption cues, loaded only when sound
// is on, so they are not part of the first view.
const narrationMp3 = code.filter((r) => r.startsWith("narration/") && r.endsWith(".mp3"));
budget("Narration MP3 (total)", narrationMp3, 1.5 * KB * KB, null);
budget("Narration captions and index (JSON)", code.filter((r) => r.startsWith("narration/") && r.endsWith(".json")), 24 * KB, 8 * KB);
const strayAudio = code.filter((r) => /\.(mp3|ogg|wav|m4a|opus|flac)$/.test(r) && !r.startsWith("narration/"));
if (strayAudio.length) failures.push(`audio files outside narration/: ${strayAudio.join(", ")}`);

// ---- data files, per-file budgets (sealed state; evaluated files get 1.8x when they have a test block)
const manifestPath = path.join(DIST, "data/manifest.json");
let firstViewData = 0;
if (fs.existsSync(manifestPath)) {
  const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
  const evaluated = manifest.test_period?.status === "evaluated";
  // With the menu built, the manifest lists its 481 files: first real menu build 100 853 / 29 387 B + 25 %.
  const menuBuilt = manifest.availability?.menu === "built";
  const RULES = [
    [/^manifest\.json$/, menuBuilt ? 124 : 17, menuBuilt ? 36 : 6, false],
    [/^sky\/index\.json$/, 4, 1, false],
    [/^sky\/\d{4}\.json$/, 40, 12, false],
    [/^events\/dev\.json$/, 150, 30, false],
    [/^market\/dev\.json$/, 100, 35, false],
    [/^astrologer\/rules\.json$/, 10, 4, false],
    [/^runs\/astrologer\/[^/]+\/[^/]+\.json$/, 120, 35, true],
    [/^chance\/astrologer\/[^/]+\/[^/]+\.json$/, 142, 55, true],
    [/^verdicts\.json$/, 80, 20, true],
    // the sky map's stars, lines and the bodies' latitudes (export R26: first real export + 25 %)
    [/^sky\/chart\.json$/, 91, 19, false],
    [/^sky\/LICENSE-d3-celestial\.txt$/, 2, 1, false],
    // the Machine (export R27: first real Machine export + 25 %, rounded up to the next KB)
    [/^runs\/machine\/[^/]+\.json$/, 185, 19, true],
    [/^chance\/machine\/[^/]+\.json$/, 141, 42, true],
    [/^machine\/act3\.json$/, 135, 27, true],
    // the menu (menu design "Sizes"): first real menu export + 25 %, rounded up to the next KB; the Combo
    // files already hold their test-period block, so no evaluated factor applies
    [/^menu\/index\.json$/, 145, 13, false],
    [/^menu\/combos\/c\d{3}\.json$/, 88, 27, false],
    // act 6 before go-live (export R29 / app R29: first real export + 25 %, rounded up). The live
    // state's files get their budgets from the Vigil's first real export (app design, "Act 6").
    [/^live\/index\.json$/, 2, 1, false],
    [/^live\/detection\.json$/, 8, 3, false],
  ];
  const dataFiles = all.filter((r) => r.startsWith("data/")).map((r) => r.slice(5));
  let totalRaw = 0, totalGz = 0;
  for (const r of dataFiles) {
    const b = read(`data/${r}`);
    const raw = b.length, z = gz(b);
    totalRaw += raw; totalGz += z;
    const rule = RULES.find(([re]) => re.test(r));
    if (!rule) { failures.push(`data/${r}: no budget defined for this file type`); rows.push(`✗ data/${r}: no budget`); continue; }
    const factor = evaluated && rule[3] ? 1.8 : 1;
    const maxRaw = rule[1] * KB * factor, maxGz = rule[2] * KB * factor;
    const ok = raw <= maxRaw && z <= maxGz;
    if (!ok) failures.push(`data/${r}`);
    rows.push(`${ok ? "  " : "✗ "}data/${r.padEnd(60)} raw ${kb(raw).padStart(9)} / ${kb(maxRaw)}  gz ${kb(z).padStart(8)} / ${kb(maxGz)}  (${(100 * raw / maxRaw).toFixed(0)}% of raw)`);
  }
  const maxTotalRaw = (evaluated ? 32 : 20) * KB * KB, maxTotalGz = 6.5 * KB * KB;
  const ok = totalRaw <= maxTotalRaw && (evaluated || totalGz <= maxTotalGz);
  if (!ok) failures.push("data total");
  rows.push(`${ok ? "  " : "✗ "}${"Data total".padEnd(40)} raw ${kb(totalRaw)} / ${kb(maxTotalRaw)}  gz ${kb(totalGz)}`);

  // First-view data: manifest + sky index + the sky chart + the largest sky year (the visitor's year is one of them).
  const skyYears = dataFiles.filter((r) => /^sky\/\d{4}\.json$/.test(r)).map((r) => gz(read(`data/${r}`)));
  firstViewData = gz(read("data/manifest.json")) + (dataFiles.includes("sky/index.json") ? gz(read("data/sky/index.json")) : 0)
    + (dataFiles.includes("sky/chart.json") ? gz(read("data/sky/chart.json")) : 0) + Math.max(0, ...skyYears);
}

// ---- first view (Req 22.2): HTML + CSS + JS + fonts + textures + act-1 data, compressed.
// Fonts and PNG are already compressed; their raw size is what is transferred. The hub's night map
// (houses redesign) is reported on its own line next to it, with its own budget above, so the
// original first-view budget keeps measuring the same things it always did.
const firstView = html.z + css.z + js.z + f.raw + tex.raw + firstViewData;
const fvOk = firstView <= 450 * KB;
if (!fvOk) failures.push("first view");
rows.push(`${fvOk ? "  " : "✗ "}${"First view (upper bound, all JS/CSS)".padEnd(40)} ${kb(firstView)} / ${kb(450 * KB)}`);
rows.push(`  ${"First view with the hub's map".padEnd(40)} ${kb(firstView + hubMap)} (map ${kb(hubMap)})`);

for (const r of rows) console.log(r);
if (failures.length) {
  console.error(`check-budgets: FAILED: ${failures.join("; ")}`);
  process.exit(1);
}
console.log("check-budgets: all budgets met");
