/**
 * Act 5's line-up (export R28): one row per pre-registered family test on one shared Sharpe axis.
 * Each row shows Chance's band (5th to 95th percentile, exported), its median tick, and the test's
 * own Sharpe as a dot (gold for the Astrologer, verdigris for the Machine). A row is a button that
 * opens the certificate panel. Positions on the axis are a rendering of exported numbers; no
 * statistic is computed and no word is chosen from a comparison here.
 *
 * The panel (Req 12.6 pattern, like "Why did the bot trade?"): non-modal, a side sheet at >= 960 px
 * and a bottom sheet below; its heading takes focus on open; Escape and the close button close it;
 * focus returns to the row that opened it. Only one panel is open at a time (panels.ts).
 */
import { el, svg } from "../el";
import { certTestPoint, checkLineupAxis } from "../data/guards";
import { axisPercent, lineupRows, type LineupRow } from "../data/lookup";
import type { Certificate, LineupAxis, VerdictsFile } from "../data/types";
import { renderCertificate } from "./certificate";
import { more } from "./more";
import { claimPanel, registerPanel } from "./panels";

export const PANEL_ID = "cert-panel";
const TITLE_ID = "cert-panel-title";

interface PanelDom {
  root: HTMLElement;
  body: HTMLElement;
}

let dom: PanelDom | null = null;
let opener: HTMLButtonElement | null = null;

function setExpanded(btn: HTMLButtonElement | null, on: boolean): void {
  btn?.setAttribute("aria-expanded", on ? "true" : "false");
}

function hide(): void {
  if (!dom || dom.root.hidden) return;
  dom.root.hidden = true;
  dom.body.replaceChildren();
  setExpanded(opener, false);
}

function ensure(): PanelDom {
  if (dom) return dom;
  const close = el(
    "button",
    { class: "button trace__close cert-panel__close", type: "button" },
    el("span", { class: "trace__close-icon", "aria-hidden": "true" }),
    "Close",
  );
  const body = el("div", { class: "cert-panel__body" });
  const root = el(
    "aside",
    { class: "cert-panel", id: PANEL_ID, "aria-labelledby": TITLE_ID, hidden: true },
    el("div", { class: "cert-panel__bar" }, el("p", { class: "cert-panel__kicker" }, "Certificate"), close),
    body,
  );
  close.addEventListener("click", () => closeCertPanel());
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && dom && !dom.root.hidden) {
      e.preventDefault();
      closeCertPanel();
    }
  });
  document.body.append(root);
  dom = { root, body };
  registerPanel("certificate", () => {
    hide();
    opener = null;
  });
  return dom;
}

export function openCertPanel(c: Certificate, from: HTMLButtonElement): void {
  const d = ensure();
  if (opener && opener !== from) setExpanded(opener, false);
  opener = from;
  d.body.replaceChildren(renderCertificate(c, { headingId: TITLE_ID, linesOutside: true }));
  d.root.hidden = false;
  claimPanel("certificate");
  setExpanded(from, true);
  d.body.scrollTop = 0;
  d.root.querySelector<HTMLElement>(`#${TITLE_ID}`)?.focus();
}

export function closeCertPanel(): void {
  if (!dom || dom.root.hidden) return;
  const back = opener;
  hide();
  opener = null;
  if (back && back.isConnected) back.focus();
}

export function isCertPanelOpen(): boolean {
  return !!dom && !dom.root.hidden;
}

// ---------------------------------------------------------------- the chart

function strip(row: LineupRow, axis: LineupAxis): SVGSVGElement {
  const pct = (x: number): string => `${axisPercent(axis, x)}%`;
  const s = svg("svg", { class: "lineup__strip", "aria-hidden": "true", focusable: "false" });
  for (const t of axis.ticks) {
    s.append(svg("line", { class: t === 0 ? "lineup__grid lineup__grid--zero" : "lineup__grid", x1: pct(t), x2: pct(t), y1: "0%", y2: "100%" }));
  }
  const b = row.band;
  if (b) {
    const x0 = axisPercent(axis, b.values.q05);
    const x1 = axisPercent(axis, b.values.q95);
    s.append(
      svg("rect", { class: "lineup__band", x: `${x0}%`, width: `${Math.max(0, x1 - x0)}%`, y: "25%", height: "50%" }),
      svg("line", { class: "lineup__median", x1: pct(b.values.q50), x2: pct(b.values.q50), y1: "12%", y2: "88%" }),
      svg("circle", { class: `lineup__dot lineup__dot--${row.cert.oracle}`, cx: pct(b.dot), cy: "50%", r: 7 }),
    );
  }
  const tp = certTestPoint(row.cert);
  if (tp) {
    // the opened test years (export R30): a short tick for their Chance median, a hollow ring for the score
    if (tp.median !== null) s.append(svg("line", { class: "lineup__median lineup__median--test", x1: pct(tp.median), x2: pct(tp.median), y1: "30%", y2: "70%" }));
    s.append(svg("circle", { class: `lineup__ring lineup__ring--${row.cert.oracle}`, cx: pct(tp.sharpe), cy: "50%", r: 5 }));
  }
  return s;
}

/** Words after the visible label (rule and coin) inside the row's button, for screen readers. */
function rowLabel(row: LineupRow): string {
  const b = row.band;
  if (!b) return ": no Chance band in the data. Open its certificate.";
  const who = row.cert.oracle === "machine" ? "fake machines" : "fake astrologers";
  const tp = certTestPoint(row.cert);
  const test = tp ? ` On 2024–2026 its score ${tp.sharpeDisplay}${tp.medianDisplay ? `, Chance's median ${tp.medianDisplay}` : ""}.` : "";
  return `: its score ${b.dotDisplay}; the middle 90% of ${who} score ${b.display.q05} to ${b.display.q95}, median ${b.display.q50}.${test} Open its certificate.`;
}

function rowButton(row: LineupRow, axis: LineupAxis): HTMLLIElement {
  const btn = el(
    "button",
    {
      class: `lineup__row lineup__row--${row.cert.oracle}`,
      type: "button",
      "aria-expanded": "false",
      "aria-controls": PANEL_ID,
      "data-test-key": row.cert.test_key,
    },
    el("span", { class: "lineup__label" }, el("span", { class: "lineup__name" }, row.name), " ", el("span", { class: "lineup__coin" }, row.coin)),
    el("span", { class: "visually-hidden" }, rowLabel(row)),
    el("span", { class: "lineup__plot" }, strip(row, axis)),
  );
  btn.addEventListener("click", () => {
    if (isCertPanelOpen() && opener === btn) closeCertPanel();
    else openCertPanel(row.cert, btn);
  });
  return el("li", { class: "lineup__item" }, btn);
}

function axisRow(axis: LineupAxis): HTMLElement {
  const s = svg("svg", { class: "lineup__ticks", "aria-hidden": "true", focusable: "false" });
  axis.ticks.forEach((t, i) => {
    const anchor = i === 0 ? "start" : i === axis.ticks.length - 1 ? "end" : "middle";
    s.append(svg("text", { class: "lineup__tick", x: `${axisPercent(axis, t)}%`, y: "70%", "text-anchor": anchor }, axis.ticks_display[i] ?? ""));
  });
  return el(
    "div",
    { class: "lineup__axis" },
    el("span", { class: "lineup__label lineup__label--axis", "aria-hidden": "true" }),
    el("span", { class: "lineup__plot" }, s),
  );
}

function table(rows: LineupRow[]): HTMLElement {
  const opened = rows.some((r) => certTestPoint(r.cert) !== null);
  const head = ["Test", "Its score (Sharpe)", "Chance, 5th percentile", "Chance, median", "Chance, 95th percentile", "p, one-sided", "Holm-adjusted p"];
  if (opened) head.push("2024–2026 score", "2024–2026 Chance median");
  return el(
    "details",
    { class: "table-view", id: "lineup-table" },
    el("summary", {}, "Show the line-up as a table"),
    el(
      "div",
      { class: "table-view__body" },
      el(
        "table",
        { class: "data-table" },
        el("caption", {}, opened ? "One row per pre-registered test, without leverage (1x): 2020–2023, then the test years 2024–2026 (no p-value or Holm correction exists for them)." : "One row per pre-registered test, 2020–2023, without leverage (1x)."),
        el("thead", {}, el("tr", {}, ...head.map((h) => el("th", { scope: "col" }, h)))),
        el(
          "tbody",
          {},
          ...rows.map((r) =>
            el(
              "tr",
              {},
              el("th", { scope: "row" }, `${r.name}, ${r.coin}`),
              el("td", { class: "num" }, r.cert.lines.dev_sharpe ?? "—"),
              el("td", { class: "num" }, r.band?.display.q05 ?? "—"),
              el("td", { class: "num" }, r.band?.display.q50 ?? "—"),
              el("td", { class: "num" }, r.band?.display.q95 ?? "—"),
              el("td", { class: "num" }, r.cert.lines.p ?? "—"),
              el("td", { class: "num" }, r.cert.lines.p_holm ?? "—"),
              ...(opened
                ? [
                    el("td", { class: "num" }, certTestPoint(r.cert)?.sharpeDisplay ?? "—"),
                    el("td", { class: "num" }, certTestPoint(r.cert)?.medianDisplay ?? "—"),
                  ]
                : []),
            ),
          ),
        ),
      ),
    ),
  );
}

function legend(hasMachine: boolean, opened: boolean): HTMLElement {
  return el(
    "p",
    { class: "lineup__legend" },
    el("span", { class: "lineup__key" }, el("span", { class: "lineup__swatch lineup__swatch--band", "aria-hidden": "true" }), "the middle 90% of Chance's scores"),
    el("span", { class: "lineup__key" }, el("span", { class: "lineup__swatch lineup__swatch--median", "aria-hidden": "true" }), "Chance's median"),
    el("span", { class: "lineup__key" }, el("span", { class: "lineup__swatch lineup__swatch--astrologer", "aria-hidden": "true" }), "the Astrologer's rule"),
    hasMachine ? el("span", { class: "lineup__key" }, el("span", { class: "lineup__swatch lineup__swatch--machine", "aria-hidden": "true" }), "the Machine") : null,
    opened ? el("span", { class: "lineup__key" }, el("span", { class: "lineup__swatch lineup__swatch--ring", "aria-hidden": "true" }), "2024–2026 score") : null,
    opened ? el("span", { class: "lineup__key" }, el("span", { class: "lineup__swatch lineup__swatch--median-test", "aria-hidden": "true" }), "2024–2026 Chance median") : null,
  );
}

/** The line-up, or null when the data carries no usable axis (the caller then shows the certificates). */
export function renderLineup(v: VerdictsFile): HTMLElement | null {
  const axis = checkLineupAxis(v.lineup_axis);
  if (!axis) return null;
  const { astrologer, machine } = lineupRows(v);
  if (astrologer.length + machine.length === 0) return null;
  const group = (title: string, id: string, cls: string, rows: LineupRow[]): HTMLElement[] =>
    rows.length === 0
      ? []
      : [
          el("h4", { class: "lineup__group", id }, el("span", { class: `oracle oracle--${cls}` }, title)),
          el("ul", { class: "lineup__rows", "aria-labelledby": id }, ...rows.map((r) => rowButton(r, axis))),
        ];
  const summaries = [v.oracle_summary_text["astrologer"], v.oracle_summary_text["machine"]].filter((t): t is string => !!t);
  const all = [...astrologer, ...machine];
  const opened = all.some((r) => certTestPoint(r.cert) !== null);
  const fin = v.family.final;
  return el(
    "section",
    { class: "lineup", id: "lineup", "aria-labelledby": "lineup-title" },
    el("h3", { class: "cert-group__title", id: "lineup-title" }, "The line-up"),
    legend(machine.length > 0, opened),
    el(
      "div",
      { class: "lineup__chart" },
      ...group("The Astrologer", "cert-astrologer-title", "astrologer", astrologer),
      ...group("The Machine", "cert-machine-title", "machine", machine),
      axisRow(axis),
      el("p", { class: "lineup__axis-label" }, axis.label_text),
    ),
    el("p", { class: "lineup__hint" }, "Choose a row to read its certificate."),
    more(
      "The details",
      ...summaries.map((t) => el("p", {}, t)),
      fin ? el("p", { class: "lineup__subhead" }, "Descriptive, not significant") : null,
      fin ? el("p", { class: "lineup__descriptive" }, fin.above_text) : null,
      el("p", {}, `The band runs from the 5th to the 95th percentile of each test's Chance scores, with a tick at the median. Percentiles: ${axis.quantile_method}.`),
      table(all),
    ),
  );
}
