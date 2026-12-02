/**
 * Method plate 3, Holm: twelve tests, one correction.
 *
 * The exported Holm walk (`family.holm_steps`): each Family member's raw p as a bar, first in
 * Family order, then moved to its exported rank; the exported thresholds alpha / (m − rank + 1) as
 * a staircase; and the exported first failure (`stops_here`) marked, with every bar after it dimmed.
 * The order, thresholds and pass flags all come from the export; the bars are only placed.
 */
import { scaleLog } from "d3-scale";
import { el, svg } from "../el";
import { assetPlain } from "../data/lookup";
import type { Family, HolmStep } from "../data/types";
import { plateSvg, PLATE_W, type PlateAnim, type PlateScene } from "./method-plate";

const X0 = 46;
const X1 = PLATE_W - 6;
const Y_TOP = 26;
const Y_BOT = 164;
const TICKS = [0.001, 0.01, 0.1, 1];

export interface HolmPlate {
  scene: PlateScene;
  note: string;
  table: HTMLElement;
}

function who(s: HolmStep): string {
  return s.pending ? `${s.rule_name}, ${assetPlain(s.asset)} (not built yet)` : `${s.rule_name}, ${assetPlain(s.asset)}`;
}

export function holmScene(family: Family): HolmPlate | null {
  const steps = family.holm_steps;
  if (!steps || steps.length === 0) return null;
  const m = steps.length;
  const slot = (X1 - X0) / m;
  const barW = Math.min(14, slot * 0.62);
  const cx = (rank: number): number => X0 + (rank - 0.5) * slot;
  // axis extent of the plotted values (a Rendering operation)
  const lo = Math.min(TICKS[0]!, ...steps.map((s) => Math.min(s.p, s.threshold))) * 0.8;
  const y = scaleLog().domain([lo, 1]).range([Y_BOT, Y_TOP]).clamp(true);
  const stopIdx = steps.findIndex((s) => s.stops_here);
  const stop = stopIdx >= 0 ? steps[stopIdx]! : null;
  const pending = steps.filter((s) => s.pending).length;
  const anims: PlateAnim[] = [];

  const label = [
    `The ${m} pre-registered p-values, smallest first, on a log scale, against the Holm thresholds from ${steps[0]!.threshold_display} to ${steps[m - 1]!.threshold_display}.`,
    stop
      ? `Test ${stop.rank}, ${who(stop)}, has p = ${stop.p_display}, not below its threshold ${stop.threshold_display}: the walk stops there and no test after it passes.`
      : "Every test is below its threshold.",
    pending > 0 ? `${pending} Machine tests are not built and count as p = 1.` : "",
  ].filter(Boolean).join(" ");
  const root = plateSvg(label);
  root.classList.add("method-plate__svg--holm");

  // log axis
  const axis = svg("g", { class: "plate-axis" }, svg("text", { class: "plate-axis__label", x: 4, y: 14 }, "p: chance a fake does as well"));
  for (const t of TICKS) {
    const ty = y(t);
    axis.append(
      svg("line", { class: "plate-grid", x1: X0, x2: X1, y1: ty, y2: ty }),
      svg("text", { class: "plate-axis__label", x: X0 - 5, y: ty + 5, "text-anchor": "end" }, String(t)),
    );
  }
  axis.append(svg("line", { class: "plate-axis__line", x1: X0, x2: X1, y1: Y_BOT, y2: Y_BOT }));
  root.append(axis);

  // the bars: drawn at their rank, animated in from their Family position
  const bars = svg("g", { class: "plate-holm__bars" });
  steps.forEach((s, i) => {
    const famIdx = family.keys.indexOf(s.test_key);
    const after = stopIdx >= 0 && i > stopIdx;
    const kind = s.pending ? "sealed" : s.passes ? "pass" : "fail";
    const top = y(s.p);
    const grow = svg(
      "g",
      { class: "plate-anim--grow-y" },
      svg("rect", { class: `plate-holm__bar plate-holm__bar--${kind}`, x: cx(s.rank) - barW / 2, y: top, width: barW, height: Y_BOT - top }),
    );
    const move = svg("g", { class: after ? "plate-holm__slot is-after" : "plate-holm__slot" }, grow);
    bars.append(move);
    anims.push({ target: grow, from: { transform: "scaleY(0)" }, at: 0.02 + i * 0.012, len: 0.16 });
    if (famIdx >= 0 && famIdx + 1 !== s.rank) {
      anims.push({ target: move, from: { transform: `translateX(${(famIdx + 1 - s.rank) * slot}px)` }, at: 0.24, len: 0.24 });
    }
    if (after) anims.push({ target: move, from: { opacity: 1 }, at: 0.86, len: 0.12 });
    bars.append(svg("text", { class: "plate-holm__rank", x: cx(s.rank), y: Y_BOT + 16, "text-anchor": "middle" }, String(s.rank)));
  });
  root.append(bars);

  // the staircase: one tread per rank at alpha / (m - rank + 1), with a riser to the next
  const stair = svg("g", { class: "plate-holm__stair" });
  steps.forEach((s, i) => {
    const a = X0 + (s.rank - 1) * slot;
    const ty = y(s.threshold);
    const next = steps[i + 1];
    const d = `M${a.toFixed(1)} ${ty.toFixed(1)}H${(a + slot).toFixed(1)}` + (next ? `V${y(next.threshold).toFixed(1)}` : "");
    const g = svg("g", {}, svg("path", { class: "plate-holm__tread", d }));
    stair.append(g);
    anims.push({ target: g, from: { opacity: 0 }, at: 0.52 + i * 0.018, len: 0.06 });
  });
  root.append(stair);

  // the first miss
  if (stop) {
    const sx = cx(stop.rank);
    const sy = y(stop.p);
    const anchor = sx < X0 + 40 ? "start" : sx > X1 - 40 ? "end" : "middle";
    const mark = svg(
      "g",
      { class: "plate-holm__stop" },
      svg("circle", { class: "plate-holm__ring", cx: sx, cy: sy, r: barW * 0.75 }),
      svg("line", { class: "plate-holm__gap", x1: sx, x2: sx, y1: sy + barW * 0.75, y2: y(stop.threshold) }),
      svg("text", { class: "plate-holm__stop-label", x: anchor === "start" ? sx - barW / 2 : sx, y: Math.max(14, sy - barW - 4), "text-anchor": anchor }, "first miss"),
    );
    root.append(mark);
    anims.push({ target: mark, from: { opacity: 0 }, at: 0.8, len: 0.08 });
  }
  root.append(svg("text", { class: "plate-axis__label", x: (X0 + X1) / 2, y: Y_BOT + 32, "text-anchor": "middle" }, "the tests, lowest p first"));

  const note = stop
    ? `First step: ${who(stop)}, p = ${stop.p_display}, needed below ${family.alpha_display}/${stop.divisor} = ${stop.threshold_display}.` +
      (stop.rank === 1 ? " The walk stops at once, so no test passes." : "")
    : "Every test is below its threshold.";

  const tbody = el("tbody");
  for (const s of steps) {
    tbody.append(
      el(
        "tr",
        { class: s.stops_here ? "is-stop" : null },
        el("td", { class: "num" }, String(s.rank)),
        el("th", { scope: "row" }, who(s)),
        el("td", { class: "num" }, s.p_display),
        el("td", { class: "num" }, `${family.alpha_display}/${s.divisor} = ${s.threshold_display}`),
        el("td", {}, s.passes ? "passes" : s.stops_here ? "first miss" : s.pending ? "pending, p = 1" : "does not pass"),
      ),
    );
  }
  const table = el(
    "details",
    { class: "table-view" },
    el("summary", {}, "Show the walk as a table"),
    el(
      "div",
      { class: "table-view__body" },
      el(
        "table",
        { class: "data-table" },
        el("caption", {}, "The Holm walk: each test's one-sided p against its threshold, smallest p first"),
        el("thead", {}, el("tr", {}, ...["Step", "Test", "p", "Threshold", "Result"].map((h) => el("th", { scope: "col" }, h)))),
        tbody,
      ),
    ),
  );
  return { scene: { svg: root, anims }, note, table };
}
