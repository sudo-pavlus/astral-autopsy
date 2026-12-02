/**
 * Act 3, The Machine writes a new astrology (Req 27). Five Steps on one sticky Stage:
 * the final tree's rules, the three Books and the "which one is real?" game, the walk-forward
 * money against just holding the coin with the in-sample curve apart, the 2020–2021 prophecy
 * applied to 2022–2023, and the closing statement. Every number is a Display string or an
 * exported integer; every sentence is Generated text. The reveal is read only after a pick.
 */
import { byId, el, svg } from "../el";
import { addDays } from "../data/dates";
import type { Loader } from "../data/loader";
import { whenNear } from "../data/loader";
import { assetPlain, availability, buyAndHold, MACHINE_ACT3_PATH, machineRunPath, modePlain } from "../data/lookup";
import type { Asset, MachineAct3, MachineAct3Asset, MachineBook, MarketFile, RunFile } from "../data/types";
import type { Store } from "../state";
import { observeSteps } from "../story/scroller";
import { createControls } from "../components/controls";
import { createMoneyChart, type MoneySeries } from "../components/machine-chart";
import { errorBlock, placeholderBlock } from "../components/status";
import {
  act3Problems,
  bookName,
  MAX_LEAVES,
  REVEAL_START,
  revealFor,
  revealReducer,
  revealStatus,
  ruleCondition,
  strongestCells,
  type RevealAction,
  type RevealState,
} from "./machine-lookup";

const WIDE = "(min-width: 960px)";
const VIEWS = ["rules", "books", "money", "prophecy", "close"] as const;

export function initMachine(loader: Loader, store: Store): void {
  whenNear(byId("machine"), () => void start(loader, store));
}

function setText(id: string, text: string | null | undefined): void {
  const n = byId(id);
  n.textContent = text ?? "";
  n.hidden = !text;
}

async function start(loader: Loader, store: Store): Promise<void> {
  const stage = byId("machine-stage");
  const missing = byId("machine-missing");
  if (availability(loader.manifest, "machine_act3") !== "built" || !loader.has(MACHINE_ACT3_PATH)) {
    stage.dataset["view"] = "missing";
    missing.replaceChildren(placeholderBlock("The Machine's act is not in this build: its horoscope and Books have not been exported yet."));
    return;
  }
  const [res, market] = await Promise.all([
    loader.load(MACHINE_ACT3_PATH, "astral-autopsy/machine-act3"),
    loader.load("market/dev.json", "astral-autopsy/market"),
  ]);
  if (!res.ok) {
    stage.dataset["view"] = "missing";
    missing.replaceChildren(errorBlock(res.error, () => void start(loader, store)));
    return;
  }
  mount(loader, store, res.value, market.ok ? market.value : null);
}

function mount(loader: Loader, store: Store, data: MachineAct3, market: MarketFile | null): void {
  const stage = byId("machine-stage");
  const steps = Array.from(byId("machine-steps").querySelectorAll<HTMLElement>(".step"));
  const wide = window.matchMedia(WIDE);

  const controls = createControls({ idPrefix: "machine", rules: [], store, showLeverage: false, showRule: false, groupLabel: "Choose the coin and the market the Machine reads" });
  const place = (): void => byId(wide.matches ? "machine-controls-stage" : "machine-controls-flow").append(controls.root);
  place();
  wide.addEventListener("change", place);

  // act-wide texts (one file, all coins)
  setText("machine-model", data.model_text);
  setText("machine-moon-angle", data.moon_angle_text);
  setText("machine-probability", data.probability_text);
  setText("machine-sun-sign", data.sun_sign_text);
  setText("machine-label", data.label_text);
  setText("machine-books-text", data.books_text);
  byId("machine-search").textContent = data.search_text;
  byId("machine-close-text").textContent = data.label_text;

  // ---- Steps -> Stage view
  let problem = false;
  const applyStep = (i: number): void => {
    stage.dataset["step"] = String(i);
    stage.dataset["view"] = problem ? "missing" : (VIEWS[i] ?? "close");
  };
  let handle = observeSteps(steps, applyStep, wide.matches ? undefined : "-80% 0px -20% 0px");
  wide.addEventListener("change", () => {
    handle.disconnect();
    handle = observeSteps(steps, applyStep, wide.matches ? undefined : "-80% 0px -20% 0px");
  });

  // ---- the Book game (state per coin; reset when the coin changes)
  let reveal: RevealState = REVEAL_START;
  let shownBook = 1;
  const dispatch = (a: RevealAction): void => {
    reveal = revealReducer(reveal, a);
    renderReveal();
  };
  const pickBox = byId("machine-pick");
  const statusLine = byId("machine-pick-status");
  const revealBox = byId("machine-reveal");

  const renderReveal = (): void => {
    const s = store.get();
    const a = data.assets[s.asset];
    const r = revealFor(data, s.asset, reveal);
    for (const b of pickBox.querySelectorAll<HTMLButtonElement>("button[data-book]")) {
      b.setAttribute("aria-pressed", String(reveal.pick === Number(b.dataset["book"])));
      b.disabled = reveal.revealed;
    }
    const rb = pickBox.querySelector<HTMLButtonElement>("button[data-reveal]");
    if (rb) rb.disabled = reveal.revealed;
    statusLine.textContent = revealStatus(reveal);
    for (const plate of byId("machine-books").querySelectorAll<HTMLElement>(".book")) {
      const n = Number(plate.dataset["book"]);
      plate.classList.toggle("is-picked", reveal.pick === n);
      plate.classList.toggle("is-real", r !== null && r.real_book_number === n);
      const tag = plate.querySelector<HTMLElement>(".book__tag");
      if (tag) {
        const parts = [reveal.pick === n ? "your choice" : "", r !== null && r.real_book_number === n ? "the real Book" : ""].filter(Boolean);
        tag.textContent = parts.join(" · ");
        tag.hidden = parts.length === 0;
      }
    }
    if (r && a) {
      revealBox.hidden = false;
      revealBox.replaceChildren(el("p", { class: "book-reveal__text" }, r.reveal_text));
      setText("machine-comparison", a.book.strong_cells.comparison_text);
    } else {
      revealBox.hidden = true;
      revealBox.replaceChildren();
      setText("machine-comparison", null);
    }
  };

  const renderBooks = (a: MachineAct3Asset, asset: Asset): void => {
    const books = a.book.books;
    pickBox.replaceChildren(
      ...books.map((b) => el("button", { class: "button book-pick__button", type: "button", "data-book": String(b.book_number), "aria-pressed": "false" }, bookName(b.book_number))),
      el("button", { class: "button book-pick__button book-pick__button--reveal", type: "button", "data-reveal": "true" }, "Reveal"),
    );
    for (const b of pickBox.querySelectorAll<HTMLButtonElement>("button[data-book]")) {
      b.addEventListener("click", () => dispatch({ type: "pick", book: Number(b.dataset["book"]) }));
    }
    pickBox.querySelector<HTMLButtonElement>("button[data-reveal]")?.addEventListener("click", () => dispatch({ type: "reveal" }));

    const tabs = byId("machine-book-tabs");
    const booksMount = byId("machine-books");
    const showTab = (n: number): void => {
      shownBook = n;
      booksMount.dataset["shown"] = String(n);
      for (const t of tabs.querySelectorAll<HTMLButtonElement>("button")) t.setAttribute("aria-pressed", String(Number(t.dataset["book"]) === n));
    };
    tabs.replaceChildren(
      ...books.map((b) => {
        const t = el("button", { class: "book-tabs__tab", type: "button", "data-book": String(b.book_number), "aria-pressed": "false", "aria-controls": "machine-books" }, bookName(b.book_number));
        t.addEventListener("click", () => showTab(b.book_number));
        return t;
      }),
    );
    booksMount.replaceChildren(...books.map((b) => bookPlate(b, asset)));
    showTab(books.some((b) => b.book_number === shownBook) ? shownBook : (books[0]?.book_number ?? 1));
    byId("machine-books-title").textContent = `Three Books of the Machine on ${assetPlain(asset)}. Which one is real?`;
    const tableBody = byId("machine-books-table-body");
    tableBody.replaceChildren(booksTable(books, asset));
    renderReveal();
  };

  // ---- money (walk-forward 1x, buy-and-hold, in-sample)
  const money = createMoneyChart(byId("machine-money"));
  let runToken = 0;
  const renderMoney = async (a: MachineAct3Asset): Promise<void> => {
    const my = ++runToken;
    const s = store.get();
    const path = machineRunPath(s.asset, s.mode);
    const tableBody = byId("machine-money-table-body");
    tableBody.replaceChildren();
    const ins = a.in_sample.mode === s.mode ? a.in_sample : null;
    byId("machine-money-title").textContent = `The Machine's money on ${assetPlain(s.asset)}, ${modePlain(s.mode)}, no leverage (1x)`;
    setText("machine-note", a.in_sample.note_text);
    setText("machine-in-caption", ins ? a.in_sample.caption_text : `The in-sample curve was fitted for ${a.in_sample.mode} only, so it is not drawn in ${s.mode} mode.`);
    byId("machine-money-caption-text").textContent = ins ? a.in_sample.note_text : `The dashed in-sample curve exists for ${a.in_sample.mode} only.`;
    setText("machine-wf-summary", a.walk_forward.summary_text);
    setText("machine-wf-bodies", a.walk_forward.bodies_text);
    const bah = market ? buyAndHold(market, s.asset, s.mode) : undefined;
    setText("machine-caveat", bah?.caveat_text ?? null);
    if (!loader.has(path)) {
      money.set(null);
      byId("machine-money").replaceChildren(placeholderBlock(`No walk-forward run of the Machine was exported for ${assetPlain(s.asset)} in ${s.mode} mode.`));
      setText("machine-run-summary", null);
      return;
    }
    const res = await loader.load(path, "astral-autopsy/run");
    if (my !== runToken) return;
    if (!res.ok) {
      money.set(null);
      byId("machine-money").replaceChildren(errorBlock(res.error, () => void renderMoney(a)));
      return;
    }
    const run: RunFile = res.value;
    const dev = run.dev;
    const wf = dev.equity["1"] ?? [];
    setText("machine-run-summary", dev.summary["1"]?.text ?? null);
    const series: MoneySeries[] = [
      { kind: "walk", label: "The Machine, walk-forward (tested)", labelShort: "Machine (tested)", equity: wf, extent: dev.extent["1"] ?? null },
    ];
    if (bah) series.push({ kind: "bah", label: "Just holding the coin (reference only)", labelShort: "Holding (reference)", equity: bah.equity, extent: bah.extent ?? null });
    if (ins) series.push({ kind: "insample", label: "Trained on the answers (not a test)", labelShort: "Trained on the answers", equity: ins.equity, extent: ins.extent });
    const alt = [dev.alt_text["1"], ins ? a.in_sample.caption_text : null].filter(Boolean).join(" ");
    money.set({ startDay: dev.start_day, nDays: dev.n_days, series, altText: alt });
    tableBody.replaceChildren(moneyTable(dev.start_day, dev.n_days, wf, ins?.equity ?? null, bah?.equity ?? null, s.asset));
  };

  // ---- one coin's block
  const render = (): void => {
    const s = store.get();
    const a = data.assets[s.asset];
    const problems = act3Problems(data, s.asset);
    problem = !a || problems.some((p) => p.startsWith("machine/act3.json") || p.startsWith("Book ") || p.startsWith("No reveal"));
    if (problem || !a) {
      stage.dataset["view"] = "missing";
      byId("machine-missing").replaceChildren(placeholderBlock(problems.join(" ") || `No act-3 block for ${assetPlain(s.asset)}.`));
      return;
    }
    if (handle.active >= 0) applyStep(handle.active);
    renderRules(a, data.sun_sign_text);
    dispatch({ type: "reset" });
    renderBooks(a, s.asset);
    renderProphecy(a, s.asset);
    void renderMoney(a);
  };

  store.subscribe((n, p) => {
    if (n.asset !== p.asset) render();
    else if (n.mode !== p.mode) {
      const a = data.assets[n.asset];
      if (a && !problem) void renderMoney(a);
    }
  });
  render();
}

// ---------------------------------------------------------------- Step 0: the rules

function renderRules(a: MachineAct3Asset, sunSignText: string): void {
  const rules = a.horoscope.rules;
  setText("machine-intro", a.horoscope.intro_text);
  byId("machine-rules-title").textContent = `The Machine's horoscope for ${a.asset_name}: the tree fitted on all of 2020–2023`;
  byId("machine-rule-list").replaceChildren(
    ...rules.map((r) => el("li", { class: "mrule-list__item" }, r.rule_text, r.sun_sign ? el("span", { class: "mrule-list__sun" }, ` ${sunSignText}`) : null)),
  );
  const mountEl = byId("machine-rules");
  mountEl.dataset["state"] = "ready";
  const shown = rules.slice(0, MAX_LEAVES);
  mountEl.replaceChildren(
    el(
      "ol",
      { class: "leaves", "aria-label": "The rules of the tree, one per leaf" },
      ...shown.map((r) =>
        el(
          "li",
          { class: `leaf leaf--${r.position.toLowerCase()}` },
          el("span", { class: "leaf__pos" }, r.position),
          el("span", { class: "leaf__cond" }, ruleCondition(r), r.sun_sign ? el("span", { class: "leaf__sun" }, " (the Sun's sign: really the calendar season)") : null),
          el(
            "span",
            { class: "leaf__meta num" },
            `strength ${r.strength} of ${r.strength_max} · held on ${r.n_fired} of ${r.n_dev_days} days`,
          ),
          el("span", { class: "leaf__bar", "aria-hidden": "true" }, freqBar(r.n_fired, r.n_dev_days)),
        ),
      ),
    ),
    rules.length > MAX_LEAVES ? el("p", { class: "mplate__more" }, `The tree has ${rules.length} rules; the first ${MAX_LEAVES} are drawn and all are listed in the Step.`) : "",
  );
}

/** A bar whose length is the share of days a rule held (a Rendering operation on two exported integers). */
function freqBar(n: number, of: number): SVGSVGElement {
  const w = of > 0 ? Math.max(0.5, (100 * n) / of) : 0;
  return svg(
    "svg",
    { class: "leaf__bar-svg", viewBox: "0 0 100 4", preserveAspectRatio: "none", focusable: "false" },
    svg("rect", { class: "leaf__track", x: 0, y: 1.5, width: 100, height: 1 }),
    svg("rect", { class: "leaf__fill", x: 0, y: 0, width: w, height: 4 }),
  );
}

// ---------------------------------------------------------------- Step 1: the Books

const LABEL_WORD: Record<string, string> = { benefic: "benefic", malefic: "malefic", silent: "silent" };

function bookPlate(b: MachineBook, asset: Asset): HTMLElement {
  const cells = strongestCells(b, 5);
  const first = b.doctrine[0]?.sentence_text ?? b.doctrine_empty_text ?? "";
  return el(
    "section",
    { class: "book", "data-book": String(b.book_number), "aria-label": `${bookName(b.book_number)} on ${assetPlain(asset)}` },
    el("p", { class: "book__title" }, bookName(b.book_number), el("span", { class: "book__tag", hidden: true })),
    el("p", { class: "book__doctrine" }, first),
    el(
      "table",
      { class: "book__table" },
      el("caption", { class: "book__caption" }, `${bookName(b.book_number)}: its strongest cells`),
      el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "Sky"), el("th", { scope: "col" }, "Days"), el("th", { scope: "col" }, "Daily move"))),
      el(
        "tbody",
        {},
        ...cells.map((c) =>
          el(
            "tr",
            { class: `book__row book__row--${c.label}` },
            el("th", { scope: "row" }, c.name, el("span", { class: "book__label" }, ` ${LABEL_WORD[c.label] ?? c.label}`)),
            el("td", { class: "num" }, String(c.n)),
            el("td", { class: "num" }, c.mean_display),
          ),
        ),
      ),
    ),
    el("p", { class: "book__count num" }, `${b.n_strong} strong cells`),
  );
}

function booksTable(books: readonly MachineBook[], asset: Asset): HTMLTableElement {
  const tbody = el("tbody");
  for (const b of books) {
    for (const c of strongestCells(b, b.doctrine.length)) {
      tbody.append(
        el(
          "tr",
          {},
          el("th", { scope: "row" }, bookName(b.book_number)),
          el("td", {}, c.name),
          el("td", {}, c.label),
          el("td", { class: "num" }, String(c.n)),
          el("td", { class: "num" }, c.mean_display),
          el("td", { class: "num" }, c.t_display),
        ),
      );
    }
  }
  return el(
    "table",
    { class: "data-table" },
    el("caption", {}, `The strongest cells of the three Books on ${assetPlain(asset)} (in-sample, descriptive, not tested): days on which the sky was so, average daily move, and t`),
    el("thead", {}, el("tr", {}, ...["Book", "Sky", "Label", "Days", "Average daily move", "t"].map((h) => el("th", { scope: "col" }, h)))),
    tbody,
  );
}

// ---------------------------------------------------------------- Step 2: the money table

function moneyTable(startDay: string, n: number, wf: readonly number[], ins: readonly number[] | null, bah: readonly number[] | null, asset: Asset): HTMLTableElement {
  const tbody = el("tbody");
  const cell = (v: number | undefined): HTMLElement => el("td", { class: "num" }, v === undefined ? "—" : v.toFixed(4));
  for (let i = 0; i < n; i++) {
    tbody.append(el("tr", {}, el("th", { scope: "row", class: "num" }, addDays(startDay, i)), cell(wf[i]), cell(ins ? ins[i] : undefined), cell(bah ? bah[i] : undefined)));
  }
  return el(
    "table",
    { class: "data-table" },
    el("caption", {}, `The Machine on ${assetPlain(asset)}: money as a multiple of the start (1 = what you started with), walk-forward at 1x, trained on the answers (in-sample, not a test) and just holding the coin (reference only)`),
    el("thead", {}, el("tr", {}, ...["Day (UTC)", "Walk-forward (tested)", "Trained on the answers (not a test)", "Just holding the coin"].map((h) => el("th", { scope: "col" }, h)))),
    tbody,
  );
}

// ---------------------------------------------------------------- Step 3: the prophecy

function renderProphecy(a: MachineAct3Asset, asset: Asset): void {
  const p = a.prophecy;
  setText("machine-prophecy-text", p.prophecy_text);
  setText("machine-keep-text", p.keep_text);
  setText("machine-days-text", p.days_text);
  setText("machine-drivers-text", p.drivers_text);
  setText("machine-null-text", p.null_text);
  setText("machine-family-text", p.family_text);
  const tl = a.walk_forward.timeline;
  setText("machine-timeline-text", tl.timeline_text);
  byId("machine-timeline").replaceChildren(...tl.events.map((e) => el("li", {}, e.event_text)));
  byId("machine-prophecy-title").textContent = `The prophecy on ${assetPlain(asset)}: learned on ${p.learn_display}, applied to ${p.apply_display}`;
  const seg = (cls: string, n: number, label: string): HTMLElement => el("span", { class: `keep__seg keep__seg--${cls}`, "data-n": String(n), title: label }, "");
  const bar = el("div", { class: "keep__bar", "aria-hidden": "true" }, seg("kept", p.n_kept, "kept"), seg("flipped", p.n_flipped, "flipped"), seg("silent", p.n_silent_late, "fell silent"));
  // segment widths are shares of exported integers (a Rendering operation), set through the CSSOM
  const total = Math.max(1, p.n_kept + p.n_flipped + p.n_silent_late);
  for (const s of bar.querySelectorAll<HTMLElement>(".keep__seg")) s.style.flexGrow = String(Number(s.dataset["n"]) / total);
  byId("machine-prophecy").replaceChildren(
    el("p", { class: "prophecy__p num" }, `p = ${p.p_display}`),
    el("p", { class: "prophecy__held" }, p.held_text),
    el(
      "div",
      { class: "keep" },
      el("p", { class: "keep__title" }, `Of the ${p.n_labelled_learn} labelled cells of the 2020–2021 Book, in a Book learned on 2022–2023 alone:`),
      bar,
      el(
        "ul",
        { class: "keep__legend num" },
        el("li", { class: "keep__key keep__key--kept" }, `${p.n_kept} kept their label`),
        el("li", { class: "keep__key keep__key--flipped" }, `${p.n_flipped} flipped`),
        el("li", { class: "keep__key keep__key--silent" }, `${p.n_silent_late} fell silent`),
      ),
    ),
    el("p", { class: "prophecy__drivers" }, p.drivers_text),
    tl.events.length > 0
      ? el(
          "div",
          { class: "flips" },
          el("p", { class: "flips__title" }, "The doctrine's first flips (walk-forward, month by month)"),
          el("ol", { class: "flips__list" }, ...tl.events.slice(0, 4).map((e) => el("li", {}, e.event_text))),
        )
      : "",
  );
}
