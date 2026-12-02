/**
 * Act 4, Chance enters (Req 9). For the selected rule, asset and mode at 1x: the exported Chance
 * cloud (Canvas, revealed in batches, static afterwards), the rule's own curve and buy-and-hold on
 * top, the histogram of null Sharpe values with the real marker, the rank sentence and p display
 * string, and the method text, all from the Chance file. Untestable Tests show their exported
 * reason instead (Req 9.7). The Leverage option never changes anything here (Req 9.8, 13.4).
 */
import { byId, el } from "../el";
import type { Loader } from "../data/loader";
import { whenNear } from "../data/loader";
import { assetPlain, availability, chancePath, machineChancePath, modePlain, runPath, yearSpan } from "../data/lookup";
import type { Asset, ChanceFile, Mode, RuleEntry } from "../data/types";
import type { Store } from "../state";
import { observeSteps } from "../story/scroller";
import { createCloud, type CloudView } from "../components/cloud";
import { createControls } from "../components/controls";
import { createHistogram, histogramTable, type Histogram } from "../components/histogram";
import { chanceView, type AstroState } from "./chance-view";
import { announce } from "../components/live";
import { createMethodPlate } from "../components/method-plate";
import { chanceScene } from "../components/plate-chance";
import { errorBlock, placeholderBlock } from "../components/status";
import { createPlayback, type Playback } from "../components/transport";
import { testChancePanel } from "../components/test-years";

const WIDE = "(min-width: 960px)";

export interface ChanceContext {
  loader: Loader;
  store: Store;
}

export function initChance(ctx: ChanceContext): void {
  whenNear(byId("chance"), () => void start(ctx));
}

async function start(ctx: ChanceContext): Promise<void> {
  const { loader } = ctx;
  const cloudMount = byId("chance-cloud");
  const res = await loader.load("astrologer/rules.json", "astral-autopsy/astrologer-rules");
  if (!res.ok) {
    cloudMount.replaceChildren(errorBlock(res.error, () => void start(ctx)));
    return;
  }
  const rules = res.value.rules;
  if (rules.length === 0) {
    cloudMount.replaceChildren(placeholderBlock("No Astrologer rule is in the data yet."));
    return;
  }
  const s = ctx.store.get();
  if (s.ruleId === null || !rules.some((r) => r.id === s.ruleId)) ctx.store.set({ ruleId: rules[0]!.id });
  mount(ctx, rules);
}

function mount(ctx: ChanceContext, rules: RuleEntry[]): void {
  const { loader, store } = ctx;
  const stage = byId("chance-stage");
  const cloudMount = byId("chance-cloud");
  const histMount = byId("chance-histogram");
  const steps = Array.from(byId("chance-steps").querySelectorAll<HTMLElement>(".step"));

  const controls = createControls({ idPrefix: "chance", rules, store, showLeverage: false });
  const wide = window.matchMedia(WIDE);
  const place = (): void => byId(wide.matches ? "chance-controls-stage" : "chance-controls-flow").append(controls.root);
  place();
  wide.addEventListener("change", place);

  // Machine step (Req 9.6, 27.7): the Machine's own Chance for the selected coin and market, from its Chance file.
  const machineBox = byId("chance-machine");
  const machineDetails = byId("chance-machine-details");
  const mhistMount = byId("chance-mhist");
  const mtableDetails = byId<HTMLDetailsElement>("chance-mtable");
  const mtableBody = byId("chance-mtable-body");
  const MACHINE_WORDS = { one: "fake machine", many: "fake machines" };
  let mhist: Histogram | null = null;
  let machineCurrent: ChanceFile | null = null;
  mtableDetails.addEventListener("toggle", () => {
    if (mtableDetails.open && machineCurrent && !mtableBody.firstChild) {
      mtableBody.append(histogramTable(machineCurrent.dev, MACHINE_WORDS) ?? placeholderBlock("No histogram for this Test."));
    }
  });
  let machineToken = 0;
  const renderMachine = async (): Promise<void> => {
    const my = ++machineToken;
    const s = store.get();
    const para = (cls: string, text: string): HTMLElement => el("p", { class: cls }, text);
    machineDetails.replaceChildren();
    mhist?.destroy();
    mhist = null;
    machineCurrent = null;
    mtableBody.replaceChildren();
    set("chance-mhist-rank", null);
    set("chance-mhist-p", null);
    byId("chance-mhist-title").textContent = "How the fake machines scored";
    const noHist = (text: string): void => {
      mhistMount.replaceChildren(placeholderBlock(text));
    };
    if (availability(loader.manifest, "chance_machine") !== "built") {
      const t = "The Machine has not been built yet, so its own crowd of fakes (the same training on shuffled price moves, called label-shuffled retraining) has not gathered.";
      machineBox.replaceChildren(para("step__summary", t));
      noHist(t);
      return;
    }
    const path = machineChancePath(s.asset, s.mode);
    if (!loader.has(path)) {
      const t = `No Chance file of the Machine was exported for ${assetPlain(s.asset)} in ${s.mode} mode.`;
      machineBox.replaceChildren(placeholderBlock(t));
      noHist(t);
      return;
    }
    const res = await loader.load(path, "astral-autopsy/chance");
    if (my !== machineToken) return;
    if (!res.ok) {
      machineBox.replaceChildren(errorBlock(res.error, () => void renderMachine()));
      mhistMount.replaceChildren(errorBlock(res.error, () => void renderMachine()));
      return;
    }
    const d = res.value.dev;
    machineCurrent = res.value;
    machineBox.replaceChildren(para("step__summary", d.rank_text ?? d.untestable_text ?? ""));
    const pText = d.p_display ? `Chance that a fake machine does at least as well (one-sided p): ${d.p_display}` : null;
    machineDetails.replaceChildren(
      ...(pText ? [para("num", pText)] : []),
      ...(d.median_display ? [para("num", `The middle fake machine's score (median Sharpe ratio): ${d.median_display}`)] : []),
      para("step__quote", d.method_text),
      el("p", {}, `${assetPlain(s.asset)}, ${modePlain(s.mode)}, no leverage (1x). The Machine's own act, with its horoscope and its in-sample curve, is act III.`),
    );
    if (d.untestable || !d.histogram) {
      noHist(d.untestable_text ?? "This Test has no Chance histogram in the data.");
      return;
    }
    byId("chance-mhist-title").textContent = `How the ${d.n_null} fake machines scored (${assetPlain(s.asset)}, ${modePlain(s.mode)}, 1x)`;
    set("chance-mhist-rank", d.rank_text);
    set("chance-mhist-p", pText);
    mhist = createHistogram(mhistMount, d, d.real_sharpe_display ? `The Machine: ${d.real_sharpe_display}` : "The Machine", MACHINE_WORDS);
    if (mtableDetails.open) mtableBody.append(histogramTable(d, MACHINE_WORDS) ?? placeholderBlock("No histogram for this Test."));
  };

  // ---- method plate: how Chance makes one shifted calendar
  const plate = createMethodPlate({
    id: "plate-chance",
    eyebrow: "How Chance works",
    caption: "A fake astrologer keeps the rule's bets and slides them to other dates. A thousand slides make the pale crowd.",
    replayLabel: "Play again: how Chance slides a calendar",
    store,
  });
  byId("chance-plate").append(plate.root);
  const placePlate = (): void => byId(wide.matches ? "chance-plate" : "chance-plate-flow").append(plate.root);
  placePlate();
  wide.addEventListener("change", placePlate);
  let plateToken = 0;
  const renderPlate = async (file: ChanceFile, ruleId: string, asset: Asset, mode: Mode): Promise<void> => {
    const my = ++plateToken;
    const rpath = runPath(ruleId, asset, mode);
    if (!loader.has(rpath)) {
      plate.setMessage("No run of this rule is in the data, so there is no calendar to slide.");
      plate.setNote(null);
      return;
    }
    const [run, market] = await Promise.all([
      loader.load(rpath, "astral-autopsy/run"),
      loader.load("market/dev.json", "astral-autopsy/market"),
    ]);
    if (my !== plateToken) return;
    const built = run.ok && market.ok ? chanceScene({ chance: file, run: run.value, market: market.value }) : null;
    if (!built) {
      plate.setMessage("The data for this plate could not be read.");
      plate.setNote(null);
      return;
    }
    plate.setScene(built.scene);
    plate.setNote(built.note);
  };

  let cloud: CloudView | null = null;
  let hist: Histogram | null = null;
  let revealedOnce = false;
  const playback: Playback = createPlayback({
    label: "Reveal of the Chance cloud",
    frames: 1,
    durationMs: 1600,
    onFrame: (f) => cloud?.setFrame(f),
    followsScroll: false,
  });
  byId("chance-transport").append(playback.root);

  const reduced = (): boolean => store.get().motion === "reduced";
  const reveal = (): void => {
    if (!cloud) return;
    revealedOnce = true;
    if (reduced()) playback.jumpTo(cloud.batches);
    else {
      playback.jumpTo(0);
      playback.play();
    }
  };

  let astroState: AstroState = "ok";
  let stepNow = -1;
  const syncView = (): void => {
    stage.dataset["view"] = chanceView(Math.max(0, stepNow), astroState);
  };
  const applyStep = (i: number): void => {
    stage.dataset["step"] = String(i);
    stepNow = i;
    syncView();
    if (!revealedOnce) reveal();
  };
  let handle = observeSteps(steps, applyStep, wide.matches ? undefined : "-80% 0px -20% 0px");
  wide.addEventListener("change", () => {
    handle.disconnect();
    handle = observeSteps(steps, applyStep, wide.matches ? undefined : "-80% 0px -20% 0px");
  });

  const levNote = byId("chance-lev-note");
  const syncLev = (): void => {
    const s = store.get();
    levNote.hidden = !(s.mode === "futures" && s.leverage !== "1");
  };

  const set = (id: string, text: string | null | undefined): void => {
    const n = byId(id);
    n.textContent = text ?? "";
    n.hidden = !text;
    const box = document.getElementById(`${id}-box`);
    if (box) box.hidden = !text;
  };

  let token = 0;
  let first = true;
  // The test years, opened once (export R30): small panels under the development chart.
  const renderTestYears = async (file: ChanceFile, ruleName: string, asset: Asset, mode: Mode, my: number): Promise<void> => {
    const mount = byId("chance-test");
    const astro = testChancePanel(file.test, "chance-test-astro", `Astrologer: ${ruleName}`, "pale lines: fake astrologers");
    const mpath = machineChancePath(asset, mode);
    let machine: HTMLElement | null = null;
    if (astro && loader.has(mpath)) {
      const m = await loader.load(mpath, "astral-autopsy/chance");
      if (my !== token) return;
      if (m.ok) machine = testChancePanel(m.value.test, "chance-test-machine", "The Machine", "pale lines: fake machines");
    }
    if (my !== token) return;
    if (machine) {
      const h = machine.querySelector(".test-years__title");
      if (h) h.textContent = "The Machine on the same coin and market, 2024–2026";
    }
    mount.replaceChildren(...[astro, machine].filter((x): x is HTMLElement => x !== null));
  };
  const tableDetails = byId<HTMLDetailsElement>("chance-table");
  const tableBody = byId("chance-table-body");
  let current: ChanceFile | null = null;
  tableDetails.addEventListener("toggle", () => {
    if (tableDetails.open && current && !tableBody.firstChild) {
      const t = histogramTable(current.dev);
      tableBody.append(t ?? placeholderBlock("No histogram for this Test."));
    }
  });

  const load = async (): Promise<void> => {
    const s = store.get();
    if (s.ruleId === null) return;
    const my = ++token;
    syncLev();
    const path = chancePath(s.ruleId, s.asset, s.mode);
    cloud?.destroy();
    hist?.destroy();
    cloud = null;
    hist = null;
    current = null;
    tableBody.replaceChildren();
    const ruleName = rules.find((r) => r.id === s.ruleId)?.rule_name ?? s.ruleId;
    byId("chance-caption-title").textContent = `Gold line: the Astrologer's “${ruleName}” rule on ${assetPlain(s.asset)}, ${modePlain(s.mode)}, no leverage (1x)`;
    byId("chance-cloud-title").textContent = "Fake astrologers: the same trades on random dates";
    byId("chance-hist-title").textContent = "How the fake astrologers scored";
    if (!loader.has(path)) {
      astroState = "missing";
      byId("chance-test").replaceChildren();
      syncView();
      byId("chance-missing").replaceChildren(placeholderBlock(`No Chance file was exported for ${s.ruleId} on ${s.asset} in ${s.mode} mode.`));
      for (const id of ["chance-method", "chance-count", "chance-rank", "chance-p", "chance-median", "chance-caveat", "chance-rank-step", "chance-p-step"]) set(id, null);
      plateToken++;
      plate.setMessage("No Chance file of this rule is in the data, so there is no calendar to slide.");
      plate.setNote(null);
      return;
    }
    cloudMount.dataset["state"] = "loading";
    const res = await loader.load(path, "astral-autopsy/chance");
    if (my !== token) return;
    if (!res.ok) {
      astroState = "missing";
      syncView();
      byId("chance-missing").replaceChildren(errorBlock(res.error, () => void load()));
      plateToken++;
      plate.setMessage("The Chance file could not be read.");
      plate.setNote(null);
      return;
    }
    const file = res.value;
    current = file;
    void renderTestYears(file, ruleName, s.asset, s.mode, my);
    const dev = file.dev;
    set("chance-method", dev.method_text);
    if (dev.untestable || !dev.cloud || !dev.histogram) {
      astroState = "untestable";
      syncView();
      byId("chance-untestable-text").textContent = dev.untestable_text ?? "This Test has no Chance comparison in the data.";
      for (const id of ["chance-count", "chance-rank", "chance-p", "chance-median", "chance-caveat", "chance-rank-step", "chance-p-step"]) set(id, null);
      set("chance-untestable-step", dev.untestable_text);
      playback.setFrames(1);
      plateToken++;
      plate.setMessage(dev.untestable_text ?? "This rule never changes position here, so sliding its calendar changes nothing.");
      plate.setNote(null);
      return;
    }
    void renderPlate(file, s.ruleId, s.asset, s.mode);
    set("chance-untestable-step", null);
    astroState = "ok";
    syncView();
    const c = dev.cloud;
    const years = yearSpan(loader.manifest.periods.dev.start_day, loader.manifest.periods.dev.n_days);
    byId("chance-cloud-title").textContent = `${c.of} fake astrologers: the same trades on random dates (${assetPlain(s.asset)}, ${years})`;
    byId("chance-hist-title").textContent = `How the ${dev.n_null} fake astrologers scored`;
    set("chance-count", `${c.n_curves} of the ${c.of} fake astrologers are drawn, one point every ${c.step_days} days.`);
    set("chance-caveat", c.buy_and_hold_caveat_text ?? dev.buy_and_hold_caveat_text ?? null);
    set("chance-rank", dev.rank_text);
    const pText = dev.p_display ? `Chance that a fake astrologer does at least as well (one-sided p): ${dev.p_display}` : null;
    set("chance-p", pText);
    set("chance-rank-step", dev.rank_text);
    set("chance-p-step", pText);
    set("chance-median", dev.median_display ? `The middle fake astrologer's score (median Sharpe ratio): ${dev.median_display}` : null);
    cloudMount.dataset["state"] = "ready";
    cloud = createCloud(cloudMount, c, {
      startDay: loader.manifest.periods.dev.start_day,
      oracleLabel: `Astrologer: ${ruleName}`,
      oracleLabelShort: "The Astrologer's rule",
      assetLabel: assetPlain(s.asset),
      altText: dev.alt_text,
      bahLiquidationDay: dev.buy_and_hold_liquidation_day ?? null,
    });
    hist = createHistogram(histMount, dev, dev.real_sharpe_display ? `Astrologer's rule: ${dev.real_sharpe_display}` : "Astrologer's rule");
    playback.setFrames(cloud.batches + 1);
    // A Test reached again after its reveal is drawn at once; the first one is revealed on its Step.
    if (revealedOnce) playback.jumpTo(cloud.batches);
    else if (handle.active >= 0) reveal();
    else cloud.setFrame(0);
    if (!first) announce(dev.alt_text);
    first = false;
  };
  store.subscribe((n, p) => {
    if (n.ruleId !== p.ruleId || n.asset !== p.asset || n.mode !== p.mode) void load();
    else if (n.leverage !== p.leverage) syncLev();
    if (n.asset !== p.asset || n.mode !== p.mode) void renderMachine();
  });
  void load();
  void renderMachine();
}
