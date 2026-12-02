import { describe, expect, it } from "vitest";
import html from "../../index.html?raw";
import hotspotsFile from "../../public/houses/hotspots.json";
import {
  ALL_SECTIONS,
  HOUSE_IDS,
  HOUSES,
  checkHotspots,
  formatVisited,
  parseHash,
  parseVisited,
  viewForAnchor,
  visibility,
  zoomTransform,
} from "../../src/houses/model";

const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v)) as T;
const good = (): { image: string; hotspots: Record<string, unknown>[] } & Record<string, unknown> => clone(hotspotsFile);

describe("houses: the hotspot file's guard", () => {
  it("accepts the committed houses/hotspots.json and orders the hotspots as the houses", () => {
    const res = checkHotspots(hotspotsFile);
    expect(res.ok ? [] : res.problems).toEqual([]);
    if (res.ok) expect(res.value.hotspots.map((h) => h.id)).toEqual([...HOUSE_IDS]);
  });

  it("orders hotspots by house whatever the file's order", () => {
    const f = good();
    f.hotspots.reverse();
    const res = checkHotspots(f);
    expect(res.ok && res.value.hotspots.map((h) => h.id)).toEqual([...HOUSE_IDS]);
  });

  const bad: [string, (f: ReturnType<typeof good>) => unknown][] = [
    ["not an object", () => [1, 2]],
    ["no hotspots list", (f) => ({ ...f, hotspots: "x" })],
    ["a missing house", (f) => ({ ...f, hotspots: f.hotspots.slice(1) })],
    ["a duplicated house", (f) => ({ ...f, hotspots: [...f.hotspots.slice(1), { ...f.hotspots[1] }] })],
    ["an unknown house", (f) => ({ ...f, hotspots: [...f.hotspots, { id: "crypt", label: "Crypt", x: 1, y: 1, w: 1, h: 1 }] })],
    ["a number above 100", (f) => (f.hotspots[0] && (f.hotspots[0]["x"] = 101), f)],
    ["a negative number", (f) => (f.hotspots[0] && (f.hotspots[0]["y"] = -1), f)],
    ["a number given as text", (f) => (f.hotspots[0] && (f.hotspots[0]["w"] = "17"), f)],
    ["a NaN-like value", (f) => (f.hotspots[0] && (f.hotspots[0]["h"] = null), f)],
    ["an empty rectangle", (f) => (f.hotspots[0] && (f.hotspots[0]["w"] = 0), f)],
    ["a rectangle running off the right edge", (f) => (f.hotspots[0] && ((f.hotspots[0]["x"] = 90), (f.hotspots[0]["w"] = 11)), f)],
    ["a rectangle running off the bottom edge", (f) => (f.hotspots[0] && ((f.hotspots[0]["y"] = 80), (f.hotspots[0]["h"] = 21)), f)],
    ["an empty label", (f) => (f.hotspots[0] && (f.hotspots[0]["label"] = " "), f)],
    ["an image with a path", (f) => ({ ...f, image: "../map.jpg" })],
    ["an absolute image URL", (f) => ({ ...f, image: "//example.org/map.jpg" })],
    ["a placeholder flag that is not a boolean", (f) => ({ ...f, placeholder: "yes" })],
  ];
  for (const [what, mutate] of bad) {
    it(`rejects ${what}`, () => {
      const res = checkHotspots(mutate(good()));
      expect(res.ok).toBe(false);
      if (!res.ok) expect(res.problems.length).toBeGreaterThan(0);
    });
  }

  it("accepts a rectangle that touches the edges exactly", () => {
    const f = good();
    Object.assign(f.hotspots[0] ?? {}, { x: 0, y: 0, w: 100, h: 100 });
    expect(checkHotspots(f).ok).toBe(true);
  });

  it("keeps the image URL relative and under houses/, and reads the image's shape", () => {
    const res = checkHotspots(hotspotsFile);
    expect(res.ok && res.value.image).toBe("houses/map.jpg");
    expect(res.ok && res.value.ratio).toBeCloseTo(1376 / 768, 6);
    const bare = checkHotspots({ ...good(), image: "map.jpg", image_size: undefined });
    expect(bare.ok && [bare.value.image, bare.value.ratio]).toEqual(["houses/map.jpg", 16 / 9]);
  });

  for (const [what, patch] of [
    ["another schema", { schema: "something-else" }],
    ["another schema version", { schema_version: 2 }],
    ["an image size of zero", { image_size: { width: 0, height: 768 } }],
    ["an image size given as text", { image_size: { width: "1376", height: 768 } }],
    ["other units", { units: "pixels" }],
    ["an image outside houses/", { image: "data/map.jpg" }],
  ] as const) {
    it(`rejects ${what}`, () => expect(checkHotspots({ ...good(), ...patch }).ok).toBe(false));
  }
});

describe("houses: hash routing", () => {
  it("reads the hub, the linear page and every room", () => {
    expect(parseHash("")).toEqual({ route: { kind: "hub" } });
    expect(parseHash("#")).toEqual({ route: { kind: "hub" } });
    expect(parseHash("#/")).toEqual({ route: { kind: "hub" } });
    expect(parseHash("#/read")).toEqual({ route: { kind: "read" } });
    for (const id of HOUSE_IDS) expect(parseHash(`#/${id}`)).toEqual({ route: { kind: "room", house: id } });
    expect(parseHash("#/astrologer/")).toEqual({ route: { kind: "room", house: "astrologer" } });
  });

  it("sends unknown routes to the hub", () => {
    for (const h of ["#/nowhere", "#/Astrologer", "#/read/more", "#//", "#/summoning"]) expect(parseHash(h), h).toEqual({ route: { kind: "hub" } });
  });

  it("treats plain hashes as the page's own anchors", () => {
    expect(parseHash("#chance")).toEqual({ anchor: "chance" });
    expect(parseHash("#%E0%A4%A")).toEqual({ anchor: "%E0%A4%A" });
  });

  it("maps an anchor's section to its house", () => {
    expect(viewForAnchor("summoning")).toEqual({ kind: "room", house: "observatory" });
    expect(viewForAnchor("astrologer")).toEqual({ kind: "room", house: "astrologer" });
    expect(viewForAnchor("autopsy")).toEqual({ kind: "room", house: "theatre" });
    expect(viewForAnchor("belief")).toEqual({ kind: "room", house: "belief" });
    expect(viewForAnchor("closing")).toEqual({ kind: "room", house: "theatre" });
    expect(viewForAnchor("opening")).toEqual({ kind: "hub" });
    expect(viewForAnchor(undefined)).toEqual({ kind: "hub" });
    expect(viewForAnchor(null)).toBeNull();
  });

  it("shows one room's section only, the hub's opening only, or everything in the linear page", () => {
    const read = visibility({ kind: "read" });
    for (const s of ALL_SECTIONS) expect(read.sections[s], s).toBe(true);
    expect(Object.values(read.inner).every(Boolean)).toBe(true);
    const hub = visibility({ kind: "hub" });
    expect(Object.entries(hub.sections).filter(([, v]) => v).map(([k]) => k)).toEqual(["opening"]);
    for (const h of HOUSES) {
      const v = visibility({ kind: "room", house: h.id });
      const shown = Object.entries(v.sections).filter(([, on]) => on).map(([k]) => k);
      expect(shown, h.id).toEqual([h.section, ...h.extra]);
      expect(shown).not.toContain("opening");
    }
    expect(visibility({ kind: "room", house: "theatre" }).inner["belief"]).toBe(false);
    const belief = visibility({ kind: "room", house: "belief" }).inner;
    expect([belief["belief"], belief["autopsy-head"], belief["autopsy-body"]]).toEqual([true, false, false]);
  });
});

describe("houses: the camera", () => {
  const box = { left: -100, top: 56, width: 1600, height: 900 };
  const vp = { width: 1440, height: 900 };
  const spot = { x: 29, y: 18, w: 16, h: 24 };

  it("does not zoom in reduced motion", () => {
    expect(zoomTransform(spot, box, vp, true)).toBeNull();
  });

  it("brings the hotspot's centre to the viewport's centre", () => {
    const t = zoomTransform(spot, box, vp, false) ?? "";
    const m = t.match(/^translate\((-?[\d.]+)px, (-?[\d.]+)px\) scale\(([\d.]+)\)$/);
    expect(m).not.toBeNull();
    const [tx, ty, s] = [Number(m?.[1]), Number(m?.[2]), Number(m?.[3])];
    const cx = ((spot.x + spot.w / 2) / 100) * box.width;
    const cy = ((spot.y + spot.h / 2) / 100) * box.height;
    expect(box.left + tx + s * cx).toBeCloseTo(vp.width / 2, 0);
    expect(box.top + ty + s * cy).toBeCloseTo(vp.height / 2, 0);
    expect(s).toBeGreaterThan(1);
    // the house fills at most the viewport
    expect(s * (spot.w / 100) * box.width).toBeLessThanOrEqual(vp.width);
    expect(s * (spot.h / 100) * box.height).toBeLessThanOrEqual(vp.height);
  });

  it("never zooms more than four times, nor out", () => {
    const tiny = zoomTransform({ x: 50, y: 50, w: 0.5, h: 0.5 }, box, vp, false) ?? "";
    expect(tiny).toMatch(/scale\(4\)$/);
    const huge = zoomTransform({ x: 0, y: 0, w: 100, h: 100 }, box, vp, false) ?? "";
    expect(huge).toMatch(/scale\(1\)$/);
  });
});

describe("houses: visited candles", () => {
  it("keeps only known houses, in house order", () => {
    const v = parseVisited("vigil,crypt,astrologer,,astrologer");
    expect([...v].sort()).toEqual(["astrologer", "vigil"]);
    expect(formatVisited(v)).toBe("astrologer,vigil");
    expect(parseVisited(null).size).toBe(0);
  });
});

describe("houses: the static page stays the linear page", () => {
  it("ships the hub and the room chrome hidden, so without the script (and in #/read) the page is as before", () => {
    expect(html).toMatch(/<nav class="hub" id="hub"[^>]*\shidden>/);
    expect(html).toMatch(/<div class="room" id="room" hidden>/);
    expect(html).toContain('id="mode-link" href="#/read">Read as one page</a>');
    for (const id of [...ALL_SECTIONS, "belief", "autopsy-head", "autopsy-body", "hub-map", "hub-spots", "hub-doors", "hub-notice", "room-title", "room-out"]) {
      expect(html, id).toContain(`id="${id}"`);
    }
    // the hub carries the short disclaimer and sits inside the opening, with the full disclaimer
    const opening = html.split('id="opening"')[1]?.split("</section>")[0] ?? "";
    expect(opening).toContain('id="hub"');
    expect(opening).toContain("Entertainment only. Not financial advice. Paper trading only.");
    expect(opening).toContain('data-disclaimer="full"');
    // every URL of the houses stays relative (the site lives under /astral-autopsy/)
    expect(html).not.toMatch(/(src|href)="\/(?!\/)/);
  });
});
