/**
 * The method plate: a small engraved explainer that shows the job of one method (design round,
 * step 3). Each plate draws exported numbers only (positions, offsets, p-values, histograms); it
 * computes no result.
 *
 * Motion:
 * - The scene is drawn in its final state. Each animation runs from a "from" keyframe back to that
 *   drawn state (transform and opacity only), timed as shares of one timeline (--d-plate).
 * - The plate plays once when it first scrolls into view; "Play again" replays it.
 * - In Reduced-motion mode no animation is created and the final state shows at once; the
 *   "Play again" control is hidden.
 * - Animated targets never carry an SVG `transform` attribute (a CSS transform would replace it):
 *   the builders wrap them in a plain <g>.
 */
import { el, svg } from "../el";
import type { Store } from "../state";
import { tokenMs, tokenPx } from "./tokens";
import { emitCue } from "../audio/bus";

export interface PlateAnim {
  target: Element;
  /** The keyframe the target starts from; it ends at its drawn state. */
  from: Keyframe;
  /** Start and length as shares (0..1) of the plate's timeline. */
  at: number;
  len: number;
  /** "linear" for sweeps whose position must match the drawn days; default: the ease-out token. */
  easing?: "linear";
}

export interface PlateScene {
  svg: SVGSVGElement;
  anims: PlateAnim[];
}

export interface MethodPlateOptions {
  id: string;
  /** Short eyebrow above the plate, e.g. "How the Astrologer works". */
  eyebrow: string;
  /** One line that says the job in plain words. */
  caption: string;
  /** Accessible name of the replay button; it starts with the visible "Play again". */
  replayLabel: string;
  store: Store;
}

export interface MethodPlate {
  readonly root: HTMLElement;
  /** Replace the drawing. A plate already played shows a new scene in its final state. */
  setScene(scene: PlateScene): void;
  /** Show a plain message instead of a drawing (missing or untestable data). */
  setMessage(text: string): void;
  /** The line under the caption: names the real data the plate draws. */
  setNote(text: string | null): void;
  /** Extra content under the plate (a table view, a control). */
  setExtra(...nodes: Node[]): void;
  setControl(node: Node | null): void;
}

/** Linear path through points, rounded to 0.1 user units. */
export function polyline(points: readonly [number, number][]): string {
  let d = "";
  points.forEach(([x, y], i) => {
    d += `${i === 0 ? "M" : "L"}${x.toFixed(1)} ${y.toFixed(1)}`;
  });
  return d;
}

export const PLATE_W = 320;
export const PLATE_H = 200;

/** The root <svg> of a plate scene. */
export function plateSvg(label: string, h = PLATE_H): SVGSVGElement {
  return svg("svg", {
    class: "method-plate__svg",
    viewBox: `0 0 ${PLATE_W} ${h}`,
    role: "img",
    "aria-label": label,
    focusable: "false",
  });
}

function easing(): string {
  const v = getComputedStyle(document.documentElement).getPropertyValue("--ease-out").trim();
  return v || "ease-out";
}

export function createMethodPlate(opts: MethodPlateOptions): MethodPlate {
  const captionId = `${opts.id}-caption`;
  const frame = el("div", { class: "method-plate__frame" });
  const note = el("p", { class: "method-plate__note", hidden: true });
  const control = el("div", { class: "method-plate__control", hidden: true });
  const extra = el("div", { class: "method-plate__extra" });
  const replay = el(
    "button",
    { class: "method-plate__replay", type: "button", "aria-label": opts.replayLabel, disabled: true },
    el("span", { class: "method-plate__replay-icon", "aria-hidden": "true" }),
    "Play again",
  );
  const root = el(
    "figure",
    { class: "method-plate", id: opts.id, "aria-labelledby": captionId, "data-state": "empty" },
    el("p", { class: "method-plate__eyebrow" }, opts.eyebrow),
    control,
    frame,
    el(
      "div",
      { class: "method-plate__foot" },
      el("figcaption", { class: "method-plate__caption", id: captionId }, opts.caption),
      replay,
    ),
    note,
    extra,
  );

  let scene: PlateScene | null = null;
  let running: Animation[] = [];
  let seen = false;
  let played = false;
  const reduced = (): boolean => opts.store.get().motion === "reduced";

  const cancel = (): void => {
    for (const a of running) a.cancel();
    running = [];
  };

  const create = (): Animation[] => {
    if (!scene || typeof Element.prototype.animate !== "function") return [];
    const total = tokenMs("--d-plate");
    if (total <= 0) return [];
    const ease = easing();
    return scene.anims.map((a) =>
      a.target.animate([{ ...a.from, offset: 0 }], {
        duration: Math.max(1, a.len * total),
        delay: a.at * total,
        easing: a.easing ?? ease,
        fill: "backwards",
      }),
    );
  };

  const play = (): void => {
    cancel();
    if (!scene || reduced()) {
      if (scene) root.dataset["state"] = "final";
      return;
    }
    played = true;
    running = create();
    root.dataset["state"] = "playing";
    emitCue("shimmer");
    const mine = running;
    void Promise.all(mine.map((a) => a.finished))
      .then(() => {
        if (running === mine) root.dataset["state"] = "final";
      })
      .catch(() => {
        // cancelled: a newer play or the motion toggle took over
      });
  };

  replay.addEventListener("click", play);

  // Observe the drawing, not the whole plate: it must be fully on screen. On phones the sticky
  // Stage covers the top of the viewport above the Steps, so that band does not count.
  const coverTop = (): number => {
    const stage = root.closest(".act__body")?.querySelector<HTMLElement>(".stage");
    if (!stage || window.matchMedia("(min-width: 960px)").matches) return 0;
    return Math.round(stage.getBoundingClientRect().height + tokenPx("--header-h"));
  };
  let io: IntersectionObserver | null = null;
  const onSeen = (entries: IntersectionObserverEntry[]): void => {
    if (!entries.some((e) => e.isIntersecting)) return;
    seen = true;
    io?.disconnect();
    if (!played && scene && !reduced()) play();
  };
  // created once the plate is in the document (the act appends it right after this call)
  requestAnimationFrame(() => {
    if (!("IntersectionObserver" in window)) {
      seen = true;
      if (scene && !played && !reduced()) play();
      return;
    }
    io = new IntersectionObserver(onSeen, { threshold: 0.9, rootMargin: `-${coverTop()}px 0px 0px 0px` });
    io.observe(frame);
  });

  opts.store.subscribe((n, p) => {
    if (n.motion === p.motion) return;
    if (n.motion === "reduced") {
      cancel();
      if (scene) root.dataset["state"] = "final";
    }
    replay.hidden = n.motion === "reduced";
  });
  replay.hidden = reduced();

  return {
    root,
    setScene(next) {
      cancel();
      scene = next;
      frame.replaceChildren(next.svg);
      replay.disabled = false;
      if (reduced() || played) {
        // final state at once; the visitor can replay
        root.dataset["state"] = "final";
        return;
      }
      if (seen) {
        play();
        return;
      }
      // Not yet seen: hold the first frame (fill: backwards) until the plate scrolls into view.
      running = create();
      for (const a of running) a.pause();
      root.dataset["state"] = "waiting";
    },
    setMessage(text) {
      cancel();
      scene = null;
      replay.disabled = true;
      root.dataset["state"] = "empty";
      frame.replaceChildren(el("p", { class: "method-plate__message" }, text));
    },
    setNote(text) {
      note.textContent = text ?? "";
      note.hidden = !text;
    },
    setExtra(...nodes) {
      extra.replaceChildren(...nodes);
    },
    setControl(node) {
      control.replaceChildren(...(node ? [node] : []));
      control.hidden = !node;
    },
  };
}
