// Verifies dist/data/ against its manifest (Req 24.4): every listed file exists with the listed
// size and sha256, carries the listed schema, schema_version and the manifest's build_id; and
// while the test period is sealed, every `test` block is exactly {"status": "sealed"} (Req 3.1).
// Also reports files present on disk but not listed. Fails with exit code 1. No dependencies.
// Usage: node web/scripts/verify-manifest.mjs [dataDir]   (default: web/dist/data)
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

const WEB = path.resolve(import.meta.dirname, "..");
const DIR = path.resolve(process.argv[2] ?? path.join(WEB, "dist/data"));
const errors = [];

const manifestPath = path.join(DIR, "manifest.json");
if (!fs.existsSync(manifestPath)) {
  console.error(`verify-manifest: ${manifestPath} not found`);
  process.exit(1);
}
const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
if (manifest.schema !== "astral-autopsy/manifest") errors.push(`manifest.json: schema is ${manifest.schema}`);
const sealed = manifest.test_period?.status === "sealed";
const TEXT_SCHEMAS = new Set(["astral-autopsy/licence-text"]);

function isExactlySealed(b) {
  return b && typeof b === "object" && !Array.isArray(b) && Object.keys(b).length === 1 && b.status === "sealed";
}
function findTestBlocks(v, where, out) {
  if (Array.isArray(v)) v.forEach((x, i) => findTestBlocks(x, `${where}[${i}]`, out));
  else if (v && typeof v === "object") {
    for (const [k, x] of Object.entries(v)) {
      if (k === "test") out.push([`${where}.test`, x]);
      findTestBlocks(x, `${where}.${k}`, out);
    }
  }
}

const listed = new Set(["manifest.json"]);
for (const f of manifest.files ?? []) {
  listed.add(f.path);
  const p = path.join(DIR, f.path);
  if (!p.startsWith(DIR + path.sep)) { errors.push(`${f.path}: path escapes the data directory`); continue; }
  if (!fs.existsSync(p)) { errors.push(`${f.path}: listed but missing`); continue; }
  const buf = fs.readFileSync(p);
  if (buf.length !== f.bytes) errors.push(`${f.path}: ${buf.length} bytes, manifest says ${f.bytes}`);
  const sha = crypto.createHash("sha256").update(buf).digest("hex");
  if (sha !== f.sha256) errors.push(`${f.path}: sha256 ${sha.slice(0, 12)}…, manifest says ${String(f.sha256).slice(0, 12)}…`);
  // The licence of the star data is plain text (export R26): size and sha256 only, no envelope.
  if (TEXT_SCHEMAS.has(f.schema)) continue;
  let data;
  try { data = JSON.parse(buf.toString("utf8")); } catch { errors.push(`${f.path}: not valid JSON`); continue; }
  if (data.schema !== f.schema) errors.push(`${f.path}: schema ${data.schema}, manifest says ${f.schema}`);
  if (data.schema_version !== f.schema_version) errors.push(`${f.path}: schema_version ${data.schema_version}, manifest says ${f.schema_version}`);
  if (data.build_id !== manifest.build_id) errors.push(`${f.path}: build_id differs from the manifest`);
  if (sealed) {
    const blocks = [];
    findTestBlocks(data, f.path, blocks);
    for (const [where, b] of blocks) if (!isExactlySealed(b)) errors.push(`${where}: not exactly {"status":"sealed"} while the test period is sealed`);
  }
}

function walk(d, rel = "") {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const r = rel ? `${rel}/${e.name}` : e.name;
    if (e.isDirectory()) walk(path.join(d, e.name), r);
    else if (!listed.has(r)) errors.push(`${r}: on disk but not listed in the manifest`);
  }
}
walk(DIR);

if (errors.length) {
  for (const e of errors) console.error(`verify-manifest: ${e}`);
  process.exit(1);
}
console.log(`verify-manifest: ${manifest.files.length} files match the manifest${manifest.fixture ? " (fixture: true)" : ""}; test period ${manifest.test_period?.status}`);
