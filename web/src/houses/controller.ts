/**
 * The houses: DOM side. Builds the hub's hotspots and doors, routes the hash to the hub, a room
 * or the linear page, moves the room's chrome into the room's section, runs the camera zoom and
 * moves focus. Every browser service is injected (HousesDeps), so the whole flow is tested in
 * Node with the small fake DOM (tests/unit/houses-controller.test.ts).
 *
 * The rooms are the existing act sections, shown one at a time in normal document flow; nothing
 * inside an act is changed, re-rendered or computed here.
 */
import {
  ALL_SECTIONS,
  HOUSES,
  HUB_HASH,
  READ_HASH,
  houseById,
  formatVisited,
  parseHash,
  parseVisited,
  roomHash,
  sameView,
  viewForAnchor,
  visibility,
  zoomTransform,
  type Box,
  type Checked,
  type HotspotFile,
  type House,
  type HouseId,
  type View,
} from "./model";

/** The part of an element the controller uses (an HTMLElement, or the tests' fake element). */
export interface El {
  id: string;
  hidden: boolean;
  textContent: string | null;
  parentNode: unknown;
  setAttribute(k: string, v: string): void;
  getAttribute(k: string): string | null;
  removeAttribute(k: string): void;
  append(...nodes: (El | string)[]): void;
  prepend(...nodes: El[]): void;
  replaceChildren(...nodes: (El | string)[]): void;
  addEventListener(type: string, fn: () => void, opts?: { once?: boolean }): void;
  focus(opts?: { preventScroll?: boolean }): void;
  style?: { setProperty(k: string, v: string): void; removeProperty(k: string): void };
}

export interface HousesDeps {
  doc: { getElementById(id: string): El | null; createElement(tag: string): El };
  /** <html>: carries data-view and data-house for the stylesheet. */
  root: El;
  nav: { hash(): string; push(hash: string): void; replace(hash: string): void };
  env: {
    reduced(): boolean;
    zoomMs(): number;
    viewport(): { width: number; height: number };
    rectOf(el: El): Box;
    /** Whether the element is laid out (not display: none). */
    shown(el: El): boolean;
    wait(ms: number): Promise<void>;
    /** document.startViewTransition when the browser has it and motion is on. */
    transition: ((swap: () => void) => void) | null;
    scrollTop(): void;
    scrollTo(el: El): void;
  };
  visited: { read(): string | null; write(v: string): void };
  /** The room's dialogue layer (houses run 2); optional, so the chrome works without it. */
  dialogue?: { open(house: HouseId, opts?: { evidence?: boolean }): void; close(): void } | undefined;
}

export interface Houses {
  start(): void;
  onHash(): void;
  onKey(e: { key: string; defaultPrevented: boolean; target?: unknown }): void;
  setHotspots(res: Checked<HotspotFile>): void;
  view(): View;
  /** Resolves when the latest navigation (zoom included) has finished. */
  settled(): Promise<void>;
}

const FALLBACK_NOTE = "The night map could not be drawn here, so the houses are listed as doors. Nothing else is broken: every room is open.";

function cssProp(el: El, k: string, v: string | null): void {
  if (!el.style) return;
  if (v === null) el.style.removeProperty(k);
  else el.style.setProperty(k, v);
}

/** The shape of a door's view of the map on phones (width / height); houses.css draws it so. */
export const DOOR_VIEW_RATIO = 2;

/**
 * The part of the map a door shows on phones: a window of DOOR_VIEW_RATIO centred on the house,
 * its height 1.3 times the house's (the house whole, with a little night around it), kept inside
 * the image. Returned as CSS background-size (percent of the door's width) and background-position
 * (percent), so the browser only draws it.
 */
export function doorCrop(s: { x: number; y: number; w: number; h: number }, imageRatio: number): { size: number; x: number; y: number } {
  let hf = Math.min(1, (s.h / 100) * 1.3);
  let wf = (hf * DOOR_VIEW_RATIO) / imageRatio;
  if (wf > 1) {
    wf = 1;
    hf = imageRatio / DOOR_VIEW_RATIO;
  }
  const cx = (s.x + s.w / 2) / 100;
  const cy = (s.y + s.h / 2) / 100;
  const left = Math.min(Math.max(cx - wf / 2, 0), 1 - wf);
  const top = Math.min(Math.max(cy - hf / 2, 0), 1 - hf);
  const round = (v: number): number => Math.round(v * 10) / 10;
  return {
    size: round(100 / wf),
    x: wf < 1 ? round((left / (1 - wf)) * 100) : 50,
    y: hf < 1 ? round((top / (1 - hf)) * 100) : 50,
  };
}

export function createHouses(deps: HousesDeps): Houses {
  const { doc, root, nav, env } = deps;
  const byId = (id: string): El | null => doc.getElementById(id);
  const hub = byId("hub");
  const map = byId("hub-map");
  const image = byId("hub-image");
  const spots = byId("hub-spots");
  const doors = byId("hub-doors");
  const notice = byId("hub-notice");
  const room = byId("room");
  const roomTitle = byId("room-title");
  const roomNumeral = byId("room-numeral");
  const roomLine = byId("room-line");
  const roomBackdrop = byId("room-backdrop");
  const modeLink = byId("mode-link");
  // phones: the same link inside the contents menu (the header row has no room for it)
  const modeLinkMenu = byId("mode-link-menu");

  let current: View | null = null;
  let hotspots: HotspotFile | null = null;
  let token = 0;
  let pending: Promise<void> = Promise.resolve();
  const visited = parseVisited(deps.visited.read());
  const spotEls = new Map<HouseId, El>();
  const doorEls = new Map<HouseId, El>();

  const make = (tag: string, cls: string, text?: string): El => {
    const e = doc.createElement(tag);
    e.setAttribute("class", cls);
    if (text !== undefined) e.append(text);
    return e;
  };

  /** One house's link: numeral, name, the one line, the candle once visited. */
  function houseLink(h: House, label: string, cls: string): El {
    const a = make("a", cls);
    a.setAttribute("href", roomHash(h.id));
    a.setAttribute("data-house", h.id);
    if (cls === "hub__door") {
      // phones: the house's own part of the night map, drawn above its door (set by setHotspots)
      const view = make("span", "hub__door-view");
      view.setAttribute("aria-hidden", "true");
      a.append(view);
    }
    if (h.numeral) {
      const n = make("span", `${cls}-numeral`, h.numeral);
      n.setAttribute("aria-hidden", "true");
      a.append(n);
    }
    const name = make("span", `${cls}-name`, label);
    const line = make("span", `${cls}-line`, h.line);
    if (cls === "hub__spot") {
      // the map: the name sits below the house, so the building stays visible
      const tag = make("span", "hub__spot-label");
      tag.append(name, line);
      a.append(tag);
    } else a.append(name, line);
    const candle = make("span", `${cls}-candle`);
    candle.setAttribute("aria-hidden", "true");
    a.append(candle, make("span", "visually-hidden", ", visited"));
    return a;
  }

  function markVisited(): void {
    for (const els of [spotEls, doorEls]) {
      for (const [id, a] of els) {
        const v = visited.has(id);
        if (v) a.setAttribute("data-visited", "true");
        else a.removeAttribute("data-visited");
        // the hidden ", visited" text is the link's last child; it is spoken only when lit
        const kids = (a as unknown as { children?: El[] }).children;
        const last = kids?.[kids.length - 1];
        if (last) last.hidden = !v;
      }
    }
  }

  function buildDoors(): void {
    if (!doors) return;
    doors.replaceChildren();
    doorEls.clear();
    for (const h of HOUSES) {
      const li = doc.createElement("li");
      const a = houseLink(h, h.name, "hub__door");
      doorEls.set(h.id, a);
      li.append(a);
      doors.append(li);
    }
  }

  function buildSpots(file: HotspotFile): void {
    if (!spots) return;
    spots.replaceChildren();
    spotEls.clear();
    for (const s of file.hotspots) {
      const h = houseById(s.id);
      if (!h) continue;
      const li = doc.createElement("li");
      const a = houseLink(h, s.label, "hub__spot");
      cssProp(a, "left", `${s.x}%`);
      cssProp(a, "top", `${s.y}%`);
      cssProp(a, "width", `${s.w}%`);
      cssProp(a, "height", `${s.h}%`);
      spotEls.set(h.id, a);
      li.append(a);
      spots.append(li);
    }
  }

  function setHotspots(res: Checked<HotspotFile>): void {
    if (!hub) return;
    if (res.ok) {
      hotspots = res.value;
      buildSpots(res.value);
      hub.setAttribute("data-map", "ok");
      if (map) cssProp(map, "--hub-ratio", String(Math.round(res.value.ratio * 10000) / 10000));
      cssProp(hub, "--hub-src", `url("${res.value.image}")`);
      for (const s of res.value.hotspots) {
        const door = doorEls.get(s.id);
        if (!door) continue;
        const c = doorCrop(s, res.value.ratio);
        cssProp(door, "--door-size", `${c.size}%`);
        cssProp(door, "--door-pos", `${c.x}% ${c.y}%`);
      }
      if (image) {
        image.addEventListener("error", () => fallBack(["the map image could not be loaded"]), { once: true });
        image.setAttribute("src", res.value.image);
      }
      if (notice) notice.hidden = true;
    } else fallBack(res.problems);
    markVisited();
  }

  function fallBack(problems: string[]): void {
    hotspots = null;
    spots?.replaceChildren();
    spotEls.clear();
    hub?.setAttribute("data-map", "doors");
    if (notice) {
      notice.textContent = FALLBACK_NOTE;
      notice.hidden = false;
    }
    console.debug(`[astral] houses: ${problems.join("; ")}`);
  }

  // ------------------------------------------------------------ views

  function apply(view: View): void {
    const vis = visibility(view);
    for (const id of ALL_SECTIONS) {
      const s = byId(id);
      if (s) s.hidden = !vis.sections[id];
    }
    for (const [id, on] of Object.entries(vis.inner)) {
      const e = byId(id);
      if (e) e.hidden = !on;
    }
    if (hub) hub.hidden = view.kind !== "hub";
    root.setAttribute("data-houses", view.kind);
    if (view.kind === "room") root.setAttribute("data-house", view.house);
    else root.removeAttribute("data-house");
    if (modeLink) {
      const read = view.kind === "read";
      for (const link of [modeLink, modeLinkMenu]) {
        if (!link) continue;
        link.setAttribute("href", read ? HUB_HASH : READ_HASH);
        link.textContent = read ? "Enter the houses" : "Read as one page";
      }
    }
    if (room) {
      room.hidden = view.kind !== "room";
      if (view.kind === "room") fillRoom(houseById(view.house) as House);
    }
  }

  function fillRoom(h: House): void {
    if (!room) return;
    const section = byId(h.id === "belief" ? "belief" : h.section);
    // The chrome becomes the first child of the room's section, so the act's own sticky Stages,
    // Steps and observers see the same section they always had, and the narrator's line at a
    // third of the viewport falls inside the room's section from the start.
    if (section && room.parentNode !== section) section.prepend(room);
    if (roomTitle) roomTitle.textContent = hotspots?.hotspots.find((s) => s.id === h.id)?.label ?? h.name;
    if (roomNumeral) {
      roomNumeral.textContent = h.numeral ? `House ${h.numeral}` : "A house apart";
    }
    if (roomLine) roomLine.textContent = h.line;
    if (roomBackdrop) cssProp(roomBackdrop, "background-image", `url("houses/${h.id}.jpg")`);
    room.setAttribute("data-house", h.id);
  }

  function focusHouse(id: HouseId): void {
    const spot = spotEls.get(id);
    const target = spot && env.shown(spot) ? spot : doorEls.get(id);
    target?.focus({ preventScroll: true });
  }

  async function go(view: View, anchor: string | null): Promise<void> {
    const prev = current;
    if (prev && sameView(prev, view) && !anchor) return;
    const my = ++token;
    current = view;
    const swap = (): void => {
      apply(view);
      if (map) cssProp(map, "transform", null);
      map?.removeAttribute("data-zooming");
      if (view.kind === "room") {
        visited.add(view.house);
        deps.visited.write(formatVisited(visited));
        markVisited();
      }
      const target = anchor ? byId(anchor) : null;
      const isTop = anchor === null || ALL_SECTIONS.includes(anchor as never) || anchor === "belief";
      // an in-page link into a room leads to its evidence, past the beats
      if (view.kind === "room") deps.dialogue?.open(view.house, { evidence: !!target && !isTop });
      else deps.dialogue?.close();
      if (target && !isTop) env.scrollTo(target);
      else env.scrollTop();
      if (view.kind === "room") roomTitle?.focus({ preventScroll: true });
      else if (view.kind === "hub" && prev?.kind === "room") focusHouse(prev.house);
    };

    // The first view of a visit, the linear page and the way out are plain swaps.
    const fromHub = prev?.kind === "hub" && view.kind === "room";
    if (!fromHub || env.reduced()) {
      if (prev) fade();
      swap();
      return;
    }
    const spot = hotspots?.hotspots.find((s) => s.id === view.house);
    const t = spot && map && env.shown(map) ? zoomTransform(spot, env.rectOf(map), env.viewport(), false) : null;
    if (t && map) {
      map.setAttribute("data-zooming", "true");
      cssProp(map, "transform", t);
      await env.wait(env.zoomMs());
      if (my !== token) return; // a newer navigation took over
    }
    if (env.transition) env.transition(swap);
    else {
      fade();
      swap();
    }
  }

  /** The plain fade (reduced motion, or no view transitions): a class the stylesheet animates. */
  function fade(): void {
    root.setAttribute("data-fade", String(token % 2));
  }

  function containerOf(id: string): string | null | undefined {
    const el = byId(id);
    if (!el) return undefined;
    const managed = new Set<string>(["belief", ...ALL_SECTIONS]);
    let n: unknown = el;
    while (n && typeof n === "object") {
      const e = n as El;
      if (typeof e.id === "string" && managed.has(e.id)) return e.id;
      n = e.parentNode;
    }
    return null;
  }

  function hashFor(v: View): string {
    return v.kind === "read" ? READ_HASH : v.kind === "room" ? roomHash(v.house) : HUB_HASH;
  }

  function onHash(): void {
    const parsed = parseHash(nav.hash());
    if ("route" in parsed) {
      pending = go(parsed.route, null);
      return;
    }
    // A plain in-page link: in the linear page the browser scrolls to it as always.
    if (current?.kind === "read") return;
    const v = viewForAnchor(containerOf(parsed.anchor));
    if (!v) return;
    nav.replace(hashFor(v));
    pending = go(v, parsed.anchor);
  }

  function onKey(e: { key: string; defaultPrevented: boolean; target?: unknown }): void {
    if (e.key !== "Escape" || e.defaultPrevented || current?.kind !== "room") return;
    const tag = (e.target as { tagName?: string } | undefined)?.tagName ?? "";
    if (/^(INPUT|SELECT|TEXTAREA)$/i.test(tag)) return;
    nav.push(HUB_HASH);
  }

  return {
    start() {
      buildDoors();
      markVisited();
      onHash();
    },
    onHash,
    onKey,
    setHotspots,
    view: () => current ?? { kind: "hub" },
    settled: () => pending,
  };
}
