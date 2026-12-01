/**
 * The engraved zodiac wheel (act 1; reused later for the small event wheels).
 *
 * - The ring is drawn before any data loads, so the Stage keeps its final size (Req 2.5).
 * - Bodies are placed at the exported sign and tenths of a degree; nothing is interpolated
 *   between snapshots. A date change cross-fades the old bodies out and the new ones in (Req 1.3).
 * - The rotor (ring + bodies) turns once per --wheel-turn; glyphs counter-rotate to stay upright.
 *   New glyphs are synchronised to the rotor's current time with the Web Animations API.
 */
import { glyph, svg } from "../el";
import { annulusPath, assignLanes, moonLitPath, polar, rotationToward, sectorPath, ticksPath } from "./geometry";

const R = {
  outerFrame: 492,
  outer: 480,
  degree: 455,
  signGlyph: 412,
  signInner: 370,
  innerFrame: 362,
  pointerOuter: 362,
  pointerInner: 346,
  lanes: [318, 268, 218],
  moon: 112,
};
const LANE_GAPS = [9.5, 11, 13];
const SIGN_GLYPH = 46;
const BODY_GLYPH = 50;
const SMALL_BODY_GLYPH = 120;
const RETRO_GLYPH = 22;

export interface WheelBody {
  id: string;
  name: string;
  /** full longitude in degrees, from the exported sign*30 + deg10/10 */
  lon: number;
  retro: boolean;
}

export interface WheelSnapshot {
  day: string;
  bodies: WheelBody[];
  moonPhaseDeg: number | null;
  sunLon: number | null;
}

export interface Wheel {
  root: SVGSVGElement;
  setSigns(signs: { id: string; name: string }[]): void;
  setSnapshot(s: WheelSnapshot, label: string): void;
  setFocus(focus: "none" | "signs" | "bodies" | "moon" | "dim"): void;
}

let uid = 0;

export function createWheel(mount: HTMLElement, opts: { titleId: string; describedBy?: string; small?: boolean }): Wheel {
  const id = `wheel-${++uid}`;
  // Small event wheels draw only a few bodies; larger glyphs keep them legible at 100 px.
  const bodyGlyph = opts.small ? SMALL_BODY_GLYPH : BODY_GLYPH;
  const title = svg("title", { id: opts.titleId }, "Zodiac wheel");
  const root = svg("svg", {
    class: `wheel${opts.small ? " wheel--small" : ""}`,
    viewBox: "-500 -500 1000 1000",
    role: "img",
    "aria-labelledby": opts.titleId,
    "aria-describedby": opts.describedBy,
    preserveAspectRatio: "xMidYMid meet",
  });
  root.append(title);

  // ---- defs: engraving hatch and the dark-limb hatch of the Moon
  const defs = svg(
    "defs",
    {},
    svg(
      "pattern",
      { id: `${id}-hatch`, width: 7, height: 7, patternUnits: "userSpaceOnUse", patternTransform: "rotate(35)" },
      svg("line", { class: "wheel__hatch-line", x1: 0, y1: 0, x2: 0, y2: 7 }),
    ),
    svg(
      "pattern",
      { id: `${id}-hatch-fine`, width: 5, height: 5, patternUnits: "userSpaceOnUse", patternTransform: "rotate(-40)" },
      svg("line", { class: "wheel__hatch-line wheel__hatch-line--fine", x1: 0, y1: 0, x2: 0, y2: 5 }),
    ),
    // Brass under candlelight: a warm highlight toward the upper left, falling off into shadow.
    svg(
      "radialGradient",
      { id: `${id}-brass`, cx: "0.34", cy: "0.28", r: "0.85" },
      svg("stop", { class: "wheel__brass-stop wheel__brass-stop--hi", offset: "0" }),
      svg("stop", { class: "wheel__brass-stop wheel__brass-stop--mid", offset: "0.55" }),
      svg("stop", { class: "wheel__brass-stop wheel__brass-stop--lo", offset: "1" }),
    ),
  );
  root.append(defs);

  // The plate itself does not turn: the light stays where the candle is.
  root.append(
    svg("path", { class: "wheel__plate", d: annulusPath(R.signInner, R.outer), fill: `url(#${id}-brass)`, "fill-rule": "evenodd" }),
  );

  const rotor = svg("g", { class: "wheel__rotor" });
  root.append(rotor);

  // ---- the static ring (no data needed): a subtle tonal alternation of the signs,
  // engraved with one continuous hatch over the whole band
  const ring = svg("g", { class: "wheel__ring" });
  for (let s = 0; s < 12; s++) {
    ring.append(
      svg("path", {
        class: `wheel__sector ${s % 2 === 0 ? "wheel__sector--a" : "wheel__sector--b"}`,
        d: sectorPath(s * 30, s * 30 + 30, R.signInner, R.degree),
      }),
    );
  }
  ring.append(
    svg("path", { class: "wheel__engraving", d: annulusPath(R.signInner, R.degree), fill: `url(#${id}-hatch)`, "fill-rule": "evenodd" }),
  );
  ring.append(
    svg("circle", { class: "wheel__line wheel__line--strong", r: R.outer }),
    svg("circle", { class: "wheel__line", r: R.outerFrame }),
    svg("circle", { class: "wheel__line wheel__line--strong", r: R.degree }),
    svg("circle", { class: "wheel__line wheel__line--strong", r: R.signInner }),
    svg("circle", { class: "wheel__line", r: R.innerFrame }),
    svg("circle", { class: "wheel__line wheel__line--faint", r: R.lanes[2]! - 34 }),
    svg("path", { class: "wheel__ticks wheel__ticks--fine", d: ticksPath(1, R.degree, R.degree + 8, 5) }),
    svg("path", { class: "wheel__ticks", d: ticksPath(5, R.degree, R.degree + 14, 10) }),
    svg("path", { class: "wheel__ticks wheel__ticks--strong", d: ticksPath(10, R.degree, R.degree + 22) }),
    svg("path", { class: "wheel__ticks wheel__ticks--strong", d: ticksPath(30, R.innerFrame, R.outer) }),
    svg("path", { class: "wheel__ticks wheel__ticks--fine", d: ticksPath(2, R.outer, R.outerFrame) }),
  );
  // the 0° Aries mark, outside the frame at 9 o'clock
  const [ax, ay] = polar(0, R.outerFrame + 4);
  ring.append(svg("path", { class: "wheel__origin", d: `M${ax} ${ay}l-10 -6v12z` }));
  rotor.append(ring);

  const signLayer = svg("g", { class: "wheel__signs" });
  rotor.append(signLayer);

  // ---- the Moon at the centre (rotates with the rotor so its lit limb keeps facing the Sun)
  const moonGroup = svg("g", { class: "wheel__moon" });
  const moonDark = svg("circle", { class: "wheel__moon-dark", r: R.moon });
  const moonHatch = svg("circle", { class: "wheel__moon-hatch", r: R.moon, fill: `url(#${id}-hatch-fine)` });
  const moonLit = svg("path", { class: "wheel__moon-lit", d: "" });
  const moonRim = svg("circle", { class: "wheel__moon-rim", r: R.moon });
  const moonHalo = svg("circle", { class: "wheel__moon-halo", r: R.moon + 14 });
  moonGroup.append(moonHalo, moonDark, moonHatch, moonLit, moonRim);
  rotor.append(moonGroup);

  let bodyLayer: SVGGElement | null = null;
  mount.append(root);

  function syncUpright(nodes: Iterable<Element>): void {
    const ref = rotor.getAnimations?.()[0];
    if (!ref || ref.currentTime === null) return;
    for (const n of nodes) {
      for (const a of n.getAnimations()) a.currentTime = ref.currentTime;
    }
  }

  function upright(child: SVGElement, extent: number): SVGGElement {
    // The invisible square keeps the fill-box centred on the glyph, so it turns in place.
    const g = svg("g", { class: "wheel__upright" });
    g.append(svg("rect", { class: "wheel__bbox", x: -extent, y: -extent, width: extent * 2, height: extent * 2 }), child);
    return g;
  }

  return {
    root,
    setSigns(signs) {
      signLayer.replaceChildren();
      signs.forEach((sg, i) => {
        const [x, y] = polar(i * 30 + 15, R.signGlyph);
        const g = svg("g", { class: "wheel__sign", transform: `translate(${x.toFixed(2)} ${y.toFixed(2)})` });
        g.append(
          upright(
            glyph(`sign-${sg.id}`, { x: -SIGN_GLYPH / 2, y: -SIGN_GLYPH / 2, width: SIGN_GLYPH, height: SIGN_GLYPH }),
            SIGN_GLYPH / 2 + 2,
          ),
        );
        signLayer.append(g);
      });
      syncUpright(signLayer.querySelectorAll(".wheel__upright"));
    },

    setSnapshot(s, label) {
      title.textContent = label;
      const next = svg("g", { class: "wheel__bodies is-entering" });
      const placed = assignLanes(
        s.bodies.map((b) => ({ id: b.id, lon: b.lon })),
        LANE_GAPS,
      );
      s.bodies.forEach((b, i) => {
        const lane = placed[i]?.lane ?? 0;
        const r = R.lanes[lane] ?? R.lanes[0]!;
        const [px1, py1] = polar(b.lon, R.pointerOuter);
        const [px2, py2] = polar(b.lon, R.pointerInner);
        const [lx, ly] = polar(b.lon, r + bodyGlyph / 2 + 4);
        const [gx, gy] = polar(b.lon, r);
        const g = svg("g", { class: `wheel__body wheel__body--${b.id}${b.retro ? " is-retro" : ""}`, "data-body": b.id });
        g.append(
          svg("path", { class: "wheel__pointer", d: `M${px1.toFixed(2)} ${py1.toFixed(2)}L${px2.toFixed(2)} ${py2.toFixed(2)}` }),
          svg("path", {
            class: "wheel__leader",
            d: `M${px2.toFixed(2)} ${py2.toFixed(2)}L${lx.toFixed(2)} ${ly.toFixed(2)}`,
          }),
        );
        const inner = svg("g", {});
        inner.append(
          svg("circle", { class: "wheel__body-ground", r: bodyGlyph / 2 + 3 }),
          glyph(`body-${b.id}`, {
            class: "glyph wheel__body-glyph",
            x: -bodyGlyph / 2,
            y: -bodyGlyph / 2,
            width: bodyGlyph,
            height: bodyGlyph,
          }),
        );
        if (b.retro) {
          inner.append(
            glyph("retro", {
              class: "glyph wheel__retro",
              x: bodyGlyph / 2 - 6,
              y: bodyGlyph / 2 - 14,
              width: RETRO_GLYPH,
              height: RETRO_GLYPH,
            }),
          );
        }
        const pos = svg("g", { transform: `translate(${gx.toFixed(2)} ${gy.toFixed(2)})` });
        pos.append(upright(inner, bodyGlyph / 2 + 12));
        g.append(pos);
        next.append(g);
      });

      // Moon phase from the exported angle, lit limb turned toward the exported Sun position.
      if (s.moonPhaseDeg !== null && s.sunLon !== null) {
        moonLit.setAttribute("d", moonLitPath(s.moonPhaseDeg, R.moon));
        moonGroup.setAttribute("transform", `rotate(${rotationToward(s.sunLon).toFixed(2)})`);
        moonGroup.classList.add("is-ready");
      }

      const prev = bodyLayer;
      rotor.insertBefore(next, moonGroup);
      bodyLayer = next;
      syncUpright(next.querySelectorAll(".wheel__upright"));
      requestAnimationFrame(() => requestAnimationFrame(() => next.classList.remove("is-entering")));
      if (prev) {
        prev.classList.add("is-leaving");
        const done = (): void => prev.remove();
        prev.addEventListener("transitionend", done, { once: true });
        window.setTimeout(done, 1000);
      }
    },

    setFocus(focus) {
      root.dataset["focus"] = focus;
    },
  };
}
