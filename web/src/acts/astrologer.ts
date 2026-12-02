/**
 * Act 2, The Astrologer speaks (Req 7, 12, 13).
 *
 * Loads astrologer/rules.json, market/dev.json, events/dev.json and sky/index.json one viewport
 * ahead, then the run file of the selection (default: first rule in file order, BTCUSDT, futures,
 * 1x; Req 7.2). The scroll playhead reveals the run day by day; play, pause, jump to end and
 * "follow the scroll" drive the same playhead (Req 5.6). In Reduced-motion mode each Step shows a
 * fixed day instead (Req 18.2). Every number shown is a Display string or an exported day.
 */
import { byId, el } from "../el";
import { addDays, dayIndex } from "../data/dates";
import type { DataError } from "../data/guards";
import type { Loader } from "../data/loader";
import { whenNear } from "../data/loader";
import { assetPlain, buyAndHold, eventById, eventDays, eventsByDay, lastDayAtOrBefore, modePlain, plateWindow, runPath, yearSpan } from "../data/lookup";
import type { EventsFile, LeverageKey, MarketFile, RuleEntry, RunFile, SkyEventEntry, SkyIndex, SkyYear } from "../data/types";
import type { Store } from "../state";
import { createPlayhead, observeSteps } from "../story/scroller";
import { createControls } from "../components/controls";
import { announce } from "../components/live";
import { createMethodPlate } from "../components/method-plate";
import { astrologerScene } from "../components/plate-astrologer";
import { createRunChart, type RunChart } from "../components/run-chart";
import { errorBlock, placeholderBlock } from "../components/status";
import { closeTrace, isTraceOpen, openTrace } from "../components/trace-panel";
import { buildTradeTable } from "../components/trade-table";
import { testRunPanel } from "../components/test-years";
import { createPlayback, type Playback } from "../components/transport";
import { createSkyMap, type SkyMap } from "../components/sky-map";
import { createSkyFollower, type SkyFollower } from "../components/sky-tween";
import { SkySource } from "../data/sky-source";
import { crossed, emitCue } from "../audio/bus";

/** Fixed day of each Step in Reduced-motion mode, as a share of the period (animation state). */
const STEP_SHARE = [0.2, 0.45, 0.7, 1, 1];
const PLAY_MS = 16000;
const WIDE = "(min-width: 960px)";

export interface ActContext {
  loader: Loader;
  store: Store;
}

interface Shared {
  rules: RuleEntry[];
  market: MarketFile;
  events: EventsFile;
  sky: SkyIndex | null;
  skySource?: SkySource | null;
}

export function initAstrologer(ctx: ActContext): void {
  const section = byId("astrologer");
  whenNear(section, () => void start(ctx));
}

async function start(ctx: ActContext): Promise<void> {
  const { loader, store } = ctx;
  const chartMount = byId("astro-chart");
  const fail = (err: DataError): void => {
    chartMount.dataset["state"] = "error";
    chartMount.replaceChildren(errorBlock(err, () => void start(ctx)));
  };
  chartMount.dataset["state"] = "loading";
  const [rules, market, events, sky] = await Promise.all([
    loader.load("astrologer/rules.json", "astral-autopsy/astrologer-rules"),
    loader.load("market/dev.json", "astral-autopsy/market"),
    loader.load("events/dev.json", "astral-autopsy/events"),
    loader.load("sky/index.json", "astral-autopsy/sky-index"),
  ]);
  if (!rules.ok) return fail(rules.error);
  if (!market.ok) return fail(market.error);
  if (!events.ok) return fail(events.error);
  const shared: Shared = { rules: rules.value.rules, market: market.value, events: events.value, sky: sky.ok ? sky.value : null };
  if (shared.rules.length === 0) {
    chartMount.replaceChildren(placeholderBlock("No Astrologer rule is in the data yet."));
    return;
  }
  const sel = store.get();
  if (sel.ruleId === null || !shared.rules.some((r) => r.id === sel.ruleId)) store.set({ ruleId: shared.rules[0]!.id });
  mount(ctx, shared);
}

function mount(ctx: ActContext, shared: Shared): void {
  const { loader, store } = ctx;
  const stage = byId("astro-stage");
  const chartMount = byId("astro-chart");
  const steps = Array.from(byId("astro-steps").querySelectorAll<HTMLElement>(".step"));
  const eventsById = eventById(shared.events.events);
  const rulesById = new Map(shared.rules.map((r) => [r.id, r]));

  // ---- rules list (Req 7.1), in file order
  byId("astro-rules").replaceChildren(
    ...shared.rules.map((r) =>
      el(
        "li",
        { class: "rule-card" },
        el("p", { class: "rule-card__name" }, r.rule_name ?? r.id),
        el("p", { class: "rule-card__id" }, r.id),
        el("p", { class: "rule-card__claim" }, r.claim),
        el("p", { class: "rule-card__source" }, el("span", { class: "rule-card__source-label" }, "Source: "), r.source_text),
      ),
    ),
  );

  // ---- controls: inside the Stage when wide, under the act heading when narrow (design "Layout")
  const controls = createControls({ idPrefix: "astro", rules: shared.rules, store, showLeverage: true });
  const wide = window.matchMedia(WIDE);
  const place = (): void => byId(wide.matches ? "astro-controls-stage" : "astro-controls-flow").append(controls.root);
  place();
  wide.addEventListener("change", place);
  // the sky map of the playhead's day: beside the chart's title when wide, in the chart's foot on phones
  const skyNow = byId("astro-sky-now");
  const placeSky = (): void => {
    if (wide.matches) byId("astro-sky-wide").append(skyNow);
    else byId("astro-foot").prepend(skyNow);
  };
  placeSky();
  wide.addEventListener("change", placeSky);

  // ---- the small sky map of the playhead's day (Req 7.4): the sky in motion, the event's bodies in gold
  let follower: SkyFollower | null = null;
  let skyMap: SkyMap | null = null;
  if (shared.sky) {
    const sm = createSkyMap(byId("astro-sky-wheel"), { titleId: "astro-sky-title", small: true });
    skyMap = sm;
    const source = new SkySource(loader);
    shared.skySource = source;
    void source.init().then(() => sm.setChart(source.chart));
    follower = createSkyFollower(sm, source, () => store.get().motion === "reduced");
  }

  // ---- method plate: how a sky state becomes a window (one real month of the selected rule)
  const plate = createMethodPlate({
    id: "plate-astrologer",
    eyebrow: "How the Astrologer works",
    caption: "The Astrologer reads the sky and opens a position for a fixed window. It never looks at the price.",
    replayLabel: "Play again: how the Astrologer opens a window",
    store,
  });
  byId("astro-plate").append(plate.root);
  // Phones: the plate sits in the page flow above the sticky chart, so the chart never covers it.
  const placePlate = (): void => byId(wide.matches ? "astro-plate" : "astro-plate-flow").append(plate.root);
  placePlate();
  wide.addEventListener("change", placePlate);
  let plateToken = 0;
  const renderPlate = async (current: RunFile): Promise<void> => {
    const my = ++plateToken;
    // The rule's windows do not depend on the mode; the futures run carries every window's trade
    // and reason (in spot mode SHORT windows are held FLAT and leave no trade).
    let r = current;
    const fpath = runPath(current.rule_id, current.asset, "futures");
    if (current.mode !== "futures" && loader.has(fpath)) {
      const fr = await loader.load(fpath, "astral-autopsy/run");
      if (my !== plateToken) return;
      if (fr.ok) r = fr.value;
    }
    const offset = dayIndex(r.dev.start_day, shared.events.start_day);
    const win = plateWindow(r, (id) => {
      const e = eventsById.get(id);
      return e ? e.day - offset : undefined;
    });
    let skyYear: SkyYear | null = null;
    if (win) {
      const year = Number(addDays(r.dev.start_day, win.from).slice(0, 4));
      const path = shared.sky?.years.find((y) => y.year === year)?.path ?? `sky/${year}.json`;
      if (loader.has(path)) {
        const res = await loader.load(path, "astral-autopsy/sky-year");
        if (my !== plateToken) return;
        skyYear = res.ok ? res.value : null;
      }
    }
    const built = astrologerScene({ run: r, ruleName: r.rule_name ?? r.rule_id, windowsText: rulesById.get(r.rule_id)?.windows_text, eventsById, eventOffset: -offset, sky: skyYear });
    if (!built) {
      plate.setMessage("This rule opened no window in the development period, so there is no month to show.");
      plate.setNote(null);
      return;
    }
    plate.setScene(built.scene);
    plate.setNote(built.note);
  };

  // ---- chart, playhead, transport
  let run: RunFile | null = null;
  let lev: LeverageKey = "1";
  let byDay = new Map<number, SkyEventEntry[]>();
  let days: number[] = [];
  let shownEventDay = -2;
  let entryDays: number[] = [];
  let liqDay = -1;
  let lastFrame = 0;
  const dayLabel = byId("astro-day");
  const eventLabel = byId("astro-event");

  const chart: RunChart = createRunChart(chartMount, (trade, opener) => {
    if (!run) return;
    openTrace(trade, {
      run,
      leverage: lev,
      rule: rulesById.get(run.rule_id),
      eventsById,
      sky: shared.sky,
      skySource: shared.skySource ?? null,
      refocus: (id) => {
        if (!chart.focusTrade(id)) document.querySelector<HTMLElement>(`#astro-trades [data-trade-id="${id}"]`)?.focus();
      },
    }, opener);
  });

  const onFrame = (d: number): void => {
    chart.setDay(d);
    if (!run) return;
    // Sound cues follow what the chart has just shown (they never stand for a result):
    // a soft chime when Play passes a trade's entry, a thud when the liquidation mark appears.
    if (d > lastFrame) {
      if (playback.playing && crossed(entryDays, lastFrame, d)) emitCue("chime");
      if (liqDay >= 0 && crossed([liqDay], lastFrame, d)) emitCue("thud");
    }
    lastFrame = d;
    const today = addDays(run.dev.start_day, d);
    dayLabel.textContent = today;
    const evDay = lastDayAtOrBefore(days, d);
    const evs = byDay.get(evDay) ?? [];
    // the event's text leads the map's name only on the event's own day (exported label_text)
    follower?.goTo(today, evDay === d && evs.length ? evs.map((e) => e.label_text).join("; ") : null);
    if (evDay === shownEventDay) return;
    shownEventDay = evDay;
    if (evs.length === 0) {
      eventLabel.textContent = "No sky event yet.";
      skyMap?.setHighlight([]);
      return;
    }
    eventLabel.textContent = `last sky event: ${evs.map((e) => e.label_text).join("; ")}, ${addDays(run.dev.start_day, evDay)}`;
    skyMap?.setHighlight([...new Set(evs.flatMap((e) => e.bodies))]);
  };

  const playback: Playback = createPlayback({
    label: "Playback of the development period",
    frames: 1,
    durationMs: PLAY_MS,
    onFrame,
    followsScroll: true,
  });
  byId("astro-transport").append(playback.root);

  const reduced = (): boolean => store.get().motion === "reduced";
  let T = 1;
  createPlayhead(byId("astro-steps"), (p) => {
    if (!reduced()) playback.setFromScroll(Math.floor(p * (T - 1)));
  });
  const applyStep = (i: number): void => {
    stage.dataset["step"] = String(i);
    if (reduced()) playback.setFromScroll(Math.round((STEP_SHARE[i] ?? 1) * (T - 1)));
  };
  let handle = observeSteps(steps, applyStep, wide.matches ? undefined : "-80% 0px -20% 0px");
  wide.addEventListener("change", () => {
    handle.disconnect();
    handle = observeSteps(steps, applyStep, wide.matches ? undefined : "-80% 0px -20% 0px");
  });
  store.subscribe((n, p) => {
    if (n.motion !== p.motion && n.motion === "reduced" && handle.active >= 0) applyStep(handle.active);
  });

  // ---- run loading by selection
  let token = 0;
  let first = true;
  const equityDetails = byId<HTMLDetailsElement>("astro-equity-table");
  const equityBody = byId("astro-equity-table-body");
  equityDetails.addEventListener("toggle", () => {
    if (equityDetails.open && run && !equityBody.firstChild) equityBody.append(equityTable(run, lev, shared.market));
  });

  const load = async (): Promise<void> => {
    const s = store.get();
    if (s.ruleId === null) return;
    const my = ++token;
    if (isTraceOpen()) closeTrace();
    const path = runPath(s.ruleId, s.asset, s.mode);
    const tradesMount = byId("astro-trades");
    if (!loader.has(path)) {
      run = null;
      chartMount.dataset["state"] = "missing";
      chartMount.replaceChildren(placeholderBlock(`No run was exported for ${s.ruleId} on ${s.asset} in ${s.mode} mode.`));
      tradesMount.replaceChildren();
      plate.setMessage("No run of this rule is in the data, so there is no month to show.");
      plate.setNote(null);
      return;
    }
    chartMount.dataset["state"] = "loading";
    const res = await loader.load(path, "astral-autopsy/run");
    if (my !== token) return;
    if (!res.ok) {
      run = null;
      chartMount.dataset["state"] = "error";
      chartMount.replaceChildren(errorBlock(res.error, () => void load()));
      tradesMount.replaceChildren();
      return;
    }
    const r = res.value;
    run = r;
    lev = r.dev.leverages.includes(s.leverage) ? s.leverage : "1";
    T = r.dev.n_days;
    byDay = eventsByDay(shared.events.events, dayIndex(shared.events.start_day, r.dev.start_day), T);
    days = eventDays(byDay);
    shownEventDay = -2;
    // day indices of the trade entries and of the selected run's liquidation (for the sound cues)
    entryDays = r.dev.trades.map((tr) => dayIndex(tr.entry_day, r.dev.start_day)).filter((i) => i >= 0).sort((a, b) => a - b);
    const liq = r.dev.liquidation[lev];
    liqDay = liq ? dayIndex(liq.day, r.dev.start_day) : -1;
    lastFrame = playback.frame;
    chartMount.dataset["state"] = "ready";
    const bah = buyAndHold(shared.market, r.asset, r.mode);
    chart.setInput({ run: r, market: shared.market, leverage: lev, bah });
    void renderPlate(r);
    playback.setFrames(T);
    onFrame(playback.frame);
    renderTexts(r, lev, rulesById.get(r.rule_id), bah?.caveat_text ?? null);
    tradesMount.replaceChildren(
      buildTradeTable(r, lev, (trade, opener) =>
        openTrace(trade, {
          run: r,
          leverage: lev,
          rule: rulesById.get(r.rule_id),
          eventsById,
          sky: shared.sky,
          skySource: shared.skySource ?? null,
          refocus: (id) => document.querySelector<HTMLElement>(`#astro-trades [data-trade-id="${id}"]`)?.focus(),
        }, opener),
      ),
    );
    equityBody.replaceChildren();
    if (equityDetails.open) equityBody.append(equityTable(r, lev, shared.market));
    const testPanel = testRunPanel(r.test, lev, `“${r.rule_name ?? r.rule_id}”`);
    byId("astro-test").replaceChildren(...(testPanel ? [testPanel] : []));
    if (!first) announce(r.dev.summary[lev]?.text ?? r.dev.alt_text[lev]);
    first = false;
  };
  store.subscribe((n, p) => {
    if (n.ruleId !== p.ruleId || n.asset !== p.asset || n.mode !== p.mode || n.leverage !== p.leverage) void load();
  });
  void load();
}

function setText(id: string, text: string | null | undefined): void {
  const node = byId(id);
  node.textContent = text ?? "";
  node.hidden = !text;
  const box = document.getElementById(`${id}-box`);
  if (box) box.hidden = !text;
}

function renderTexts(run: RunFile, lev: LeverageKey, rule: RuleEntry | undefined, caveat: string | null): void {
  const dev = run.dev;
  setText("astro-windows", rule?.windows_text);
  setText("astro-claim", rule?.claim);
  setText(
    "astro-spot-note",
    run.mode === "spot" && dev.spot_mapped ? "Spot can only buy or stay out: the rule's bets on a fall (SHORT) are spent out of the market (FLAT)." : null,
  );
  setText("astro-caveat", caveat);
  setText("astro-caveat-step", caveat);
  const liq = dev.liquidation[lev];
  setText("astro-liquidation", liq ? liq.text : null);
  setText("astro-liquidation-step", liq ? liq.text : null);
  const sum = dev.summary[lev];
  setText("astro-summary", sum?.text);
  setText("astro-untestable", dev.untestable ? dev.untestable_text : null);
  const list = byId("astro-figures");
  list.replaceChildren();
  const main = byId("astro-figure-main");
  main.replaceChildren();
  if (sum) {
    main.append(el("dt", {}, "Score for steady gains (Sharpe ratio)"), el("dd", { class: "num" }, sum.sharpe_display));
    const pairs: [string, string | undefined][] = [
      ["Score for steady gains (Sharpe ratio)", sum.sharpe_display],
      ["Total gain or loss", sum.total_return_display],
      ["Worst fall from a high point (drawdown)", sum.max_drawdown_display],
      ["Money at the end (×1 = start)", sum.final_equity_display],
      ["Trades", String(sum.trade_count)],
    ];
    for (const [k, v] of pairs) if (v !== undefined) list.append(el("dt", {}, k), el("dd", { class: "num" }, v));
  }
  const name = run.rule_name ?? run.rule_id;
  const years = yearSpan(dev.start_day, dev.n_days);
  byId("astro-chart-title").replaceChildren(
    el("span", { class: "chart-title__long" }, `Your money if you had followed the Astrologer's “${name}” rule (${assetPlain(run.asset)}, ${years})`),
    el("span", { class: "chart-title__short" }, `Your money with “${name}” (${assetPlain(run.asset)}, ${years})`),
  );
  byId("astro-caption-title").textContent = `${modePlain(run.mode)}, ${lev === "1" ? "no leverage (1x)" : `leverage ${lev}x`}`;
}

const POS_WORD: Record<number, string> = { 1: "LONG", 0: "FLAT", [-1]: "SHORT" };

/** "Show as table" for the chart (Req 19.5): exported values with their declared decimals. */
function equityTable(run: RunFile, lev: LeverageKey, market: MarketFile): HTMLTableElement {
  const dev = run.dev;
  const closes = market.assets[run.asset]?.close ?? [];
  const off = dayIndex(dev.start_day, market.start_day);
  const eq = dev.equity[lev] ?? [];
  const bah = buyAndHold(market, run.asset, run.mode)?.equity ?? [];
  const held: number[] = new Array<number>(dev.n_days).fill(0);
  for (const [s, len, code] of dev.held) for (let i = s; i < s + len && i < held.length; i++) held[i] = code;
  const tbody = el("tbody");
  for (let i = 0; i < dev.n_days; i++) {
    const c = closes[i + off];
    const e = eq[i];
    const b = bah[i];
    tbody.append(
      el(
        "tr",
        {},
        el("th", { scope: "row", class: "num" }, addDays(dev.start_day, i)),
        el("td", { class: "num" }, c === undefined ? "—" : c.toFixed(2)),
        el("td", {}, POS_WORD[held[i] ?? 0] ?? ""),
        el("td", { class: "num" }, e === undefined ? "—" : e.toFixed(4)),
        el("td", { class: "num" }, b === undefined ? "—" : b.toFixed(4)),
      ),
    );
  }
  return el(
    "table",
    { class: "data-table" },
    el("caption", {}, `${run.rule_name ?? run.rule_id} on ${assetPlain(run.asset)} (${modePlain(run.mode)}, ${lev}x): each day's closing price in US dollars, the bet held, and the money as a multiple of the start (1 = what you started with), for the rule and for just holding the coin`),
    el(
      "thead",
      {},
      el(
        "tr",
        {},
        ...["Day (UTC)", "Closing price", "Bet held", `Money with the rule at ${lev}x`, "Just holding the coin (reference only)"].map((h) => el("th", { scope: "col" }, h)),
      ),
    ),
    tbody,
  );
}
