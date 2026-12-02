/**
 * Act 1, The Summoning (Req 6).
 *
 * Steps: 0 the map, 1 your sky (date input, body list), 2 the Moon, 3 the oracles,
 * 4 the sky over the price. Everything shown is looked up from sky/index.json, sky/chart.json,
 * sky/<year>.json, market/dev.json and events/dev.json.
 *
 * The sky map starts at the chosen day and, while motion is on and the visitor has not paused it,
 * moves on one day per --d-sky-day, gliding between the exported midnights (data/sky-frames.ts).
 * In Reduced-motion mode it stays on the chosen day and jumps only when the day is changed.
 */
import { byId, el, glyph } from "../el";
import { addDays, clampDay, dayIndex, dayNumber, isDay, todayUtc, yearOf } from "../data/dates";
import type { DataError } from "../data/guards";
import type { Loader } from "../data/loader";
import { whenNear } from "../data/loader";
import { marketExtent, phaseLabel } from "../data/lookup";
import { skyLabel } from "../data/sky-frames";
import { SkySource } from "../data/sky-source";
import type { SkyIndex, SkyYear } from "../data/types";
import { formatBodyLine } from "../format";
import type { Store } from "../state";
import { observeSteps } from "../story/scroller";
import { createSkyPrice, buildPriceTable } from "../components/sky-price";
import { createSkyMap, type SkyFocus, type SkyMap } from "../components/sky-map";
import { errorBlock } from "../components/status";
import { tokenMs } from "../components/tokens";

const PRICE_ASSET = "BTCUSDT";

export interface SummoningContext {
  loader: Loader | null;
  manifestError: DataError | null;
  store: Store;
  retryBoot: () => void;
}

interface Dom {
  stage: HTMLElement;
  wheelFigure: HTMLElement;
  priceFigure: HTMLElement;
  wheelMount: HTMLElement;
  priceMount: HTMLElement;
  instant: HTMLElement;
  frame: HTMLElement;
  pause: HTMLButtonElement;
  date: HTMLInputElement;
  notice: HTMLElement;
  bodyList: HTMLUListElement;
  moonLine: HTMLElement;
  priceTable: HTMLDetailsElement;
  priceTableBody: HTMLElement;
  steps: HTMLElement[];
}

function dom(): Dom {
  const section = byId("summoning");
  return {
    stage: byId("summoning-stage"),
    wheelFigure: byId("wheel-figure"),
    priceFigure: byId("price-figure"),
    wheelMount: byId("wheel-mount"),
    priceMount: byId("price-mount"),
    instant: byId("sky-instant"),
    frame: byId("sky-frame"),
    pause: byId<HTMLButtonElement>("wheel-pause"),
    date: byId<HTMLInputElement>("sky-date"),
    notice: byId("sky-notice"),
    bodyList: byId("body-list") as HTMLUListElement,
    moonLine: byId("moon-line"),
    priceTable: byId("price-table") as HTMLDetailsElement,
    priceTableBody: byId("price-table-body"),
    steps: Array.from(section.querySelectorAll<HTMLElement>(".step")),
  };
}

let skyMap: SkyMap | null = null;
let stepsBound = false;
let showDay: ((requested: string) => void) | null = null;

/** The moving sky: the fractional day shown, the last covered day, and the animation loop. */
interface Clock {
  source: SkySource | null;
  t: number;
  end: number;
  shownDay: string;
  label: string;
  raf: number;
  last: number;
  visible: boolean;
}
const clock: Clock = { source: null, t: 0, end: 0, shownDay: "", label: "Sky map", raf: 0, last: 0, visible: true };

export function initSummoning(ctx: SummoningContext): void {
  const d = dom();
  if (!skyMap) skyMap = createSkyMap(d.wheelMount, { titleId: "sky-map-title", describedBy: "body-list" });
  const map = skyMap;

  initPause(d, ctx.store);
  if (!stepsBound) {
    bindSteps(d, map);
    bindVisibility(d, ctx.store);
    stepsBound = true;
  }

  if (!ctx.loader) {
    const err = ctx.manifestError ?? { kind: "network", path: "manifest.json", message: "manifest.json: the file could not be loaded." };
    d.bodyList.replaceChildren(el("li", { class: "body-list__error" }, errorBlock(err, ctx.retryBoot)));
    d.bodyList.setAttribute("aria-busy", "false");
    d.instant.textContent = "The sky could not be summoned";
    return;
  }
  const loader = ctx.loader;
  const m = loader.manifest;
  d.frame.textContent = "as seen from Earth";
  const frameDetail = document.getElementById("sky-frame-detail");
  if (frameDetail) frameDetail.textContent = m.sky.frame;

  // ---- the Visitor date (Req 6.4–6.6, 6.11)
  const first = m.sky.covered_start_day;
  const last = m.sky.covered_end_day;
  d.date.min = first;
  d.date.max = last;
  clock.end = dayNumber(last);

  const source = new SkySource(loader);
  clock.source = source;
  void source.init().then((err) => {
    if (err || !source.index) {
      showSkyError(d, err ?? { kind: "missing", path: "sky/index.json", message: "sky/index.json could not be read." }, () => initSummoning(ctx));
      return;
    }
    const index = source.index;
    map.setChart(source.chart, index.signs);
    showDay = (requested: string): void => {
      const c = clampDay(requested, first, last);
      d.date.value = c.day;
      ctx.store.set({ visitorDay: requested });
      showNotice(d, c.requested, c.day, c.clamped, first, last);
      void renderDay(d, loader, index, c.day, () => showDay?.(requested));
      // the map starts again at the chosen day
      clock.t = dayNumber(c.day);
      clock.shownDay = "";
      void source.ensure(c.day, c.day < last ? addDays(c.day, 1) : c.day).then(() => {
        drawSky(d, map);
        syncLoop(d, ctx.store);
      });
    };
    d.date.disabled = false;
    if (!d.date.dataset["bound"]) {
      d.date.dataset["bound"] = "1";
      d.date.addEventListener("change", () => {
        const v = d.date.value;
        if (isDay(v)) showDay?.(v);
      });
    }
    showDay(ctx.store.get().visitorDay ?? todayUtc(new Date()));
  });

  // ---- the sky over the price, loaded one viewport ahead of its Step (Req 22.4)
  const priceStep = d.steps[4];
  if (priceStep) whenNear(priceStep, () => loadPrice(d, loader));
}

/** Draw the frame at clock.t; the readout and the accessible name change once per day. */
function drawSky(d: Dom, map: SkyMap): void {
  const source = clock.source;
  if (!source) return;
  const frame = source.frameAt(clock.t);
  if (!frame) return; // the next year is still loading: keep the last frame
  const day = frame.day;
  if (day !== clock.shownDay) {
    clock.shownDay = day;
    d.instant.textContent = `Sky on ${day} (UTC)`;
    d.frame.textContent = frame.latKnown ? "as seen from Earth" : "as seen from Earth; planets drawn on the Sun's path";
    clock.label = `Sky map, ${skyLabel(source.snapshot(day) ?? frame)}`;
    // prefetch the coming days' year file
    if (dayNumber(day) < clock.end) void source.ensure(addDays(day, 1), addDays(day, Math.min(2, clock.end - dayNumber(day))));
  }
  map.setFrame(frame, clock.label);
}

function moving(d: Dom, store: Store): boolean {
  return store.get().motion !== "reduced" && d.stage.dataset["wheel"] !== "paused" && clock.visible && !document.hidden;
}

/** Start or stop the animation loop to match the motion setting, the pause control and visibility. */
function syncLoop(d: Dom, store: Store): void {
  const map = skyMap;
  if (!map) return;
  const want = moving(d, store) && clock.t < clock.end;
  if (want && !clock.raf) {
    clock.last = performance.now();
    const tick = (now: number): void => {
      const dayMs = Math.max(1, tokenMs("--d-sky-day"));
      clock.t = Math.min(clock.end, clock.t + (now - clock.last) / dayMs);
      clock.last = now;
      drawSky(d, map);
      if (!moving(d, store) || clock.t >= clock.end) {
        clock.raf = 0;
        return;
      }
      clock.raf = requestAnimationFrame(tick);
    };
    clock.raf = requestAnimationFrame(tick);
  } else if (!want && clock.raf) {
    cancelAnimationFrame(clock.raf);
    clock.raf = 0;
  }
}

function bindVisibility(d: Dom, store: Store): void {
  if ("IntersectionObserver" in window) {
    const io = new IntersectionObserver((entries) => {
      clock.visible = entries.some((e) => e.isIntersecting);
      syncLoop(d, store);
    });
    io.observe(d.stage);
  }
  document.addEventListener("visibilitychange", () => syncLoop(d, store));
  store.subscribe((n, p) => {
    if (n.motion !== p.motion) {
      // Reduced motion: back to the chosen day, no continuous motion
      if (n.motion === "reduced" && skyMap && clock.source) {
        const v = d.date.value;
        if (isDay(v)) {
          clock.t = dayNumber(v);
          clock.shownDay = "";
          drawSky(d, skyMap);
        }
      }
      syncLoop(d, store);
    }
  });
}

function initPause(d: Dom, store: Store): void {
  const label = d.pause.querySelector(".pause-control__label");
  const sync = (): void => {
    const reduced = store.get().motion === "reduced";
    const paused = d.stage.dataset["wheel"] === "paused";
    d.pause.disabled = reduced;
    d.pause.setAttribute("aria-pressed", paused || reduced ? "true" : "false");
    if (label) label.textContent = reduced ? "Motion is off" : paused ? "Let the sky move on" : "Pause the moving sky";
  };
  if (!d.pause.dataset["bound"]) {
    d.pause.dataset["bound"] = "1";
    d.pause.addEventListener("click", () => {
      d.stage.dataset["wheel"] = d.stage.dataset["wheel"] === "paused" ? "turning" : "paused";
      sync();
      syncLoop(d, store);
    });
    store.subscribe((n, p) => {
      if (n.motion !== p.motion) sync();
    });
  }
  sync();
}

function bindSteps(d: Dom, map: SkyMap): void {
  const focus: SkyFocus[] = ["signs", "bodies", "moon", "dim", "dim"];
  const apply = (i: number): void => {
    d.stage.dataset["view"] = i >= 4 ? "price" : "wheel";
    d.stage.dataset["step"] = String(i);
    map.setFocus(focus[i] ?? "none");
  };
  // First Step state at once, so an anchor link lands on a defined Stage (Req 5.5).
  d.priceFigure.hidden = false;
  apply(0);
  // Desktop: the middle of the viewport. Below 960 px the Stage covers the top of the screen,
  // so the trigger line is the middle of the text area under it (see web/DECISIONS.md).
  const wide = window.matchMedia("(min-width: 960px)");
  let handle = observeSteps(d.steps, apply, wide.matches ? undefined : "-80% 0px -20% 0px");
  wide.addEventListener("change", () => {
    handle.disconnect();
    handle = observeSteps(d.steps, apply, wide.matches ? undefined : "-80% 0px -20% 0px");
  });
}

function showNotice(d: Dom, requested: string, shown: string, side: "before" | "after" | null, first: string, last: string): void {
  if (side === null) {
    d.notice.hidden = true;
    d.notice.textContent = "";
    return;
  }
  d.notice.hidden = false;
  d.notice.textContent =
    side === "before"
      ? `You asked for the sky of ${requested}. The snapshots begin on ${first}, so the map shows ${shown}.`
      : `You asked for the sky of ${requested}. The snapshots end on ${last}, so the map shows ${shown}.`;
}

function showSkyError(d: Dom, error: DataError, retry: () => void): void {
  d.bodyList.replaceChildren(el("li", { class: "body-list__error" }, errorBlock(error, retry)));
  d.bodyList.setAttribute("aria-busy", "false");
  d.instant.textContent = "The sky could not be summoned";
}

let renderToken = 0;

/** The words for the chosen day: the body list and the Moon's line (the map moves on; these stay). */
async function renderDay(d: Dom, loader: Loader, index: SkyIndex, day: string, retry: () => void): Promise<void> {
  const token = ++renderToken;
  const year = yearOf(day);
  const entry = index.years.find((y) => y.year === year);
  if (!entry) {
    showSkyError(d, { kind: "missing", path: `sky/${year}.json`, message: `sky/index.json lists no sky file for ${year}.` }, retry);
    return;
  }
  d.bodyList.setAttribute("aria-busy", "true");
  const res = await loader.load(entry.path, "astral-autopsy/sky-year");
  if (token !== renderToken) return; // a newer date was picked meanwhile
  if (!res.ok) {
    showSkyError(d, res.error, retry);
    return;
  }
  const sky = res.value;
  const i = dayIndex(day, sky.start_day);
  if (i < 0 || i >= sky.n_days) {
    showSkyError(d, { kind: "shape", path: entry.path, message: `${entry.path}: no snapshot for ${day}.` }, retry);
    return;
  }
  const signNames = index.signs.map((s) => s.name);
  const bodies = readBodies(index, sky, i);
  if (!bodies) {
    showSkyError(d, { kind: "shape", path: entry.path, message: `${entry.path}: a body's sign or degree is missing or out of range for ${day}.` }, retry);
    return;
  }

  // Announce date changes made with the control (Req 19.7); not the first, automatic render.
  if (token > 1) {
    const live = document.getElementById("live");
    if (live) live.textContent = `Sky at ${sky.instant_utc.slice(0, 5)} UTC on ${day}, ${loader.manifest.sky.frame}.`;
  }
  const phaseDeg = sky.moon_phase_deg[i];
  const phaseName = phaseLabel(index.moon_phase_names[sky.moon_phase_name[i] ?? -1]);

  // Text equivalents (Req 6.10, 19.9)
  d.bodyList.replaceChildren(
    ...bodies.map((b) =>
      el(
        "li",
        { class: `body-list__item${b.retro ? " is-retro" : ""}` },
        glyph(`body-${b.id}`, { class: "glyph glyph--inline" }),
        el("span", { class: "body-list__text" }, formatBodyLine(b.name, b.retro, b.sign, b.deg10, signNames)),
      ),
    ),
  );
  d.bodyList.setAttribute("aria-busy", "false");

  d.moonLine.textContent =
    phaseDeg !== undefined && phaseName !== undefined
      ? `On ${day}: ${phaseName}, ${phaseDeg}° from the Sun along the zodiac.`
      : `The Moon's phase for ${day} is not in the data.`;
}

interface ReadBody {
  id: string;
  name: string;
  retro: boolean;
  sign: number;
  deg10: number;
}

/** Look up every body of the index for day i; null when a value is missing or out of range. */
function readBodies(index: SkyIndex, sky: SkyYear, i: number): ReadBody[] | null {
  const out: ReadBody[] = [];
  for (const b of index.bodies) {
    const sign = sky.sign[b.id]?.[i];
    const deg10 = sky.deg10[b.id]?.[i];
    if (sign === undefined && deg10 === undefined) continue; // body not exported (Req 6.2 "where the data contains them")
    if (sign === undefined || deg10 === undefined) return null;
    if (!Number.isInteger(sign) || sign < 0 || sign > 11 || !Number.isInteger(deg10) || deg10 < 0 || deg10 > 299) return null;
    out.push({ id: b.id, name: b.name, retro: sky.retro[b.id]?.[i] === 1, sign, deg10 });
  }
  return out;
}

let priceLoaded = false;

function loadPrice(d: Dom, loader: Loader): void {
  if (priceLoaded) return;
  priceLoaded = true;
  d.priceMount.dataset["state"] = "loading";
  void Promise.all([
    loader.load("market/dev.json", "astral-autopsy/market"),
    loader.load("events/dev.json", "astral-autopsy/events"),
  ]).then(([market, events]) => {
    if (!market.ok || !events.ok) {
      const err = !market.ok ? market.error : !events.ok ? events.error : null;
      if (err) {
        d.priceMount.replaceChildren(
          errorBlock(err, () => {
            priceLoaded = false;
            loadPrice(d, loader);
          }),
        );
      }
      d.priceMount.dataset["state"] = "error";
      return;
    }
    if (!market.value.assets[PRICE_ASSET] || !marketExtent(market.value, PRICE_ASSET)) {
      d.priceMount.replaceChildren(
        errorBlock({ kind: "shape", path: "market/dev.json", message: `market/dev.json: no ${PRICE_ASSET} prices.` }, null),
      );
      return;
    }
    createSkyPrice(d.priceMount, market.value, events.value, {
      asset: PRICE_ASSET,
      periodLabel: "development period 2020–2023",
    });
    d.priceMount.dataset["state"] = "ready";
    d.priceTable.addEventListener(
      "toggle",
      () => {
        if (d.priceTable.open && !d.priceTableBody.firstChild) {
          d.priceTableBody.append(buildPriceTable(market.value, events.value, PRICE_ASSET));
        }
      },
    );
  });
}
