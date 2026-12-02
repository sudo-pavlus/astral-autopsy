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
  /** false: coin and market only (act 3). Default true. */
  showRule?: boolean;
  /** Accessible name of the group. */
  groupLabel?: string;
}

export interface Controls {
  root: HTMLElement;
  destroy(): void;
}

function field(id: string, label: string, select: HTMLSelectElement, extra?: HTMLElement): HTMLElement {
  return el("div", { class: "control" }, el("label", { class: "control__label", for: id }, label), select, extra ?? null);
}

/** One-line hint under the Leverage option. */
const LEV_HINT = "Leverage: borrowed money multiplies gains and losses; verdicts always use 1x";

/** Short labels so the closed selects never truncate; the full names stay in each option's aria-label. */
const ASSET_SHORT: Record<Asset, string> = { BTCUSDT: "Bitcoin", ETHUSDT: "Ether" };
const MODE_SHORT: Record<Mode, string> = { spot: "Spot (buy only)", futures: "Futures (can bet down)" };
const MODE_FULL: Record<Mode, string> = { spot: "buy or stay out, no borrowing", futures: "bet up or down, with optional leverage" };

export function createControls(opts: ControlsOptions): Controls {
  const { idPrefix: p, store } = opts;
  const rule = el("select", { class: "control__select", id: `${p}-rule`, name: `${p}-rule` });
  for (const r of opts.rules) rule.append(el("option", { value: r.id, "aria-label": `${r.rule_name ?? r.id} (${r.id})` }, r.rule_name ?? r.id));
  const asset = el("select", { class: "control__select", id: `${p}-asset`, name: `${p}-asset` });
  for (const a of ASSETS) asset.append(el("option", { value: a, "aria-label": assetName(a) }, ASSET_SHORT[a]));
  const mode = el("select", { class: "control__select", id: `${p}-mode`, name: `${p}-mode` });
  for (const m of MODES) mode.append(el("option", { value: m, "aria-label": `${MODE_SHORT[m]}: ${MODE_FULL[m]}` }, MODE_SHORT[m]));

  const fields: HTMLElement[] = [
    ...(opts.showRule === false ? [] : [el("div", { class: "control control--rule" }, el("label", { class: "control__label", for: rule.id }, "Astrologer's rule"), rule)]),
    field(asset.id, "Coin", asset),
    el("div", { class: "control control--mode" }, el("label", { class: "control__label", for: mode.id }, "Market"), mode),
  ];

  let lev: HTMLSelectElement | null = null;
  let levNote: HTMLElement | null = null;
  if (opts.showLeverage) {
    lev = el("select", { class: "control__select", id: `${p}-leverage`, name: `${p}-leverage`, "aria-describedby": `${p}-leverage-note` });
    for (const l of LEVERAGES) lev.append(el("option", { value: l }, `${l}x`));
    levNote = el("p", { class: "control__note controls__note", id: `${p}-leverage-note` }, LEV_HINT);
    fields.push(field(lev.id, "Leverage", lev), levNote);
  }

  const root = el("div", { class: "controls", role: "group", "aria-label": opts.groupLabel ?? "Choose what the Astrologer reads" }, ...fields);

  function sync(s: Selection): void {
    if (s.ruleId !== null) rule.value = s.ruleId;
    asset.value = s.asset;
    mode.value = s.mode;
    if (lev && levNote) {
      const spot = s.mode === "spot";
      lev.value = s.leverage;
      lev.disabled = spot;
      levNote.textContent = spot ? "Leverage: spot buys only with your own money (1x)" : LEV_HINT;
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
