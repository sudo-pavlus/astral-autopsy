// Lists every installed package with its version and licence, and fails on a licence
// outside the allowed set. No dependencies. Run: node web/scripts/check-licenses.mjs [--list]
import fs from "node:fs";
import path from "node:path";

const WEB = path.resolve(import.meta.dirname, "..");
const ALLOWED = new Set([
  "MIT", "ISC", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "0BSD", "OFL-1.1",
]);
// Owner decisions recorded in web/DECISIONS.md (test-only exceptions).
const TEST_ONLY_EXCEPTIONS = new Map([["axe-core", "MPL-2.0"]]);

const lock = JSON.parse(fs.readFileSync(path.join(WEB, "package-lock.json"), "utf8"));
const rows = [];
let bad = 0;
for (const [key, meta] of Object.entries(lock.packages ?? {})) {
  if (key === "") continue;
  const name = key.slice(key.lastIndexOf("node_modules/") + "node_modules/".length);
  const pkgJson = path.join(WEB, key, "package.json");
  // Optional platform binaries that are not installed on this machine have no folder.
  if (!fs.existsSync(pkgJson)) continue;
  const pkg = JSON.parse(fs.readFileSync(pkgJson, "utf8"));
  const licence = typeof pkg.license === "string" ? pkg.license : JSON.stringify(pkg.license ?? pkg.licenses ?? null);
  const kind = meta.dev ? "dev" : "runtime";
  let ok = ALLOWED.has(licence);
  if (!ok) {
    // SPDX "OR" expressions are fine when one branch is allowed.
    const parts = licence.replace(/[()]/g, "").split(/\s+OR\s+/);
    ok = parts.some((p) => ALLOWED.has(p.trim()));
  }
  if (!ok && TEST_ONLY_EXCEPTIONS.get(name) === licence && kind === "dev") ok = true;
  if (!ok) bad += 1;
  rows.push({ name, version: pkg.version, licence, kind, ok });
}
rows.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
if (process.argv.includes("--list") || bad > 0) {
  for (const r of rows) console.log(`${r.ok ? " " : "!"} ${r.kind.padEnd(7)} ${r.name}@${r.version}  ${r.licence}`);
}
console.log(`check-licenses: ${rows.length} installed packages, ${bad} with a disallowed licence`);
process.exit(bad > 0 ? 1 : 0);
