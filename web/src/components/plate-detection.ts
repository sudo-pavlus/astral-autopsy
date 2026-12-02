/**
 * Method plate 4, the detection limit: where the rule stood and where it had to stand.
 *
 * For one in-family certificate: the exported histogram of its Chance Sharpe values (bins chosen in
 * Python), the rule's own Sharpe (`histogram.real_x`) and the exported Holm bar
 * (`holm_bar_sharpe`, the lowest Chance value that would have cleared the first Holm step). The
 * labels are the exported Display strings; the caption quotes the certificate's detection text.
 */
import { scaleLinear } from "d3-scale";
import { svg } from "../el";
import type { Certificate, ChanceDev } from "../data/types";
import { linearTicks, tickLabel } from "./axes";
import { plateSvg, PLATE_H, PLATE_W, type PlateAnim, type PlateScene } from "./method-plate";

const X0 = 12;
const X1 = PLATE_W - 12;
const Y_LABEL_1 = 16;
const Y_LABEL_2 = 34;
const Y_TOP = 46;
const Y_BOT = 156;

export interface DetectionPlate {
  scene: PlateScene;
  note: string;
}

let hatchUid = 0;

export function detectionScene(cert: Certificate, dev: ChanceDev): DetectionPlate | null {
  const h = dev.histogram;
  const bar = cert.holm_bar_sharpe;
  if (!h || h.edges.length < 2 || h.counts.length !== h.edges.length - 1 || bar === null || bar === undefined) return null;
  const rule = h.real_x;
  // axis extent that holds the bins and both markers (a Rendering operation)
  const lo = Math.min(h.edges[0]!, rule, bar);
  const hi = Math.max(h.edges[h.edges.length - 1]!, rule, bar);
  const x = scaleLinear().domain([lo, hi]).range([X0, X1]);
  const maxCount = Math.max(1, ...h.counts);
  const y = scaleLinear().domain([0, maxCount]).range([Y_BOT, Y_TOP]);
  const anims: PlateAnim[] = [];
  const ruleText = `rule's score ${dev.real_sharpe_display ?? cert.lines.dev_sharpe ?? ""}`.trim();
  const barText = `score needed ${cert.holm_bar_sharpe_display ?? ""}`.trim();

  const label =
    `${cert.rule_name}, ${cert.asset}, ${cert.mode}: the Sharpe ratios of ${dev.n_null} Chance runs as a histogram. ` +
    `The rule's own Sharpe, ${dev.real_sharpe_display ?? cert.lines.dev_sharpe ?? ""}, and the Holm bar, ${cert.holm_bar_sharpe_display ?? ""}: ` +
    `the lowest Chance value a rule would have had to reach to clear the correction for ${cert.lines.m ?? ""} tests.`;
  const root = plateSvg(label, PLATE_H);
  root.classList.add("method-plate__svg--detection");
  const hatchId = `plate-hatch-${++hatchUid}`;
  root.append(
    svg(
      "defs",
      {},
      svg("pattern", { id: hatchId, width: 5, height: 5, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, svg("line", { class: "histogram__hatch", x1: 0, y1: 0, x2: 0, y2: 5 })),
    ),
  );

  // the zone the rule had to reach: from the Holm bar to the far edge
  const bx = x(bar);
  const zone = svg("g", {}, svg("rect", { class: "plate-detect__zone", x: bx, y: Y_TOP - 4, width: Math.max(0, X1 - bx), height: Y_BOT - Y_TOP + 4 }));
  root.append(zone);
  anims.push({ target: zone, from: { opacity: 0 }, at: 0.72, len: 0.14 });

  // the bins
  const bins = svg("g", {});
  h.counts.forEach((c, i) => {
    if (c <= 0) return;
    const a = x(h.edges[i]!);
    const b = x(h.edges[i + 1]!);
    const g = svg("g", { class: "plate-anim--grow-y" }, svg("rect", { class: "histogram__bar", x: a + 0.5, y: y(c), width: Math.max(1, b - a - 1), height: Y_BOT - y(c), fill: `url(#${hatchId})` }));
    bins.append(g);
    anims.push({ target: g, from: { transform: "scaleY(0)" }, at: 0.02 + (i / h.counts.length) * 0.2, len: 0.12 });
  });
  root.append(bins);

  // axis
  const axis = svg("g", { class: "plate-axis" }, svg("line", { class: "plate-axis__line", x1: X0, x2: X1, y1: Y_BOT, y2: Y_BOT }));
  for (const t of linearTicks(lo, hi, X1 - X0, 44)) {
    const tx = x(t);
    axis.append(
      svg("line", { class: "plate-axis__tick", x1: tx, x2: tx, y1: Y_BOT, y2: Y_BOT + 4 }),
      svg("text", { class: "plate-axis__label", x: tx, y: Y_BOT + 19, "text-anchor": "middle" }, tickLabel(t)),
    );
  }
  axis.append(svg("text", { class: "plate-axis__label", x: (X0 + X1) / 2, y: Y_BOT + 38, "text-anchor": "middle" }, `score (Sharpe) of each fake ${cert.oracle === "machine" ? "machine" : "astrologer"}`));
  root.append(axis);

  // the Holm bar
  const barAnchor = bx > X1 - 130 ? "end" : "start";
  const holm = svg(
    "g",
    { class: "plate-detect__bar" },
    svg("line", { class: "plate-detect__bar-line", x1: bx, x2: bx, y1: Y_LABEL_1 + 4, y2: Y_BOT }),
    svg("text", { class: "plate-detect__bar-label", x: barAnchor === "end" ? bx - 5 : bx + 5, y: Y_LABEL_1, "text-anchor": barAnchor }, barText),
  );
  root.append(holm);
  anims.push({ target: holm, from: { opacity: 0 }, at: 0.7, len: 0.12 });

  // the rule's own Sharpe slides in from the left edge
  const rx = x(rule);
  const ruleAnchor = rx > X1 - 130 ? "end" : "start";
  const ruleMark = svg(
    "g",
    { class: "plate-detect__rule" },
    svg("line", { class: "plate-detect__rule-line", x1: rx, x2: rx, y1: Y_LABEL_2 + 4, y2: Y_BOT }),
    svg("text", { class: "plate-detect__rule-label", x: ruleAnchor === "end" ? rx - 5 : rx + 5, y: Y_LABEL_2, "text-anchor": ruleAnchor }, ruleText),
  );
  root.append(ruleMark);
  anims.push({ target: ruleMark, from: { transform: `translateX(${X0 - rx}px)`, opacity: 0 }, at: 0.3, len: 0.34 });

  const note = cert.texts.detection ?? "";
  return { scene: { svg: root, anims }, note };
}
