import { beforeEach, describe, expect, it } from "vitest";
import hotspotsFile from "../../public/houses/hotspots.json";
import { createHouses, type El, type Houses } from "../../src/houses/controller";
import { HOUSE_IDS, HOUSES, checkHotspots } from "../../src/houses/model";
import { FakeDocument, FakeElement } from "./fake-dom";

/** A page shaped like index.html: the room chrome, the opening with the hub, every act section. */
function page(doc: FakeDocument): void {
  const add = (parent: FakeElement, tag: string, id?: string): FakeElement => {
    const e = doc.createElement(tag);
    if (id) e.setAttribute("id", id);
    parent.append(e);
    return e;
  };
  const header = add(doc.body, "header");
  add(header, "a", "mode-link");
  add(header, "a", "mode-link-menu");
  const main = add(doc.body, "main", "main");
  const room = add(main, "div", "room");
  room.hidden = true;
  for (const id of ["room-backdrop", "room-numeral", "room-title", "room-line", "room-out", "room-dialogue"]) add(room, "p", id);
  doc.getElementById("room-out")?.setAttribute("href", "#/");
  const opening = add(main, "section", "opening");
  const hub = add(opening, "nav", "hub");
  hub.hidden = true;
  const map = add(hub, "div", "hub-map");
  add(map, "img", "hub-image");
  add(map, "ol", "hub-spots");
  add(hub, "p", "hub-notice").hidden = true;
  add(hub, "ol", "hub-doors");
  add(opening, "aside", "disclaimer");
  for (const id of ["summoning", "astrologer", "machine", "chance"]) add(add(main, "section", id), "h2", `${id}-title`);
  const autopsy = add(main, "section", "autopsy");
  add(add(autopsy, "header", "autopsy-head"), "h2", "autopsy-title");
  add(add(autopsy, "div", "autopsy-body"), "h3", "cert-machine-title");
  add(add(autopsy, "section", "belief"), "h3", "belief-title");
  add(add(main, "section", "vigil"), "input", "vigil-input");
  add(add(main, "section", "closing"), "h2", "closing-title");
}

interface Rig {
  dialogueCalls: string[];
  doc: FakeDocument;
  houses: Houses;
  root: FakeElement;
  hash: () => string;
  /** What a browser does when a link is followed (Enter on a focused link, or a click). */
  follow: (link: FakeElement) => Promise<void>;
  press: (key: string, init?: { defaultPrevented?: boolean; target?: unknown }) => Promise<void>;
  waits: number[];
  transforms: string[];
  scrolls: string[];
  stored: { v: string | null };
  el: (id: string) => FakeElement;
}

function rig(opts: { reduced?: boolean; hash?: string; stored?: string | null; transition?: boolean } = {}): Rig {
  const doc = new FakeDocument();
  page(doc);
  const root = doc.createElement("html");
  let hash = opts.hash ?? "";
  const waits: number[] = [];
  const transforms: string[] = [];
  const scrolls: string[] = [];
  const stored = { v: opts.stored ?? null };
  const dialogueCalls: string[] = [];
  const el = (id: string): FakeElement => {
    const e = doc.getElementById(id);
    if (!e) throw new Error(`no #${id}`);
    return e;
  };
  // Record every transform set on the map, so the reduced-motion path can prove it set none.
  const map = el("hub-map");
  const setProperty = map.style.setProperty;
  map.style.setProperty = (k: string, v: string): void => {
    if (k === "transform") transforms.push(v);
    setProperty(k, v);
  };
  const shown = (e: El): boolean => {
    for (let n: FakeElement | null = e as unknown as FakeElement; n; n = n.parentNode) if (n.hidden) return false;
    return true;
  };
  let houses: Houses | null = null;
  const nav = {
    hash: () => hash,
    push: (h: string) => {
      hash = h;
      houses?.onHash();
    },
    replace: (h: string) => {
      hash = h;
    },
  };
  houses = createHouses({
    doc: doc as unknown as { getElementById(id: string): El | null; createElement(tag: string): El },
    root: root as unknown as El,
    nav,
    env: {
      reduced: () => opts.reduced ?? false,
      zoomMs: () => 900,
      viewport: () => ({ width: 1440, height: 900 }),
      rectOf: () => ({ left: -10, top: 56, width: 1600, height: 900 }),
      shown,
      wait: async (ms) => {
        waits.push(ms);
      },
      transition: opts.transition ? (swap) => swap() : null,
      scrollTop: () => void scrolls.push("top"),
      scrollTo: (e) => void scrolls.push(e.id),
    },
    visited: { read: () => stored.v, write: (v) => void (stored.v = v) },
    dialogue: {
      open: (house, o) => void dialogueCalls.push(`open:${house}:${o?.evidence ? "evidence" : "beats"}`),
      close: () => void dialogueCalls.push("close"),
    },
  });
  const h = houses;
  return {
    dialogueCalls,
    doc,
    houses: h,
    root,
    hash: () => hash,
    follow: async (link) => {
      nav.push(link.getAttribute("href") ?? "");
      await h.settled();
    },
    press: async (key, init = {}) => {
      h.onKey({ key, defaultPrevented: init.defaultPrevented ?? false, target: init.target });
      await h.settled();
    },
    waits,
    transforms,
    scrolls,
    stored,
    el,
  };
}

const sectionsShown = (r: Rig): string[] =>
  ["opening", "summoning", "astrologer", "machine", "chance", "autopsy", "vigil", "closing"].filter((id) => !r.el(id).hidden);
const spots = (r: Rig): FakeElement[] => r.el("hub-spots").byClass("hub__spot");
const doors = (r: Rig): FakeElement[] => r.el("hub-doors").byClass("hub__door");
const spot = (r: Rig, id: string): FakeElement => spots(r).find((s) => s.getAttribute("data-house") === id) as FakeElement;

let r: Rig;
beforeEach(() => {
  r = rig();
  r.houses.start();
  r.houses.setHotspots(checkHotspots(hotspotsFile));
});

describe("houses: the hub", () => {
  it("opens on the hub: the opening (title and disclaimer) and the map, every act hidden", () => {
    expect(r.root.getAttribute("data-houses")).toBe("hub");
    expect(sectionsShown(r)).toEqual(["opening"]);
    expect(r.el("hub").hidden).toBe(false);
    expect(r.el("room").hidden).toBe(true);
    expect(r.el("mode-link").getAttribute("href")).toBe("#/read");
  });

  it("draws one link per house, in the suggested order, placed in percent of the image", () => {
    const s = spots(r);
    expect(s.map((a) => a.getAttribute("data-house"))).toEqual([...HOUSE_IDS]);
    for (const a of s) {
      expect(a.tagName).toBe("a");
      expect(a.getAttribute("href")).toBe(`#/${a.getAttribute("data-house")}`);
      expect(a.getAttribute("tabindex")).toBeNull();
      for (const k of ["left", "top", "width", "height"]) expect(a.styles.get(k)).toMatch(/^\d+(\.\d+)?%$/);
    }
    const first = s[0] as FakeElement;
    expect(first.styles.get("left")).toBe("4.4%");
    expect(r.el("hub-map").styles.get("--hub-ratio")).toBe("1.7917");
    expect(first.textContent).toContain("The Observatory");
    expect(first.textContent).toContain(HOUSES[0]?.line ?? "?");
    expect(s.map((a) => a.byClass("hub__spot-numeral")[0]?.textContent ?? "")).toEqual(["I", "II", "III", "IV", "V", "", "VI"]);
    expect(r.el("hub-image").getAttribute("src")).toBe("houses/map.jpg");
    expect(r.el("hub").getAttribute("data-map")).toBe("ok");
  });

  it("falls back to labelled doors with a calm notice when the file is invalid or missing", () => {
    const bad = rig();
    bad.houses.start();
    bad.houses.setHotspots(checkHotspots({ image: "map.jpg", hotspots: [] }));
    expect(bad.el("hub").getAttribute("data-map")).toBe("doors");
    expect(spots(bad)).toHaveLength(0);
    expect(doors(bad).map((d) => d.getAttribute("href"))).toEqual(HOUSE_IDS.map((id) => `#/${id}`));
    expect(doors(bad)[0]?.textContent).toContain("The Observatory");
    expect(bad.el("hub-notice").hidden).toBe(false);
    expect(bad.el("hub-notice").textContent).toContain("Nothing else is broken");
  });

  it("falls back to doors when the map image fails to load", () => {
    r.el("hub-image").dispatchEvent({ type: "error", defaultPrevented: false, preventDefault() {} });
    expect(r.el("hub").getAttribute("data-map")).toBe("doors");
    expect(r.el("hub-notice").hidden).toBe(false);
  });
});

describe("houses: routing in and out", () => {
  it("enters a room: only its section shows, with the room chrome at its top", async () => {
    await r.follow(spot(r, "astrologer"));
    expect(r.root.getAttribute("data-houses")).toBe("room");
    expect(r.root.getAttribute("data-house")).toBe("astrologer");
    expect(sectionsShown(r)).toEqual(["astrologer"]);
    expect(r.el("room").hidden).toBe(false);
    expect(r.el("room").parentNode).toBe(r.el("astrologer"));
    expect(r.el("astrologer").children[0]).toBe(r.el("room"));
    expect(r.el("room-title").textContent).toBe("House of the Astrologer");
    expect(r.el("room-backdrop").styles.get("background-image")).toBe('url("houses/astrologer.jpg")');
    expect(r.scrolls.at(-1)).toBe("top");
  });

  it("routes every house to its own section, the theatre with the methods and without the belief room", async () => {
    const want: Record<string, string[]> = {
      observatory: ["summoning"], astrologer: ["astrologer"], machine: ["machine"], chance: ["chance"],
      theatre: ["autopsy", "closing"], belief: ["autopsy"], vigil: ["vigil"],
    };
    for (const id of HOUSE_IDS) {
      await r.follow(spot(r, id));
      expect(sectionsShown(r), id).toEqual(want[id]);
      await r.follow(r.el("room-out"));
      expect(sectionsShown(r)).toEqual(["opening"]);
    }
    await r.follow(spot(r, "theatre"));
    expect(r.el("belief").hidden).toBe(true);
    expect(r.el("autopsy-body").hidden).toBe(false);
    await r.follow(r.el("room-out"));
    await r.follow(spot(r, "belief"));
    expect([r.el("belief").hidden, r.el("autopsy-head").hidden, r.el("autopsy-body").hidden]).toEqual([false, true, true]);
    expect(r.el("room").parentNode).toBe(r.el("belief"));
  });

  it("sends unknown routes and unknown anchors to the hub", async () => {
    await r.follow(spot(r, "machine"));
    const back = r.doc.createElement("a");
    back.setAttribute("href", "#/crypt");
    await r.follow(back);
    expect(r.root.getAttribute("data-houses")).toBe("hub");
    await r.follow(spot(r, "machine"));
    back.setAttribute("href", "#no-such-id");
    await r.follow(back);
    expect(r.root.getAttribute("data-houses")).toBe("hub");
  });

  it("opens a linked room directly (rooms are linkable) without a zoom", async () => {
    const d = rig({ hash: "#/vigil" });
    d.houses.start();
    await d.houses.settled();
    expect(sectionsShown(d)).toEqual(["vigil"]);
    expect(d.transforms).toEqual([]);
    expect(d.doc.activeElement?.id).toBe("room-title");
  });

  it("turns the page's own anchors into rooms and scrolls to the anchor", async () => {
    const link = r.doc.createElement("a");
    link.setAttribute("href", "#chance");
    await r.follow(link);
    expect(r.hash()).toBe("#/chance");
    expect(sectionsShown(r)).toEqual(["chance"]);
    expect(r.scrolls.at(-1)).toBe("top");
    link.setAttribute("href", "#cert-machine-title");
    await r.follow(link);
    expect(r.hash()).toBe("#/theatre");
    expect(r.scrolls.at(-1)).toBe("cert-machine-title");
    link.setAttribute("href", "#belief");
    await r.follow(link);
    expect(r.hash()).toBe("#/belief");
    link.setAttribute("href", "#disclaimer");
    await r.follow(link);
    expect(r.hash()).toBe("#/");
    expect(r.root.getAttribute("data-houses")).toBe("hub");
    expect(r.scrolls.at(-1)).toBe("disclaimer");
    link.setAttribute("href", "#main");
    await r.follow(link);
    expect(r.hash()).toBe("#main");
    expect(r.root.getAttribute("data-houses")).toBe("hub");
  });
});

describe("houses: the linear page (#/read)", () => {
  it("shows every section as today, with the hub and the room chrome hidden", async () => {
    await r.follow(r.el("mode-link"));
    expect(r.root.getAttribute("data-houses")).toBe("read");
    expect(sectionsShown(r)).toEqual(["opening", "summoning", "astrologer", "machine", "chance", "autopsy", "vigil", "closing"]);
    for (const id of ["belief", "autopsy-head", "autopsy-body"]) expect(r.el(id).hidden, id).toBe(false);
    expect(r.el("hub").hidden).toBe(true);
    expect(r.el("room").hidden).toBe(true);
    expect(r.el("mode-link").getAttribute("href")).toBe("#/");
    expect(r.el("mode-link").textContent).toBe("Enter the houses");
    // phones: the same link in the contents menu
    expect(r.el("mode-link-menu").getAttribute("href")).toBe("#/");
    expect(r.el("mode-link-menu").textContent).toBe("Enter the houses");
  });

  it("leaves the page's own anchors to the browser and stays linear", async () => {
    await r.follow(r.el("mode-link"));
    const link = r.doc.createElement("a");
    link.setAttribute("href", "#chance");
    await r.follow(link);
    expect(r.hash()).toBe("#chance");
    expect(r.root.getAttribute("data-houses")).toBe("read");
    await r.press("Escape");
    expect(r.root.getAttribute("data-houses")).toBe("read");
    await r.follow(r.el("mode-link"));
    expect(r.root.getAttribute("data-houses")).toBe("hub");
  });
});

describe("houses: keyboard only", () => {
  it("Tab reaches every house as a link, Enter enters with focus on the room heading, Escape returns focus to the house", async () => {
    // Tab order is document order; every hotspot is a plain link with no negative tabindex.
    const order = spots(r).map((a) => a.getAttribute("data-house"));
    expect(order).toEqual([...HOUSE_IDS]);
    for (const id of HOUSE_IDS) {
      const a = spot(r, id);
      a.focus();
      expect(r.doc.activeElement).toBe(a);
      await r.follow(a); // Enter on a focused link follows it
      expect(r.root.getAttribute("data-house"), id).toBe(id);
      expect(r.doc.activeElement?.id).toBe("room-title");
      await r.press("Escape");
      expect(r.hash()).toBe("#/");
      expect(r.root.getAttribute("data-houses")).toBe("hub");
      expect(r.doc.activeElement, id).toBe(a);
    }
  });

  it("the out button does the same as Escape", async () => {
    await r.follow(spot(r, "chance"));
    await r.follow(r.el("room-out"));
    expect(r.doc.activeElement).toBe(spot(r, "chance"));
  });

  it("leaves Escape to an open panel (event already handled) and to form fields", async () => {
    await r.follow(spot(r, "vigil"));
    await r.press("Escape", { defaultPrevented: true });
    expect(r.root.getAttribute("data-houses")).toBe("room");
    await r.press("Escape", { target: r.el("vigil-input") });
    expect(r.root.getAttribute("data-houses")).toBe("room");
  });

  it("returns focus to the door when the map is not drawn", async () => {
    const d = rig();
    d.houses.start();
    d.houses.setHotspots({ ok: false, problems: ["test"] });
    const door = doors(d)[2] as FakeElement;
    door.focus();
    await d.follow(door);
    expect(d.doc.activeElement?.id).toBe("room-title");
    await d.press("Escape");
    expect(d.doc.activeElement).toBe(door);
  });
});

describe("houses: motion", () => {
  it("zooms into the hotspot for --d-zoom, then swaps and clears the transform", async () => {
    await r.follow(spot(r, "machine"));
    expect(r.transforms).toHaveLength(1);
    expect(r.transforms[0]).toMatch(/^translate\(.+px, .+px\) scale\([\d.]+\)$/);
    expect(r.waits).toEqual([900]);
    expect(r.el("hub-map").styles.has("transform")).toBe(false);
    expect(r.el("hub-map").hasAttribute("data-zooming")).toBe(false);
  });

  it("uses the view transition for the swap when there is one", async () => {
    const d = rig({ transition: true });
    d.houses.start();
    d.houses.setHotspots(checkHotspots(hotspotsFile));
    await d.follow(spot(d, "chance"));
    expect(sectionsShown(d)).toEqual(["chance"]);
    expect(d.root.hasAttribute("data-fade")).toBe(false);
  });

  it("in reduced motion sets no transform and waits for nothing: a plain fade", async () => {
    const d = rig({ reduced: true, transition: true });
    d.houses.start();
    d.houses.setHotspots(checkHotspots(hotspotsFile));
    for (const id of HOUSE_IDS) {
      await d.follow(spot(d, id));
      expect(d.root.getAttribute("data-house")).toBe(id);
      expect(d.root.hasAttribute("data-fade")).toBe(true);
      await d.press("Escape");
    }
    expect(d.transforms).toEqual([]);
    expect(d.waits).toEqual([]);
  });
});

describe("houses: candles", () => {
  it("lights a candle on each house entered and remembers it", async () => {
    expect(spot(r, "astrologer").hasAttribute("data-visited")).toBe(false);
    await r.follow(spot(r, "astrologer"));
    await r.press("Escape");
    expect(r.stored.v).toBe("astrologer");
    expect(spot(r, "astrologer").getAttribute("data-visited")).toBe("true");
    expect(spot(r, "machine").hasAttribute("data-visited")).toBe(false);
    const again = rig({ stored: "astrologer,nonsense" });
    again.houses.start();
    again.houses.setHotspots(checkHotspots(hotspotsFile));
    expect(spot(again, "astrologer").getAttribute("data-visited")).toBe("true");
    expect(doors(again)[1]?.getAttribute("data-visited")).toBe("true");
  });

  it("works without storage", async () => {
    const d = rig();
    d.houses.start();
    expect(() => d.houses.setHotspots(checkHotspots(hotspotsFile))).not.toThrow();
  });
});

describe("houses: the dialogue layer", () => {
  it("opens a room's beats on entering, goes to the evidence for an in-page link, and closes outside rooms", async () => {
    r.dialogueCalls.length = 0;
    await r.follow(spot(r, "machine"));
    expect(r.dialogueCalls).toEqual(["open:machine:beats"]);
    await r.press("Escape");
    expect(r.dialogueCalls.at(-1)).toBe("close");
    r.dialogueCalls.length = 0;
    await r.follow({ getAttribute: () => "#cert-machine-title" } as unknown as FakeElement);
    expect(r.dialogueCalls).toEqual(["open:theatre:evidence"]);
  });
});
