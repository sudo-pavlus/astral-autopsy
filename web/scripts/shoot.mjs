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
// The houses (default view) live at the bare URL; the linear page, which every walk below was
// written for, is #/read.
const readUrl = (() => {
  const u = new URL(url);
  u.hash = "/read";
  return u.toString();
})();
const HOUSES = ["observatory", "astrologer", "machine", "chance", "theatre", "belief", "vigil"];

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM ?? "/usr/bin/chromium" });
const problems = [];
const plateSizes = [];

/** The hub and every room at the top, entered and left by keyboard only (Tab/Enter/Escape). */
async function shootHouses(vp, dir, reduced) {
  const tag = `[${vp.width}${reduced ? " reduced" : ""} houses]`;
  const page = await browser.newPage({ viewport: vp, deviceScaleFactor: 1, ...(reduced ? { reducedMotion: "reduce" } : {}) });
  page.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") problems.push(`${tag} console ${m.type()}: ${m.text()}`); });
  page.on("pageerror", (e) => problems.push(`${tag} pageerror: ${e.message}`));
  page.on("request", (r) => { if (!r.url().startsWith(new URL(url).origin) && !r.url().startsWith("data:")) problems.push(`${tag} external request: ${r.url()}`); });
  await page.goto(url, { waitUntil: "networkidle" });
  await page.waitForSelector("#hub-spots .hub__spot", { timeout: 10000 }).catch(() => problems.push(`${tag} the hub drew no hotspots`));
  await page.waitForTimeout(600);
  const hub = await page.evaluate(() => {
    const spots = [...document.querySelectorAll("#hub-spots .hub__spot")];
    const vis = spots.filter((s) => {
      const r = s.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && r.left >= -0.5 && r.right <= innerWidth + 0.5 && r.top >= 0 && r.bottom <= innerHeight + 0.5;
    }).length;
    const img = document.getElementById("hub-image");
    return { view: document.documentElement.dataset.houses, spots: spots.length, inView: vis, img: img.complete && img.naturalWidth > 0, map: document.getElementById("hub").dataset.map, disclaimer: !!document.querySelector("#opening [data-disclaimer='full']") && !document.getElementById("opening").hidden, foot: document.querySelector(".hub__foot")?.getBoundingClientRect().bottom <= innerHeight };
  });
  if (hub.view !== "hub" || hub.spots !== 7 || hub.map !== "ok" || !hub.img) problems.push(`${tag} hub: view ${hub.view}, ${hub.spots} spots, map ${hub.map}, image ${hub.img ? "loaded" : "missing"}`);
  if (hub.inView !== 7) problems.push(`${tag} hub: only ${hub.inView} of 7 hotspots inside the first screen`);
  if (!hub.disclaimer) problems.push(`${tag} hub: the full disclaimer is not on the hub`);
  if (!hub.foot && vp.width >= 960) problems.push(`${tag} hub: the short disclaimer is below the first screen`);
  if (!reduced) {
    await page.screenshot({ path: path.join(dir, "hub.png") });
    await page.screenshot({ path: path.join(dir, "hub-full.png"), fullPage: true });
  }
  // Keyboard only: Tab from the top of the page to the first hotspot, then each house in turn.
  await page.keyboard.press("Tab");
  let tabs = 0;
  while (tabs < 40 && !(await page.evaluate(() => document.activeElement?.classList.contains("hub__spot")))) {
    await page.keyboard.press("Tab");
    tabs++;
  }
  for (const id of HOUSES) {
    await page.focus(`#hub-spots .hub__spot[data-house="${id}"]`);
    await page.keyboard.press("Enter");
    if (reduced) {
      // no zoom: the room is there at once (only a plain fade of at most 120 ms)
      const t = await page.evaluate(() => getComputedStyle(document.getElementById("hub-map")).transform);
      if (t !== "none") problems.push(`${tag} ${id}: the map was transformed (${t}) in reduced motion`);
    }
    await page.waitForTimeout(reduced ? 300 : 1900);
    const st = await page.evaluate(() => ({ view: document.documentElement.dataset.houses, house: document.documentElement.dataset.house, focus: document.activeElement?.id, hash: location.hash, y: scrollY, shown: [...document.querySelectorAll("main > section[id]")].filter((s) => !s.hidden).map((s) => s.id) }));
    if (st.view !== "room" || st.house !== id || st.hash !== `#/${id}`) problems.push(`${tag} ${id}: Enter gave view ${st.view} / ${st.house} / ${st.hash}`);
    if (st.focus !== "room-title") problems.push(`${tag} ${id}: focus on "${st.focus}", not the room heading`);
    if (st.y > 1) problems.push(`${tag} ${id}: the room did not open at its top (scrollY ${st.y})`);
    if (!reduced) {
      await page.screenshot({ path: path.join(dir, `room-${id}-dialogue.png`) });
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      if (overflow > 0) problems.push(`${tag} ${id}: horizontal overflow ${overflow}px`);
    }
    // The dialogue: the first beat is shown, the skip link is visible, the evidence waits.
    const dlg = await page.evaluate(() => {
      const vis = (e) => !!e && e.getClientRects().length > 0;
      const box = document.querySelector("#room-dialogue .dialogue__box");
      const skip = document.querySelector("#room-dialogue .dialogue__skip");
      const head = document.querySelector("main > section:not([hidden]) .act__head, main > section:not([hidden]) .belief__title, #summoning .act__body");
      return {
        stage: document.documentElement.dataset.roomStage,
        text: box?.querySelector(".dialogue__text")?.textContent ?? "",
        who: box?.querySelector(".dialogue__who")?.textContent ?? "",
        portrait: vis(document.querySelector("#room-dialogue .dialogue__portrait")),
        skip: vis(skip),
        evidenceShown: vis(head),
        animate: box?.getAttribute("data-animate") ?? null,
      };
    });
    if (dlg.stage !== "dialogue" || !dlg.text || !dlg.skip) problems.push(`${tag} ${id}: dialogue stage ${dlg.stage}, text "${dlg.text}", skip ${dlg.skip ? "shown" : "missing"}`);
    if (/\d/.test(dlg.text)) problems.push(`${tag} ${id}: a beat shows a digit: ${dlg.text}`);
    if (dlg.evidenceShown) problems.push(`${tag} ${id}: the evidence is shown during the beats`);
    if (reduced && dlg.animate !== null) problems.push(`${tag} ${id}: the beat is animated in reduced motion`);
    const masters = { astrologer: "The Astrologer", machine: "The Machine", chance: "Chance" };
    if ((masters[id] ?? "Narrator") !== dlg.who || dlg.portrait !== !!masters[id]) problems.push(`${tag} ${id}: first beat by "${dlg.who}", portrait ${dlg.portrait}`);
    // Focus order: heading, then the dialogue, then the skip link.
    const order = [];
    for (let i = 0; i < 6; i++) {
      await page.keyboard.press("Tab");
      order.push(await page.evaluate(() => { const a = document.activeElement; return a?.id || [...(a?.classList ?? [])].find((c) => c.startsWith("dialogue__") || c.startsWith("room__")) || a?.tagName; }));
      if (order.at(-1) === "dialogue__skip") break;
    }
    const iBox = order.indexOf("dialogue__box");
    const iSkip = order.indexOf("dialogue__skip");
    if (iBox < 0 || iSkip < iBox) problems.push(`${tag} ${id}: focus order after the heading was ${order.join(" > ")}`);
    // Enter on the box goes on; the skip link leads to the evidence.
    await page.focus("#room-dialogue .dialogue__box");
    await page.keyboard.press("Enter");
    const second = await page.evaluate(() => document.querySelector("#room-dialogue .dialogue__text")?.textContent);
    if (second === dlg.text) problems.push(`${tag} ${id}: Enter on the dialogue box did not go on`);
    await page.focus("#room-dialogue .dialogue__skip");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(reduced ? 400 : 2200);
    const ev = await page.evaluate(() => ({ stage: document.documentElement.dataset.roomStage, focus: document.activeElement?.id, hash: location.hash }));
    if (ev.stage !== "evidence" || ev.focus !== "room-evidence" || ev.hash !== `#/${id}`) problems.push(`${tag} ${id}: skip gave stage ${ev.stage}, focus ${ev.focus}, hash ${ev.hash}`);
    if (!reduced) {
      await page.evaluate(() => document.getElementById("room-evidence")?.scrollIntoView({ block: "start", behavior: "instant" }));
      await page.waitForTimeout(600);
      await page.screenshot({ path: path.join(dir, `room-${id}-evidence.png`) });
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      if (overflow > 0) problems.push(`${tag} ${id} evidence: horizontal overflow ${overflow}px`);
    }
    plateSizes.push(`${tag} ${id}: sections shown ${st.shown.join(", ")}`);
    await page.keyboard.press("Escape");
    await page.waitForTimeout(reduced ? 200 : 600);
    const back = await page.evaluate(() => ({ view: document.documentElement.dataset.houses, focus: document.activeElement?.getAttribute("data-house") }));
    if (back.view !== "hub" || back.focus !== id) problems.push(`${tag} ${id}: Escape gave view ${back.view}, focus on ${back.focus}`);
  }
  // The browser's back button leaves a room; unknown routes are the hub; the linear link works.
  await page.focus('#hub-spots .hub__spot[data-house="machine"]');
  await page.keyboard.press("Enter");
  await page.waitForTimeout(reduced ? 300 : 1500);
  await page.goBack();
  await page.waitForTimeout(500);
  const afterBack = await page.evaluate(() => document.documentElement.dataset.houses);
  if (afterBack !== "hub") problems.push(`${tag} the back button gave view ${afterBack}`);
  await page.evaluate(() => { location.hash = "#/crypt"; });
  await page.waitForTimeout(300);
  if ((await page.evaluate(() => document.documentElement.dataset.houses)) !== "hub") problems.push(`${tag} an unknown route did not show the hub`);
  // phones: the link lives in the contents menu
  if (await page.isVisible("#mode-link")) await page.click("#mode-link");
  else {
    await page.click(".toc__summary");
    await page.click("#mode-link-menu");
  }
  await page.waitForTimeout(500);
  const read = await page.evaluate(() => ({ view: document.documentElement.dataset.houses, hidden: [...document.querySelectorAll("main > section[id]")].filter((s) => s.hidden).map((s) => s.id) }));
  if (read.view !== "read" || read.hidden.length) problems.push(`${tag} "Read as one page": view ${read.view}, hidden ${read.hidden.join(", ")}`);
  if (!reduced) await page.screenshot({ path: path.join(dir, "read-top.png") });
  await page.close();
}

/** The belief room: the scene "the best of the menu" beat by beat, then the menu with a Combo chosen. */
async function shootBelief(vp, dir) {
  const tag = `[${vp.width} belief]`;
  const page = await browser.newPage({ viewport: vp, deviceScaleFactor: 1 });
  page.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") problems.push(`${tag} console ${m.type()}: ${m.text()}`); });
  page.on("pageerror", (e) => problems.push(`${tag} pageerror: ${e.message}`));
  const combosAsked = [];
  page.on("request", (r) => {
    if (!r.url().startsWith(new URL(url).origin) && !r.url().startsWith("data:")) problems.push(`${tag} external request: ${r.url()}`);
    if (r.url().includes("/data/menu/combos/")) combosAsked.push(new URL(r.url()).pathname);
  });
  const u = new URL(url);
  u.hash = "/belief";
  await page.goto(u.toString(), { waitUntil: "networkidle" });
  await page.waitForSelector("#room-dialogue .dialogue__box", { timeout: 10000 }).catch(() => problems.push(`${tag} no dialogue box`));
  await page.waitForTimeout(1500);
  const beats = [];
  for (let i = 0; i < 20; i++) {
    const b = await page.evaluate(() => {
      const box = document.querySelector("#room-dialogue .dialogue__box");
      return { text: box?.querySelector(".dialogue__text")?.textContent ?? "", kind: box?.getAttribute("data-beat") ?? "", next: box?.querySelector(".dialogue__next")?.textContent ?? "" };
    });
    beats.push(b);
    if (b.kind === "data") await page.screenshot({ path: path.join(dir, `belief-scene-${beats.filter((x) => x.kind === "data").length - 1}.png`) });
    if (b.next !== "Next") break;
    await page.click("#room-dialogue .dialogue__next");
    await page.waitForTimeout(350);
  }
  const data = beats.filter((b) => b.kind === "data");
  plateSizes.push(`${tag} beats: ${beats.length} (${data.length} from the data)`);
  // title, caveat, [calendar for a Sun-sign pick], development result, test block
  const cal = data.findIndex((b) => /is a calendar/.test(b.text));
  const want = cal === -1 ? 4 : 5;
  if (data.length !== want) problems.push(`${tag} the scene has ${data.length} data beats, expected ${want}`);
  else {
    const dev = data[want - 2], test = data[want - 1];
    if (!data[0].text.includes("“the best of the menu”")) problems.push(`${tag} the scene's first beat does not name the scene: ${data[0].text}`);
    if (!/found by browsing/.test(data[1].text)) problems.push(`${tag} the caveat is not the second scene beat: ${data[1].text}`);
    if (cal !== -1 && cal !== 2) problems.push(`${tag} the calendar line is not right after the caveat`);
    if (!/Sharpe/.test(dev.text) || /Sharpe/.test(data[0].text + data[1].text)) problems.push(`${tag} the development result is not the beat before the test block`);
    if (!test.text) problems.push(`${tag} the test block beat is empty`);
  }
  for (const b of beats) {
    if (b.kind !== "data" && /\d/.test(b.text)) problems.push(`${tag} a built-in beat shows a digit: ${b.text}`);
    if (/best/i.test(b.text.split("“the best of the menu”").join(""))) problems.push(`${tag} "best" outside the quoted scene title: ${b.text}`);
    if (/(?<![a-z])(win|wins|winner|winning|outperform\w*)(?![a-z])/i.test(b.text)) problems.push(`${tag} winner language in a beat: ${b.text}`);
  }
  if (combosAsked.length > 1) problems.push(`${tag} ${combosAsked.length} Combo files loaded before any choice: ${combosAsked.join(", ")}`);
  await page.click("#room-dialogue .dialogue__next");
  await page.waitForTimeout(800);
  const caveat = await page.evaluate(() => { const c = document.getElementById("menu-caveat"); return c && c.getClientRects().length > 0 ? c.textContent : null; });
  if (caveat !== "A low p-value found by browsing is a reason for a new pre-registered test, not evidence.") problems.push(`${tag} the browsing caveat is not visible next to the menu (${caveat})`);
  await page.waitForSelector("#menu-state", { timeout: 10000 }).catch(() => problems.push(`${tag} the menu did not load`));
  const before = combosAsked.length;
  const state = await page.evaluate(() => [...document.querySelectorAll("#menu-state option")].map((o) => o.value).find((v) => v) ?? "");
  await page.selectOption("#menu-state", state);
  await page.waitForSelector("#menu-result[data-state='combo']", { timeout: 10000 }).catch(() => problems.push(`${tag} no Combo certificate after choosing ${state}`));
  if (combosAsked.length - before !== 1) problems.push(`${tag} choosing one Combo loaded ${combosAsked.length - before} files`);
  await page.evaluate(() => document.getElementById("menu-picker")?.scrollIntoView({ block: "start", behavior: "instant" }));
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(dir, "belief-menu.png") });
  await page.evaluate(() => document.getElementById("menu-result")?.scrollIntoView({ block: "start", behavior: "instant" }));
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(dir, "belief-combo.png") });
  await page.screenshot({ path: path.join(dir, "belief-combo-full.png"), fullPage: true });
  const cert = await page.evaluate(() => ({
    caveat: !!document.querySelector("#menu-result .combo-cert__caveat")?.textContent,
    figures: [...document.querySelectorAll("#menu-result .combo-cert__figures dt")].map((d) => d.textContent),
    chart: document.querySelectorAll("#menu-result .combo-cloud__fake").length,
  }));
  if (!cert.caveat || cert.chart === 0) problems.push(`${tag} the certificate lacks its caveat or its Chance cloud`);
  plateSizes.push(`${tag} certificate rows: ${cert.figures.join(" | ")}; ${cert.chart} pale curves`);
  // a disabled choice and its reason: spot cannot hold SHORT
  await page.check("#menu-mode input[value='spot']");
  await page.waitForTimeout(300);
  const dis = await page.evaluate(() => ({ disabled: document.querySelector("#menu-mapping input[value='short-in']")?.disabled, why: document.getElementById("menu-mapping-why-short-in")?.textContent ?? "" }));
  if (!dis.disabled || !dis.why) problems.push(`${tag} spot: "short while it holds" is not disabled with its reason`);
  await page.evaluate(() => document.getElementById("menu-mapping")?.scrollIntoView({ block: "start", behavior: "instant" }));
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(dir, "belief-menu-spot.png") });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  if (overflow > 0) problems.push(`${tag} horizontal overflow ${overflow}px`);
  await page.close();
}

for (const vp of viewports) {
  const dir = path.join(out, `${vp.width}`);
  fs.mkdirSync(dir, { recursive: true });
  if (!only || only.includes("belief")) await shootBelief(vp, dir);
  if (!only || only.includes("houses")) {
    await shootHouses(vp, dir, false);
    await shootHouses(vp, dir, true);
  }
  const page = await browser.newPage({ viewport: vp, deviceScaleFactor: 1 });
  page.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") problems.push(`[${vp.width}] console ${m.type()}: ${m.text()}`); });
  page.on("pageerror", (e) => problems.push(`[${vp.width}] pageerror: ${e.message}`));
  page.on("request", (r) => { if (!r.url().startsWith(new URL(url).origin) && !r.url().startsWith("data:")) problems.push(`[${vp.width}] external request: ${r.url()}`); });
  await page.goto(readUrl, { waitUntil: "networkidle" });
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
  // Act 6 in its live state, from the SYNTHETIC live fixtures (dev server only: ?vigil-fixture reads
  // web/tests/fixtures/live-on/, every file stamped "FIXTURE DATA — not results"). The real site stays
  // in the before-go-live state; this view exists only for review.
  if (!only || only.includes("vigil")) {
    const vpage = await browser.newPage({ viewport: vp, deviceScaleFactor: 1 });
    vpage.on("pageerror", (e) => problems.push(`[${vp.width} vigil] pageerror: ${e.message}`));
    vpage.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") problems.push(`[${vp.width} vigil] console ${m.type()}: ${m.text()}`); });
    const u = new URL(url);
    u.searchParams.set("vigil-fixture", "1");
    u.hash = "/read";
    await vpage.goto(u.toString(), { waitUntil: "networkidle" });
    const yv = await vpage.evaluate(() => document.getElementById("vigil").getBoundingClientRect().top + scrollY);
    await vpage.mouse.move(vp.width / 2, vp.height / 2);
    await vpage.mouse.wheel(0, yv);
    await vpage.waitForTimeout(1500);
    const st = await vpage.evaluate(() => ({ state: document.getElementById("vigil").dataset.vigil, stamp: !document.getElementById("vigil-stamp").hidden, cards: document.querySelectorAll("#vigil-live .vigil-card").length }));
    plateSizes.push(`[${vp.width}] act 6 fixture view: state ${st.state}, stamp ${st.stamp ? "shown" : "hidden"}, ${st.cards} live cards`);
    if (st.state === "live" && !st.stamp) problems.push(`[${vp.width} vigil] the fixture view has no FIXTURE stamp`);
    const cards = await vpage.evaluate(() => document.querySelectorAll("#vigil-live .vigil-card").length);
    await vpage.screenshot({ path: path.join(dir, "vigil-live-top.png") });
    for (let i = 0; i < cards; i++) {
      await vpage.evaluate((k) => document.querySelectorAll("#vigil-live .vigil-card")[k].scrollIntoView({ block: "start" }), i);
      await vpage.waitForTimeout(500);
      await vpage.screenshot({ path: path.join(dir, `vigil-live-${i}.png`) });
    }
    await vpage.close();
  }
  // The same plates in Reduced-motion mode: final state at once, no "Play again".
  if (!only || only.includes("plates")) {
    const rpage = await browser.newPage({ viewport: vp, deviceScaleFactor: 1, reducedMotion: "reduce" });
    rpage.on("pageerror", (e) => problems.push(`[${vp.width} reduced] pageerror: ${e.message}`));
    await rpage.goto(readUrl, { waitUntil: "networkidle" });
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
    await spage.goto(readUrl, { waitUntil: "networkidle" });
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
    // Every act with the narrator showing: at each Step, act top and act-5 element, the bar's box must
    // not intersect any visible card, plate, certificate, line-up, panel or Stage. A part of an element
    // that has scrolled under the sticky header is hidden by the header and does not count; the bar
    // itself must lie inside the header (it is chrome, never a layer over the page).
    const COVER = ".step, .plate, .method-plate, .certificate, .lineup, .lineup__row, .cert-panel, .trace, .stage";
    const checkBar = async (where) => {
      const r = await spage.evaluate((sel) => {
        const b = document.getElementById("narrator");
        if (b.hidden) return { hidden: true };
        const q = b.getBoundingClientRect();
        const head = document.querySelector(".masthead").getBoundingClientRect();
        const inside = q.top >= head.top - 0.5 && q.bottom <= head.bottom + 0.5 && q.left >= head.left - 0.5 && q.right <= head.right + 0.5;
        const hits = [];
        for (const e of document.querySelectorAll(sel)) {
          if (e.closest("[hidden]")) continue;
          const s = e.getBoundingClientRect();
          if (s.width === 0 || s.height === 0) continue;
          const top = getComputedStyle(e).position === "fixed" ? s.top : Math.max(s.top, head.bottom);
          if (top >= s.bottom) continue;
          if (s.right > q.left && s.left < q.right && s.bottom > q.top && top < q.bottom) {
            hits.push(`${e.tagName.toLowerCase()}${e.id ? "#" + e.id : ""}.${String(e.className).split(" ")[0]}`);
          }
        }
        return { hidden: false, inside, hits: hits.slice(0, 4) };
      }, COVER);
      if (r.hidden) problems.push(`[${vp.width} sound] ${where}: the narrator's bar is hidden`);
      else {
        if (!r.inside) problems.push(`[${vp.width} sound] ${where}: the narrator's bar lies outside the header`);
        if (r.hits.length) problems.push(`[${vp.width} sound] ${where}: the narrator's bar covers ${r.hits.join(", ")}`);
      }
      return r;
    };
    let checks = 0;
    const sections = await spage.evaluate(() => [...document.querySelectorAll("main > section[id]")].map((s) => ({ id: s.id, steps: s.querySelectorAll("[data-step]").length })));
    for (const sec of sections) {
      for (let i = -1; i < sec.steps; i++) {
        const yy = await spage.evaluate(({ id, i }) => {
          const s = document.getElementById(id);
          const e = i < 0 ? s : s.querySelectorAll("[data-step]")[i];
          return e.getBoundingClientRect().top + scrollY - (i < 0 ? 0 : innerHeight * 0.35);
        }, { id: sec.id, i });
        const cur = await spage.evaluate(() => scrollY);
        await spage.mouse.wheel(0, yy - cur);
        await spage.waitForTimeout(500);
        await checkBar(`${sec.id} ${i < 0 ? "top" : `Step ${i}`}`);
        checks++;
      }
    }
    // act 5: the line-up row by row, then with a certificate panel open
    const nRows = await spage.evaluate(() => document.querySelectorAll("#lineup .lineup__row").length);
    for (let i = 0; i < nRows; i += 3) {
      await spage.evaluate((k) => document.querySelectorAll("#lineup .lineup__row")[k].scrollIntoView({ block: "center" }), i);
      await spage.waitForTimeout(300);
      await checkBar(`line-up row ${i}`);
      checks++;
    }
    if (nRows > 0) {
      await spage.click("#lineup .lineup__row >> nth=1");
      await spage.waitForTimeout(600);
      await checkBar("certificate panel open");
      checks++;
      await spage.screenshot({ path: path.join(dir, "sound-panel.png") });
      await spage.keyboard.press("Escape");
    }
    await spage.evaluate(() => document.getElementById("autopsy").scrollIntoView());
    await spage.waitForTimeout(800);
    await spage.screenshot({ path: path.join(dir, "sound-autopsy.png") });
    plateSizes.push(`[${vp.width}] sound: narrator overlap checked at ${checks} scroll positions`);
    await spage.close();
  }
  // Act 5's line-up: the chart, a row's certificate panel (focus on its heading), Escape back to the row.
  if (!only || only.includes("lineup")) {
    const lpage = await browser.newPage({ viewport: vp, deviceScaleFactor: 1 });
    lpage.on("pageerror", (e) => problems.push(`[${vp.width} lineup] pageerror: ${e.message}`));
    lpage.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") problems.push(`[${vp.width} lineup] console ${m.type()}: ${m.text()}`); });
    await lpage.goto(readUrl, { waitUntil: "networkidle" });
    const yl = await lpage.evaluate(() => document.getElementById("autopsy").getBoundingClientRect().top + scrollY);
    await lpage.mouse.move(vp.width / 2, vp.height / 2);
    await lpage.mouse.wheel(0, yl);
    await lpage.waitForTimeout(1500);
    const n = await lpage.evaluate(() => document.querySelectorAll("#lineup .lineup__row").length);
    if (n === 0) problems.push(`[${vp.width} lineup] no line-up rows`);
    else {
      await lpage.evaluate(() => document.getElementById("lineup").scrollIntoView({ block: "start" }));
      await lpage.waitForTimeout(400);
      await lpage.screenshot({ path: path.join(dir, "lineup.png") });
      await lpage.evaluate(() => document.querySelector("#lineup .lineup__chart").scrollIntoView({ block: "center" }));
      await lpage.waitForTimeout(400);
      await lpage.screenshot({ path: path.join(dir, "lineup-chart.png") });
      await lpage.focus("#lineup .lineup__row >> nth=2");
      await lpage.keyboard.press("Enter");
      await lpage.waitForTimeout(700);
      const st = await lpage.evaluate(() => {
        const p = document.getElementById("cert-panel");
        const r = p?.getBoundingClientRect();
        return { open: !!p && !p.hidden, focus: document.activeElement?.id ?? "", r: r ? { top: r.top, bottom: r.bottom, left: r.left, right: r.right } : null, head: document.querySelector(".masthead").getBoundingClientRect().bottom };
      });
      if (!st.open) problems.push(`[${vp.width} lineup] Enter on a row did not open the certificate panel`);
      else {
        if (st.focus !== "cert-panel-title") problems.push(`[${vp.width} lineup] the panel's heading did not take focus (focus on "${st.focus}")`);
        if (st.r.right > vp.width + 0.5 || st.r.left < -0.5 || st.r.bottom > vp.height + 0.5 || st.r.top < st.head - 0.5) problems.push(`[${vp.width} lineup] the panel leaves the viewport or runs under the header`);
      }
      await lpage.screenshot({ path: path.join(dir, "lineup-panel.png") });
      await lpage.keyboard.press("Escape");
      await lpage.waitForTimeout(300);
      const back = await lpage.evaluate(() => ({ open: !document.getElementById("cert-panel").hidden, row: document.activeElement === document.querySelectorAll("#lineup .lineup__row")[2] }));
      if (back.open) problems.push(`[${vp.width} lineup] Escape did not close the panel`);
      if (!back.row) problems.push(`[${vp.width} lineup] focus did not return to the row after Escape`);
      plateSizes.push(`[${vp.width}] line-up: ${n} rows, panel ${st.open ? "opened" : "missing"}, focus ${st.focus}`);
    }
    await lpage.close();
  }
  // "Why did the bot trade?": play act II to its end, click one trade marker and shoot the open
  // panel twice: at its top, and scrolled to the sky event with its small sky map.
  if (!only || only.includes("trace")) {
    const tpage = await browser.newPage({ viewport: vp, deviceScaleFactor: 1 });
    tpage.on("pageerror", (e) => problems.push(`[${vp.width} trace] pageerror: ${e.message}`));
    tpage.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") problems.push(`[${vp.width} trace] console ${m.type()}: ${m.text()}`); });
    await tpage.goto(readUrl, { waitUntil: "networkidle" });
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
