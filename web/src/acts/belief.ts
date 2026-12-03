/**
 * Act 5b, the belief room (menu spec; app "Requests to the app spec" 1–3): the menu of sky
 * state × mapping × coin × market, read from menu/index.json. Unavailable combinations are
 * disabled with the data's reason; a chosen Combo's file is loaded only then, and its
 * certificate shows its development block and its test block from the file's Display and text
 * fields. The same section is the belief room in houses mode and act 5b in the linear page.
 * Nothing here ranks, picks or computes a result.
 */
import { scaleLinear, scaleLog } from "d3-scale";
import { line } from "d3-shape";
import { byId, el, svg } from "../el";
import type { Loader } from "../data/loader";
import { whenNear } from "../data/loader";
import type { Checked } from "../data/guards";
import {
  BROWSING_CAVEAT,
  MENU_INDEX_PATH,
  checkCombo,
  checkMenuIndex,
  choices,
  comboView,
  defaultSelection,
  lookup,
  optionsOf,
  selectionOf,
  stateGroups,
  type ComboFile,
  type MenuIndex,
  type Selection,
} from "../data/menu";
import { sceneBeats } from "../houses/menu-scene";
import { errorBlock } from "../components/status";

let resolveLoader: (l: Loader | null) => void = () => undefined;
const loaderReady = new Promise<Loader | null>((r) => {
  resolveLoader = r;
});

async function loadIndex(loader: Loader): Promise<Checked<MenuIndex>> {
  if (!loader.has(MENU_INDEX_PATH)) {
    return { ok: false, error: { kind: "missing", path: MENU_INDEX_PATH, message: `${MENU_INDEX_PATH}: the menu is not in this build.` } };
  }
  const res = await loader.load(MENU_INDEX_PATH, "astral-autopsy/menu-index");
  return res.ok ? checkMenuIndex(MENU_INDEX_PATH, res.value) : res;
}

async function loadCombo(loader: Loader, key: string, path: string): Promise<Checked<ComboFile>> {
  const res = await loader.load(path, "astral-autopsy/combo");
  return res.ok ? checkCombo(path, res.value, key) : res;
}

/** The belief room's scene beats (the dialogue asks for them when the room opens). */
export async function menuScene(): Promise<string[] | null> {
  const loader = await loaderReady;
  if (!loader) return null;
  const idx = await loadIndex(loader);
  if (!idx.ok || !idx.value.pick) return null;
  const pick = idx.value.pick;
  const entry = idx.value.combos[pick.key];
  if (!entry) return null;
  const combo = await loadCombo(loader, pick.key, entry.path);
  return sceneBeats(idx.value, combo.ok ? combo.value : null)?.map((b) => b.text) ?? null;
}

let started = false;
export function initBelief(loader: Loader | null): void {
  if (started) return;
  resolveLoader(loader);
  const section = document.getElementById("belief");
  if (!section || !loader) return;
  started = true;
  whenNear(section, () => void start(loader));
}

async function start(loader: Loader): Promise<void> {
  const mount = byId("menu-picker");
  mount.setAttribute("aria-busy", "true");
  const res = await loadIndex(loader);
  mount.setAttribute("aria-busy", "false");
  if (!res.ok) {
    mount.replaceChildren(errorBlock(res.error, () => void start(loader)));
    return;
  }
  const index = res.value;
  byId("menu-caveat").textContent = index.pick?.caveat_text ?? BROWSING_CAVEAT;
  const status = document.getElementById("menu-status");
  if (status && index.status_text) {
    status.textContent = index.status_text;
    status.hidden = false;
  }
  picker(loader, index, mount);
}

function picker(loader: Loader, index: MenuIndex, mount: HTMLElement): void {
  let sel: Selection = defaultSelection(index);
  const result = byId("menu-result");

  const stateSelect = el(
    "select",
    { class: "control__select", id: "menu-state" },
    el("option", { value: "" }, "Choose a sky state…"),
    ...stateGroups(index).map((g) => el("optgroup", { label: g.label }, ...g.options.map((o) => el("option", { value: o.id }, o.label)))),
  );
  const stateHelp = el("p", { class: "menu__help", id: "menu-state-help" });
  const assetSelect = el(
    "select",
    { class: "control__select", id: "menu-asset" },
    ...optionsOf(index, "asset").map((o) => el("option", { value: o.id }, o.label)),
  );
  const mappingSet = el("fieldset", { class: "menu__set", id: "menu-mapping" });
  const modeSet = el("fieldset", { class: "menu__set", id: "menu-mode" });

  const radios = (set: HTMLFieldSetElement, dim: "mapping" | "mode", legend: string): void => {
    const cs = choices(index, sel, dim);
    const notes = cs.filter((c) => c.disabled && c.reason);
    const hadFocus = set.contains(document.activeElement);
    const why = notes.length > 0
      ? el(
          "ul",
          { class: "menu__why" },
          ...notes.map((c) => el("li", { id: `menu-${dim}-why-${c.id}` }, el("span", { class: "menu__why-label" }, `${c.label}: `), c.reason ?? "")),
        )
      : "";
    set.replaceChildren(
      el("legend", { class: "control__label" }, legend),
      ...cs.map((c) =>
        el(
          "label",
          { class: "menu__radio", "data-disabled": c.disabled ? "true" : null },
          (() => {
            const input = el("input", { type: "radio", name: `menu-${dim}`, value: c.id, checked: c.checked, disabled: c.disabled, "aria-describedby": c.disabled ? `menu-${dim}-why-${c.id}` : null });
            input.addEventListener("change", () => {
              sel = { ...sel, [dim]: c.id };
              update();
            });
            return input;
          })(),
          el("span", {}, c.label),
        ),
      ),
      why,
    );
    if (hadFocus) set.querySelector<HTMLInputElement>("input:checked")?.focus();
  };

  let token = 0;
  const update = (): void => {
    stateSelect.value = sel.sky_state ?? "";
    assetSelect.value = sel.asset;
    const st = optionsOf(index, "sky_state").find((o) => o.id === sel.sky_state);
    stateHelp.textContent = st?.help_text ?? "";
    stateHelp.hidden = !st?.help_text;
    radios(mappingSet, "mapping", "The bet");
    radios(modeSet, "mode", "The market");
    const r = lookup(index, sel);
    const my = ++token;
    if (r.kind === "none") {
      result.dataset["state"] = "none";
      result.replaceChildren(el("p", { class: "placeholder-note" }, "Choose a sky state to read its autopsy notes."));
      return;
    }
    if (r.kind === "unavailable" || r.kind === "missing") {
      result.dataset["state"] = "unavailable";
      const btn = r.kind === "unavailable" && r.reason.same_as
        ? el("button", { class: "button menu__same", type: "button" }, `Show that rule: ${r.sameAsLabel ?? ""}`)
        : null;
      btn?.addEventListener("click", () => {
        if (r.kind !== "unavailable" || !r.reason.same_as) return;
        sel = selectionOf(r.reason.same_as);
        update();
        byId("menu-result").focus();
      });
      result.replaceChildren(
        el("div", { class: "plate plate--inset menu__unavailable" },
          el("p", { class: "plate__lead" }, "This combination is not on the menu."),
          el("p", { class: "plate__body" }, r.kind === "unavailable" ? r.reason.text : "This combination is not in the menu's data."),
          btn),
      );
      return;
    }
    result.dataset["state"] = "loading";
    result.setAttribute("aria-busy", "true");
    result.replaceChildren(el("p", { class: "placeholder-note" }, "The autopsy notes are being read."));
    void loadCombo(loader, r.key, r.entry.path).then((c) => {
      if (my !== token) return;
      result.setAttribute("aria-busy", "false");
      if (!c.ok) {
        result.dataset["state"] = "error";
        result.replaceChildren(errorBlock(c.error, () => update()));
        return;
      }
      result.dataset["state"] = "combo";
      result.dataset["combo"] = c.value.id;
      result.replaceChildren(renderCombo(c.value));
    });
  };

  stateSelect.addEventListener("change", () => {
    sel = { ...sel, sky_state: stateSelect.value || null };
    update();
  });
  assetSelect.addEventListener("change", () => {
    sel = { ...sel, asset: assetSelect.value };
    update();
  });

  mount.replaceChildren(
    el("div", { class: "menu__row" },
      el("div", { class: "control menu__state" }, el("label", { class: "control__label", for: "menu-state" }, "The sky state"), stateSelect, stateHelp),
      el("div", { class: "control" }, el("label", { class: "control__label", for: "menu-asset" }, "The coin"), assetSelect)),
    mappingSet,
    modeSet,
  );
  update();
}

const dlRow = (term: string, value: string | null, cls = ""): HTMLElement[] =>
  value === null ? [] : [el("dt", {}, term), el("dd", { class: `num ${cls}`.trim() }, value)];

/** The detection-limit row: the exported headline value, then the exported sentence (m = 1, descriptive). */
const detectionRow = (value: string | null, text: string | null): HTMLElement[] => {
  if (value === null && text === null) return dlRow("Detection limit", "not in this rule's data", "combo-cert__missing");
  return [
    el("dt", {}, "Detection limit"),
    el("dd", { class: "num" }, value ?? "", text ? el("span", { class: "combo-cert__detection-text" }, " ", text) : null),
  ];
};

/** One Combo's certificate: the caveat above, the development block, then the test block. */
export function renderCombo(c: ComboFile): HTMLElement {
  const v = comboView(c);
  const testBlock =
    v.test.kind === "computed"
      ? el(
          "section",
          { class: "combo-cert__block combo-cert__block--test", "aria-labelledby": `combo-${c.id}-test` },
          el("h5", { class: "combo-cert__h", id: `combo-${c.id}-test` }, "The test years, 2024–2026"),
          el("dl", { class: "combo-cert__figures" },
            ...dlRow("Sharpe", v.test.sharpe),
            ...dlRow("Its own Chance median", v.test.median),
            ...dlRow("Against that median", v.test.side)),
          el("p", { class: "combo-cert__text" }, v.test.text),
        )
      : el(
          "section",
          { class: "combo-cert__block combo-cert__block--test", "aria-labelledby": `combo-${c.id}-test` },
          el("h5", { class: "combo-cert__h", id: `combo-${c.id}-test` }, "The test years, 2024–2026"),
          el("p", { class: "combo-cert__text" }, "Sealed: nothing about these years is shown."),
        );
  return el(
    "article",
    { class: "certificate combo-cert", "aria-labelledby": `combo-${c.id}-title`, "data-twin": v.twin ? "true" : "false" },
    el("p", { class: "combo-cert__caveat" }, v.caveat),
    el("h4", { class: "combo-cert__title", id: `combo-${c.id}-title` }, v.heading),
    el("p", { class: "combo-cert__help" }, v.helpText),
    v.twin ? el("p", { class: "combo-cert__twin" }, "A twin of a pre-registered rule: the note below says which.") : null,
    el(
      "section",
      { class: "combo-cert__block", "aria-labelledby": `combo-${c.id}-dev` },
      el("h5", { class: "combo-cert__h", id: `combo-${c.id}-dev` }, "The development years, 2020–2023"),
      el("dl", { class: "combo-cert__figures" },
        ...dlRow("Sharpe", v.dev.sharpe),
        ...dlRow("Its own Chance median", v.dev.median),
        ...dlRow("One-sided p", v.dev.p),
        ...detectionRow(v.dev.detection, v.dev.detectionText)),
      el("p", { class: "combo-cert__text" }, v.dev.verdict),
      v.dev.untestable ? el("p", { class: "combo-cert__text" }, v.dev.untestable) : null,
      cloudChart(c),
    ),
    testBlock,
  );
}

/** The development money at 1x (gold) inside a sample of its Chance cloud (pale). Drawing only. */
function cloudChart(c: ComboFile): HTMLElement | null {
  const cl = c.dev.chance.cloud;
  if (!cl || cl.day_index.length < 2) return null;
  const W = 600;
  const H = 220;
  const pad = { l: 8, r: 8, t: 10, b: 10 };
  const lo = Math.max(1, Math.min(cl.extent_milli[0], ...cl.oracle_milli));
  const hi = Math.max(lo * 2, cl.extent_milli[1], ...cl.oracle_milli);
  const x = scaleLinear().domain([0, cl.day_index[cl.day_index.length - 1]!]).range([pad.l, W - pad.r]);
  const y = scaleLog().domain([lo, hi]).range([H - pad.b, pad.t]).clamp(true);
  const path = line<number>()
    .x((_, i) => x(cl.day_index[i]!))
    .y((d) => y(Math.max(lo, d)));
  return el(
    "figure",
    { class: "combo-cert__chart" },
    svg(
      "svg",
      { viewBox: `0 0 ${W} ${H}`, class: "combo-cloud", role: "img", "aria-label": "The rule's money over 2020–2023 at 1x (gold line) among a sample of its shifted calendars (pale lines); dotted: just holding the coin." },
      svg("line", { class: "combo-cloud__one", x1: pad.l, x2: W - pad.r, y1: y(1000), y2: y(1000) }),
      ...cl.curves_milli.map((cv) => svg("path", { class: "combo-cloud__fake", d: path(cv) ?? "" })),
      cl.buy_and_hold_milli ? svg("path", { class: "combo-cloud__hold", d: path(cl.buy_and_hold_milli) ?? "" }) : null,
      svg("path", { class: "combo-cloud__rule", d: path(cl.oracle_milli) ?? "" }),
    ),
    el("figcaption", { class: "combo-cert__caption" }, "Gold: this rule at 1x. Pale: a sample of its shifted calendars. Dotted: just holding the coin. The line across marks the starting stake; the scale is logarithmic."),
  );
}
