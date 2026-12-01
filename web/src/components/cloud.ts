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

export const CLOUD_BATCH = 10;

export interface CloudOptions {
  startDay: string;
  /** label of the oracle's curve */
  oracleLabel: string;
  /** accessible text alternative (exported alt_text) */
  altText: string;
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
    const x0 = pad;
    const x1 = W - pad;
    const top = pad * 0.5 + labelH;
    const bottom = H - axisH;
    const lastDay = cloud.day_index[cloud.day_index.length - 1] ?? 1;
    const xs = scaleLinear().domain([0, Math.max(1, lastDay)]).range([x0, x1]);
    const dom = logDomain(cloud.extent_milli);
    const ys = scaleLog().domain(dom).range([bottom, top + labelH * 0.5]).clamp(true);
    const y = (m: number): number => (m > 0 ? ys(m) : bottom);
    geom = { x: (i) => xs(cloud.day_index[i] ?? 0), y, bottom, dpr };

    // ---- SVG overlay: grid, ticks, the oracle and the reference, labels, year axis
    const root = svg("svg", { class: "cloud__svg", viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", "aria-label": opts.altText });
    const frameG = svg("g", { class: "cloud__frame" });
    frameG.append(
      svg("text", { class: "cloud__pane-title", x: x0, y: pad * 0.5 + labelH * 0.75 }, W < 560 ? "Equity at 1x, log scale" : "Equity at 1x, multiple of the stake, log scale"),
    );
    for (const t of logTicks(dom[0] / 1000, dom[1] / 1000, bottom - top, labelH * 1.25)) {
      const yy = ys(t * 1000);
      frameG.append(
        svg("line", { class: t === 1 ? "cloud__grid cloud__grid--start" : "cloud__grid", x1: x0, x2: x1, y1: yy, y2: yy }),
        svg("text", { class: "cloud__tick", x: x0, y: yy - 4 }, `${tickLabel(t)}×`),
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
    const path = (values: readonly number[]): string =>
      line<number>()
        .x((i) => xs(cloud.day_index[i] ?? 0))
        .y((i) => y(values[i] ?? 0))(idx) ?? "";
    const layers = svg("g", { class: "cloud__layers" });
    const bahG = svg("g", { class: "cloud__bah-layer" }, svg("path", { class: "cloud__bah", d: path(cloud.buy_and_hold_milli) }));
    const oracleG = svg("g", { class: "cloud__oracle-layer" }, svg("path", { class: "cloud__oracle-halo", d: path(cloud.oracle_milli) }), svg("path", { class: "cloud__oracle", d: path(cloud.oracle_milli) }));
    // direct labels at the right end, nudged apart when they would collide
    const yo = y(cloud.oracle_milli[cloud.oracle_milli.length - 1] ?? 1000);
    const yb = y(cloud.buy_and_hold_milli[cloud.buy_and_hold_milli.length - 1] ?? 1000);
    let lo = yo;
    let lb = yb;
    if (Math.abs(yo - yb) < labelH) {
      if (yo <= yb) {
        lo -= labelH / 2;
        lb += labelH / 2;
      } else {
        lo += labelH / 2;
        lb -= labelH / 2;
      }
    }
    const clampY = (v: number): number => Math.min(bottom - 4, Math.max(top + labelH, v - 6));
    oracleG.append(svg("text", { class: "cloud__label cloud__label--oracle", x: x1 - 2, y: clampY(lo), "text-anchor": "end" }, opts.oracleLabel));
    bahG.append(svg("text", { class: "cloud__label cloud__label--bah", x: x1 - 2, y: clampY(lb), "text-anchor": "end" }, "Buy and hold, reference only"));
    const chanceLabel = svg("text", { class: "cloud__label cloud__label--chance", x: x0, y: top + labelH * 1.2 }, "Chance: pale curves");
    layers.append(bahG, oracleG);
    root.append(frameG, chanceLabel, layers);
    overlay?.remove();
    overlay = root;
    mount.replaceChildren(canvas, root);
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
    ctx.lineWidth = 1;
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
