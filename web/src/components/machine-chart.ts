/**
 * Act 3's money chart (Req 27.1, 27.5): the Machine's walk-forward equity at 1x (solid verdigris),
 * just holding the coin (dotted reference) and, when it exists for this market, the in-sample
 * curve (dashed verdigris, "trained on the answers (not a test)"). Log axis from the exported
 * extents; every label is direct and inside the plot area. Rendering operations only.
 */
import { scaleLinear, scaleLog } from "d3-scale";
import { line } from "d3-shape";
import { svg } from "../el";
import { logDomain, unionExtent } from "../data/lookup";
import { logTicks, tickLabel, yearTicks } from "./axes";
import { tokenPx } from "./tokens";

export interface MoneySeries {
  kind: "walk" | "insample" | "bah";
  label: string;
  labelShort: string;
  equity: readonly number[];
  extent: readonly [number, number] | null;
}

export interface MoneyChartInput {
  startDay: string;
  nDays: number;
  series: MoneySeries[];
  altText: string;
}

export interface MoneyChart {
  set(input: MoneyChartInput | null): void;
  destroy(): void;
}

export function createMoneyChart(mount: HTMLElement): MoneyChart {
  let input: MoneyChartInput | null = null;
  let raf = 0;
  const ro = new ResizeObserver(() => {
    if (raf) cancelAnimationFrame(raf);
    raf = requestAnimationFrame(() => {
      raf = 0;
      draw();
    });
  });

  function draw(): void {
    if (!input) {
      mount.replaceChildren();
      return;
    }
    const W = Math.floor(mount.clientWidth);
    const H = Math.floor(mount.clientHeight);
    if (W < 160 || H < 120) return;
    const pad = tokenPx("--chart-pad");
    const axisW = tokenPx("--chart-axis-w");
    const axisH = tokenPx("--chart-axis-h");
    const small = tokenPx("--t-small");
    const x0 = axisW;
    const x1 = W - pad;
    const y0 = pad * 0.5;
    const y1 = H - axisH;
    let ext: [number, number] | null = null;
    for (const s of input.series) ext = unionExtent(ext, s.extent);
    const dom = logDomain(ext ?? [0.5, 2]);
    const y = scaleLog().domain(dom).range([y1, y0]);
    const x = scaleLinear().domain([0, Math.max(1, input.nDays - 1)]).range([x0, x1]);

    const root = svg("svg", { class: "money__svg", viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", "aria-label": input.altText });
    const grid = svg("g", { class: "money__grid" });
    for (const t of logTicks(dom[0], dom[1], y1 - y0, small * 1.6)) {
      const yy = y(t);
      grid.append(
        svg("line", { class: t === 1 ? "money__one" : "money__gridline", x1: x0, x2: x1, y1: yy, y2: yy }),
        svg("text", { class: "money__tick", x: x0 - 6, y: yy, "text-anchor": "end", "dominant-baseline": "middle" }, `×${tickLabel(t)}`),
      );
    }
    for (const yt of yearTicks(input.startDay, input.nDays)) {
      const xa = x(yt.start);
      const xm = x((yt.start + yt.end) / 2);
      grid.append(
        svg("line", { class: "money__year-tick", x1: xa, x2: xa, y1: y1, y2: y1 + axisH * 0.3 }),
        svg("text", { class: "money__year", x: xm, y: y1 + axisH * 0.75, "text-anchor": "middle" }, String(yt.year)),
      );
    }
    grid.append(svg("text", { class: "money__axis-note", x: x0 + 4, y: y0 + small, "text-anchor": "start" }, "money, ×1 = the start (log scale)"));
    root.append(grid);

    const path = line<number>()
      .defined((v) => v > 0)
      .x((_, i) => x(i))
      .y((v) => y(v));
    const order: MoneySeries["kind"][] = ["bah", "insample", "walk"];
    const labels: { y: number; text: string; kind: string }[] = [];
    for (const kind of order) {
      const s = input.series.find((q) => q.kind === kind);
      if (!s) continue;
      root.append(svg("path", { class: `money__line money__line--${kind}`, d: path(s.equity as number[]) ?? "" }));
      let last = s.equity.length - 1;
      while (last > 0 && !(s.equity[last]! > 0)) last--;
      const v = s.equity[last];
      if (v !== undefined && v > 0) labels.push({ y: y(v), text: W < 560 ? s.labelShort : s.label, kind });
    }
    // direct labels at the right end, nudged apart (a Rendering operation)
    labels.sort((a, b) => a.y - b.y);
    const gap = small * 1.25;
    for (let i = 0; i < labels.length; i++) {
      const prev = labels[i - 1];
      let yy = Math.max(y0 + small * 2, Math.min(y1 - 4, labels[i]!.y - 6));
      if (prev && yy - prev.y < gap) yy = prev.y + gap;
      labels[i]!.y = yy;
    }
    const over = labels.length ? labels[labels.length - 1]!.y - (y1 - 4) : 0;
    if (over > 0) for (const l of labels) l.y -= over;
    for (const l of labels) {
      root.append(svg("text", { class: `money__label money__label--${l.kind}`, x: x1 - 2, y: l.y, "text-anchor": "end" }, l.text));
    }
    mount.replaceChildren(root);
  }

  ro.observe(mount);
  return {
    set(i) {
      input = i;
      draw();
    },
    destroy() {
      ro.disconnect();
      mount.replaceChildren();
    },
  };
}
