/**
 * "Why did the bot trade?" (Req 12). A non-modal region: a side sheet at >= 960 px, a bottom
 * sheet below. Content in order: the trade, the rule, the sky event (with a small sky map of the
 * event's day), the séance text. Every value is looked up; nothing is derived.
 *
 * Focus (Req 12.6): the heading receives focus on open; Escape and the close button close the
 * panel; focus returns to the element that opened it (or, if that element was redrawn, to the
 * marker or row of the same trade).
 */
import { el } from "../el";
import { assetPlain, exitReasonText, modePlain, positionPlain, tradeAt } from "../data/lookup";
import type { LeverageKey, RuleEntry, RunFile, SkyEventEntry, SkyIndex, Trade } from "../data/types";
import { skyLabel } from "../data/sky-frames";
import type { SkySource } from "../data/sky-source";
import { createSkyMap } from "./sky-map";
import { claimPanel, registerPanel } from "./panels";

export interface TraceContext {
  run: RunFile;
  leverage: LeverageKey;
  rule: RuleEntry | undefined;
  eventsById: ReadonlyMap<string, SkyEventEntry>;
  sky: SkyIndex | null;
  /** the sky map's data; null draws no map */
  skySource?: SkySource | null;
  /** Called after closing when the opener is gone, to refocus the same trade elsewhere. */
  refocus: (tradeId: number) => void;
}

interface PanelDom {
  root: HTMLElement;
  title: HTMLHeadingElement;
  body: HTMLElement;
}

let dom: PanelDom | null = null;
let opener: HTMLElement | null = null;
let openTradeId: number | null = null;
let refocus: ((tradeId: number) => void) | null = null;

function ensure(): PanelDom {
  if (dom) return dom;
  const title = el("h2", { class: "trace__title", id: "trace-title", tabindex: -1 }, "Why did the bot trade?");
  const close = el("button", { class: "button trace__close", type: "button" }, el("span", { class: "trace__close-icon", "aria-hidden": "true" }), "Close");
  const body = el("div", { class: "trace__body" });
  const root = el(
    "aside",
    { class: "trace", id: "trace", "aria-labelledby": "trace-title", hidden: true },
    el("header", { class: "trace__head" }, title, close),
    body,
  );
  close.addEventListener("click", () => closeTrace());
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && dom && !dom.root.hidden) {
      e.preventDefault();
      closeTrace();
    }
  });
  document.body.append(root);
  dom = { root, title, body };
  registerPanel("trace", () => {
    if (!dom || dom.root.hidden) return;
    dom.root.hidden = true;
    document.documentElement.classList.remove("has-trace");
    opener = null;
    openTradeId = null;
  });
  return dom;
}

function row(term: string, value: string | null | undefined, cls = ""): HTMLElement[] {
  if (value === null || value === undefined || value === "") return [];
  return [el("dt", {}, term), el("dd", { class: cls }, value)];
}

function section(titleText: string, ...children: (Node | null)[]): HTMLElement {
  return el("section", { class: "trace__section" }, el("h3", { class: "trace__subtitle" }, titleText), ...children);
}

const KIND_TEXT: Record<string, string> = {
  moon_phase: "Moon phase",
  mercury_retrograde: "Mercury station",
  lunar_eclipse: "Lunar eclipse",
  aspect: "Aspect",
  moon_sign_ingress: "Moon enters a sign",
  sun_ingress: "Sun enters a sign",
};

function eventSection(ev: SkyEventEntry | undefined, eventId: string | null, sky: SkyIndex | null, source: SkySource | null): HTMLElement {
  if (!eventId) {
    return section("The sky event", el("p", { class: "trace__note" }, "No sky event is recorded as the reason for this trade."));
  }
  if (!ev) {
    return section("The sky event", el("p", { class: "trace__note" }, `The event ${eventId} is not in events/dev.json.`));
  }
  const names = new Map((sky?.bodies ?? []).map((b) => [b.id, b.name]));
  const bodies = ev.bodies.map((b) => names.get(b) ?? b).join(", ");
  const mapMount = el("div", { class: "trace__wheel" });
  const day = ev.ts_utc.slice(0, 10);
  const out = section(
    "The sky event",
    el("p", { class: "trace__event-label" }, ev.label_text),
    ev.synthetic ? el("p", { class: "trace__tag" }, "A window, not an exact event") : null,
    el(
      "dl",
      { class: "trace__dl" },
      ...row("Kind", `${KIND_TEXT[ev.kind] ?? ev.kind}, ${ev.subtype.replace(/_/g, " ")}`),
      ...row("Instant (UTC)", ev.ts_utc, "num"),
      ...row("Bodies", bodies),
    ),
    source ? mapMount : null,
    source ? el("p", { class: "trace__note" }, `The small map shows the sky at 00:00 UTC on ${day}, the event's day; the event's bodies are in gold.`) : null,
  );
  if (source) {
    const map = createSkyMap(mapMount, { titleId: "trace-sky-title", small: true });
    map.setHighlight(ev.bodies);
    void source.ensure(day).then(() => {
      map.setChart(source.chart);
      const snap = source.snapshot(day);
      // the exported midnight of the event's day (positions at the event's own instant are in the dl above)
      map.setFrame(snap ? { ...snap, f: 0, latKnown: snap.bodies.every((b) => b.lat !== null) } : null, snap ? `Small sky map, ${skyLabel(snap, ev.label_text)}` : "Small sky map: no snapshot for this day");
    });
  }
  return out;
}

export function openTrace(trade: Trade, ctx: TraceContext, from: HTMLElement): void {
  const d = ensure();
  opener = from;
  openTradeId = trade.trade_id;
  refocus = ctx.refocus;
  const L = ctx.leverage;
  const at = tradeAt(trade, L);
  const liq = ctx.run.dev.liquidation[L];

  const tradeDl = el(
    "dl",
    { class: "trace__dl" },
    ...row("Bet", positionPlain(trade.position)),
    ...row("Decided at the close of", trade.entry_decision_day, "num"),
    ...row("Made at the open of", trade.entry_day, "num"),
    ...row("Entry price", trade.entry_fill_price_display, "num"),
    ...row("Exit decided at the close of", trade.exit_decision_day, "num"),
    ...row("Exit made at the open of", trade.exit_day, "num"),
    ...row("Exit price", trade.exit_fill_price_display, "num"),
    ...(at
      ? [
          ...row(`Why it ended at ${L}x`, exitReasonText(at.exit_reason)),
          ...row(`Gain or loss at ${L}x`, at.pnl_display, "num"),
          ...row("Funding fees (paid between futures traders)", at.funding_display, "num"),
          ...row("Costs (commission and slippage)", at.costs_display, "num"),
        ]
      : row(`At ${L}x`, "Not opened at this leverage")),
  );
  const liquidated = at?.exit_reason === "liquidation" && liq ? el("p", { class: "trace__liquidation" }, liq.text) : null;

  const rule = ctx.rule;
  const ruleSection = section(
    "The rule",
    el("p", { class: "trace__rule-id" }, ctx.run.rule_name ?? ctx.run.rule_id),
    rule ? el("p", { class: "trace__claim" }, rule.claim) : null,
    rule ? el("p", { class: "trace__windows" }, rule.windows_text) : null,
    rule ? el("p", { class: "trace__source" }, el("span", { class: "trace__source-label" }, "Source: "), rule.source_text) : null,
  );

  d.title.textContent = `Why did the bot trade? Trade ${trade.trade_id}`;
  d.body.replaceChildren(
    section(`The trade, ${assetPlain(ctx.run.asset)}, ${modePlain(ctx.run.mode)}`, tradeDl, liquidated),
    ruleSection,
    eventSection(trade.reason_event_id ? ctx.eventsById.get(trade.reason_event_id) : undefined, trade.reason_event_id, ctx.sky, ctx.skySource ?? null),
    section("The séance", el("blockquote", { class: "trace__seance" }, el("p", {}, trade.seance_text))),
  );
  d.root.hidden = false;
  claimPanel("trace");
  document.documentElement.classList.add("has-trace");
  d.body.scrollTop = 0;
  d.title.focus();
}

export function closeTrace(): void {
  if (!dom || dom.root.hidden) return;
  dom.root.hidden = true;
  document.documentElement.classList.remove("has-trace");
  const back = opener;
  const id = openTradeId;
  opener = null;
  openTradeId = null;
  if (back && back.isConnected) back.focus();
  else if (id !== null && refocus) refocus(id);
}

export function isTraceOpen(): boolean {
  return !!dom && !dom.root.hidden;
}
