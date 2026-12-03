// Accessibility scan of the running site with axe-core (test-only, MPL-2.0, owner-approved for tests).
// Usage: node web/scripts/axe-scan.mjs [url]   (system Chromium through playwright-core)
// At 1440 and 375 px: the linear page (#/read), scrolled through so every act has loaded its data,
// with and without the act-5 panel open; then the houses: the hub and every room, each scrolled
// through first. Prints the violations (WCAG 2.x A/AA rules).
import fs from "node:fs";
import { createRequire } from "node:module";
import { chromium } from "playwright-core";

const require = createRequire(import.meta.url);
const axeSource = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const url = process.argv[2] ?? "http://localhost:5173/";
const withHash = (h) => {
  const u = new URL(url);
  u.hash = h;
  return u.toString();
};
const HOUSES = ["observatory", "astrologer", "machine", "chance", "theatre", "belief", "vigil"];
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM ?? "/usr/bin/chromium" });
let total = 0;

async function scan(page, label) {
  const res = await page.evaluate(async () => await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } }));
  for (const v of res.violations) {
    total += v.nodes.length;
    console.log(`[${label}] ${v.impact} ${v.id}: ${v.help} (${v.nodes.length})`);
    for (const n of v.nodes.slice(0, 3)) console.log(`    ${n.target.join(" ")} — ${n.failureSummary?.split("\n")[1] ?? ""}`);
  }
  console.log(`[${label}] ${res.violations.length} rules violated, ${res.passes.length} rules passed`);
}

async function scrollThrough(page, vp) {
  const h = await page.evaluate(() => document.body.scrollHeight);
  for (let y = 0; y < h; y += vp.height) { await page.mouse.wheel(0, vp.height); await page.waitForTimeout(250); }
  await page.waitForTimeout(800);
}

for (const vp of [{ width: 1440, height: 900 }, { width: 375, height: 812 }]) {
  // ---- the linear page
  const page = await browser.newPage({ viewport: vp, reducedMotion: "reduce", bypassCSP: true }); // test browser only: lets axe be injected; the site CSP itself is unchanged
  await page.goto(withHash("/read"), { waitUntil: "networkidle" });
  await scrollThrough(page, vp);
  await page.evaluate(() => document.getElementById("autopsy")?.scrollIntoView());
  await page.waitForSelector("#lineup .lineup__row", { timeout: 10000 }).catch(() => console.log(`[${vp.width}] the line-up did not load`));
  await page.addScriptTag({ content: axeSource });
  await scan(page, `${vp.width} linear`);
  // the act-5 certificate panel, open (a line-up row clicked); act 5 loads when it comes near
  await page.evaluate(() => document.getElementById("autopsy")?.scrollIntoView());
  await page.waitForSelector("#lineup .lineup__row", { timeout: 10000 }).catch(() => {});
  const row = await page.$("#lineup .lineup__row");
  if (row) {
    await row.scrollIntoViewIfNeeded();
    await row.click();
    await page.waitForTimeout(300);
    await scan(page, `${vp.width} linear, panel open`);
  } else console.log(`[${vp.width}] no line-up row to open`);
  await page.close();

  // ---- the houses: the hub, then every room (entered by its route, scrolled through)
  const hp = await browser.newPage({ viewport: vp, reducedMotion: "reduce", bypassCSP: true });
  await hp.goto(url, { waitUntil: "networkidle" });
  await hp.waitForSelector("#hub-spots .hub__spot", { timeout: 10000 }).catch(() => console.log(`[${vp.width}] the hub drew no hotspots`));
  await hp.addScriptTag({ content: axeSource });
  await scan(hp, `${vp.width} hub`);
  for (const id of HOUSES) {
    await hp.evaluate((h) => { location.hash = `#/${h}`; }, id);
    await hp.waitForTimeout(500);
    await scan(hp, `${vp.width} room ${id}, dialogue`);
    if (id === "belief") {
      // the scene "the best of the menu": scan each of its beats (they come from the data)
      await hp.waitForTimeout(1200);
      for (let i = 0; i < 20; i++) {
        const b = await hp.evaluate(() => ({ kind: document.querySelector("#room-dialogue .dialogue__box")?.getAttribute("data-beat"), next: document.querySelector("#room-dialogue .dialogue__next")?.textContent }));
        if (b.kind === "data") await scan(hp, `${vp.width} room belief, scene beat ${i}`);
        if (b.next !== "Next") break;
        await hp.click("#room-dialogue .dialogue__next");
        await hp.waitForTimeout(200);
      }
    }
    await hp.click("#room-dialogue .dialogue__skip").catch(() => console.log(`[${vp.width}] ${id}: no skip link to click`));
    await hp.waitForTimeout(300);
    await scrollThrough(hp, vp);
    await scan(hp, `${vp.width} room ${id}, evidence`);
    if (id === "belief") {
      const state = await hp.evaluate(() => [...document.querySelectorAll("#menu-state option")].map((o) => o.value).find((v) => v) ?? "");
      if (!state) console.log(`[${vp.width}] belief: the menu did not load`);
      else {
        await hp.selectOption("#menu-state", state);
        await hp.waitForSelector("#menu-result[data-state='combo']", { timeout: 10000 }).catch(() => console.log(`[${vp.width}] belief: no Combo certificate`));
        await scan(hp, `${vp.width} room belief, Combo chosen`);
        await hp.check("#menu-mode input[value='spot']");
        await hp.waitForTimeout(300);
        await scan(hp, `${vp.width} room belief, spot with disabled choices`);
      }
    }
  }
  await hp.close();
}
await browser.close();
process.exitCode = total ? 1 : 0;
