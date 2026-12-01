// Screenshot review of the running site (dev server or a served build).
// Usage: node web/scripts/shoot.mjs <url> <out-dir> [width x height ...]
// Uses the system Chromium (CHROMIUM env var, default /usr/bin/chromium) through playwright-core;
// no browser is downloaded. Scrolls to every narrator step and every act, one viewport screenshot each.
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const [url = "http://localhost:5173/", out = "shots", ...sizes] = process.argv.slice(2);
const viewports = (sizes.length ? sizes : ["1440x900", "375x812"]).map((s) => {
  const [w, h] = s.split("x").map(Number);
  return { width: w, height: h };
});
const only = process.env.ONLY ? process.env.ONLY.split(",") : null;

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM ?? "/usr/bin/chromium" });
const problems = [];
for (const vp of viewports) {
  const dir = path.join(out, `${vp.width}`);
  fs.mkdirSync(dir, { recursive: true });
  const page = await browser.newPage({ viewport: vp, deviceScaleFactor: 1 });
  page.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") problems.push(`[${vp.width}] console ${m.type()}: ${m.text()}`); });
  page.on("pageerror", (e) => problems.push(`[${vp.width}] pageerror: ${e.message}`));
  page.on("request", (r) => { if (!r.url().startsWith(new URL(url).origin) && !r.url().startsWith("data:")) problems.push(`[${vp.width}] external request: ${r.url()}`); });
  await page.goto(url, { waitUntil: "networkidle" });
  await page.waitForTimeout(800);
  const targets = await page.evaluate(() => {
    const list = [];
    for (const sec of document.querySelectorAll("main section[id], body > section[id], section[id]")) {
      if (list.some((t) => t.section === sec.id)) continue;
      list.push({ section: sec.id, step: "top", sel: `#${sec.id}` });
      sec.querySelectorAll("[data-step]").forEach((s, i) => list.push({ section: sec.id, step: String(i), sel: `#${sec.id} [data-step]:nth-of-type(${i + 1})`, idx: i }));
    }
    return list;
  });
  for (const t of targets) {
    if (only && !only.includes(t.section)) continue;
    // Scroll with the wheel so IntersectionObserver and scroll handlers see a real scroll.
    const y = await page.evaluate(({ section, idx }) => {
      const sec = document.getElementById(section);
      const el = idx === undefined ? sec : sec.querySelectorAll("[data-step]")[idx];
      const r = el.getBoundingClientRect();
      return idx === undefined ? r.top + scrollY : r.top + scrollY - innerHeight * 0.35;
    }, t);
    const cur = await page.evaluate(() => scrollY);
    await page.mouse.move(vp.width / 2, vp.height / 2);
    await page.mouse.wheel(0, y - cur);
    await page.waitForTimeout(1400);
    const file = path.join(dir, `${t.section}-${t.step}.png`);
    await page.screenshot({ path: file });
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  if (overflow > 0) problems.push(`[${vp.width}] horizontal overflow ${overflow}px`);
  await page.close();
}
await browser.close();
console.log(problems.length ? problems.join("\n") : "no console errors, no external requests, no horizontal overflow");
