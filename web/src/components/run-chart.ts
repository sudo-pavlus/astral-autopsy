/**
 * Act 2's Stage chart (Req 7.3, 7.4, 13.2, 13.3): the asset's daily close on a log scale with the
 * rule's windows, the account's exposure and the trade markers, and below it, on the same time
 * axis, the run's equity with the buy-and-hold reference.
 *
 * Rendering operations only: day index -> x, price and equity -> y on log scales whose domains
 * are the exported extents; the playhead reveals the data up to a day with a clip. Every text is
 * a static label or comes from the data. Trade markers are HTML <button>s over the SVG, so that
 * pointer, touch and keyboard reach them (Req 12.1); one is in the tab order (roving tabindex).
 */
import { scaleLinear, scaleLog } from "d3-scale";
import { line } from "d3-shape";
import { el, svg } from "../el";
import { dayIndex } from "../data/dates";
import { logDomain, marketExtent, positiveExtent, segmentsOf, tradeAt, unionExtent } from "../data/lookup";
import type { BuyAndHold, LeverageKey, MarketFile, RunFile, Trade } from "../data/types";
import { logTicks, tickLabel, yearTicks } from "./axes";
import { tokenPx } from "./tokens";

export interface RunChartInput {
  run: RunFile;
  market: MarketFile;
  leverage: LeverageKey;
  bah: BuyAndHold | undefined;
}

export interface RunChart {
  setInput(input: RunChartInput): void;
  /** Reveal the data up to and including this day index. */
  setDay(day: number): void;
  /** Move focus to a trade marker; false when it is not visible. */
  focusTrade(tradeId: number): boolean;
  destroy(): void;
}

interface Marker {
  btn: HTMLButtonElement;
  idx: number;
  tradeId: number;
}

let uid = 0;

export function createRunChart(mount: HTMLElement, onTrade: (trade: Trade, opener: HTMLElement) => void): RunChart {
  const id = `run-chart-${++uid}`;
  let input: RunChartInput | null = null;
  let day = 0;
  let markers: Marker[] = [];
  let reveal: SVGRectElement | null = null;
  let head: SVGGElement | null = null;
  let xOf: ((i: number) => number) | null = null;
  let width = 0;
  let frame = 0;

  const ro = new ResizeObserver(() => {
    if (frame) cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      frame = 0;
      draw();
    });
  });
  ro.observe(mount);

  function draw(): void {
    if (!input) return;
    const W = Math.floor(mount.clientWidth);
    const H = Math.floor(mount.clientHeight);
    if (W < 120 || H < 160) return;
    width = W;
    const { run, market, leverage: L, bah } = input;
    const dev = run.dev;
    const T = dev.n_days;
    const off = dayIndex(dev.start_day, market.start_day);
    const closes = market.assets[run.asset]?.close ?? [];
    const priceExt = marketExtent(market, run.asset);
    const eq = dev.equity[L] ?? [];
    const eqExt = dev.extent[L] ?? positiveExtent(eq);
    const bahExt = bah ? (bah.extent ?? positiveExtent(bah.equity)) : null;
    const eqDomain = logDomain(unionExtent(eqExt, bahExt) ?? [1, 1]);

    const pad = tokenPx("--chart-pad");
    const laneH = tokenPx("--chart-lane-h");
    const axisH = tokenPx("--chart-axis-h");
    const gap = tokenPx("--chart-gap");
    const labelH = tokenPx("--t-small") * 1.35;

    const x0 = pad;
    const x1 = W - pad;
    const laneTop = (i: number): number => pad * 0.25 + i * (laneH + 4);
    const priceTop = laneTop(2) + gap * 0.75;
    const avail = H - axisH - priceTop - gap;
    const priceH = Math.round(avail * 0.56);
    const priceBottom = priceTop + priceH;
    const eqTop = priceBottom + gap;
    const eqBottom = H - axisH;

    const x = scaleLinear().domain([0, Math.max(1, T - 1)]).range([x0, x1]);
    xOf = (i: number) => x(i);
    const xEnd = (i: number): number => Math.min(x1, x(i));
    const yP = priceExt ? scaleLog().domain(logDomain(priceExt)).range([priceBottom, priceTop + labelH]) : null;
    const yE = scaleLog().domain(eqDomain).range([eqBottom, eqTop + labelH]).clamp(true);

    const root = svg("svg", {
      class: "run-chart__svg",
      viewBox: `0 0 ${W} ${H}`,
      width: W,
      height: H,
      role: "img",
      "aria-label": dev.alt_text[L] ?? `Price and equity of ${run.rule_id}`,
    });
    reveal = svg("rect", { class: "run-chart__reveal", x: 0, y: 0, width: W, height: H });
    root.append(
      svg(
        "defs",
        {},
        svg("clipPath", { id: `${id}-clip` }, reveal),
        svg(
          "pattern",
          { id: `${id}-short`, width: 4, height: 4, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
          svg("line", { class: "run-chart__short-hatch", x1: 0, y1: 0, x2: 0, y2: 4 }),
        ),
      ),
    );

    // ---------- static frame: lanes' labels, grids, ticks, pane titles, year axis (not clipped)
    const frameG = svg("g", { class: "run-chart__frame" });
    const data = svg("g", { class: "run-chart__data", "clip-path": `url(#${id}-clip)` });

    // lanes: the rule's windows as decided (before the spot mapping and the next-open shift)
    const laneLabels = [
      "LONG windows",
      dev.spot_mapped ? "SHORT windows, held FLAT in spot" : "SHORT windows",
    ];
    for (let i = 0; i < 2; i++) {
      const yy = laneTop(i);
      frameG.append(
        svg("rect", { class: "run-chart__lane", x: x0, y: yy, width: x1 - x0, height: laneH }),
        svg("text", { class: "run-chart__lane-label", x: x0 + 4, y: yy + laneH * 0.72 }, laneLabels[i] ?? ""),
      );
    }
    for (const [s, len] of segmentsOf(dev.rule_positions, 1)) {
      data.append(svg("rect", { class: "run-chart__win run-chart__win--long", x: x(s), y: laneTop(0) + laneH * 0.2, width: Math.max(1, xEnd(s + len) - x(s)), height: laneH * 0.6 }));
    }
    for (const [s, len] of segmentsOf(dev.rule_positions, -1)) {
      data.append(
        svg("rect", {
          class: "run-chart__win run-chart__win--short",
          x: x(s),
          y: laneTop(1) + laneH * 0.2,
          width: Math.max(1, xEnd(s + len) - x(s)),
          height: laneH * 0.6,
          fill: `url(#${id}-short)`,
        }),
      );
    }

    // price pane (shorter titles on narrow Stages, so that the two never overlap)
    const narrow = W < 560;
    frameG.append(
      svg("text", { class: "run-chart__pane-title", x: x0, y: priceTop + labelH * 0.75 }, narrow ? `${run.asset} close, log scale` : `${run.asset} close, USDT, log scale`),
    );
    if (!narrow) {
      frameG.append(svg("text", { class: "run-chart__pane-note", x: x1, y: priceTop + labelH * 0.75, "text-anchor": "end" }, "shaded: position held"));
    }
    if (yP && priceExt) {
      for (const t of logTicks(...logDomain(priceExt), priceH - labelH, labelH * 1.25)) {
        const yy = yP(t);
        frameG.append(
          svg("line", { class: "run-chart__grid", x1: x0, x2: x1, y1: yy, y2: yy }),
          svg("text", { class: "run-chart__tick", x: x0, y: yy - 4 }, tickLabel(t)),
        );
      }
      // exposure bands (held), full height of the price pane
      for (const [code, cls] of [[1, "long"], [-1, "short"]] as const) {
        for (const [s, len] of segmentsOf(dev.held, code)) {
          data.append(svg("rect", { class: `run-chart__held run-chart__held--${cls}`, x: x(s), y: priceTop + labelH, width: Math.max(1, xEnd(s + len) - x(s)), height: priceH - labelH }));
        }
      }
      const idx = Array.from({ length: T }, (_, i) => i);
      const pl = line<number>()
        .defined((i) => (closes[i + off] ?? 0) > 0)
        .x((i) => x(i))
        .y((i) => yP(closes[i + off] ?? 1));
      data.append(svg("path", { class: "run-chart__price", d: pl(idx) ?? "" }));
    }
    frameG.append(svg("line", { class: "run-chart__rule", x1: x0, x2: x1, y1: priceBottom, y2: priceBottom }));

    // equity pane
    frameG.append(
      svg("text", { class: "run-chart__pane-title", x: x0, y: eqTop + labelH * 0.75 }, narrow ? `Equity at ${L}x, log scale` : `Equity at ${L}x, multiple of the stake, log scale`),
    );
    for (const t of logTicks(eqDomain[0], eqDomain[1], eqBottom - eqTop - labelH, labelH * 1.25)) {
      const yy = yE(t);
      frameG.append(
        svg("line", { class: t === 1 ? "run-chart__grid run-chart__grid--start" : "run-chart__grid", x1: x0, x2: x1, y1: yy, y2: yy }),
        svg("text", { class: "run-chart__tick", x: x0, y: yy - 4 }, `${tickLabel(t)}×`),
      );
    }
    const idx = Array.from({ length: T }, (_, i) => i);
    const series = (values: readonly number[]): string =>
      line<number>()
        .defined((i) => (values[i] ?? 0) > 0)
        .x((i) => x(i))
        .y((i) => yE(values[i] ?? 1))(idx) ?? "";
    const labels: { y: number; x: number; text: string; cls: string }[] = [];
    if (bah) {
      data.append(svg("path", { class: "run-chart__bah", d: series(bah.equity) }));
      const lastB = lastPositive(bah.equity);
      if (lastB >= 0) labels.push({ x: x(lastB), y: yE(bah.equity[lastB]!), text: "Buy and hold, reference only", cls: "run-chart__label--bah" });
      if (bah.liquidation) {
        const bi = dayIndex(bah.liquidation.day, dev.start_day);
        if (bi >= 0 && bi < T) data.append(svg("path", { class: "run-chart__bah-cross", d: cross(x(bi), eqBottom - 6, 4) }));
      }
    }
    data.append(svg("path", { class: "run-chart__equity", d: series(eq) }));
    const lastE = lastPositive(eq);
    if (lastE >= 0) labels.push({ x: x(lastE), y: yE(eq[lastE]!), text: L === "1" ? "The rule" : `The rule at ${L}x`, cls: "run-chart__label--rule" });

    // liquidation of the selected run (Req 13.3): blood-red rule, cross, equity 0 from that day on
    const liq = dev.liquidation[L];
    if (liq) {
      const li = dayIndex(liq.day, dev.start_day);
      if (li >= 0 && li < T) {
        const lx = x(li);
        data.append(
          svg("line", { class: "run-chart__liq-rule", x1: lx, x2: lx, y1: priceTop + labelH, y2: eqBottom }),
          svg("line", { class: "run-chart__zero", x1: lx, x2: x1, y1: eqBottom - 1, y2: eqBottom - 1 }),
          svg("path", { class: "run-chart__liq-cross", d: cross(lx, eqBottom - 8, 6) }),
          svg("text", { class: "run-chart__liq-label", x: Math.min(lx + 6, x1 - 4), y: eqBottom - 14, "text-anchor": lx + 120 > x1 ? "end" : "start" }, "Liquidated; equity 0 from here"),
        );
      }
    }

    // direct labels at the right end of each equity series, nudged apart when they would collide
    if (labels.length === 2) {
      const p = labels[0]!;
      const q = labels[1]!;
      if (Math.abs(p.y - q.y) < labelH) {
        const upper = p.y <= q.y ? p : q;
        const lower = upper === p ? q : p;
        upper.y -= labelH / 2;
        lower.y += labelH / 2;
      }
    }
    for (const lb of labels) {
      const yy = Math.min(eqBottom - 4, Math.max(eqTop + labelH * 1.6, lb.y - 6));
      data.append(svg("text", { class: `run-chart__label ${lb.cls}`, x: Math.max(x0 + 80, Math.min(x1, lb.x)) - 2, y: yy, "text-anchor": "end" }, lb.text));
    }

    // year axis under the equity pane
    frameG.append(svg("line", { class: "run-chart__baseline", x1: x0, x2: x1, y1: eqBottom, y2: eqBottom }));
    for (const yt of yearTicks(dev.start_day, T)) {
      const xa = x(yt.start);
      frameG.append(
        svg("line", { class: "run-chart__year-tick", x1: xa, x2: xa, y1: eqBottom, y2: eqBottom + axisH * 0.3 }),
        svg("text", { class: "run-chart__year", x: (xa + x(yt.end)) / 2, y: eqBottom + axisH * 0.75, "text-anchor": "middle" }, String(yt.year)),
      );
    }

    // playhead hairline
    head = svg("g", { class: "run-chart__head" }, svg("line", { x1: 0, x2: 0, y1: laneTop(0), y2: eqBottom }));
    root.append(frameG, data, head);

    // ---------- trade markers (HTML buttons over the price line)
    const layer = el("div", { class: "run-chart__markers" });
    markers = [];
    if (yP) {
      for (const tr of dev.trades) {
        const i = dayIndex(tr.entry_day, dev.start_day);
        if (i < 0 || i >= T) continue;
        const c = closes[i + off];
        const at = tradeAt(tr, L);
        const btn = el(
          "button",
          {
            class: `trade-marker trade-marker--${tr.position === "LONG" ? "long" : "short"}${at?.exit_reason === "liquidation" ? " is-liquidated" : ""}${at ? "" : " is-absent"}`,
            type: "button",
            tabindex: -1,
            "data-trade-id": tr.trade_id,
            "aria-label": `Trade ${tr.trade_id}: ${tr.position}, filled at the open of ${tr.entry_day}. Why did the bot trade?`,
          },
        );
        btn.style.transform = `translate(${x(i).toFixed(1)}px, ${(c !== undefined && c > 0 ? yP(c) : priceBottom).toFixed(1)}px)`;
        btn.addEventListener("click", () => onTrade(tr, btn));
        btn.addEventListener("keydown", (e) => roving(e, btn));
        btn.addEventListener("focus", () => setTabbable(btn));
        layer.append(btn);
        markers.push({ btn, idx: i, tradeId: tr.trade_id });
      }
    }
    mount.replaceChildren(root, layer);
    applyDay();
  }

  function visible(): Marker[] {
    return markers.filter((m) => m.idx <= day);
  }

  function setTabbable(btn: HTMLButtonElement | null): void {
    for (const m of markers) m.btn.tabIndex = m.btn === btn ? 0 : -1;
  }

  function roving(e: KeyboardEvent, btn: HTMLButtonElement): void {
    const keys = ["ArrowRight", "ArrowLeft", "Home", "End"];
    if (!keys.includes(e.key)) return;
    const vis = visible();
    const i = vis.findIndex((m) => m.btn === btn);
    if (i < 0 || vis.length === 0) return;
    e.preventDefault();
    const j = e.key === "Home" ? 0 : e.key === "End" ? vis.length - 1 : e.key === "ArrowRight" ? Math.min(vis.length - 1, i + 1) : Math.max(0, i - 1);
    const target = vis[j]!.btn;
    setTabbable(target);
    target.focus();
  }

  function applyDay(): void {
    if (reveal && xOf && width > 0) {
      const s = Math.min(1, Math.max(0, (xOf(day) + 1) / width));
      reveal.setAttribute("transform", `scale(${s.toFixed(5)} 1)`);
    }
    if (head && xOf) head.setAttribute("transform", `translate(${xOf(day).toFixed(1)} 0)`);
    let tabbable: HTMLButtonElement | null = null;
    for (const m of markers) {
      const future = m.idx > day;
      m.btn.classList.toggle("is-future", future);
      if (!future && m.btn.tabIndex === 0) tabbable = m.btn;
    }
    if (!tabbable) {
      const first = markers.find((m) => m.idx <= day);
      setTabbable(first ? first.btn : null);
    }
  }

  return {
    setInput(next) {
      input = next;
      draw();
    },
    setDay(d) {
      day = d;
      applyDay();
    },
    focusTrade(tradeId) {
      const m = markers.find((k) => k.tradeId === tradeId && k.idx <= day);
      if (!m) return false;
      setTabbable(m.btn);
      m.btn.focus();
      return true;
    },
    destroy() {
      ro.disconnect();
      mount.replaceChildren();
    },
  };
}

function lastPositive(values: readonly number[]): number {
  for (let i = values.length - 1; i >= 0; i--) if ((values[i] ?? 0) > 0) return i;
  return -1;
}

function cross(cx: number, cy: number, r: number): string {
  return `M${(cx - r).toFixed(1)} ${(cy - r).toFixed(1)}L${(cx + r).toFixed(1)} ${(cy + r).toFixed(1)}M${(cx + r).toFixed(1)} ${(cy - r).toFixed(1)}L${(cx - r).toFixed(1)} ${(cy + r).toFixed(1)}`;
}
