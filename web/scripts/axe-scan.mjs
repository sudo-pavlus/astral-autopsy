// Accessibility scan of the running site with axe-core (test-only, MPL-2.0, owner-approved for tests).
// Usage: node web/scripts/axe-scan.mjs [url]   (system Chromium through playwright-core)
// Scrolls through the page first so every act has loaded its data, then runs axe on the whole document
// at 1440 and 375 px and prints the violations (WCAG 2.x A/AA rules).
import fs from "node:fs";
import { createRequire } from "node:module";
import { chromium } from "playwright-core";

const require = createRequire(import.meta.url);
const axeSource = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const url = process.argv[2] ?? "http://localhost:5173/";
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM ?? "/usr/bin/chromium" });
let total = 0;
for (const vp of [{ width: 1440, height: 900 }, { width: 375, height: 812 }]) {
  const page = await browser.newPage({ viewport: vp, reducedMotion: "reduce", bypassCSP: true }); // test browser only: lets axe be injected; the site CSP itself is unchanged
  await page.goto(url, { waitUntil: "networkidle" });
  const h = await page.evaluate(() => document.body.scrollHeight);
  for (let y = 0; y < h; y += vp.height) { await page.mouse.wheel(0, vp.height); await page.waitForTimeout(250); }
  await page.waitForTimeout(1000);
  await page.evaluate(() => document.getElementById("autopsy")?.scrollIntoView());
  await page.waitForSelector("#lineup .lineup__row", { timeout: 10000 }).catch(() => console.log(`[${vp.width}] the line-up did not load`));
  await page.addScriptTag({ content: axeSource });
  const scan = async (label) => {
    const res = await page.evaluate(async () => await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } }));
    for (const v of res.violations) {
      total += v.nodes.length;
      console.log(`[${vp.width}${label}] ${v.impact} ${v.id}: ${v.help} (${v.nodes.length})`);
      for (const n of v.nodes.slice(0, 3)) console.log(`    ${n.target.join(" ")} — ${n.failureSummary?.split("\n")[1] ?? ""}`);
    }
    console.log(`[${vp.width}${label}] ${res.violations.length} rules violated, ${res.passes.length} rules passed`);
  };
  await scan("");
  // the act-5 certificate panel, open (a line-up row clicked); act 5 loads when it comes near
  await page.evaluate(() => document.getElementById("autopsy")?.scrollIntoView());
  await page.waitForSelector("#lineup .lineup__row", { timeout: 10000 }).catch(() => {});
  const row = await page.$("#lineup .lineup__row");
  if (row) {
    await row.scrollIntoViewIfNeeded();
    await row.click();
    await page.waitForTimeout(300);
    await scan(" panel open");
  } else console.log(`[${vp.width}] no line-up row to open`);
  await page.close();
}
await browser.close();
process.exitCode = total ? 1 : 0;
