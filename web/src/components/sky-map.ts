/**
 * The sky map: an engraved star-atlas plate (a planisphere) of the sky seen from Earth.
 *
 * - Projection (geometry.planisphere): azimuthal equidistant, centred on the north pole of the
 *   ecliptic; the ecliptic is a circle and the map edge is latitude −40° (the chart's
 *   limits.lat_min_deg). Longitude runs as on the old wheel: 0° at the left, counter-clockwise.
 * - Stars and constellation lines come from sky/chart.json and never move (they are fixed on the
 *   ecliptic of date at the chart's star_epoch); they are drawn once into a Canvas per size and are
 *   decorative (aria-hidden). The ecliptic ring, the Sun, the Moon and the planets are SVG.
 * - A frame (data/sky-frames.ts) gives each body's exported longitude, latitude and retrograde flag
 *   and the Moon's exported phase angle; the map only places them. The Moon's lit side is turned
 *   toward the Sun's place on the map, and its shape comes from the exported phase angle.
 * - Rendering operations only: value -> screen position, size and tint. No ephemeris, no sign.
 */
import { glyph, svg } from "../el";
import type { SkyFrame } from "../data/sky-frames";
import type { SkyChart } from "../data/types";
import { latRadius, moonLitPath, planisphere, polar } from "./geometry";
import { tokenPx } from "./tokens";

const HALF = 500;
const R_EDGE = 468;
const DEFAULT_LAT_MIN = -40;
/** Maps narrower than this draw the planets as dots (no glyphs, no ring labels). */
const DOTS_BELOW_PX = 90;
/** Maps at least this wide carry the ring's degree and sign labels and a few constellation names. */
const LABELS_FROM_PX = 420;
/** Stars within about this many degrees of the Sun are dimmed by its glow. */
const SUN_DIM_DEG = 15;

export type SkyFocus = "none" | "signs" | "bodies" | "moon" | "dim";

export interface SkyMapOptions {
  titleId: string;
  /** a small map (act 2, trace panel): fewer stars, no labels */
  small?: boolean;
  describedBy?: string;
}

export interface SkyMap {
  readonly root: HTMLElement;
  setChart(chart: SkyChart | null, signs?: readonly { name: string }[]): void;
  setFrame(frame: SkyFrame | null, label: string): void;
  /** bodies of the Astrologer's event, drawn in gold */
  setHighlight(ids: readonly string[]): void;
  setFocus(focus: SkyFocus): void;
  destroy(): void;
}

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

const fx = (n: number): string => (Math.round(n * 100) / 100).toString();

interface BodyNodes {
  g: SVGGElement;
  dot: SVGCircleElement;
  leader: SVGPathElement;
  mark: SVGGElement;
  retro: SVGElement | null;
  moonLit?: SVGPathElement;
  moonDisc?: SVGGElement;
}

let uid = 0;

export function createSkyMap(mount: HTMLElement, opts: SkyMapOptions): SkyMap {
  const id = `sky-map-${++uid}`;
  const small = !!opts.small;
  let chart: SkyChart | null = null;
  let signs: readonly { name: string }[] = [];
  let latMin = DEFAULT_LAT_MIN;
  let frame: SkyFrame | null = null;
  let highlight = new Set<string>();
  let sizePx = 0;

  const root = document.createElement("div");
  root.className = `sky-map${small ? " sky-map--small" : ""}`;
  const canvas = document.createElement("canvas");
  canvas.className = "sky-map__canvas";
  canvas.setAttribute("aria-hidden", "true");
  const title = svg("title", { id: opts.titleId }, "Sky map");
  const map = svg("svg", {
    class: "sky-map__svg",
    viewBox: `${-HALF} ${-HALF} ${2 * HALF} ${2 * HALF}`,
    role: "img",
    "aria-labelledby": opts.titleId,
    "aria-describedby": opts.describedBy,
    preserveAspectRatio: "xMidYMid meet",
  });
  map.append(title);
  map.append(
    svg(
      "defs",
      {},
      svg("clipPath", { id: `${id}-clip` }, svg("circle", { r: R_EDGE })),
      svg(
        "radialGradient",
        { id: `${id}-dim` },
        svg("stop", { class: "sky-map__dim-stop", offset: "0" }),
        svg("stop", { class: "sky-map__dim-stop sky-map__dim-stop--mid", offset: "0.6" }),
        svg("stop", { class: "sky-map__dim-stop sky-map__dim-stop--edge", offset: "1" }),
      ),
      svg(
        "radialGradient",
        { id: `${id}-glow` },
        svg("stop", { class: "sky-map__glow-stop", offset: "0" }),
        svg("stop", { class: "sky-map__glow-stop sky-map__glow-stop--edge", offset: "1" }),
      ),
    ),
  );

  // ---- static furniture: the plate's edge, the ecliptic (an engraved graduated circle)
  const rEcl = (): number => latRadius(0, R_EDGE, latMin);
  const furniture = svg("g", { class: "sky-map__furniture" });
  const ring = svg("g", { class: "sky-map__ecliptic" });
  const labels = svg("g", { class: "sky-map__labels" });
  const sunLayer = svg("g", { class: "sky-map__sun-layer", "clip-path": `url(#${id}-clip)` });
  const bodyLayer = svg("g", { class: "sky-map__bodies" });
  map.append(furniture, sunLayer, ring, labels, bodyLayer);

  const dim = svg("ellipse", { class: "sky-map__dim", fill: `url(#${id}-dim)`, rx: 0, ry: 0 });
  const glow = svg("circle", { class: "sky-map__glow", fill: `url(#${id}-glow)`, r: small ? 90 : 46 });
  sunLayer.append(dim, glow);
  sunLayer.setAttribute("visibility", "hidden");

  root.append(canvas, map);
  mount.append(root);

  function drawFurniture(): void {
    const re = rEcl();
    furniture.replaceChildren(
      svg("circle", { class: "sky-map__edge", r: R_EDGE }),
      svg("circle", { class: "sky-map__edge sky-map__edge--outer", r: R_EDGE + 10 }),
    );
    let ticks = "";
    let major = "";
    for (let lon = 0; lon < 360; lon += 10) {
      const outer = lon % 30 === 0 ? re + (small ? 34 : 18) : re + (small ? 18 : 10);
      const [x1, y1] = polar(lon, re);
      const [x2, y2] = polar(lon, outer);
      const d = `M${fx(x1)} ${fx(y1)}L${fx(x2)} ${fx(y2)}`;
      if (lon % 30 === 0) major += d;
      else ticks += d;
    }
    ring.replaceChildren(
      svg("circle", { class: "sky-map__ecl-line", r: re }),
      svg("circle", { class: "sky-map__ecl-line sky-map__ecl-line--faint", r: re + (small ? 12 : 5) }),
      svg("path", { class: "sky-map__ecl-ticks", d: ticks }),
      svg("path", { class: "sky-map__ecl-ticks sky-map__ecl-ticks--major", d: major }),
    );
  }

  // ---- labels: degrees every 30°, sign names between them, a few constellation names
  function drawLabels(): void {
    labels.replaceChildren();
    if (small || sizePx < LABELS_FROM_PX) return;
    const unit = (2 * HALF) / sizePx;
    const fs = tokenPx("--t-label") * unit;
    labels.setAttribute("font-size", fx(fs));
    const re = rEcl();
    const ringG = svg("g", { class: "sky-map__ring-labels" });
    for (let lon = 0; lon < 360; lon += 30) {
      const [x, y] = polar(lon, re + 18 + fs * 0.9);
      ringG.append(svg("text", { class: "sky-map__deg", x: fx(x), y: fx(y), "text-anchor": "middle", "dominant-baseline": "middle", "data-lon": String(lon) }, `${lon}°`));
    }
    signs.forEach((s, i) => {
      const lon = i * 30 + 15;
      const r = re + 14 + fs * 0.75;
      const [x, y] = polar(lon, r);
      // tangent to the ring, upright: the screen angle of the tangent, flipped on the lower half
      const ang = (Math.atan2(y, x) * 180) / Math.PI + 90;
      const up = ang > 90 && ang < 270 ? ang - 180 : ang;
      ringG.append(
        svg("text", { class: "sky-map__sign", x: 0, y: 0, transform: `translate(${fx(x)} ${fx(y)}) rotate(${fx(up)})`, "text-anchor": "middle", "dominant-baseline": "middle" }, s.name),
      );
    });
    labels.append(ringG);
    const cons = svg("g", { class: "sky-map__cons" });
    const boxes: [number, number, number, number][] = [];
    for (const lb of chart?.labels ?? []) {
      if (lb.rank !== 1) continue;
      const [x, y] = planisphere(lb.lon10 / 10, lb.lat10 / 10, R_EDGE, latMin);
      // keep clear of the ecliptic's degree and sign labels, of the edge and of each other
      const r = Math.hypot(x, y);
      if ((r > re - fs * 1.5 && r < re + fs * 3.4) || r > R_EDGE - fs) continue;
      const w = lb.name.length * fs * 0.62;
      const box: [number, number, number, number] = [x - w / 2, y - fs * 0.7, x + w / 2, y + fs * 0.7];
      if (boxes.some((b) => b[0] < box[2] && box[0] < b[2] && b[1] < box[3] && box[1] < b[3])) continue;
      boxes.push(box);
      cons.append(svg("text", { class: "sky-map__con", x: fx(x), y: fx(y), "text-anchor": "middle", "dominant-baseline": "middle", "data-x": fx(x), "data-y": fx(y) }, lb.name));
    }
    labels.append(cons);
    hideCrowdedLabels();
  }

  /** Drawn marks of the last render (centre and radius in map units), for the degree labels. */
  let marks: [number, number, number][] = [];

  /**
   * A degree label never sits on a body: the body keeps its place and the label steps outward
   * along its own radius; if every step still touches a mark, that one label is hidden.
   */
  function placeDegLabels(): void {
    const degs = labels.querySelectorAll<SVGTextElement>(".sky-map__deg");
    if (degs.length === 0) return;
    const unit = sizePx > 0 ? (2 * HALF) / sizePx : 1;
    const fs = tokenPx("--t-label") * unit;
    const base = rEcl() + 18 + fs * 0.9;
    for (const t of degs) {
      const lon = Number(t.getAttribute("data-lon"));
      const w = (t.textContent ?? "").length * fs * 0.62;
      const h = fs * 1.1;
      const hits = (x: number, y: number): boolean =>
        marks.some(([mx, my, mr]) => Math.abs(mx - x) < w / 2 + mr && Math.abs(my - y) < h / 2 + mr);
      let shown = false;
      for (const k of [0, 1.3, 2.6]) {
        const r = base + k * fs;
        if (r > R_EDGE - fs * 0.6) break;
        const [x, y] = polar(lon, r);
        if (!hits(x, y)) {
          t.setAttribute("x", fx(x));
          t.setAttribute("y", fx(y));
          shown = true;
          break;
        }
      }
      t.setAttribute("visibility", shown ? "visible" : "hidden");
    }
  }

  /** Constellation names never sit over a body: hide the ones near a body's current place. */
  function hideCrowdedLabels(): void {
    placeDegLabels();
    if (!frame) return;
    const unit = sizePx > 0 ? (2 * HALF) / sizePx : 1;
    const clear = tokenPx("--t-label") * unit * 2.4;
    const pts = frame.bodies.map((b) => planisphere(b.lon, b.lat ?? 0, R_EDGE, latMin));
    for (const t of labels.querySelectorAll<SVGTextElement>(".sky-map__con")) {
      const x = Number(t.getAttribute("data-x"));
      const y = Number(t.getAttribute("data-y"));
      const near = pts.some(([px, py]) => Math.abs(px - x) < clear * 1.6 && Math.abs(py - y) < clear * 0.7);
      t.setAttribute("visibility", near ? "hidden" : "visible");
    }
  }

  // ---- stars and constellation lines (Canvas, decorative)
  function drawCanvas(): void {
    const W = Math.floor(root.clientWidth);
    if (W < 20) return;
    sizePx = W;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(W * dpr);
    canvas.style.width = `${W}px`;
    canvas.style.height = `${W}px`;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const k = (W * dpr) / (2 * HALF);
    ctx.setTransform(k, 0, 0, k, (W * dpr) / 2, (W * dpr) / 2);
    ctx.clearRect(-HALF, -HALF, 2 * HALF, 2 * HALF);
    if (!chart) return;
    ctx.save();
    ctx.beginPath();
    ctx.arc(0, 0, R_EDGE, 0, 2 * Math.PI);
    ctx.clip();
    // hairlines: one device pixel wide whatever the map size
    ctx.lineWidth = 1 / k;
    ctx.strokeStyle = cssVar("--c-sky-line");
    ctx.lineJoin = "round";
    ctx.beginPath();
    for (const ln of chart.lines) {
      for (const seg of ln.segments) {
        seg.forEach(([l10, b10], i) => {
          const [x, y] = planisphere(l10 / 10, b10 / 10, R_EDGE, latMin);
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        });
      }
    }
    ctx.stroke();
    const base = cssVar("--c-sky-star");
    const tint = { cool: cssVar("--c-sky-tint-cool"), warm: cssVar("--c-sky-tint-warm"), red: cssVar("--c-sky-tint-red") };
    const sizeK = Math.min(1.3, Math.max(0.55, W / 560));
    const magMax = small ? 3.5 : chart.limits.mag_max;
    for (const [l10, b10, m10, bv] of chart.stars) {
      const mag = m10 / 10;
      if (mag > magMax) break; // brightest first
      const [x, y] = planisphere(l10 / 10, b10 / 10, R_EDGE, latMin);
      const rPx = sizeK * (0.45 + 0.4 * (4.6 - mag)) * (small ? 1.2 : 1);
      const r = Math.max(0.5, rPx) * dpr / k;
      const alpha = 0.4 + 0.6 * Math.min(1, Math.max(0, (4.6 - mag) / 5));
      ctx.globalAlpha = alpha;
      ctx.fillStyle = base;
      ctx.beginPath();
      ctx.arc(x, y, r, 0, 2 * Math.PI);
      ctx.fill();
      const t = bv === null ? null : bv < 0 ? tint.cool : bv >= 120 ? tint.red : bv >= 60 ? tint.warm : null;
      if (t) {
        ctx.fillStyle = t;
        ctx.fill();
      }
    }
    ctx.globalAlpha = 1;
    ctx.restore();
  }

  // ---- bodies
  const nodes = new Map<string, BodyNodes>();
  /** marks keep about the same size on screen whatever the map's width (map units per CSS px) */
  const scaleK = (): number => (small || sizePx <= 0 ? 1 : Math.max(1, 560 / sizePx));
  const glyphUnits = (): number => (small ? 96 : 36 * scaleK());
  const moonR = (): number => (small ? 56 : 17 * scaleK());

  function nodeFor(bid: string): BodyNodes {
    const hit = nodes.get(bid);
    if (hit) return hit;
    const g = svg("g", { class: `sky-map__body sky-map__body--${bid}`, "data-body": bid });
    const leader = svg("path", { class: "sky-map__leader", d: "" });
    const dot = svg("circle", { class: "sky-map__dot", r: small ? 14 : 4 * scaleK() });
    const mark = svg("g", { class: "sky-map__mark" });
    const n: BodyNodes = { g, dot, leader, mark, retro: null };
    const size = glyphUnits();
    if (bid === "sun") {
      mark.append(
        svg("circle", { class: "sky-map__sun-disc", r: small ? 40 : 11 * scaleK() }),
        svg("circle", { class: "sky-map__sun-ring", r: small ? 58 : 17 * scaleK() }),
      );
    } else if (bid === "moon") {
      const rm = moonR();
      const disc = svg("g", { class: "sky-map__moon" });
      const lit = svg("path", { class: "sky-map__moon-lit", d: "" });
      disc.append(svg("circle", { class: "sky-map__moon-dark", r: rm }), lit, svg("circle", { class: "sky-map__moon-rim", r: rm }));
      mark.append(disc);
      n.moonLit = lit;
      n.moonDisc = disc;
    } else {
      mark.append(
        svg("circle", { class: "sky-map__ground", r: size / 2 + 2 }),
        glyph(`body-${bid}`, { class: "glyph sky-map__glyph", x: -size / 2, y: -size / 2, width: size, height: size }),
      );
      const rg = glyph("retro", { class: "glyph sky-map__retro", x: size / 2 - 8, y: size / 2 - 12, width: size * 0.5, height: size * 0.5 });
      rg.setAttribute("visibility", "hidden");
      mark.append(rg);
      n.retro = rg;
    }
    g.append(leader, dot, mark);
    bodyLayer.append(g);
    nodes.set(bid, n);
    return n;
  }

  function render(): void {
    if (!frame) {
      marks = [];
      bodyLayer.setAttribute("visibility", "hidden");
      sunLayer.setAttribute("visibility", "hidden");
      return;
    }
    bodyLayer.setAttribute("visibility", "visible");
    const dots = small && sizePx > 0 && sizePx < DOTS_BELOW_PX;
    root.classList.toggle("sky-map--dots", dots);
    const size = glyphUnits();
    const placed: [number, number][] = [];
    const pos = new Map<string, [number, number]>();
    for (const b of frame.bodies) pos.set(b.id, planisphere(b.lon, b.lat ?? 0, R_EDGE, latMin));
    const sun = pos.get("sun") ?? null;
    // the Sun and the Moon keep their exact places; planet glyphs step aside from each other
    const order = [...frame.bodies].sort((a, b) => rank(a.id) - rank(b.id));
    const seen = new Set<string>();
    const nextMarks: [number, number, number][] = [];
    for (const b of order) {
      seen.add(b.id);
      const n = nodeFor(b.id);
      const [x, y] = pos.get(b.id)!;
      let gx = x;
      let gy = y;
      if (b.id !== "sun" && b.id !== "moon" && !dots) {
        const r = Math.hypot(x, y) || 1;
        const ux = x / r;
        const uy = y / r;
        const steps = [0, 1, -1, 2, -2, 3];
        for (const s of steps) {
          const cx = x + ux * s * size * 0.95;
          const cy = y + uy * s * size * 0.95;
          if (!placed.some(([px, py]) => Math.hypot(px - cx, py - cy) < size * 0.95)) {
            gx = cx;
            gy = cy;
            break;
          }
        }
      }
      placed.push([gx, gy]);
      const mr = b.id === "sun" ? (small ? 58 : 17 * scaleK()) : b.id === "moon" ? moonR() : dots ? 0 : size * 0.6;
      if (mr > 0) nextMarks.push([gx, gy, mr]);
      n.dot.setAttribute("cx", fx(x));
      n.dot.setAttribute("cy", fx(y));
      n.mark.setAttribute("transform", `translate(${fx(gx)} ${fx(gy)})`);
      n.leader.setAttribute("d", gx !== x || gy !== y ? `M${fx(x)} ${fx(y)}L${fx(gx)} ${fx(gy)}` : "");
      n.g.classList.toggle("is-event", highlight.has(b.id));
      n.g.classList.toggle("is-retro", b.retro);
      if (n.retro) n.retro.setAttribute("visibility", b.retro && !dots ? "visible" : "hidden");
      if (b.id === "moon" && n.moonLit && n.moonDisc) {
        if (frame.moonPhaseDeg !== null && sun) {
          const rm = moonR();
          n.moonLit.setAttribute("d", moonLitPath(frame.moonPhaseDeg, rm));
          const ang = (Math.atan2(sun[1] - y, sun[0] - x) * 180) / Math.PI;
          n.moonDisc.setAttribute("transform", `rotate(${fx(ang)})`);
        } else n.moonLit.setAttribute("d", "");
      }
      n.g.removeAttribute("visibility");
    }
    for (const [bid, n] of nodes) if (!seen.has(bid)) n.g.setAttribute("visibility", "hidden");
    marks = nextMarks;
    // the Sun's light: a warm glow and, over the stars, a soft dimming within about 15°
    if (sun) {
      const [sx, sy] = sun;
      const re = rEcl();
      const along = (re * SUN_DIM_DEG * Math.PI) / 180;
      const across = (R_EDGE * SUN_DIM_DEG) / (90 - latMin);
      const ang = (Math.atan2(sy, sx) * 180) / Math.PI;
      dim.setAttribute("rx", fx(across));
      dim.setAttribute("ry", fx(along));
      dim.setAttribute("transform", `translate(${fx(sx)} ${fx(sy)}) rotate(${fx(ang)})`);
      glow.setAttribute("cx", fx(sx));
      glow.setAttribute("cy", fx(sy));
      sunLayer.setAttribute("visibility", "visible");
    } else sunLayer.setAttribute("visibility", "hidden");
    hideCrowdedLabels();
  }

  const ro = new ResizeObserver(() => {
    const W = Math.floor(root.clientWidth);
    if (W === sizePx) return;
    drawCanvas();
    // marks are sized for the width: build them again
    nodes.clear();
    bodyLayer.replaceChildren();
    glow.setAttribute("r", fx(small ? 90 : 46 * scaleK()));
    drawLabels();
    render();
  });
  ro.observe(root);
  drawFurniture();

  return {
    root,
    setChart(c, s) {
      chart = c;
      if (s) signs = s;
      latMin = c?.limits.lat_min_deg ?? DEFAULT_LAT_MIN;
      root.classList.toggle("has-stars", !!c);
      drawFurniture();
      drawCanvas();
      drawLabels();
      render();
    },
    setFrame(f, label) {
      frame = f;
      if (title.textContent !== label) title.textContent = label;
      render();
    },
    setHighlight(ids) {
      highlight = new Set(ids);
      render();
    },
    setFocus(focus) {
      root.dataset["focus"] = focus;
    },
    destroy() {
      ro.disconnect();
      root.remove();
    },
  };
}

const RANK: Record<string, number> = { sun: 0, moon: 1 };
function rank(bid: string): number {
  return RANK[bid] ?? 2;
}
