/**
 * Method plate 1, the Astrologer: how a sky state becomes a LONG or SHORT window.
 *
 * One real month of the selected rule: the Moon's phase from the exported sky-year angles (for
 * Moon rules), the rule's trigger events from events/dev.json, and the rule's own decision windows
 * (`rule_positions`, before the spot mapping). A playhead walks the month; each window opens when
 * the playhead reaches its event. Every position, day and label is exported; nothing is decided here.
 */
import { svg } from "../el";
import { addDays, dayIndex } from "../data/dates";
import { clipRuns, plateWindow } from "../data/lookup";
import type { RunFile, SkyEventEntry, SkyYear } from "../data/types";
import { moonLitPath } from "./geometry";
import { plateSvg, PLATE_W, type PlateAnim, type PlateScene } from "./method-plate";

const H = 172;
const X0 = 58;
const X1 = PLATE_W - 10;
const SWEEP_AT = 0.04;
const SWEEP_LEN = 0.8;
const Y_MOON = 36;
const MOON_R = 5.5;
const Y_LANES = [60, 77, 94];
const Y_STRIP = 106;
const STRIP_H = 22;
const Y_AXIS = 136;
/** Generous advance of a 14 px label character, for label collision only (a layout estimate). */
const CHAR_W = 8.4;

const POS: Record<number, string> = { 1: "LONG", [-1]: "SHORT" };

export interface AstrologerPlateInput {
  run: RunFile;
  ruleName: string;
  /** the rule's exported windows_text, quoted in the note */
  windowsText?: string | undefined;
  eventsById: ReadonlyMap<string, SkyEventEntry>;
  /** day offset from the events file's start_day to the run's start_day */
  eventOffset: number;
  /** the sky year that holds the window's first day, if loaded */
  sky: SkyYear | null;
}

export interface AstrologerPlate {
  scene: PlateScene;
  note: string;
}

export function astrologerScene(input: AstrologerPlateInput): AstrologerPlate | null {
  const { run, eventsById, eventOffset, sky } = input;
  const dev = run.dev;
  const evDay = (id: string): number | undefined => {
    const e = eventsById.get(id);
    return e ? e.day + eventOffset : undefined;
  };
  const win = plateWindow(run, evDay);
  if (!win) return null;
  const n = win.to - win.from;
  const x = (d: number): number => X0 + ((d - win.from) / n) * (X1 - X0);
  const when = (d: number): number => SWEEP_AT + Math.min(1, Math.max(0, (d - win.from) / n)) * SWEEP_LEN;
  const day = (d: number): string => addDays(dev.start_day, d);
  const anims: PlateAnim[] = [];

  // the trigger events: entry and exit reasons of the trades in the window, once each, in time order
  const triggers: SkyEventEntry[] = [];
  const seen = new Set<string>();
  for (const t of win.trades) {
    for (const id of [t.reason_event_id, t.exit_reason_event_id]) {
      if (!id || seen.has(id)) continue;
      const e = eventsById.get(id);
      const d = evDay(id);
      if (!e || d === undefined || d < win.from || d >= win.to) continue;
      seen.add(id);
      triggers.push(e);
    }
  }
  triggers.sort((a, b) => (a.ts_utc < b.ts_utc ? -1 : a.ts_utc > b.ts_utc ? 1 : 0));
  const moonRule = triggers.some((e) => e.kind === "moon_phase");

  const runs = clipRuns(dev.rule_positions, win.from, win.to);
  const label = [
    `${input.ruleName}, ${day(win.from)} to ${day(win.to - 1)}.`,
    ...triggers.map((e) => `${e.label_text} on ${e.ts_utc.slice(0, 10)}.`),
    ...runs.map(([s, len, c]) => `${POS[c]} from ${day(s)} to ${day(s + len - 1)}.`),
    runs.length === 0 ? "No window in this month." : "",
  ].filter(Boolean).join(" ");
  const root = plateSvg(label, H);
  root.classList.add("method-plate__svg--astrologer");

  // lane labels
  const lanes = svg("g", { class: "plate-lane" });
  if (moonRule && sky) lanes.append(svg("text", { x: 4, y: Y_MOON + 5 }, "Moon"));
  lanes.append(
    svg("text", { x: 4, y: Y_LANES[0]! + 5 }, "Sky"),
    svg("text", { x: 4, y: Y_STRIP + STRIP_H / 2 + 5 }, "Rule"),
  );
  root.append(lanes);

  // the time strip: a hairline for FLAT, then the windows
  root.append(
    svg("line", { class: "plate-strip__base", x1: X0, x2: X1, y1: Y_STRIP + STRIP_H / 2, y2: Y_STRIP + STRIP_H / 2 }),
    svg("rect", { class: "plate-strip__frame", x: X0, y: Y_STRIP, width: X1 - X0, height: STRIP_H }),
  );
  const bands = svg("g", { class: "plate-strip" });
  for (const [s, len, c] of runs) {
    const a = x(s);
    const w = x(s + len) - a;
    const grow = svg("g", { class: "plate-anim--grow-x" }, svg("rect", { class: `plate-band plate-band--${c > 0 ? "long" : "short"}`, x: a, y: Y_STRIP, width: w, height: STRIP_H }));
    bands.append(grow);
    anims.push({ target: grow, from: { transform: "scaleX(0)" }, at: when(s), len: Math.max(0.02, when(s + len) - when(s)), easing: "linear" });
    if (w >= 46) {
      const word = svg("g", {}, svg("text", { class: `plate-band__word plate-band__word--${c > 0 ? "long" : "short"}`, x: a + w / 2, y: Y_STRIP + STRIP_H / 2 + 5, "text-anchor": "middle" }, POS[c] ?? ""));
      bands.append(word);
      anims.push({ target: word, from: { opacity: 0 }, at: when(s) + 0.02, len: 0.06 });
    }
  }
  root.append(bands);

  // the Moon's phase every second day, from the exported angle at 00:00 UTC, with the New and Full
  // Moons of the month named above it (exported events)
  if (moonRule && sky) {
    const moons = svg("g", { class: "plate-moons" });
    for (const e of eventsById.values()) {
      if (e.kind !== "moon_phase" || (e.subtype !== "new" && e.subtype !== "full")) continue;
      const d = e.day + eventOffset;
      if (d < win.from || d >= win.to) continue;
      const ex = x(d);
      const anchor = ex < X0 + 30 ? "start" : ex > X1 - 30 ? "end" : "middle";
      const g = svg(
        "g",
        { class: "plate-moon-name" },
        svg("text", { class: "plate-moon-name__label", x: anchor === "start" ? ex - 4 : anchor === "end" ? ex + 4 : ex, y: Y_MOON - 12, "text-anchor": anchor }, e.label_text),
      );
      moons.append(g);
      anims.push({ target: g, from: { opacity: 0 }, at: when(d), len: 0.06 });
    }
    for (let d = win.from; d < win.to; d += 2) {
      const i = dayIndex(day(d), sky.start_day);
      const deg = sky.moon_phase_deg[i];
      if (deg === undefined || i < 0) continue;
      const lit = svg("path", { class: "plate-moon__lit", d: moonLitPath(deg, MOON_R), transform: deg > 180 ? "rotate(180)" : null });
      const g = svg("g", {}, svg("g", { transform: `translate(${x(d).toFixed(1)} ${Y_MOON})` }, svg("circle", { class: "plate-moon__rim", r: MOON_R }), lit));
      moons.append(g);
      anims.push({ target: g, from: { opacity: 0 }, at: when(d), len: 0.04 });
    }
    root.append(moons);
  }

  // trigger events: a tick down to the strip and the event's own label, in one of two lanes
  const placed: { lane: number; a: number; b: number }[] = [];
  const marks = svg("g", { class: "plate-events" });
  for (const e of triggers) {
    const d = evDay(e.id)!;
    const ex = x(d);
    const w = e.label_text.length * CHAR_W;
    let anchor: "start" | "middle" | "end" = "middle";
    let a = ex - w / 2;
    if (a < X0 - 8) {
      anchor = "start";
      a = ex - 2;
    } else if (ex + w / 2 > PLATE_W - 2) {
      anchor = "end";
      a = ex - w + 2;
    }
    const b = a + w;
    let lane = Y_LANES.findIndex((_, li) => !placed.some((p) => p.lane === li && a < p.b + 10 && b > p.a - 10));
    if (lane < 0) lane = 0;
    placed.push({ lane, a, b });
    const ly = Y_LANES[lane]!;
    const g = svg(
      "g",
      { class: `plate-event plate-event--${e.kind}` },
      svg("line", { class: "plate-event__tick", x1: ex, x2: ex, y1: ly + 5, y2: Y_STRIP }),
      svg("circle", { class: "plate-event__dot", cx: ex, cy: ly + 5, r: 2.5 }),
      svg("text", { class: "plate-event__label", x: anchor === "start" ? ex - 2 : anchor === "end" ? ex + 2 : ex, y: ly, "text-anchor": anchor }, e.label_text),
    );
    marks.append(g);
    anims.push({ target: g, from: { opacity: 0, transform: "translateY(-6px)" }, at: Math.max(0, when(d) - 0.01), len: 0.07 });
  }
  root.append(marks);

  // axis: weekly ticks and the first and last day
  const axis = svg("g", { class: "plate-axis" }, svg("line", { class: "plate-axis__line", x1: X0, x2: X1, y1: Y_AXIS, y2: Y_AXIS }));
  for (let d = win.from; d <= win.to; d += 7) axis.append(svg("line", { class: "plate-axis__tick", x1: x(d), x2: x(d), y1: Y_AXIS, y2: Y_AXIS + 4 }));
  axis.append(
    svg("text", { class: "plate-axis__label", x: X0, y: Y_AXIS + 20, "text-anchor": "start" }, day(win.from)),
    svg("text", { class: "plate-axis__label", x: X1, y: Y_AXIS + 20, "text-anchor": "end" }, day(win.to - 1)),
  );
  root.append(axis);

  // the playhead walks the month, then fades
  const fade = svg("g", { class: "plate-playhead" }, svg("line", { class: "plate-playhead__line", x1: X1, x2: X1, y1: 18, y2: Y_AXIS }));
  const head = svg("g", {}, fade);
  root.append(head);
  anims.push({ target: head, from: { transform: `translateX(${-(X1 - X0)}px)` }, at: SWEEP_AT, len: SWEEP_LEN, easing: "linear" });
  anims.push({ target: fade, from: { opacity: 1 }, at: SWEEP_AT + SWEEP_LEN, len: 0.1 });

  const note = `${input.windowsText ? input.windowsText + " " : ""}Shown: ${day(win.from)} to ${day(win.to - 1)}, the real sky events and the rule's own windows. Gold is a bet up (LONG), violet a bet down (SHORT), empty is out of the market (FLAT).`;
  return { scene: { svg: root, anims }, note };
}
