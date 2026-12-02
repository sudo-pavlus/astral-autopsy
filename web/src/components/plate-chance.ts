/**
 * Method plate 2, Chance: how Chance makes one shifted calendar.
 *
 * The rule's real held positions (the run file's `held`) slide along the calendar by the first
 * exported offset of the Chance file (`cloud.offsets[0]`), wrapping at the end; the price stays
 * where it is; then the equity curve of that same shifted calendar (`cloud.curves_milli[0]`, which
 * the export built from that offset) fades in as one pale line, and a few more cloud curves follow.
 * Every value is exported; the slide distance is the offset drawn to scale.
 */
import { scaleLog } from "d3-scale";
import { svg } from "../el";
import { addDays, dayIndex } from "../data/dates";
import { assetPlain, marketExtent, modePlain, segmentsOf } from "../data/lookup";
import type { ChanceFile, MarketFile, RunFile } from "../data/types";
import { plateSvg, PLATE_W, polyline, type PlateAnim, type PlateScene } from "./method-plate";

const X0 = 66;
const X1 = PLATE_W - 8;
const Y_RULE = 10;
const Y_SLID = 34;
const STRIP_H = 14;
const Y_PRICE: [number, number] = [76, 110];
const Y_EQ: [number, number] = [120, 172];
const Y_AXIS = 178;
/** Cloud curves drawn after the first one (a bounded sample; the act-4 chart shows all of them). */
const MORE_CURVES = 24;

export interface ChancePlateInput {
  chance: ChanceFile;
  run: RunFile;
  market: MarketFile;
}

export interface ChancePlate {
  scene: PlateScene;
  note: string;
}

function strip(run: RunFile, x: (d: number) => number, y: number, shiftPx: number, tracer: [number, number] | null): SVGGElement {
  const g = svg("g", {});
  for (const code of [1, -1] as const) {
    for (const [s, len] of segmentsOf(run.dev.held, code)) {
      g.append(svg("rect", { class: `plate-band plate-band--${code > 0 ? "long" : "short"}`, x: x(s) + shiftPx, y, width: Math.max(0.6, x(s + len) - x(s)), height: STRIP_H }));
    }
  }
  // one window outlined, so that the eye can follow it along the calendar
  if (tracer) {
    const [s, len] = tracer;
    g.append(svg("rect", { class: "plate-band--tracer", x: x(s) + shiftPx - 1, y: y - 2, width: Math.max(3, x(s + len) - x(s)) + 2, height: STRIP_H + 4 }));
  }
  return g;
}

let clipUid = 0;

export function chanceScene(input: ChancePlateInput): ChancePlate | null {
  const { chance, run, market } = input;
  const cloud = chance.dev.cloud;
  const offset = cloud?.offsets?.[0];
  const first = cloud?.curves_milli[0];
  if (!cloud || offset === undefined || !first) return null;
  const T = run.dev.n_days;
  const W = X1 - X0;
  const x = (d: number): number => X0 + (d / T) * W;
  const dx = (offset / T) * W;
  const anims: PlateAnim[] = [];
  const noun = chance.dev.method === "circular_shift_exhaustive" ? "admissible shifts" : "shifted calendars";

  const label =
    `${chance.rule_name}, ${run.asset}, ${run.mode}: the rule's held positions over 2020 to 2023, and the same positions slid ` +
    `${offset} days later along the calendar, wrapping around at the end. The price stays where it was. ` +
    `The pale line is the account of that slid calendar, one of the ${cloud.of} ${noun} that make Chance.`;
  const root = plateSvg(label);
  root.classList.add("method-plate__svg--chance");

  const lanes = svg(
    "g",
    { class: "plate-lane" },
    svg("text", { x: 4, y: Y_RULE + STRIP_H - 2 }, "Rule"),
    svg("text", { x: 4, y: Y_SLID + STRIP_H - 2 }, "Fake"),
    svg("text", { x: 4, y: Y_PRICE[0] + 16 }, "Price"),
    svg("text", { x: 4, y: Y_EQ[0] + 16 }, "Money"),
  );
  root.append(lanes);

  // the rule's own strip, still; its first window is outlined as a tracer
  const firstRun = run.dev.held.find(([, len, c]) => c !== 0 && len > 0);
  const tracer: [number, number] | null = firstRun ? [firstRun[0], firstRun[1]] : null;
  root.append(
    svg("rect", { class: "plate-strip__frame", x: X0, y: Y_RULE, width: W, height: STRIP_H }),
    strip(run, x, Y_RULE, 0, tracer),
    svg("rect", { class: "plate-strip__frame", x: X0, y: Y_SLID, width: W, height: STRIP_H }),
  );

  // the slid strip: two copies (shifted, and shifted minus one period) clipped to the strip
  const clipId = `plate-chance-clip-${++clipUid}`;
  root.append(svg("defs", {}, svg("clipPath", { id: clipId }, svg("rect", { x: X0 - 2, y: Y_SLID - 3, width: W + 4, height: STRIP_H + 6 }))));
  const slide = svg("g", {}, strip(run, x, Y_SLID, dx, tracer), strip(run, x, Y_SLID, dx - W, tracer));
  root.append(svg("g", { "clip-path": `url(#${clipId})` }, slide));
  anims.push({ target: slide, from: { transform: `translateX(${-dx}px)` }, at: 0.08, len: 0.42 });
  // the distance, drawn under the slid strip once it has moved
  const span = svg(
    "g",
    { class: "plate-offset" },
    svg("line", { class: "plate-offset__line", x1: X0, x2: X0 + dx, y1: Y_SLID + STRIP_H + 5, y2: Y_SLID + STRIP_H + 5 }),
    svg("line", { class: "plate-offset__line", x1: X0 + dx, x2: X0 + dx, y1: Y_SLID + STRIP_H + 1, y2: Y_SLID + STRIP_H + 9 }),
    svg("text", { class: "plate-offset__label", x: X0 + dx, y: Y_SLID + STRIP_H + 22, "text-anchor": dx > W * 0.6 ? "end" : "start" }, `slid ${offset} days`),
  );
  root.append(span);
  anims.push({ target: span, from: { opacity: 0 }, at: 0.46, len: 0.08 });

  // the price, still (exported closes, log scale over the exported extent)
  const closes = market.assets[run.asset]?.close ?? [];
  const off = dayIndex(run.dev.start_day, market.start_day);
  const pext = marketExtent(market, run.asset);
  if (pext && pext[0] > 0 && pext[1] > pext[0]) {
    const py = scaleLog().domain(pext).range([Y_PRICE[1], Y_PRICE[0]]);
    const pts: [number, number][] = [];
    for (let d = 0; d < T; d += 3) {
      const c = closes[d + off];
      if (c !== undefined && c > 0) pts.push([x(d), py(c)]);
    }
    root.append(svg("path", { class: "plate-price", d: polyline(pts) }));
  }

  // the accounts: the first slid calendar, then a handful more of the cloud (exported thousandths)
  const [lo, hi] = cloud.extent_milli;
  const eLo = Math.max(1, lo);
  if (hi > eLo) {
    const ey = scaleLog().domain([eLo, hi]).range([Y_EQ[1], Y_EQ[0]]).clamp(true);
    const path = (c: readonly number[]): string => polyline(cloud.day_index.map((d, i) => [x(d), ey(Math.max(eLo, c[i] ?? eLo))]));
    const more = svg("g", { class: "plate-cloud" });
    for (const c of cloud.curves_milli.slice(1, 1 + MORE_CURVES)) more.append(svg("path", { class: "plate-cloud__curve", d: path(c) }));
    const one = svg("g", {}, svg("path", { class: "plate-cloud__first", d: path(first) }));
    root.append(more, one);
    anims.push({ target: one, from: { opacity: 0 }, at: 0.56, len: 0.14 });
    anims.push({ target: more, from: { opacity: 0 }, at: 0.76, len: 0.2 });
    const base = svg("line", { class: "plate-axis__line", x1: X0, x2: X1, y1: ey(1000), y2: ey(1000) });
    root.insertBefore(base, more);
  }

  root.append(
    svg(
      "g",
      { class: "plate-axis" },
      svg("text", { class: "plate-axis__label", x: X0, y: Y_AXIS + 16, "text-anchor": "start" }, run.dev.start_day.slice(0, 4)),
      svg("text", { class: "plate-axis__label", x: X1, y: Y_AXIS + 16, "text-anchor": "end" }, addDays(run.dev.start_day, T - 1).slice(0, 4)),
    ),
  );

  const note = `${chance.rule_name}, ${assetPlain(run.asset)}, ${modePlain(run.mode)}: the same bets slide ${offset} days later (follow the outlined window); the dashed line is the money you started with. The pale lines are a few of the ${cloud.of} fake astrologers (${noun}).`;
  return { scene: { svg: root, anims }, note };
}
