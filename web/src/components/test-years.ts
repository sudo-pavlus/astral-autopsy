/**
 * The test years, opened once (export R30), as a separate small panel under the development
 * chart of acts 2 and 4. The development story comes first and its chart is unchanged; this
 * panel draws the opened block's exported curves and prints its generated texts. The test years
 * carry no p-value, no Holm correction and no detection limit, so none is shown. Rendering only:
 * equity multiples become thousandths of the stake for the shared cloud drawing, nothing else.
 */
import { el } from "../el";
import { openedChanceTest, openedRunTest } from "../data/guards";
import type { Cloud, LeverageKey } from "../data/types";
import { createCloud, type CloudView } from "./cloud";

const TITLE = "Test years, opened once: 2024–2026";
const NO_STATS = "These years have no p-value, no Holm correction and no detection limit, by the rule written down before testing.";

function panel(id: string, ...body: (HTMLElement | null)[]): HTMLElement {
  return el(
    "div",
    { class: "test-years", role: "group", "aria-labelledby": `${id}-title` },
    el("p", { class: "test-years__divider", "aria-hidden": "true" }),
    el("h3", { class: "test-years__title", id: `${id}-title` }, TITLE),
    ...body,
  );
}

function para(cls: string, t: string | null | undefined): HTMLElement | null {
  return t ? el("p", { class: cls }, t) : null;
}

/** Mounts a cloud drawing once the panel is in the page (it measures its box) and reveals it whole. */
function drawLater(mount: HTMLElement, cloud: Cloud, label: string, alt: string, chanceLabel: string | null): void {
  let tries = 0;
  const tick = (): void => {
    // the caller may insert the panel after another file has loaded; wait for it (about 10 s at most)
    if (!mount.isConnected) {
      if (++tries < 600) requestAnimationFrame(tick);
      return;
    }
    const view: CloudView = createCloud(mount, cloud, { startDay: "2024-01-01", oracleLabel: label, oracleLabelShort: label.length > 24 ? "The rule" : label, altText: alt, chanceLabel });
    view.setFrame(view.batches);
  };
  requestAnimationFrame(tick);
}

/** Act 2: the selected run's test-period money at the selected leverage, or null when sealed. */
export function testRunPanel(block: unknown, lev: LeverageKey, oracleLabel: string): HTMLElement | null {
  const t = openedRunTest(block);
  if (!t) return null;
  const L: LeverageKey = t.leverages.includes(lev) ? lev : "1";
  const eq = t.equity[L] ?? [];
  const s = t.summary[L];
  const mount = el("div", { class: "cloud test-years__chart" });
  const days = eq.map((_, i) => i);
  const cloud: Cloud = {
    sample: "test",
    n_curves: 0,
    of: 0,
    step_days: 1,
    day_index: days,
    curves_milli: [],
    oracle_milli: eq.map((v) => Math.round(v * 1000)),
    buy_and_hold_milli: [],
    extent_milli: [1, 1],
  };
  const figures = s
    ? el(
        "dl",
        { class: "figures test-years__figures" },
        el("dt", {}, "Score for steady gains (Sharpe ratio), 2024–2026"),
        el("dd", { class: "num" }, s.sharpe_display),
        el("dt", {}, "Money at the end (×1 = start)"),
        el("dd", { class: "num" }, s.final_equity_display ?? "—"),
      )
    : null;
  const liq = t.liquidation[L];
  const root = panel(
    "astro-test",
    para("test-years__lead", t.label_text),
    mount,
    figures,
    para("test-years__text", s?.text),
    liq ? para("test-years__liquidation", liq.text) : null,
    L !== "1" ? para("test-years__text", t.leverage_text) : null,
    para("test-years__note", "Just holding the coin is not drawn for these years: the data has no reference line for them."),
    para("test-years__note", NO_STATS),
  );
  drawLater(mount, cloud, oracleLabel, s?.alt_text ?? TITLE, null);
  return root;
}

/** Act 4: the test-period Chance cloud and median of the selected test, or null when sealed. */
export function testChancePanel(block: unknown, id: string, oracleLabel: string, chanceLabel: string): HTMLElement | null {
  const t = openedChanceTest(block);
  if (!t) return null;
  const figures = el(
    "dl",
    { class: "figures test-years__figures" },
    el("dt", {}, "Its score (Sharpe ratio), 2024–2026"),
    el("dd", { class: "num" }, t.real_sharpe_display),
    el("dt", {}, "Chance's median, 2024–2026"),
    el("dd", { class: t.median_display ? "num" : "num is-empty" }, t.median_display ?? "—"),
  );
  let mount: HTMLElement | null = null;
  if (t.cloud) mount = el("div", { class: "cloud test-years__chart" });
  const root = panel(id, para("test-years__lead", t.method_text), mount, figures, para("test-years__text", t.rank_text), para("test-years__note", NO_STATS));
  if (mount && t.cloud) {
    const c = t.cloud;
    drawLater(mount, { ...c, buy_and_hold_milli: [] }, oracleLabel, c.alt_text ?? TITLE, chanceLabel);
  }
  return root;
}
