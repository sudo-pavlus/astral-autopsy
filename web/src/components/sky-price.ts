/**
 * Act 1, last Step: "the sky over the price". The development-period daily close of one asset on
 * a log scale, with the sky's rhythm above it as engraved rows (moon phases, Mercury retrograde
 * spans, lunar eclipses). No rule, no position, no result.
 *
 * Rendering operations only: day index -> x, price -> y (log scale from the exported extent),
 * event day -> x. A Mercury span is drawn from a "start" event to the next "end" event in file
 * order; nothing is derived from prices.
 */
import { scaleLinear, scaleLog } from "d3-scale";
import { area, line } from "d3-shape";
import { el, svg } from "../el";
import { addDays, dayIndex } from "../data/dates";
import { assetPlain, marketExtent } from "../data/lookup";
import type { EventsFile, MarketFile, SkyEventEntry } from "../data/types";
import { logTicks, moonMarkPlan, tickLabel, yearTicks } from "./axes";
import { tokenPx } from "./tokens";

export interface SkyPriceOptions {
  asset: string;
  periodLabel: string;
}

export interface SkyPrice {
  render(): void;
  destroy(): void;
}

export function createSkyPrice(
  mount: HTMLElement,
  market: MarketFile,
  events: EventsFile,
  opts: SkyPriceOptions,
): SkyPrice {
  const closes = market.assets[opts.asset]?.close ?? [];
  const extent = marketExtent(market, opts.asset);
  const T = closes.length;
  const startDay = market.start_day;
  const evOffset = dayIndex(events.start_day, startDay);

  const moon = events.events.filter((e) => e.kind === "moon_phase");
  const mercury = events.events.filter((e) => e.kind === "mercury_retrograde");
  const eclipses = events.events.filter((e) => e.kind === "lunar_eclipse");

  // Mercury spans: pair each start with the next end, in file order.
  const spans: [number, number][] = [];
  let open: number | null = null;
  for (const e of mercury) {
    const d = e.day + evOffset;
    if (e.subtype === "start") open = d;
    else if (e.subtype === "end") {
      spans.push([open ?? 0, d]);
      open = null;
    }
  }
  if (open !== null) spans.push([open, T - 1]);

  let frame = 0;
  const ro = new ResizeObserver(() => {
    if (frame) cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      frame = 0;
      draw();
    });
  });

  function draw(): void {
    const width = Math.floor(mount.clientWidth);
    const height = Math.floor(mount.clientHeight);
    if (width < 50 || height < 120 || T < 2 || !extent) return;

    const pad = tokenPx("--chart-pad");
    const rowH = tokenPx("--chart-row-h");
    const axisH = tokenPx("--chart-axis-h");
    const labelH = tokenPx("--t-small") * 1.3;
    const marker = tokenPx("--chart-marker");

    const x0 = pad;
    const x1 = width - pad;
    const rowsTop = pad;
    const rowBlock = labelH + rowH;
    const rows = 3;
    const plotTop = rowsTop + rows * rowBlock + pad;
    const plotBottom = height - axisH;
    if (plotBottom - plotTop < 60) return;

    const x = scaleLinear().domain([0, T - 1]).range([x0, x1]);
    const y = scaleLog().domain(extent).range([plotBottom, plotTop + labelH]);

    const root = svg("svg", {
      class: "sky-price__svg",
      viewBox: `0 0 ${width} ${height}`,
      width,
      height,
      role: "img",
      "aria-labelledby": "price-caption",
    });

    const gradId = "sky-price-wash";
    root.append(
      svg(
        "defs",
        {},
        svg(
          "linearGradient",
          { id: gradId, x1: 0, y1: 0, x2: 0, y2: 1 },
          svg("stop", { class: "sky-price__wash-stop", offset: "0" }),
          svg("stop", { class: "sky-price__wash-stop sky-price__wash-stop--end", offset: "1" }),
        ),
        svg(
          "pattern",
          { id: "sky-price-hatch", width: 5, height: 5, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
          svg("line", { class: "sky-price__hatch-line", x1: 0, y1: 0, x2: 0, y2: 5 }),
        ),
      ),
    );

    // ---- sky rows
    const rowsG = svg("g", { class: "sky-price__rows" });
    const rowY = (i: number): number => rowsTop + i * rowBlock + labelH + rowH / 2;
    const rowLabel = (i: number, text: string): SVGTextElement =>
      svg("text", { class: "sky-price__row-label", x: x0, y: rowsTop + i * rowBlock + labelH * 0.8 }, text);

    // row 0: moon phases, thinned to the available width so the row never fuses into a bar
    const plan = moonMarkPlan((x1 - x0) / Math.max(1, T - 1), marker);
    const r0 = svg("g", { class: "sky-price__row sky-price__row--moon" });
    r0.append(
      svg("line", { class: "sky-price__row-rule", x1: x0, x2: x1, y1: rowY(0), y2: rowY(0) }),
      rowLabel(0, plan.showFull ? "Moon phases: new (filled), full (open)" : "New moons"),
    );
    let dNew = "";
    let dFull = "";
    let dQuarter = "";
    for (const e of moon) {
      const cx = x(e.day + evOffset);
      const cy = rowY(0);
      if (e.subtype === "new") dNew += circlePath(cx, cy, plan.r);
      else if (e.subtype === "full") {
        if (plan.showFull) dFull += circlePath(cx, cy, plan.r);
      } else if (plan.showQuarter) dQuarter += `M${cx.toFixed(1)} ${(cy - marker * 0.6).toFixed(1)}v${(marker * 1.2).toFixed(1)}`;
    }
    r0.append(
      svg("path", { class: "sky-price__quarter", d: dQuarter }),
      svg("path", { class: "sky-price__full", d: dFull }),
      svg("path", { class: "sky-price__new", d: dNew }),
    );

    // row 1: Mercury retrograde spans
    const r1 = svg("g", { class: "sky-price__row sky-price__row--mercury" });
    r1.append(svg("line", { class: "sky-price__row-rule", x1: x0, x2: x1, y1: rowY(1), y2: rowY(1) }), rowLabel(1, "Mercury retrograde"));
    for (const [a, b] of spans) {
      const xa = x(Math.max(0, a));
      const xb = x(Math.min(T - 1, b));
      r1.append(
        svg("rect", {
          class: "sky-price__span",
          x: xa,
          y: rowY(1) - rowH * 0.32,
          width: Math.max(1, xb - xa),
          height: rowH * 0.64,
          fill: "url(#sky-price-hatch)",
        }),
        svg("path", {
          class: "sky-price__span-edge",
          d: `M${xa.toFixed(1)} ${(rowY(1) - rowH * 0.4).toFixed(1)}v${(rowH * 0.8).toFixed(1)}M${xb.toFixed(1)} ${(rowY(1) - rowH * 0.4).toFixed(1)}v${(rowH * 0.8).toFixed(1)}`,
        }),
      );
    }

    // row 2: lunar eclipses
    const r2 = svg("g", { class: "sky-price__row sky-price__row--eclipse" });
    r2.append(svg("line", { class: "sky-price__row-rule", x1: x0, x2: x1, y1: rowY(2), y2: rowY(2) }), rowLabel(2, "Lunar eclipses"));
    for (const e of eclipses) {
      const cx = x(e.day + evOffset);
      r2.append(
        svg("circle", { class: "sky-price__eclipse", cx, cy: rowY(2), r: marker * 1.5 }),
        svg("path", { class: "sky-price__eclipse-shadow", d: halfDisc(cx, rowY(2), marker * 1.5) }),
      );
    }
    rowsG.append(r0, r1, r2);

    // ---- price plot
    const plot = svg("g", { class: "sky-price__plot" });
    // Log-axis ticks, thinned by the available height so that labels never collide.
    const ticks = logTicks(extent[0], extent[1], plotBottom - (plotTop + labelH), labelH * 1.4);
    for (const t of ticks) {
      const yy = y(t);
      plot.append(
        svg("line", { class: "sky-price__grid", x1: x0, x2: x1, y1: yy, y2: yy }),
        svg("text", { class: "sky-price__tick", x: x0, y: yy - 4 }, tickLabel(t)),
      );
    }
    plot.append(svg("text", { class: "sky-price__axis-label", x: x1, y: plotTop + labelH * 0.8, "text-anchor": "end" }, `${assetPlain(opts.asset)}'s price, US dollars`));

    const idx = closes.map((_, i) => i);
    const ln = line<number>()
      .x((i) => x(i))
      .y((i) => y(closes[i] ?? extent[0]));
    const ar = area<number>()
      .x((i) => x(i))
      .y0(plotBottom)
      .y1((i) => y(closes[i] ?? extent[0]));
    plot.append(
      svg("path", { class: "sky-price__wash", d: ar(idx) ?? "", fill: `url(#${gradId})` }),
      svg("path", { class: "sky-price__line", d: ln(idx) ?? "" }),
    );

    // ---- year axis: ticks at 1 January, labels centred in each year
    const axis = svg("g", { class: "sky-price__axis" });
    axis.append(svg("line", { class: "sky-price__baseline", x1: x0, x2: x1, y1: plotBottom, y2: plotBottom }));
    for (const yt of yearTicks(startDay, T)) {
      const xa = x(yt.start);
      axis.append(svg("line", { class: "sky-price__year-tick", x1: xa, x2: xa, y1: plotBottom, y2: plotBottom + axisH * 0.35 }));
      axis.append(
        svg("text", { class: "sky-price__year", x: (xa + x(yt.end)) / 2, y: plotBottom + axisH * 0.75, "text-anchor": "middle" }, String(yt.year)),
      );
    }

    root.append(rowsG, plot, axis);
    mount.replaceChildren(root);
  }

  ro.observe(mount);
  draw();

  return {
    render: draw,
    destroy() {
      ro.disconnect();
    },
  };
}

function circlePath(cx: number, cy: number, r: number): string {
  return `M${(cx - r).toFixed(1)} ${cy.toFixed(1)}a${r} ${r} 0 1 0 ${(2 * r).toFixed(1)} 0a${r} ${r} 0 1 0 ${(-2 * r).toFixed(1)} 0`;
}

function halfDisc(cx: number, cy: number, r: number): string {
  return `M${cx.toFixed(1)} ${(cy - r).toFixed(1)}a${r} ${r} 0 0 0 0 ${(2 * r).toFixed(1)}z`;
}

/** The "Show as table" view: day, close (2 decimals as exported) and that day's sky events. */
export function buildPriceTable(market: MarketFile, events: EventsFile, asset: string): HTMLTableElement {
  const closes = market.assets[asset]?.close ?? [];
  const evOffset = dayIndex(events.start_day, market.start_day);
  const byDay = new Map<number, SkyEventEntry[]>();
  for (const e of events.events) {
    if (e.kind !== "moon_phase" && e.kind !== "mercury_retrograde" && e.kind !== "lunar_eclipse") continue;
    const d = e.day + evOffset;
    const list = byDay.get(d);
    if (list) list.push(e);
    else byDay.set(d, [e]);
  }
  const start = market.start_day;
  const tbody = el("tbody");
  closes.forEach((c, i) => {
    const day = addDays(start, i);
    const evs = byDay.get(i) ?? [];
    tbody.append(
      el(
        "tr",
        {},
        el("th", { scope: "row" }, day),
        el("td", { class: "num" }, c.toFixed(2)),
        el("td", {}, evs.map((e) => e.label_text).join(" ")),
      ),
    );
  });
  return el(
    "table",
    { class: "data-table" },
    el("caption", {}, `${assetPlain(asset)}'s closing price each day in US dollars (${asset}), 2020–2023, with the sky events of each day`),
    el(
      "thead",
      {},
      el("tr", {}, el("th", { scope: "col" }, "Day (UTC)"), el("th", { scope: "col" }, "Closing price"), el("th", { scope: "col" }, "Sky events")),
    ),
    tbody,
  );
}
