/**
 * Act 6, "The Vigil" (app R29). Two states, chosen by data/live/index.json:
 * - before go-live: the static copy of index.html plus the pre-live detection chart (days needed per
 *   rule and coin, on the exported log axis) and its exported texts;
 * - live: the accounts since the live start (Final days solid, the Provisional tail dashed), tomorrow's
 *   sky and decisions with their reasons, the running detection limit and the ledger's chain tips.
 * Lookups and Rendering operations only. No ranking, no ordering by result, no colour for a leading account.
 * The narration index has no act-6 entry yet: the act is silent until the owner adds one.
 */
import { byId, clear, el, svg } from "../el";
import { whenNear } from "../data/loader";
import type { SkyFrame } from "../data/sky-frames";
import { skyLabel } from "../data/sky-frames";
import {
  chartPlayers, checkLiveAsset, checkLiveDetection, checkPreliveDetection, checkTomorrow, detectionBars, fileEntry,
  isFixture, liveRuleIds, liveUrl, logX, playerName, splitProvisional, vigilState,
  type LiveAsset, type LiveDetection, type LiveIndex, type LiveTomorrow, type PreliveDetection, type PreliveIndex, type TomorrowSky,
} from "../data/vigil";
import { createSkyMap } from "../components/sky-map";

const LIVE_DIR = "data/live/";
/** Dev server only: `?vigil-fixture` reads the synthetic live fixtures (stamped) instead of data/live/. */
const FIXTURE_DIR = "tests/fixtures/live-on/";
const ASSET_NAMES: Record<string, string> = { BTCUSDT: "Bitcoin", ETHUSDT: "Ether" };
const BODY_NAMES: Record<string, string> = {
  sun: "Sun", moon: "Moon", mercury: "Mercury", venus: "Venus", mars: "Mars", jupiter: "Jupiter",
  saturn: "Saturn", uranus: "Uranus", neptune: "Neptune", pluto: "Pluto",
};
const PHASE_NAMES = ["New Moon", "Waxing crescent", "First quarter", "Waxing gibbous", "Full Moon", "Waning gibbous", "Last quarter", "Waning crescent"];
export const PROVISIONAL_LABEL = "provisional: funding not yet published";
export const FIXTURE_STAMP = "FIXTURE DATA — not results";

function liveDir(): string {
  const env = (import.meta as unknown as { env?: { DEV?: boolean } }).env;
  if (env?.DEV === true && typeof location !== "undefined" && new URLSearchParams(location.search).has("vigil-fixture")) return FIXTURE_DIR;
  return LIVE_DIR;
}

async function getJson(url: string, init?: RequestInit): Promise<unknown> {
  try {
    const res = await fetch(url, init);
    if (!res.ok) return null;
    return (await res.json()) as unknown;
  } catch {
    return null;
  }
}

// ------------------------------------------------------------------ before go-live

/** The detection chart: one bar per rule and coin, on the exported log axis, with plain labels. */
export function renderDetectionChart(det: PreliveDetection): HTMLElement {
  const bars = detectionBars(det);
  const W = 1000;
  const x = (n: number): number => logX(det.axis, n) * W;
  /** a position on the axis as a custom property, set through the CSSOM (no style attribute) */
  const at = <T extends HTMLElement>(node: T, n: number): T => {
    (node as unknown as { style?: CSSStyleDeclaration }).style?.setProperty("--x", String(logX(det.axis, n)));
    return node;
  };
  const track = (n: number | null, k: number): SVGSVGElement => {
    const s = svg("svg", { class: "vigil-detect__track", viewBox: `0 0 ${W} 12`, preserveAspectRatio: "none", "aria-hidden": "true", focusable: "false" });
    for (const t of det.axis.ticks) s.append(svg("line", { class: "vigil-detect__grid", x1: x(t), x2: x(t), y1: 0, y2: 12 }));
    for (const m of det.axis.markers) s.append(svg("line", { class: "vigil-detect__marker", x1: x(m.n), x2: x(m.n), y1: 0, y2: 12 }));
    if (n !== null) s.append(svg("rect", { class: `vigil-detect__bar vigil-detect__bar--${k % 2 ? "b" : "a"}`, x: 0, y: 2, width: Math.max(2, x(n)), height: 8 }));
    return s;
  };
  const markers = el("div", { class: "vigil-detect__scale vigil-detect__scale--markers", "aria-hidden": "true" },
    ...det.axis.markers.map((m, i) => at(el("span", { class: `vigil-detect__pos vigil-detect__marker-label${i % 2 ? " is-low" : ""}` }, m.label_text), m.n)));
  const rows = bars.map(({ rule, asset, bar }, i) => el("li", { class: "vigil-detect__row" },
    el("p", { class: "vigil-detect__name" }, `${rule.rule_name}, ${ASSET_NAMES[asset] ?? asset}`),
    track(bar.n_star, i),
    el("p", { class: "vigil-detect__label" }, bar.label_text)));
  const ticks = el("div", { class: "vigil-detect__scale vigil-detect__scale--ticks", "aria-hidden": "true" },
    ...det.axis.ticks.map((t, i) => at(el("span", { class: `vigil-detect__pos vigil-detect__tick${i === 0 ? " is-first" : i === det.axis.ticks.length - 1 ? " is-last" : ""}` }, det.axis.ticks_display[i] ?? ""), t)));
  const chart = el("figure", { class: "vigil-detect__chart", "aria-labelledby": "vigil-detect-title" },
    el("figcaption", { class: "visually-hidden", id: "vigil-detect-title" }, `Days needed to see the claimed effect, ${det.axis.label_text}`),
    markers, el("ol", { class: "vigil-detect__rows" }, ...rows), ticks,
    el("p", { class: "vigil-detect__axis-label" }, det.axis.label_text));
  const table = el("table", { class: "vigil-table" },
    el("caption", {}, "Days needed, in words and numbers"),
    el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "Rule"), el("th", { scope: "col" }, "Coin"), el("th", { scope: "col" }, "Days needed"), el("th", { scope: "col" }, "In years"))),
    el("tbody", {}, ...bars.map(({ rule, asset, bar }) => el("tr", {},
      el("th", { scope: "row" }, rule.rule_name), el("td", {}, ASSET_NAMES[asset] ?? asset),
      el("td", { class: "num" }, bar.n_star_display), el("td", {}, bar.label_text.split(": ").slice(1).join(": ") || bar.label_text)))),
  );
  return el("div", { class: "vigil-detect" }, el("div", { class: "vigil-detect__frame" }, chart),
    el("details", { class: "table-view" }, el("summary", {}, "Show as table"), el("div", { class: "table-view__body" }, table)));
}

export function renderPreliveDetails(det: PreliveDetection): HTMLElement[] {
  const out: HTMLElement[] = [el("p", {}, det.few_weeks_text)];
  for (const f of Object.values(det.few_weeks)) out.push(el("p", {}, f.text));
  for (const r of det.rules) {
    if (r.claim && r.assets) {
      out.push(el("p", {}, `${r.rule_name}: the studies claim about ${r.claim.annual_display}, ${r.claim.per_day_display} (${r.claim.source_text}).`));
    } else if (r.text) {
      out.push(el("p", {}, `${r.rule_name}: ${r.text}`));
    }
  }
  out.push(el("p", {}, det.machine_text));
  out.push(el("p", {}, det.formula_text));
  for (const [a, s] of Object.entries(det.sigma)) out.push(el("p", {}, `${ASSET_NAMES[a] ?? a}: daily spread ${s.display}, ${s.source_text}.`));
  return out;
}

function showPrelive(index: PreliveIndex, det: PreliveDetection | null): void {
  byId("vigil-not-started").textContent = index.text;
  byId("vigil-players-text").textContent = index.players_text;
  const mount = byId("vigil-detection");
  if (!det) {
    mount.replaceChildren(el("p", { class: "placeholder-note" }, "The detection limits could not be loaded."));
    return;
  }
  mount.replaceChildren(renderDetectionChart(det));
  byId("vigil-detection-details").replaceChildren(...renderPreliveDetails(det));
}

// ------------------------------------------------------------------ live

export interface LiveView {
  index: LiveIndex;
  assets: Record<string, LiveAsset>;
  tomorrow: LiveTomorrow | null;
  detection: LiveDetection | null;
}

/** The equity chart of one rule on one coin at one leverage: Final solid, Provisional tail dashed. */
export function renderEquityChart(asset: LiveAsset, ruleId: string, lev: string): HTMLElement {
  const players = chartPlayers(asset, ruleId);
  const W = 640, H = 260, padL = 8, padR = 8, padT = 16, padB = 28;
  const series = players.map((p) => p.equity[lev] ?? []);
  const all = series.flat();
  const lo = Math.min(...all), hi = Math.max(...all);
  const span = hi - lo || 1;
  const n = asset.days.length;
  const x = (i: number): number => padL + (n > 1 ? (i / (n - 1)) * (W - padL - padR) : 0);
  const y = (v: number): number => padT + (1 - (v - lo) / span) * (H - padT - padB);
  const { final, tail } = splitProvisional(asset.provisional);
  const chart = svg("svg", { class: "vigil-equity__svg", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-labelledby": "vigil-equity-title", preserveAspectRatio: "none" });
  chart.append(svg("title", { id: "vigil-equity-title" }, `Paper accounts on ${ASSET_NAMES[asset.asset] ?? asset.asset} at ${lev}x since the live start, ${asset.days[0] ?? ""} to ${asset.last_candle_day ?? ""}`));
  const path = (eq: number[], [a, b]: [number, number]): string => eq.slice(a, b + 1).map((v, k) => `${k ? "L" : "M"}${x(a + k).toFixed(1)},${y(v).toFixed(1)}`).join("");
  players.forEach((p, k) => {
    const eq = series[k] ?? [];
    const cls = `vigil-equity__line vigil-equity__line--${p.kind}${p.kind === "chance" && p.twin_of === "machine|machine" ? "-m" : ""}`;
    if (final) chart.append(svg("path", { class: cls, d: path(eq, final) }));
    if (tail) chart.append(svg("path", { class: `${cls} vigil-equity__line--provisional`, d: path(eq, tail) }));
  });
  if (tail) {
    chart.append(svg("line", { class: "vigil-equity__split", x1: x(tail[0]), x2: x(tail[0]), y1: padT, y2: H - padB }));
  }
  const legend = el("ul", { class: "vigil-legend" }, ...players.map((p) => el("li", { class: `vigil-legend__item vigil-legend__item--${p.kind}${p.kind === "chance" && p.twin_of === "machine|machine" ? "-m" : ""}` },
    el("span", { class: "vigil-legend__swatch", "aria-hidden": "true" }), `${playerName(p.id)}: ${p.latest[lev]?.display ?? "no value"}`)));
  const liq = players.map((p) => p.liquidation[lev]?.text).filter((t): t is string => !!t);
  return el("figure", { class: "vigil-equity" },
    tail ? el("p", { class: "vigil-equity__split-label" }, `Right of the thin line, dashed: ${PROVISIONAL_LABEL}.`) : null,
    el("div", { class: "vigil-equity__frame" }, chart), legend,
    el("figcaption", { class: "vigil-equity__caption" }, `Solid: final days. Dashed: ${PROVISIONAL_LABEL}. Equity as a multiple of the 10,000 paper stake.`),
    ...liq.map((t) => el("p", { class: "vigil-equity__liq" }, t)));
}

export function skyFrameOf(sky: TomorrowSky, day: string): SkyFrame {
  const bodies = Object.keys(BODY_NAMES).filter((id) => sky.sign[id] !== undefined && sky.deg10[id] !== undefined).map((id) => ({
    id, name: BODY_NAMES[id] ?? id, lon: (sky.sign[id] ?? 0) * 30 + (sky.deg10[id] ?? 0) / 10, lat: null, retro: sky.retro[id] === 1,
  }));
  return { day, bodies, moonPhaseDeg: sky.moon_phase_deg, moonPhaseName: PHASE_NAMES[sky.moon_phase_name] ?? null, f: 0, latKnown: false };
}

export function renderTomorrow(t: LiveTomorrow, assetId: string, ruleId: string, drawSky = true): HTMLElement {
  const a = t.assets[assetId];
  if (!a) return el("p", { class: "placeholder-note" }, "No decision day is listed for this coin.");
  const want = [`astrologer|${ruleId}`, `chance|${ruleId}`, "machine|machine", "chance|machine"];
  const items = want.map((id) => a.players.find((p) => p.id === id)).filter((p) => !!p).map((p) => el("li", { class: "vigil-decision" },
    el("span", { class: "vigil-decision__who" }, playerName(p!.id)), " ",
    el("span", { class: "vigil-decision__pos" }, p!.status === "decided" ? (p!.position ?? "") : p!.status === "pending" ? "not decided yet" : "ended"), " ",
    el("span", { class: "vigil-decision__why" }, p!.status === "decided" ? (p!.text ?? "") : p!.status === "pending" ? `It waits for ${p!.waits_for ?? "a file"}.` : "The Vigil has ended.")));
  const map = el("div", { class: "vigil-sky__map" });
  const box = el("div", { class: "vigil-sky" }, map,
    el("div", { class: "vigil-sky__text" }, el("p", { class: "vigil-sky__day num" }, `Decision day ${a.decision_day_utc}, filled at the ${a.fill}`), el("ul", { class: "vigil-decisions" }, ...items)));
  if (a.sky && drawSky) {
    const frame = skyFrameOf(a.sky, a.decision_day_utc);
    const m = createSkyMap(map, { titleId: "vigil-sky-title", small: true });
    m.setChart(null);
    m.setFrame(frame, skyLabel(frame, "the sky at the decision"));
  }
  return box;
}

export function renderDetectionLine(d: LiveDetection, assetId: string, ruleId: string): HTMLElement {
  const p = d.assets[assetId]?.players.find((x) => x.id === `astrologer|${ruleId}`);
  if (!p) return el("p", { class: "placeholder-note" }, "No final day yet.");
  const vals = p.mde_pct.map((v, i) => ({ v, i })).filter((q): q is { v: number; i: number } => q.v !== null);
  const W = 640, H = 160, pad = 12;
  const hi = Math.max(...vals.map((q) => q.v), 0.0001);
  const n = Math.max(1, p.mde_pct.length - 1);
  const chart = svg("svg", { class: "vigil-mde__svg", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-labelledby": "vigil-mde-title", preserveAspectRatio: "none" });
  chart.append(svg("title", { id: "vigil-mde-title" }, `Detection limit after each final day: ${p.current.display} per day now`));
  chart.append(svg("path", { class: "vigil-mde__line", d: vals.map((q, k) => `${k ? "L" : "M"}${(pad + (q.i / n) * (W - 2 * pad)).toFixed(1)},${(pad + (1 - q.v / hi) * (H - 2 * pad)).toFixed(1)}`).join("") }));
  return el("figure", { class: "vigil-mde" }, el("div", { class: "vigil-mde__frame" }, chart), el("figcaption", {}, p.current.text));
}

export function renderLedger(index: LiveIndex, base: string): HTMLElement {
  return el("dl", { class: "method-list vigil-ledger" }, ...Object.entries(index.assets).flatMap(([a, v]) => [
    el("dt", {}, ASSET_NAMES[a] ?? a),
    el("dd", {}, `Last day with a candle ${v.last_candle_day ?? "none"}; last final day ${v.last_final_day ?? "none"}; ${v.entries} entries; chain tip `,
      el("code", { class: "vigil-ledger__tip" }, v.chain_tip ?? "none"), ". ",
      el("a", { href: liveUrl(base, v.ledger), rel: "noopener noreferrer" }, "The ledger file")),
  ]));
}

function select(id: string, label: string, options: [string, string][], value: string, onChange: (v: string) => void): HTMLElement {
  const s = el("select", { id, class: "select" }, ...options.map(([v, t]) => el("option", { value: v, selected: v === value }, t)));
  s.addEventListener("change", () => onChange(s.value));
  return el("div", { class: "control" }, el("label", { class: "control__label", for: id }, label), s);
}

export function renderLive(root: HTMLElement, view: LiveView, base: string, drawSky = true): void {
  const assetIds = Object.keys(view.assets);
  let asset = assetIds[0] ?? "";
  const first = view.assets[asset];
  if (!first) return;
  let rule = liveRuleIds(first)[0] ?? "";
  let lev = "1";
  const controls = el("div", { class: "vigil-controls" });
  const money = el("div", { class: "vigil-live__money" });
  const tomorrow = el("div", { class: "vigil-live__tomorrow" });
  const detect = el("div", { class: "vigil-live__detect" });
  const draw = (): void => {
    const a = view.assets[asset];
    if (!a) return;
    money.replaceChildren(renderEquityChart(a, rule, lev));
    tomorrow.replaceChildren(view.tomorrow ? renderTomorrow(view.tomorrow, asset, rule, drawSky) : el("p", { class: "placeholder-note" }, "Tomorrow's decisions could not be loaded."));
    detect.replaceChildren(view.detection ? renderDetectionLine(view.detection, asset, rule) : el("p", { class: "placeholder-note" }, "The detection limit could not be loaded."));
  };
  controls.append(
    select("vigil-asset", "Coin", assetIds.map((a) => [a, ASSET_NAMES[a] ?? a]), asset, (v) => { asset = v; draw(); }),
    select("vigil-rule", "Rule", liveRuleIds(first).map((r) => [r, r]), rule, (v) => { rule = v; draw(); }),
    select("vigil-lev", "Leverage (display option)", [["1", "1x"], ["2", "2x"], ["3", "3x"]], lev, (v) => { lev = v; draw(); }),
  );
  const step = (k: number, eyebrow: string, lead: string, body: HTMLElement, more: string, moreBody: HTMLElement[]): HTMLElement =>
    el("article", { class: "vigil-card", "data-step": String(k) }, el("p", { class: "step__eyebrow" }, eyebrow), el("p", { class: "step__lead" }, lead), body,
      el("details", { class: "more" }, el("summary", { class: "more__summary" }, more), el("div", { class: "more__body" }, ...moreBody)));
  root.replaceChildren(
    controls,
    step(0, "The accounts", "Each line is one paper account since the first live day. The dashed end waits for its month's funding file.", money, "How to read it",
      [el("p", {}, "The rule, its Chance twin, the Machine, the Machine's twin and just holding the coin are drawn in a fixed order. Nothing here is a test: the Vigil reports positions and limits, never a ranking."), renderLedger(view.index, base),
        el("p", {}, "Each ledger line carries the hash of the line before it, so changing any past day breaks the chain. Recompute the sha256 of each line without its hash field and compare.")]),
    step(1, "Tomorrow", "The sky at the next decision, and what each player will hold, with its reason.", tomorrow, "How decisions are made",
      [el("p", {}, "Every decision is written into the ledger before the day it trades on. A twin's side comes from a public coin: the first bit of a sha256 hash that anyone can recompute from the message shown.")]),
    step(2, "What it can see so far", "The line shows the smallest daily edge this account's days could reveal. It falls slowly.", detect, "Why so slowly",
      [el("p", {}, "The limit shrinks with the square root of the number of days with an open position: four times as many days halve it.")]),
  );
  draw();
}

// ------------------------------------------------------------------ boot

async function loadLive(index: LiveIndex, base: string): Promise<LiveView> {
  const get = async <T>(path: string, check: (v: unknown) => T | null): Promise<T | null> => {
    const e = fileEntry(index, path);
    return e ? check(await getJson(liveUrl(base, e))) : null;
  };
  const assets: Record<string, LiveAsset> = {};
  for (const a of Object.keys(index.assets)) {
    const doc = await get(`${a}.json`, checkLiveAsset);
    if (doc) assets[a] = doc;
  }
  return { index, assets, tomorrow: await get("tomorrow.json", checkTomorrow), detection: await get("detection.json", checkLiveDetection) };
}

export function initVigil(): void {
  const section = document.getElementById("vigil");
  if (!section) return;
  whenNear(section, () => {
    const base = liveDir();
    void getJson(`${base}index.json`, { cache: "no-cache" }).then(async (index) => {
      const state = vigilState(index);
      section.dataset["vigil"] = state;
      if (state === "not_started") {
        const idx = index as PreliveIndex;
        const e = fileEntry(idx, "detection.json");
        const det = e ? checkPreliveDetection(await getJson(liveUrl(base, e))) : null;
        showPrelive(idx, det);
        return;
      }
      if (state !== "live") {
        byId("vigil-detection").replaceChildren(el("p", { class: "placeholder-note" }, "The Vigil's files could not be read; no number is shown."));
        return;
      }
      const view = await loadLive(index as LiveIndex, base);
      const stamp = byId("vigil-stamp");
      stamp.hidden = !isFixture(view.index, ...Object.values(view.assets), view.tomorrow, view.detection);
      stamp.textContent = FIXTURE_STAMP;
      for (const n of section.querySelectorAll<HTMLElement>("[data-vigil-before]")) n.hidden = true;
      const live = byId("vigil-live");
      clear(live);
      live.hidden = false;
      renderLive(live, view, base);
    });
  });
}
