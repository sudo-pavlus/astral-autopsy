/**
 * Closing: methods in plain words from `manifest.methods` and the manifest itself (periods,
 * costs, stake), the Family size from verdicts.json, and the build information (Req 5.1).
 * The static HTML already says the same in general words, so the page reads without JavaScript.
 */
import { byId, el } from "../el";
import type { Loader } from "../data/loader";
import { whenNear } from "../data/loader";

function pair(term: string, value: string | null | undefined): HTMLElement[] {
  return value ? [el("dt", {}, term), el("dd", {}, value)] : [];
}

export function initClosing(loader: Loader): void {
  const m = loader.manifest;
  const methods = m.methods ?? {};
  byId("closing-build").replaceChildren(
    el(
      "dl",
      { class: "method-list" },
      ...pair("Development period", `${m.periods.dev.start_day} to ${m.periods.dev.end_day} (UTC days)`),
      ...pair("Test period", `${m.periods.test.start_day} to ${m.periods.test.end_day}, ${m.test_period.status === "sealed" ? "sealed until the final evaluation" : "evaluated once"}`),
      ...pair("Final evaluation", m.test_period.status === "evaluated" ? m.test_period.label_text : null),
      ...pair("Stake", m.stake.display),
      ...pair("Costs", methods.costs_text ?? m.costs.display),
      ...pair("Fills", methods.fills_text),
      ...pair("Futures", methods.futures_text),
      ...pair("Funding", methods.funding_text),
      ...pair("Leverage", methods.leverage_text),
      ...pair("Sky", `${m.sky.frame}; one snapshot per day at ${m.sky.instant_utc.slice(0, 5)} UTC, from ${m.sky.covered_start_day} to ${m.sky.covered_end_day}`),
    ),
  );
  byId("build-id").textContent = `${m.build_id}${m.fixture ? " (fixture)" : ""}`;
  byId("contract-version").textContent = `version ${m.contract_version}`;
  byId("package-version").textContent = m.package_version;
  byId("test-status").textContent = m.test_period.status === "sealed" ? "Sealed until the final evaluation" : `Evaluated once${typeof m.test_period["date"] === "string" ? `, on ${m.test_period["date"]}` : ""}`;

  whenNear(byId("closing"), () => {
    void loader.load("verdicts.json", "astral-autopsy/verdicts").then((res) => {
      const node = byId("closing-family");
      if (!res.ok) return;
      const f = res.value.family;
      node.textContent = `The pre-registered family holds m = ${f.m} tests, and its Holm correction is run at ${f.alpha_display}.`;
      node.hidden = false;
    });
  });
}
