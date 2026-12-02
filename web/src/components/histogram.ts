/**
 * The histogram of the null Sharpe values (Req 9.4): bars from the exported `edges` and `counts`
 * (bins chosen by Python), a marker at the exported `real_x`, labelled with the exported Display
 * string. Rendering operations only; no binning, sorting or ranking happens here.
 */
import { scaleLinear } from "d3-scale";
import { el, svg } from "../el";
import type { ChanceDev } from "../data/types";
import { linearTicks, tickLabel } from "./axes";
import { tokenPx } from "./tokens";

export interface Histogram {
  destroy(): void;
}

let hatchUid = 0;

export interface HistogramWords {
  /** "fake astrologer" */
  one: string;
  /** "fake astrologers" */
  many: string;
}
const ASTRO_WORDS: HistogramWords = { one: "fake astrologer", many: "fake astrologers" };

export function createHistogram(mount: HTMLElement, dev: ChanceDev, markerLabel: string, words: HistogramWords = ASTRO_WORDS): Histogram {
  const h = dev.histogram;
  let raf = 0;
  const ro = new ResizeObserver(() => {
    if (raf) cancelAnimationFrame(raf);
    raf = requestAnimationFrame(() => {
      raf = 0;
      draw();
    });
  });

  function draw(): void {
    if (!h || h.edges.length < 2 || h.counts.length !== h.edges.length - 1) return;
    const W = Math.floor(mount.clientWidth);
    const H = Math.floor(mount.clientHeight);
    if (W < 120 || H < 100) return;
    const pad = tokenPx("--chart-pad");
    const axisH = tokenPx("--chart-axis-h");
    const labelH = tokenPx("--t-small") * 1.35;
    const x0 = pad;
    const x1 = W - pad;
    const top = pad * 0.5 + labelH * 2.4;
    // a row of its own for the rule's marker label, so that it never sits on a bar
    const markerRow = top + labelH * 0.7;
    const barsTop = top + labelH * 1.5;
    const bottom = H - axisH - labelH;
    const lo = h.edges[0]!;
    const hi = h.edges[h.edges.length - 1]!;
    const x = scaleLinear().domain([Math.min(lo, h.real_x), Math.max(hi, h.real_x)]).range([x0, x1]);
    // axis extent of the bar heights (a Rendering operation)
    const maxCount = Math.max(1, ...h.counts);
    const y = scaleLinear().domain([0, maxCount]).range([bottom, barsTop]);

    const root = svg("svg", { class: "histogram__svg", viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", "aria-label": dev.alt_text });
    const hatchId = `histogram-hatch-${++hatchUid}`;
    root.append(
      svg(
        "defs",
        {},
        svg(
          "pattern",
          { id: hatchId, width: 5, height: 5, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
          svg("line", { class: "histogram__hatch", x1: 0, y1: 0, x2: 0, y2: 5 }),
        ),
      ),
    );
    // engraved bars: a hairline outline and a light hatch, no heavy fill
    const bars = svg("g", { class: "histogram__bars" });
    h.counts.forEach((c, i) => {
      if (c <= 0) return;
      const a = x(h.edges[i]!);
      const b = x(h.edges[i + 1]!);
      bars.append(svg("rect", { class: "histogram__bar", x: a + 0.5, y: y(c), width: Math.max(1, b - a - 1), height: bottom - y(c), fill: `url(#${hatchId})` }));
    });
    const frame = svg("g", { class: "histogram__frame" });
    frame.append(
      svg("text", { class: "histogram__pane-title", x: x0, y: pad * 0.5 + labelH * 0.75 }, W < 560 ? `Each ${words.one}'s score` : `The score of each ${words.one}, 2020–2023`),
      svg("text", { class: "histogram__pane-note", x: x0, y: pad * 0.5 + labelH * 1.75 }, W < 560 ? "bar height: number of fakes" : `bar height: how many ${words.many} got that score`),
      svg("line", { class: "histogram__baseline", x1: x0, x2: x1, y1: bottom, y2: bottom }),
    );
    for (const t of linearTicks(x.domain()[0]!, x.domain()[1]!, x1 - x0, tokenPx("--t-small") * 3.2)) {
      const xx = x(t);
      frame.append(
        svg("line", { class: "histogram__tick-mark", x1: xx, x2: xx, y1: bottom, y2: bottom + axisH * 0.25 }),
        svg("text", { class: "histogram__tick", x: xx, y: bottom + axisH * 0.75, "text-anchor": "middle" }, tickLabel(t)),
      );
    }
    frame.append(
      svg("text", { class: "histogram__axis-label", x: (x0 + x1) / 2, y: H - labelH * 0.3, "text-anchor": "middle" }, W < 560 ? "score (Sharpe ratio): higher = steadier gains" : "score for steady gains (Sharpe ratio): higher is better, below 0 is a loss"),
    );
    const mx = x(h.real_x);
    const right = mx > (x0 + x1) / 2;
    const marker = svg(
      "g",
      { class: "histogram__marker" },
      svg("line", { class: "histogram__marker-line", x1: mx, x2: mx, y1: markerRow + labelH * 0.3, y2: bottom }),
      svg("text", { class: "histogram__marker-label", x: right ? mx - 6 : mx + 6, y: markerRow, "text-anchor": right ? "end" : "start", "dominant-baseline": "middle" }, markerLabel),
    );
    root.append(bars, frame, marker);
    mount.replaceChildren(root);
  }

  ro.observe(mount);
  draw();
  return {
    destroy() {
      ro.disconnect();
      mount.replaceChildren();
    },
  };
}

/** "Show as table" for the histogram (Req 19.5): exported edges (3 decimals) and counts. */
export function histogramTable(dev: ChanceDev, words: HistogramWords = ASTRO_WORDS): HTMLTableElement | null {
  const h = dev.histogram;
  if (!h) return null;
  const tbody = el("tbody");
  h.counts.forEach((c, i) => {
    const a = h.edges[i];
    const b = h.edges[i + 1];
    if (a === undefined || b === undefined) return;
    tbody.append(el("tr", {}, el("td", { class: "num" }, a.toFixed(3)), el("td", { class: "num" }, b.toFixed(3)), el("td", { class: "num" }, String(c))));
  });
  return el(
    "table",
    { class: "data-table" },
    el("caption", {}, `How many ${words.many} got each score (Sharpe ratio): each row holds the scores from its lower edge up to, not including, its upper edge (the last row includes its upper edge)`),
    el("thead", {}, el("tr", {}, ...["Score from", "Score to", words.many.charAt(0).toUpperCase() + words.many.slice(1)].map((t) => el("th", { scope: "col" }, t)))),
    tbody,
  );
}
