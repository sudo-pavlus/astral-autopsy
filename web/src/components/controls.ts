/**
 * Selection controls (Req 7.5, 13): rule, asset, mode and, in futures mode, the Leverage option.
 * Native <select> elements styled in the palette. They only write the selection store; every
 * act looks its data up from the store. Options come from rules.json (file order) and the
 * contract's fixed asset, mode and leverage lists, never from a result.
 */
import { el } from "../el";
import { assetName } from "../data/lookup";
import { ASSETS, LEVERAGES, MODES, type Asset, type LeverageKey, type Mode, type RuleEntry } from "../data/types";
import type { Selection, Store } from "../state";

export interface ControlsOptions {
  idPrefix: string;
  rules: readonly RuleEntry[];
  store: Store;
  showLeverage: boolean;
}

export interface Controls {
  root: HTMLElement;
  destroy(): void;
}

function field(id: string, label: string, select: HTMLSelectElement, extra?: HTMLElement): HTMLElement {
  return el("div", { class: "control" }, el("label", { class: "control__label", for: id }, label), select, extra ?? null);
}

/** Short labels so the closed selects never truncate; the full names stay in each option's aria-label. */
const ASSET_SHORT: Record<Asset, string> = { BTCUSDT: "BTC", ETHUSDT: "ETH" };
const MODE_SHORT: Record<Mode, string> = { spot: "Spot", futures: "Futures" };
const MODE_FULL: Record<Mode, string> = { spot: "Spot (long or flat)", futures: "Futures (long or short)" };

export function createControls(opts: ControlsOptions): Controls {
  const { idPrefix: p, store } = opts;
  const rule = el("select", { class: "control__select", id: `${p}-rule`, name: `${p}-rule` });
  for (const r of opts.rules) rule.append(el("option", { value: r.id, "aria-label": `${r.rule_name ?? r.id} (${r.id})` }, r.rule_name ?? r.id));
  const asset = el("select", { class: "control__select", id: `${p}-asset`, name: `${p}-asset` });
  for (const a of ASSETS) asset.append(el("option", { value: a, "aria-label": `${ASSET_SHORT[a]}, ${assetName(a)}` }, ASSET_SHORT[a]));
  const mode = el("select", { class: "control__select", id: `${p}-mode`, name: `${p}-mode` });
  for (const m of MODES) mode.append(el("option", { value: m, "aria-label": `${MODE_SHORT[m]}, ${MODE_FULL[m]}` }, MODE_SHORT[m]));

  const fields: HTMLElement[] = [
    el("div", { class: "control control--rule" }, el("label", { class: "control__label", for: rule.id }, "Rule"), rule),
    field(asset.id, "Asset", asset),
    field(mode.id, "Mode", mode),
  ];

  let lev: HTMLSelectElement | null = null;
  let levNote: HTMLElement | null = null;
  if (opts.showLeverage) {
    lev = el("select", { class: "control__select", id: `${p}-leverage`, name: `${p}-leverage`, "aria-describedby": `${p}-leverage-note` });
    for (const l of LEVERAGES) lev.append(el("option", { value: l }, `${l}x`));
    levNote = el("p", { class: "control__note controls__note", id: `${p}-leverage-note` }, "Verdicts are computed at 1x");
    fields.push(field(lev.id, "Leverage", lev), levNote);
  }

  const root = el("div", { class: "controls", role: "group", "aria-label": "Choose what the Astrologer reads" }, ...fields);

  function sync(s: Selection): void {
    if (s.ruleId !== null) rule.value = s.ruleId;
    asset.value = s.asset;
    mode.value = s.mode;
    if (lev && levNote) {
      const spot = s.mode === "spot";
      lev.value = s.leverage;
      lev.disabled = spot;
      levNote.textContent = spot ? "Spot is 1x only" : "Verdicts are computed at 1x";
    }
  }

  rule.addEventListener("change", () => store.set({ ruleId: rule.value }));
  asset.addEventListener("change", () => store.set({ asset: asset.value as Asset }));
  mode.addEventListener("change", () => store.set({ mode: mode.value as Mode }));
  lev?.addEventListener("change", () => store.set({ leverage: lev!.value as LeverageKey }));

  const off = store.subscribe((n) => sync(n));
  sync(store.get());
  return {
    root,
    destroy() {
      off();
      root.remove();
    },
  };
}
