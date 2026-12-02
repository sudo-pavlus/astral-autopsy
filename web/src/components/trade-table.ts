/**
 * The trade list of a featured run (Req 12.7): every trade reachable without the chart.
 * Every value is an exported day string or Display string, at the selected leverage.
 */
import { el } from "../el";
import { exitReasonText, positionPlain, tradeAt } from "../data/lookup";
import type { LeverageKey, RunFile, Trade } from "../data/types";

export function buildTradeTable(
  run: RunFile,
  lev: LeverageKey,
  onOpen: (trade: Trade, opener: HTMLElement) => void,
): HTMLElement {
  const dev = run.dev;
  if (dev.trades.length === 0) {
    return el(
      "p",
      { class: "trade-list__empty" },
      dev.spot_mapped
        ? "This run never trades: spot can only buy or stay out, so every bet on a fall (SHORT) of the rule is spent out of the market (FLAT)."
        : "This run has no trades.",
    );
  }
  const spot = run.mode === "spot";
  const head = el(
    "tr",
    {},
    ...["Trade", "Bet", "Decided at the close of", "Made at the open of", "Entry price", "Exit day", "Exit price", "Why it ended", `Gain or loss at ${lev}x`, spot ? null : "Funding fees", "Costs", "Explain"]
      .filter((h): h is string => h !== null)
      .map((h) => el("th", { scope: "col" }, h)),
  );
  const body = el("tbody");
  for (const tr of dev.trades) {
    const at = tradeAt(tr, lev);
    const why = el(
      "button",
      { class: "button button--small trade-list__why", type: "button", "data-trade-id": tr.trade_id, "aria-label": `Why did the bot trade? Trade ${tr.trade_id}` },
      "Why?",
    );
    why.addEventListener("click", () => onOpen(tr, why));
    const cells: (HTMLElement | null)[] = [
      el("th", { scope: "row", class: "num", "data-label": "Trade" }, `#${tr.trade_id}`),
      el("td", { "data-label": "Bet" }, el("span", { class: `pos pos--${tr.position === "LONG" ? "long" : "short"}` }, positionPlain(tr.position))),
      el("td", { class: "num", "data-label": "Decided" }, tr.entry_decision_day),
      el("td", { class: "num", "data-label": "Made" }, tr.entry_day),
      el("td", { class: "num", "data-label": "Entry price" }, tr.entry_fill_price_display),
    ];
    if (at) {
      cells.push(
        el("td", { class: "num", "data-label": "Exit day" }, at.liquidation_day ?? tr.exit_day ?? "open at the end"),
        el("td", { class: "num", "data-label": "Exit price" }, at.exit_reason === "liquidation" ? "liquidated" : (tr.exit_fill_price_display ?? "—")),
        el("td", { "data-label": "Why it ended" }, exitReasonText(at.exit_reason)),
        el("td", { class: "num", "data-label": `Gain or loss at ${lev}x` }, at.pnl_display ?? "—"),
        spot ? null : el("td", { class: "num", "data-label": "Funding fees" }, at.funding_display ?? "—"),
        el("td", { class: "num", "data-label": "Costs" }, at.costs_display ?? "—"),
      );
    } else {
      cells.push(el("td", { class: "trade-list__absent", colspan: spot ? 5 : 6, "data-label": `At ${lev}x` }, `Not opened at ${lev}x`));
    }
    cells.push(el("td", { "data-label": "Explain" }, why));
    body.append(el("tr", { class: at?.exit_reason === "liquidation" ? "is-liquidated" : null }, ...cells));
  }
  return el(
    "table",
    { class: "data-table trade-list" },
    el("caption", {}, `Every trade of the “${run.rule_name ?? run.rule_id}” rule on ${run.asset} (${run.mode}), 2020–2023, at ${lev}x. Funding fees are the regular payments between futures traders; costs are commission and slippage.`),
    el("thead", {}, head),
    body,
  );
}
