/**
 * The Chance cloud (Req 9.1–9.3, 22.5, 22.6): the exported sample of null equity curves drawn
 * once into one Canvas, in batches during the reveal and static afterwards; the rule's own
 * curve (sampled on the same days, Req 9.3) and the buy-and-hold reference are SVG on top.
 * No DOM or SVG element per Chance curve. Rendering operations only: day index -> x,
 * thousandths of the stake -> y on a log scale over the exported extent.
 */
import { scaleLinear, scaleLog } from "d3-scale";
import { line } from "d3-shape";
import { svg } from "../el";
import { logDomain } from "../data/lookup";
import type { Cloud } from "../data/types";
import { logTicks, tickLabel, yearTicks } from "./axes";
import { tokenPx } from "./tokens";
import { clearY, seriesSpan, type Span } from "./label-place";

export const CLOUD_BATCH = 10;
let clipUid = 0;

export interface CloudOptions {
  startDay: string;
  /** label of the oracle's curve */
  oracleLabel: string;
  /** shorter label of the oracle's curve for narrow charts */
  oracleLabelShort?: string;
  /** plain name of the coin, for the reference line's label */
  assetLabel?: string;
  /** accessible text alternative (exported alt_text) */
  altText: string;
  /** exported liquidation day of the buy-and-hold reference, if any */
  bahLiquidationDay?: string | null;
  /** label of the pale curves; null draws no label (a chart without Chance curves) */
  chanceLabel?: string | null;
}

/**
 * Axis extent of the cloud and the rule's curve only (a Rendering operation on exported values):
 * the buy-and-hold reference may leave this range, for example after a liquidation, and is clipped.
 */
export function figureExtentMilli(cloud: Cloud): [number, number] {
  let lo = Infinity;
  let hi = -Infinity;
  const take = (v: number | undefined): void => {
    if (v === undefined || !(v > 0)) return;
    if (v < lo) lo = v;
    if (v > hi) hi = v;
  };
  for (const row of cloud.curves_milli) for (const v of row) take(v);
  for (const v of cloud.oracle_milli) take(v);
  return Number.isFinite(lo) && Number.isFinite(hi) ? [lo, hi] : cloud.extent_milli;
}

export interface CloudView {
  /** number of reveal frames: 0 (no curve) .. batches (all curves) */
  readonly batches: number;
  /** draw the first `frame` batches of curves (Canvas only) */
  setFrame(frame: number): void;
  destroy(): void;
}

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export function createCloud(mount: HTMLElement, cloud: Cloud, opts: CloudOptions): CloudView {
  const n = Math.min(cloud.n_curves, cloud.curves_milli.length);
  const batches = Math.ceil(n / CLOUD_BATCH);
  const canvas = document.createElement("canvas");
  canvas.className = "cloud__canvas";
  canvas.setAttribute("aria-hidden", "true");
  let overlay: SVGSVGElement | null = null;
  let drawn = 0;
  let frame = 0;
  let geom: { x: (i: number) => number; y: (m: number) => number; bottom: number; dpr: number } | null = null;
  let raf = 0;

  const ro = new ResizeObserver(() => {
    if (raf) cancelAnimationFrame(raf);
    raf = requestAnimationFrame(() => {
      raf = 0;
      layout();
    });
  });

  function layout(): void {
    const W = Math.floor(mount.clientWidth);
    const H = Math.floor(mount.clientHeight);
    if (W < 120 || H < 120 || cloud.day_index.length < 2) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    canvas.style.width = `${W}px`;
    canvas.style.height = `${H}px`;

    const pad = tokenPx("--chart-pad");
    const axisH = tokenPx("--chart-axis-h");
    const labelH = tokenPx("--t-small") * 1.35;
    const x0 = tokenPx("--chart-axis-w");
    const x1 = W - pad;
    const gutterX = x0 - tokenPx("--s-2");
    const top = pad * 0.5 + labelH;
    const bottom = H - axisH;
    const lastDay = cloud.day_index[cloud.day_index.length - 1] ?? 1;
    const xs = scaleLinear().domain([0, Math.max(1, lastDay)]).range([x0, x1]);
    const dom = logDomain(figureExtentMilli(cloud));
    const plotTop = top + labelH * 0.5;
    const ys = scaleLog().domain(dom).range([bottom, plotTop]).clamp(true);
    const y = (m: number): number => (m > 0 ? ys(m) : bottom);
    geom = { x: (i) => xs(cloud.day_index[i] ?? 0), y, bottom, dpr };
    const clipId = `cloud-clip-${++clipUid}`;

    // ---- SVG overlay: grid, ticks, the oracle and the reference, labels, year axis
    const root = svg("svg", { class: "cloud__svg", viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", "aria-label": opts.altText });
    root.append(svg("defs", {}, svg("clipPath", { id: clipId }, svg("rect", { x: x0, y: plotTop, width: x1 - x0, height: bottom - plotTop }))));
    const frameG = svg("g", { class: "cloud__frame" });
    const narrowW = W < 560;
    const coin = opts.assetLabel ?? "the coin";
    frameG.append(
      svg("text", { class: "cloud__pane-title", x: x0, y: pad * 0.5 + labelH * 0.75 }, narrowW ? "Money (×1 = start)" : "Money (×1 = what you started with)"),
    );
    for (const t of logTicks(dom[0] / 1000, dom[1] / 1000, bottom - top, labelH * 1.25)) {
      const yy = ys(t * 1000);
      frameG.append(
        svg("line", { class: t === 1 ? "cloud__grid cloud__grid--start" : "cloud__grid", x1: x0, x2: x1, y1: yy, y2: yy }),
        svg("text", { class: "cloud__tick", x: gutterX, y: yy, "text-anchor": "end", "dominant-baseline": "middle" }, `×${tickLabel(t)}`),
      );
    }
    frameG.append(svg("line", { class: "cloud__baseline", x1: x0, x2: x1, y1: bottom, y2: bottom }));
    for (const yt of yearTicks(opts.startDay, lastDay + 1)) {
      const xa = xs(yt.start);
      frameG.append(
        svg("line", { class: "cloud__year-tick", x1: xa, x2: xa, y1: bottom, y2: bottom + axisH * 0.3 }),
        svg("text", { class: "cloud__year", x: (xa + xs(yt.end)) / 2, y: bottom + axisH * 0.75, "text-anchor": "middle" }, String(yt.year)),
      );
    }

    const idx = cloud.day_index.map((_, i) => i);
    const path = (values: readonly number[], yf: (m: number) => number = y): string =>
      line<number>()
        .x((i) => xs(cloud.day_index[i] ?? 0))
        .y((i) => yf(values[i] ?? 0))(idx) ?? "";
    // The reference is drawn on the same scale without clamping and clipped to the plot, so that
    // it leaves through the edge instead of running along it.
    const ysFree = ys.copy().clamp(false);
    const below = bottom + labelH * 4;
    const yFree = (m: number): number => (m > 0 ? Math.min(below, Math.max(plotTop - labelH * 4, ysFree(m))) : below);
    const bah = cloud.buy_and_hold_milli ?? [];
    const inDomain = (m: number | undefined): boolean => m !== undefined && m >= dom[0] && m <= dom[1];
    const layers = svg("g", { class: "cloud__layers" });
    const bahG = svg("g", { class: "cloud__bah-layer" });
    if (bah.length > 0) bahG.append(svg("path", { class: "cloud__bah", d: path(bah, yFree), "clip-path": `url(#${clipId})` }));
    const oracleG = svg("g", { class: "cloud__oracle-layer" }, svg("path", { class: "cloud__oracle-halo", d: path(cloud.oracle_milli) }), svg("path", { class: "cloud__oracle", d: path(cloud.oracle_milli) }));
    // direct labels: the rule at its right end; the reference at its last point inside the plot.
    // Each is placed after mounting (it needs its measured width), on a dark plate in the clear
    // space above or below the curves, with a short leader to the curve's end (review F2).
    const yo = y(cloud.oracle_milli[cloud.oracle_milli.length - 1] ?? 1000);
    let lastIn = bah.length - 1;
    while (lastIn >= 0 && !inDomain(bah[lastIn])) lastIn--;
    const bahEndsInside = bah.length > 0 && lastIn === bah.length - 1;
    const yb = lastIn >= 0 ? y(bah[lastIn]!) : bottom;
    const pending: { node: SVGTextElement; plate: SVGRectElement; leader: SVGLineElement; endY: number; parent: SVGGElement }[] = [];
    let exitBox: { xa: number; xb: number; span: Span } | null = null;
    const makeLabel = (parent: SVGGElement, cls: string, text: string, endY: number): void => {
      const plate = svg("rect", { class: "cloud__label-plate", x: 0, y: 0, width: 0, height: 0 });
      const leader = svg("line", { class: "cloud__leader", x1: 0, y1: 0, x2: 0, y2: 0, visibility: "hidden" });
      const node = svg("text", { class: `cloud__label ${cls}`, x: x1 - 2, y: endY, "text-anchor": "start", "dominant-baseline": "middle" }, text);
      parent.append(leader, plate, node);
      pending.push({ node, plate, leader, endY, parent });
    };
    makeLabel(oracleG, "cloud__label--oracle", narrowW ? (opts.oracleLabelShort ?? opts.oracleLabel) : opts.oracleLabel, yo);
    if (bahEndsInside) {
      makeLabel(bahG, "cloud__label--bah", narrowW ? `Just holding ${coin}` : `Just holding ${coin} (reference)`, yb);
    } else if (lastIn >= 0) {
      // the reference leaves the plot: a small blood-red note where it exits
      const ex = xs(cloud.day_index[Math.min(bah.length - 1, lastIn + 1)] ?? 0);
      const exitsBelow = (bah[lastIn + 1] ?? 0) < dom[0];
      const narrow = narrowW;
      const note = opts.bahLiquidationDay
        ? narrow
          ? `Holding ${coin}: wiped out ${opts.bahLiquidationDay}`
          : `Just holding ${coin} (reference) leaves the chart: wiped out (liquidated) on ${opts.bahLiquidationDay}`
        : narrow
          ? `Holding ${coin} leaves the chart`
          : `Just holding ${coin} (reference) leaves the chart here`;
      const estW = note.length * labelH * 0.42;
      const right = ex + 6 + estW <= x1;
      const nx = right ? ex + 6 : Math.min(x1, Math.max(x0 + estW, ex - 6));
      const ny = exitsBelow ? bottom - labelH * 0.9 : plotTop + labelH;
      exitBox = { xa: right ? nx : nx - estW, xb: right ? nx + estW : nx, span: { lo: ny - labelH, hi: ny + labelH * 0.4 } };
      bahG.append(
        svg("path", { class: "cloud__exit-mark", d: `M${ex.toFixed(1)} ${(exitsBelow ? bottom - 8 : plotTop).toFixed(1)}v8` }),
        svg("text", { class: "cloud__exit-note", x: nx, y: ny, "text-anchor": right ? "start" : "end" }, note),
      );
    }
    const chanceText = opts.chanceLabel === undefined ? "pale lines: fake astrologers" : (opts.chanceLabel ?? "");
    const chanceLabel = svg("text", { class: "cloud__label cloud__label--chance", x: x0, y: top + labelH * 1.2 }, chanceText);
    layers.append(bahG, oracleG);
    root.append(frameG, ...(chanceText ? [chanceLabel] : []), layers);
    overlay?.remove();
    overlay = root;
    mount.replaceChildren(canvas, root);

    // place the direct labels now that they can be measured
    const padX = tokenPx("--s-1");
    const boxes: { xa: number; xb: number; span: Span }[] = exitBox ? [exitBox] : [];
    const chanceW = chanceText ? chanceLabel.getComputedTextLength() || 28 * labelH * 0.42 : 0;
    if (chanceText) boxes.push({ xa: x0, xb: x0 + chanceW, span: { lo: top + labelH * 0.2, hi: top + labelH * 1.6 } });
    const columns = (xa: number, xb: number): [number, number] => {
      let a = -1;
      let b = -1;
      for (let i = 0; i < cloud.day_index.length; i++) {
        const xx = xs(cloud.day_index[i] ?? 0);
        if (xx < xa) continue;
        if (xx > xb) break;
        if (a < 0) a = i;
        b = i;
      }
      // include the samples just outside, whose segments cross the label's edges
      return a < 0 ? [-1, -1] : [Math.max(0, a - 1), Math.min(cloud.day_index.length - 1, b + 1)];
    };
    for (const p of pending) {
      const w = p.node.getComputedTextLength() || (p.node.textContent ?? "").length * labelH * 0.42;
      const xb = x1 - padX;
      const xa = Math.max(x0 + padX, xb - w);
      const [ia, ib] = columns(xa - padX, xb + padX);
      const occupied: Span[] = [];
      if (ia >= 0) {
        const o = seriesSpan(cloud.oracle_milli, ia, ib, y, labelH * 0.25);
        if (o) occupied.push(o);
        const b = seriesSpan(bah, ia, ib, (m) => Math.min(bottom, Math.max(plotTop, yFree(m))), labelH * 0.2);
        if (b && bahEndsInside) occupied.push(b);
      }
      for (const bx of boxes) if (bx.xb > xa - padX && bx.xa < xb + padX) occupied.push(bx.span);
      const cy = clearY(occupied, labelH, top + labelH * 0.5, bottom, p.endY - labelH) ?? Math.min(bottom - labelH / 2, Math.max(top + labelH, p.endY - labelH));
      p.node.setAttribute("x", xa.toFixed(1));
      p.node.setAttribute("y", cy.toFixed(1));
      for (const [k, v] of Object.entries({ x: xa - padX, y: cy - labelH / 2, width: w + 2 * padX, height: labelH })) p.plate.setAttribute(k, v.toFixed(1));
      if (Math.abs(cy - p.endY) > labelH * 0.6) {
        const ly = cy + (p.endY > cy ? labelH / 2 : -labelH / 2);
        const lx = Math.min(xb, x1 - labelH);
        for (const [k, v] of Object.entries({ x1: lx, y1: ly, x2: x1, y2: p.endY })) p.leader.setAttribute(k, v.toFixed(1));
        p.leader.removeAttribute("visibility");
      }
      boxes.push({ xa: xa - padX, xb: xb + padX, span: { lo: cy - labelH / 2 - 2, hi: cy + labelH / 2 + 2 } });
    }
    // A resize redraws what was already revealed, once, without animation.
    const keep = Math.min(n, frame * CLOUD_BATCH);
    drawn = 0;
    clearCanvas();
    drawUpTo(keep);
  }

  function clearCanvas(): void {
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
  }

  function drawUpTo(target: number): void {
    const ctx = canvas.getContext("2d");
    if (!ctx || !geom) return;
    ctx.setTransform(geom.dpr, 0, 0, geom.dpr, 0, 0);
    ctx.lineWidth = tokenPx("--line-chance");
    ctx.lineJoin = "round";
    ctx.strokeStyle = cssVar("--c-chance-curve");
    const g = geom;
    for (let k = drawn; k < target; k++) {
      const c = cloud.curves_milli[k];
      if (!c) continue;
      ctx.beginPath();
      for (let j = 0; j < c.length; j++) {
        const px = g.x(j);
        const py = g.y(c[j] ?? 0);
        if (j === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.stroke();
    }
    drawn = Math.max(drawn, target);
  }

  ro.observe(mount);
  layout();

  return {
    batches,
    setFrame(f) {
      frame = Math.max(0, Math.min(batches, f));
      const target = Math.min(n, frame * CLOUD_BATCH);
      if (target < drawn) {
        drawn = 0;
        clearCanvas();
      }
      drawUpTo(target);
      mount.dataset["revealed"] = frame >= batches ? "all" : "partial";
    },
    destroy() {
      ro.disconnect();
      if (raf) cancelAnimationFrame(raf);
      mount.replaceChildren();
    },
  };
}
