// Static check (Req 4.2, 15.6, 21, 25.6). No dependencies. Usage: node web/scripts/check-static.mjs
//
// Scans web/src, web/index.html, web/public and web/dist (excluding dist/data, which holds the
// Generated texts) for:
//  - verdict phrases that only Generated text may contain (Req 4.2);
//  - eval(, new Function, innerHTML/outerHTML/insertAdjacentHTML/document.write, Math.random;
//  - inline event handlers and inline <script> in HTML;
//  - absolute http(s):// URLs (except XML namespace URIs) and fetch() with a non-relative argument;
//  - key/order/account strings and exchange hosts;
//  - raw colours, sizes and durations in CSS outside tokens.css, and hex colours in TS (Req 15.6).
// The pattern list below is assembled from fragments so that this file does not match itself;
// this file is also excluded from the scan.
import fs from "node:fs";
import path from "node:path";

const WEB = path.resolve(import.meta.dirname, "..");
const SELF = path.resolve(import.meta.filename);
const j = (...p) => p.join("");

const PHRASES = [j("cause ", "of death"), j("alive, ", "for now")];
const BANNED = [
  [new RegExp(j("\\be", "val\\s*\\(")), "eval("],
  [new RegExp(j("new\\s+F", "unction\\b")), "new Function"],
  [new RegExp(j("\\.inner", "HTML\\b")), "innerHTML"],
  [new RegExp(j("\\.outer", "HTML\\s*=")), "outerHTML assignment"],
  [new RegExp(j("insertAdjacent", "HTML")), "insertAdjacentHTML"],
  [new RegExp(j("document\\.wr", "ite")), "document.write"],
  [new RegExp(j("Math\\.ran", "dom")), "Math.random"],
  [new RegExp(j("api", "[_-]?key"), "i"), "api key string"],
  [new RegExp(j("\\bsec", "ret\\b"), "i"), "secret"],
  [new RegExp(j("/or", "der\\b"), "i"), "order endpoint"],
  [new RegExp(j("/acc", "ount\\b"), "i"), "account endpoint"],
  [new RegExp(j("binance", "\\.com"), "i"), "exchange host"],
  [new RegExp(j("data\\.binance", "\\.vision"), "i"), "Binance Vision host"],
  [new RegExp(j("service", "Worker")), "service worker"],
  [new RegExp(j("document\\.coo", "kie")), "cookies"],
];
// Local storage holds only the sound choice (Req 21.7, 26.2): one mention, in src/audio/prefs.ts;
// the bundle in dist may carry that one mention and no other.
const LOCAL_STORE = new RegExp(j("local", "Storage"), "g");
const LOCAL_STORE_FILE = path.join("src", "audio", "prefs.ts");
let distLocalStore = 0;
const NAMESPACE_URLS = new Set([
  "http://www.w3.org/2000/svg",
  "http://www.w3.org/1999/xlink",
  "http://www.w3.org/1999/xhtml",
  "http://www.w3.org/XML/1998/namespace",
  "http://www.w3.org/2000/xmlns/",
]);

const errors = [];
function scanFile(file) {
  if (path.resolve(file) === SELF) return;
  const rel = path.relative(WEB, file);
  const ext = path.extname(file);
  if (![".ts", ".js", ".mjs", ".css", ".html", ".svg", ".json"].includes(ext)) return;
  const text = fs.readFileSync(file, "utf8");
  const lower = text.toLowerCase();
  const isSrcCss = ext === ".css" && rel.startsWith("src");
  const isTokens = rel === path.join("src", "styles", "tokens.css");

  for (const p of PHRASES) if (lower.includes(p)) errors.push(`${rel}: contains the phrase "${p}" (Generated text only)`);
  for (const [re, name] of BANNED) if (re.test(text)) errors.push(`${rel}: ${name}`);
  const stores = (text.match(LOCAL_STORE) ?? []).length;
  if (rel.startsWith("dist")) distLocalStore += stores;
  else if (rel === LOCAL_STORE_FILE ? stores > 1 : stores > 0) errors.push(`${rel}: local storage outside ${LOCAL_STORE_FILE} (or more than one use there)`);

  for (const m of text.matchAll(/https?:\/\/[^\s"'`)<>]+/g)) {
    const url = m[0].replace(/[.,;]+$/, "");
    if (!NAMESPACE_URLS.has(url)) errors.push(`${rel}: absolute URL ${url}`);
  }
  for (const m of text.matchAll(/fetch\(\s*(["'`])([^"'`]*)/g)) {
    if (/^(\/\/|[a-z]+:)/i.test(m[2])) errors.push(`${rel}: fetch with a non-relative URL ${m[2]}`);
  }
  if (ext === ".html") {
    if (/<script(?![^>]*\bsrc=)[^>]*>/i.test(text)) errors.push(`${rel}: inline <script>`);
    if (/\son[a-z]+\s*=/i.test(text)) errors.push(`${rel}: inline event handler attribute`);
    if (/\sstyle\s*=/i.test(text)) errors.push(`${rel}: style attribute (CSP)`);
  }
  if (isSrcCss && !isTokens) {
    // Media-query breakpoints cannot use custom properties (design "Layout": 960 / 1280 px);
    // zero lengths and durations are not raw values.
    const css = text
      .replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ""))
      .replace(/^\s*@media[^{\n]*/gm, "");
    for (const [re, what] of [
      [/#[0-9a-f]{3,8}\b/gi, "hex colour"],
      [/\b(rgba?|hsla?|oklch|lab|lch)\(/gi, "colour function"],
      [/(?<![\w.-])(?!0+(?:\.0+)?(?:px|rem|ms|s)\b)\d*\.?\d+(px|rem|ms|s)\b/g, "raw size or duration"],
    ]) {
      for (const hit of css.matchAll(re)) {
        const lineNo = css.slice(0, hit.index).split("\n").length;
        errors.push(`${rel}:${lineNo}: ${what} "${hit[0]}" outside tokens.css (Req 15.6)`);
      }
    }
  }
  if (ext === ".ts" && rel.startsWith("src")) {
    const hit = text.match(/["'`]#[0-9a-f]{3,8}["'`]/i);
    if (hit) errors.push(`${rel}: hex colour ${hit[0]} in script (use a token)`);
  }
}

function walk(dir, skip = () => false) {
  if (!fs.existsSync(dir)) return;
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (skip(p)) continue;
    if (e.isDirectory()) walk(p, skip);
    else scanFile(p);
  }
}

walk(path.join(WEB, "src"));
walk(path.join(WEB, "public"));
scanFile(path.join(WEB, "index.html"));

// Act 6 (vigil Req 15.2, 16.6): its static copy never uses the Vigil's forbidden words. Checked on the
// #vigil section of index.html and on the act's own sources (whole words, case-insensitive).
const VIGIL_WORDS = ["winner", "winning", "wins", "leads", "leader", "ahead", "beats", "beating", "outperform", "best", "worst", "alive", j("cause of ", "death")];
function vigilWords(rel, text) {
  for (const w of VIGIL_WORDS) {
    if (new RegExp(`(?<![a-z])${w}(?![a-z])`, "i").test(text)) errors.push(`${rel}: act 6 copy contains "${w}" (vigil Req 15.2)`);
  }
}
{
  const html = fs.readFileSync(path.join(WEB, "index.html"), "utf8");
  const m = html.match(/<section[^>]*\bid="vigil"[\s\S]*?<\/section>/);
  if (!m) errors.push("index.html: the act-6 section #vigil is missing");
  else vigilWords("index.html#vigil", m[0]);
  for (const rel of ["src/acts/vigil.ts", "src/styles/vigil.css"]) {
    const f = path.join(WEB, rel);
    if (fs.existsSync(f)) vigilWords(rel, fs.readFileSync(f, "utf8").replace(/^.*FORBIDDEN.*$/gm, ""));
  }
}
const distData = path.join(WEB, "dist", "data");
const hadDist = fs.existsSync(path.join(WEB, "dist"));
walk(path.join(WEB, "dist"), (p) => p === distData);
if (distLocalStore > 1) errors.push(`dist: ${distLocalStore} uses of local storage, at most 1 (the sound choice)`);

if (errors.length) {
  for (const e of errors) console.error(`check-static: ${e}`);
  process.exit(1);
}
console.log(`check-static: src, public, index.html${hadDist ? " and dist (without dist/data)" : " (no dist yet)"} are clean`);
