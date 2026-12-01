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
  // Act 5 loads its certificates when it comes near, so its groups are found after the walk.
  const groups = await page.evaluate(() => document.querySelectorAll("#autopsy .cert-group").length);
  for (let g = 0; g < groups && (!only || only.includes("autopsy")); g++) {
    const y = await page.evaluate((i) => document.querySelectorAll("#autopsy .cert-group")[i].getBoundingClientRect().top + scrollY - 80, g);
    const cur = await page.evaluate(() => scrollY);
    await page.mouse.wheel(0, y - cur);
    await page.waitForTimeout(800);
    await page.screenshot({ path: path.join(dir, `autopsy-group${g}.png`) });
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  if (overflow > 0) {
    problems.push(`[${vp.width}] horizontal overflow ${overflow}px`);
    // Name the outermost elements that stick out past the viewport (their parent does not).
    const culprits = await page.evaluate(() => {
      const out = [];
      const sticks = (el) => el.getBoundingClientRect().right > innerWidth + 0.5;
      for (const el of document.querySelectorAll("body *")) {
        if (!sticks(el) || (el.parentElement && el.parentElement !== document.body && sticks(el.parentElement))) continue;
        const r = el.getBoundingClientRect();
        out.push(`${el.tagName.toLowerCase()}${el.id ? "#" + el.id : ""}.${String(el.className?.baseVal ?? el.className).split(" ").join(".")} in ${el.parentElement?.tagName.toLowerCase()}.${String(el.parentElement?.className ?? "").split(" ").join(".")} "${(el.textContent ?? "").slice(0, 30)}" right=${Math.round(r.right)}`);
        if (out.length >= 8) break;
      }
      return out;
    });
    for (const c of culprits) problems.push(`[${vp.width}]   overflowing: ${c}`);
  }
  await page.close();
}
await browser.close();
console.log(problems.length ? problems.join("\n") : "no console errors, no external requests, no horizontal overflow");
