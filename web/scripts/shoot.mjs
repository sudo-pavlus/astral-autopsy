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
const plateSizes = [];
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
  // Method plates: each scrolled to the middle of the viewport and shot once it has finished
  // playing (data-state "final"), so that the review sees the final state with motion on.
  const plateIds = await page.evaluate(() => [...document.querySelectorAll(".method-plate")].map((p) => p.id));
  for (const id of plateIds) {
    if (only && !only.includes("plates")) continue;
    const y = await page.evaluate((pid) => {
      const r = document.querySelector(`#${pid} .method-plate__frame`).getBoundingClientRect();
      return r.top + scrollY - innerHeight * 0.55;
    }, id);
    const cur = await page.evaluate(() => scrollY);
    await page.mouse.wheel(0, y - cur);
    await page.waitForTimeout(400);
    await page.waitForFunction((pid) => ["final", "empty"].includes(document.getElementById(pid)?.dataset.state ?? ""), id, { timeout: 15000 })
      .catch(() => problems.push(`[${vp.width}] plate ${id} did not reach its final state`));
    await page.waitForTimeout(300);
    // Every plate text at its rendered size (computed font size times the drawing's scale), and
    // whether a Stage covers any part of the plate at this scroll position.
    const plateCheck = await page.evaluate((pid) => {
      const plate = document.getElementById(pid);
      let min = Infinity;
      let minText = "";
      for (const t of plate.querySelectorAll("svg text")) {
        const svgEl = t.ownerSVGElement;
        const ctm = svgEl?.getScreenCTM();
        if (!ctm || !t.textContent) continue;
        const px = parseFloat(getComputedStyle(t).fontSize) * ctm.a;
        if (px < min) { min = px; minText = t.textContent; }
      }
      const r = plate.getBoundingClientRect();
      let covered = false;
      for (const s of document.querySelectorAll(".stage")) {
        const q = s.getBoundingClientRect();
        if (getComputedStyle(s).position === "sticky" && q.bottom > r.top && q.top < r.bottom && q.right > r.left && q.left < r.right) {
          const z = Number(getComputedStyle(s).zIndex) || 0;
          if (z > 1) covered = true;
        }
      }
      return { min: Number.isFinite(min) ? Math.round(min * 10) / 10 : null, minText, covered };
    }, id);
    if (plateCheck.min !== null && plateCheck.min < 14) problems.push(`[${vp.width}] plate ${id}: text "${plateCheck.minText}" renders at ${plateCheck.min} px (< 14)`);
    if (plateCheck.covered) problems.push(`[${vp.width}] plate ${id} is partly under a sticky Stage`);
    plateSizes.push(`[${vp.width}] ${id}: smallest plate text ${plateCheck.min} px`);
    const box = await page.evaluate((pid) => {
      const r = document.getElementById(pid).getBoundingClientRect();
      return { x: Math.max(0, r.left - 8), y: Math.max(0, r.top - 8), width: Math.min(innerWidth, r.width + 16), height: Math.min(innerHeight, r.height + 16) };
    }, id);
    await page.screenshot({ path: path.join(dir, `${id}.png`), clip: box });
  }
  // Act 3 and act 4's Machine Step (Req 27): the Stage view of each Step, nothing under the sticky
  // Stage on phones, the Book pick and its reveal, and act 4 switching back when scrolling up.
  if (!only || only.includes("machine") || only.includes("chance")) {
    const at = async (sel, idx) => {
      const y = await page.evaluate(({ s, i }) => {
        const top = document.querySelectorAll(s)[i].getBoundingClientRect().top + scrollY;
        if (innerWidth >= 960) return top - innerHeight * 0.35;
        // phones: the card starts just under the sticky Stage (header + Stage height)
        const stage = document.querySelector(s.startsWith("#machine") ? "#machine-stage" : "#chance-stage");
        const head = document.querySelector(".masthead").getBoundingClientRect().height;
        return top - head - stage.getBoundingClientRect().height - 8;
      }, { s: sel, i: idx });
      const cur = await page.evaluate(() => scrollY);
      await page.mouse.move(vp.width / 2, vp.height / 2);
      await page.mouse.wheel(0, y - cur);
      await page.waitForTimeout(1400);
    };
    const want = ["rules", "books", "money", "prophecy", "close"];
    for (let i = 0; i < want.length; i++) {
      await at("#machine-steps .step", i);
      const st = await page.evaluate((k) => {
        const stage = document.getElementById("machine-stage");
        const q = stage.getBoundingClientRect();
        const step = document.querySelectorAll("#machine-steps .step")[k].getBoundingClientRect();
        const sticky = getComputedStyle(stage).position === "sticky" && innerWidth < 960;
        return { view: stage.dataset.view, under: sticky && step.top < q.bottom - 1 && step.bottom > q.top };
      }, i);
      if (st.view !== want[i]) problems.push(`[${vp.width}] act 3 Step ${i}: Stage view "${st.view}", expected "${want[i]}"`);
      if (st.under) problems.push(`[${vp.width}] act 3 Step ${i}: the active card is under the sticky Stage`);
      await page.screenshot({ path: path.join(dir, `machine-step${i}.png`) });
      if (i === 1) {
        await page.click("#machine-pick button[data-book='2']");
        await page.waitForTimeout(400);
        const r = await page.evaluate(() => ({ shown: !document.getElementById("machine-reveal").hidden, status: document.getElementById("machine-pick-status").textContent }));
        if (!r.shown) problems.push(`[${vp.width}] act 3: the reveal did not show after a pick`);
        plateSizes.push(`[${vp.width}] act 3 pick: "${r.status}"`);
        await page.screenshot({ path: path.join(dir, "machine-1-picked.png") });
      }
    }
    await at("#chance-steps .step", 3);
    const v3 = await page.evaluate(() => ({ view: document.getElementById("chance-stage").dataset.view, bars: document.querySelectorAll("#chance-mhist .histogram__bar").length }));
    if (v3.view !== "mhist" || v3.bars === 0) problems.push(`[${vp.width}] act 4 Machine Step: view "${v3.view}", ${v3.bars} bars`);
    await page.screenshot({ path: path.join(dir, "chance-3-machine.png") });
    await at("#chance-steps .step", 2);
    const v2 = await page.evaluate(() => document.getElementById("chance-stage").dataset.view);
    if (v2 !== "histogram") problems.push(`[${vp.width}] act 4: scrolling back up shows "${v2}", expected "histogram"`);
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
  // The same plates in Reduced-motion mode: final state at once, no "Play again".
  if (!only || only.includes("plates")) {
    const rpage = await browser.newPage({ viewport: vp, deviceScaleFactor: 1, reducedMotion: "reduce" });
    rpage.on("pageerror", (e) => problems.push(`[${vp.width} reduced] pageerror: ${e.message}`));
    await rpage.goto(url, { waitUntil: "networkidle" });
    const SECTION = { "plate-astrologer": "astrologer", "plate-chance": "chance", "plate-holm": "autopsy", "plate-detection": "autopsy" };
    for (const id of plateIds) {
      for (const target of [SECTION[id] ?? id, id]) {
        const y = await rpage.evaluate((t) => {
          const e = document.getElementById(t);
          if (!e) return null;
          const r = e.getBoundingClientRect();
          return r.top + scrollY - Math.max(0, (innerHeight - r.height) / 2);
        }, target);
        if (y === null) continue;
        const cur = await rpage.evaluate(() => scrollY);
        await rpage.mouse.move(vp.width / 2, vp.height / 2);
        await rpage.mouse.wheel(0, y - cur);
        await rpage.waitForTimeout(1200);
      }
      const box = await rpage.evaluate((pid) => {
        const e = document.getElementById(pid);
        if (!e) return null;
        const r = e.getBoundingClientRect();
        return { x: Math.max(0, r.left - 8), y: Math.max(0, r.top - 8), width: Math.min(innerWidth, r.width + 16), height: Math.min(innerHeight, r.height + 16) };
      }, id);
      if (box) await rpage.screenshot({ path: path.join(dir, `${id}-reduced.png`), clip: box });
      else problems.push(`[${vp.width} reduced] plate ${id} was not drawn`);
    }
    await rpage.close();
  }
  // Sound on (design "Sound"): click the header toggle, scroll into act I, and shoot the header and
  // the narrator's bar with its captions. Headless Chromium plays into a null sink; nothing is heard.
  if (!only || only.includes("sound")) {
    const spage = await browser.newPage({ viewport: vp, deviceScaleFactor: 1 });
    spage.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") problems.push(`[${vp.width} sound] console ${m.type()}: ${m.text()}`); });
    spage.on("pageerror", (e) => problems.push(`[${vp.width} sound] pageerror: ${e.message}`));
    await spage.goto(url, { waitUntil: "networkidle" });
    await spage.click("#sound-toggle");
    const pressed = await spage.getAttribute("#sound-toggle", "aria-pressed");
    if (pressed !== "true") problems.push(`[${vp.width} sound] the toggle did not turn on (aria-pressed=${pressed})`);
    const y = await spage.evaluate(() => document.querySelector("#summoning [data-step]").getBoundingClientRect().top + scrollY - innerHeight * 0.35);
    await spage.mouse.move(vp.width / 2, vp.height / 2);
    await spage.mouse.wheel(0, y);
    await spage.waitForTimeout(2500);
    const bar = await spage.evaluate(() => {
      const b = document.getElementById("narrator");
      const r = b.getBoundingClientRect();
      const header = document.querySelector(".masthead").getBoundingClientRect().bottom;
      let overStage = false;
      let overLoose = false;
      for (const s of document.querySelectorAll(".stage")) {
        const q = s.getBoundingClientRect();
        if (!(q.bottom > r.top && q.top < r.bottom && q.right > r.left && q.left < r.right)) continue;
        // a Stage stuck under the header must never be covered; one still scrolling into place may
        // pass under the bar for a moment (reported, not a failure)
        if (Math.abs(q.top - header) < 2) overStage = true;
        else overLoose = true;
      }
      return { hidden: b.hidden, status: b.dataset.status, caption: document.getElementById("narrator-caption").textContent, overStage, overLoose, right: r.right, height: Math.round(r.height) };
    });
    if (bar.hidden) problems.push(`[${vp.width} sound] the narrator's bar is hidden`);
    if (bar.overStage) problems.push(`[${vp.width} sound] the narrator's bar overlaps a stuck Stage`);
    if (bar.right > vp.width + 0.5) problems.push(`[${vp.width} sound] the narrator's bar overflows`);
    plateSizes.push(`[${vp.width}] sound: narrator ${bar.status}, bar ${bar.height} px tall${bar.overLoose ? ", over a Stage that is still scrolling into place" : ""}, caption "${bar.caption}"`);
    await spage.screenshot({ path: path.join(dir, "sound-summoning.png") });
    // act II: entering it lets the current narration run 4 s more, then the Astrologer's begins
    const y2 = await spage.evaluate(() => document.querySelectorAll("#astrologer [data-step]")[1].getBoundingClientRect().top + scrollY - innerHeight * 0.35);
    const cur2 = await spage.evaluate(() => scrollY);
    await spage.mouse.wheel(0, y2 - cur2);
    await spage.waitForTimeout(6500);
    const cap2 = await spage.evaluate(() => `${document.getElementById("narrator").dataset.status}: "${document.getElementById("narrator-caption").textContent}"`);
    plateSizes.push(`[${vp.width}] sound in act II: ${cap2}`);
    await spage.screenshot({ path: path.join(dir, "sound-astrologer.png") });
    await spage.close();
  }
  // "Why did the bot trade?": play act II to its end, click one trade marker and shoot the open
  // panel twice: at its top, and scrolled to the sky event with its small sky map.
  if (!only || only.includes("trace")) {
    const tpage = await browser.newPage({ viewport: vp, deviceScaleFactor: 1 });
    tpage.on("pageerror", (e) => problems.push(`[${vp.width} trace] pageerror: ${e.message}`));
    tpage.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") problems.push(`[${vp.width} trace] console ${m.type()}: ${m.text()}`); });
    await tpage.goto(url, { waitUntil: "networkidle" });
    const y = await tpage.evaluate(() => {
      const s = document.querySelectorAll("#astrologer [data-step]");
      return s[s.length - 1].getBoundingClientRect().top + scrollY - innerHeight * 0.35;
    });
    await tpage.mouse.move(vp.width / 2, vp.height / 2);
    await tpage.mouse.wheel(0, y);
    await tpage.waitForTimeout(2000);
    const box = await tpage.evaluate(() => {
      const ms = [...document.querySelectorAll("#astro-chart .trade-marker:not(.is-future)")];
      const m = ms[Math.floor(ms.length / 3)];
      if (!m) return null;
      const r = m.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
    });
    if (!box) problems.push(`[${vp.width} trace] no trade marker to click in act II`);
    else {
      await tpage.mouse.click(box.x, box.y);
      await tpage.waitForTimeout(1200);
      const state = await tpage.evaluate(() => {
        const p = document.getElementById("trace");
        if (!p || p.hidden) return null;
        const r = p.getBoundingClientRect();
        const w = p.querySelector(".trace__wheel");
        const wr = w?.getBoundingClientRect();
        const svgEl = w?.querySelector(".sky-map__svg");
        const bodies = w ? [...w.querySelectorAll(".sky-map__body")].filter((b) => b.getAttribute("visibility") !== "hidden").length : 0;
        return { top: r.top, bottom: r.bottom, left: r.left, right: r.right, map: wr ? { w: wr.width, h: wr.height } : null, svg: !!svgEl, bodies };
      });
      if (!state) problems.push(`[${vp.width} trace] the panel did not open`);
      else {
        if (state.right > vp.width + 0.5 || state.left < -0.5 || state.bottom > vp.height + 0.5) problems.push(`[${vp.width} trace] the panel leaves the viewport`);
        if (state.map && (state.map.w < 40 || Math.abs(state.map.w - state.map.h) > 1)) problems.push(`[${vp.width} trace] the small sky map is ${state.map.w}x${state.map.h}`);
        if (state.map && state.bodies === 0) problems.push(`[${vp.width} trace] the small sky map shows no body`);
        plateSizes.push(`[${vp.width}] trace: panel open, sky map ${state.map ? `${Math.round(state.map.w)} px, ${state.bodies} bodies` : "absent (no event)"}`);
      }
      await tpage.screenshot({ path: path.join(dir, "trace.png") });
      await tpage.evaluate(() => document.querySelector("#trace .trace__wheel")?.scrollIntoView({ block: "center" }));
      await tpage.waitForTimeout(500);
      await tpage.screenshot({ path: path.join(dir, "trace-sky.png") });
    }
    await tpage.close();
  }
}
await browser.close();
console.log(plateSizes.join("\n"));
console.log(problems.length ? problems.join("\n") : "no console errors, no external requests, no horizontal overflow, plate text >= 14 px, no plate under a sticky Stage");
