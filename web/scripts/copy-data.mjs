// Copies the Data files into dist/data/ byte for byte after `vite build` (Req 24.2).
//
// Source: web/data/ when the export step has written web/data/manifest.json. Otherwise the
// synthetic fixtures (web/tests/fixtures/data/, fixture: true), with a loud warning, so that
// the Site can be built and reviewed before the first export; the Site then shows the
// "FIXTURE DATA" banner. Set ASTRAL_REQUIRE_DATA=1 (for a deploy) to fail instead.
// Never writes into web/data/ (Req 24.3). No dependencies.
import fs from "node:fs";
import path from "node:path";

const WEB = path.resolve(import.meta.dirname, "..");
const REAL = path.join(WEB, "data");
const FIXTURE = path.join(WEB, "tests/fixtures/data");
const DEST = path.join(WEB, "dist/data");

let src = REAL;
if (!fs.existsSync(path.join(REAL, "manifest.json"))) {
  if (process.env.ASTRAL_REQUIRE_DATA === "1") {
    console.error("copy-data: web/data/manifest.json is missing and ASTRAL_REQUIRE_DATA=1; run the export step first.");
    process.exit(1);
  }
  src = FIXTURE;
  console.warn("copy-data: WARNING web/data/manifest.json not found; copying the SYNTHETIC FIXTURES into dist/data/ (fixture: true).");
}
if (!fs.existsSync(path.join(src, "manifest.json"))) {
  console.error(`copy-data: ${path.relative(WEB, src)}/manifest.json is missing.`);
  process.exit(1);
}
if (!fs.existsSync(path.join(WEB, "dist"))) {
  console.error("copy-data: dist/ does not exist; run vite build first.");
  process.exit(1);
}

fs.rmSync(DEST, { recursive: true, force: true });
let n = 0;
let bytes = 0;
function copy(dir, out) {
  fs.mkdirSync(out, { recursive: true });
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const s = path.join(dir, e.name);
    const d = path.join(out, e.name);
    if (e.isDirectory()) copy(s, d);
    else if (e.isFile()) {
      fs.copyFileSync(s, d);
      n += 1;
      bytes += fs.statSync(d).size;
    }
  }
}
copy(src, DEST);
console.log(`copy-data: copied ${n} files (${bytes} bytes) from ${path.relative(WEB, src)}/ to dist/data/`);
