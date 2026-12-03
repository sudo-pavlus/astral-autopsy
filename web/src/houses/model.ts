/**
 * The houses (visual-novel front end): the pure part. The seven houses and the act section each
 * one opens, the hotspot file's guard, hash routing, and the camera zoom's geometry. No DOM here,
 * so every rule below is unit-tested in Node (tests/unit/houses.test.ts).
 *
 * The houses only choose which part of the existing page is shown. They never compute or word a
 * result: every number and every generated text stays where the acts already put it.
 */

export const HOUSE_IDS = ["observatory", "astrologer", "machine", "chance", "theatre", "belief", "vigil"] as const;
export type HouseId = (typeof HOUSE_IDS)[number];

export interface House {
  id: HouseId;
  /** The house's name on the map and above the room. */
  name: string;
  /** The suggested order, as on the acts ("" for the belief room, which is unnumbered). */
  numeral: string;
  /** One line shown on hover and focus, taken from the act's existing copy (no new claim). */
  line: string;
  /** The section of index.html that is the room. */
  section: string;
  /** Element ids inside `section` that are hidden in this room (two rooms share act V's section). */
  hide: readonly string[];
  /** Further sections shown after the room's own one (the theatre keeps the methods at its end). */
  extra: readonly string[];
}

export const HOUSES: readonly House[] = [
  { id: "observatory", name: "The Observatory", numeral: "I", line: "The real sky, seen from Earth.", section: "summoning", hide: [], extra: [] },
  { id: "astrologer", name: "House of the Astrologer", numeral: "II", line: "Every rule was written down before it was tested.", section: "astrologer", hide: [], extra: [] },
  { id: "machine", name: "House of the Machine", numeral: "III", line: "The Machine writes a new astrology.", section: "machine", hide: [], extra: [] },
  { id: "chance", name: "House of Chance", numeral: "IV", line: "Fake astrologers: the same trades on random dates.", section: "chance", hide: [], extra: [] },
  { id: "theatre", name: "The Anatomy Theatre", numeral: "V", line: "The Autopsy. Visit it last.", section: "autopsy", hide: ["belief"], extra: ["closing"] },
  { id: "belief", name: "Your Own Belief", numeral: "", line: "Do you have a belief? Pick a rule and read its autopsy.", section: "autopsy", hide: ["autopsy-head", "autopsy-body"], extra: [] },
  { id: "vigil", name: "The Vigil Tower", numeral: "VI", line: "New days, on paper, after the sealed years.", section: "vigil", hide: [], extra: [] },
];

/** Every section the router shows or hides, in page order. `opening` is the hub's own section. */
export const ALL_SECTIONS = ["opening", "summoning", "astrologer", "machine", "chance", "autopsy", "vigil", "closing"] as const;

export function houseById(id: string): House | null {
  return HOUSES.find((h) => h.id === id) ?? null;
}

// ---------------------------------------------------------------- the hotspot file

export interface Hotspot {
  id: HouseId;
  label: string;
  /** Percent of the image: left, top, width, height. */
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface HotspotFile {
  placeholder: boolean;
  /** The map's URL, relative to the site (always under houses/). */
  image: string;
  /** The image's width divided by its height (the map box keeps this shape). */
  ratio: number;
  hotspots: Hotspot[];
}

export type Checked<T> = { ok: true; value: T } | { ok: false; problems: string[] };

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
/** A plain file name, optionally under houses/: no other path, no scheme, so the URL stays relative. */
const IMAGE_NAME = /^(houses\/)?[A-Za-z0-9_-]+\.(jpe?g|png|webp|avif)$/;
const LABEL_MAX = 60;
export const HOTSPOT_SCHEMA = "astral-autopsy/houses-hotspots";
const DEFAULT_RATIO = 16 / 9;

/**
 * Guard for houses/hotspots.json. Accepts only: the known schema (when named), an image file
 * name under houses/, an optional positive image size, and exactly one hotspot per house with a
 * short label and a rectangle in percent that lies inside the image. Anything else is reported
 * and the hub shows doors.
 */
export function checkHotspots(raw: unknown): Checked<HotspotFile> {
  const problems: string[] = [];
  if (!isObject(raw)) return { ok: false, problems: ["the file is not a JSON object"] };
  if (raw["schema"] !== undefined && raw["schema"] !== HOTSPOT_SCHEMA) problems.push(`schema is not ${HOTSPOT_SCHEMA}`);
  if (raw["schema_version"] !== undefined && raw["schema_version"] !== 1) problems.push("schema_version is not 1");
  if (raw["units"] !== undefined && raw["units"] !== "percent of the image") problems.push("units are not percent of the image");
  if (raw["placeholder"] !== undefined && typeof raw["placeholder"] !== "boolean") problems.push("placeholder is not true or false");
  const image = raw["image"];
  if (typeof image !== "string" || !IMAGE_NAME.test(image)) problems.push("image is not a plain image file name");
  let ratio = DEFAULT_RATIO;
  const size = raw["image_size"];
  if (size !== undefined) {
    const w = isObject(size) ? size["width"] : undefined;
    const h = isObject(size) ? size["height"] : undefined;
    if (typeof w !== "number" || typeof h !== "number" || !(w > 0) || !(h > 0) || !Number.isFinite(w / h)) problems.push("image_size is not a positive width and height");
    else ratio = w / h;
  }
  const list = raw["hotspots"];
  if (!Array.isArray(list)) return { ok: false, problems: [...problems, "hotspots is not a list"] };
  const seen = new Set<string>();
  const out: Hotspot[] = [];
  list.forEach((s: unknown, i) => {
    const at = `hotspot ${i + 1}`;
    if (!isObject(s)) {
      problems.push(`${at} is not an object`);
      return;
    }
    const id = s["id"];
    if (typeof id !== "string" || !houseById(id)) {
      problems.push(`${at}: unknown house id ${JSON.stringify(id)}`);
      return;
    }
    if (seen.has(id)) problems.push(`${at}: house ${id} appears twice`);
    seen.add(id);
    const label = s["label"];
    if (typeof label !== "string" || label.trim() === "" || label.length > LABEL_MAX) problems.push(`${id}: label missing or longer than ${LABEL_MAX} characters`);
    const n: Record<"x" | "y" | "w" | "h", number> = { x: NaN, y: NaN, w: NaN, h: NaN };
    for (const k of ["x", "y", "w", "h"] as const) {
      const v = s[k];
      if (typeof v !== "number" || !Number.isFinite(v) || v < 0 || v > 100) problems.push(`${id}: ${k} is not a number from 0 to 100`);
      else n[k] = v;
    }
    if (n.w === 0 || n.h === 0) problems.push(`${id}: the rectangle is empty`);
    if (n.x + n.w > 100 || n.y + n.h > 100) problems.push(`${id}: the rectangle runs outside the image`);
    out.push({ id: id as HouseId, label: typeof label === "string" ? label : "", ...n });
  });
  for (const id of HOUSE_IDS) if (!seen.has(id)) problems.push(`house ${id} has no hotspot`);
  if (problems.length) return { ok: false, problems };
  // Order the hotspots as the houses (the suggested order), whatever the file's order.
  out.sort((a, b) => HOUSE_IDS.indexOf(a.id) - HOUSE_IDS.indexOf(b.id));
  const name = image as string;
  const url = name.startsWith("houses/") ? name : `houses/${name}`;
  return { ok: true, value: { placeholder: raw["placeholder"] === true, image: url, ratio, hotspots: out } };
}

// ---------------------------------------------------------------- routing

export type View = { kind: "hub" } | { kind: "room"; house: HouseId } | { kind: "read" };

export const READ_HASH = "#/read";
export const HUB_HASH = "#/";
export const roomHash = (id: HouseId): string => `#/${id}`;

/**
 * A location hash is either a route (`#/…`, or empty) or a plain in-page anchor (`#chance`,
 * `#disclaimer`, the existing links of the page). Unknown routes are the hub.
 */
export function parseHash(hash: string): { route: View } | { anchor: string } {
  if (hash === "" || hash === "#") return { route: { kind: "hub" } };
  if (hash.startsWith("#/")) {
    const name = hash.slice(2).replace(/\/+$/, "");
    if (name === "read") return { route: { kind: "read" } };
    const house = houseById(name);
    return { route: house ? { kind: "room", house: house.id } : { kind: "hub" } };
  }
  let id = hash.slice(1);
  try {
    id = decodeURIComponent(id);
  } catch {
    // a malformed escape: keep the raw text, it simply will not match an id
  }
  return { anchor: id };
}

/**
 * Where a plain anchor leads in houses mode. `container` is the id of the innermost managed
 * container holding the anchor's element (`belief`, or one of ALL_SECTIONS), `null` when the
 * element exists outside them (for example #main), or `undefined` when no element has that id.
 * Returns the view to show, or null to stay where we are.
 */
export function viewForAnchor(container: string | null | undefined): View | null {
  if (container === undefined) return { kind: "hub" };
  if (container === null) return null;
  if (container === "opening") return { kind: "hub" };
  if (container === "belief") return { kind: "room", house: "belief" };
  if (container === "closing") return { kind: "room", house: "theatre" };
  const house = HOUSES.find((h) => h.section === container && h.id !== "belief");
  return house ? { kind: "room", house: house.id } : { kind: "hub" };
}

export const sameView = (a: View, b: View): boolean =>
  a.kind === b.kind && (a.kind !== "room" || (b.kind === "room" && a.house === b.house));

/** What each view shows: the managed sections and inner ids, each visible or hidden. */
export function visibility(view: View): { sections: Record<string, boolean>; inner: Record<string, boolean> } {
  const sections: Record<string, boolean> = {};
  const inner: Record<string, boolean> = { "autopsy-head": true, "autopsy-body": true, belief: true };
  for (const s of ALL_SECTIONS) sections[s] = view.kind === "read";
  if (view.kind === "hub") sections["opening"] = true;
  if (view.kind === "room") {
    const h = houseById(view.house);
    if (h) {
      sections[h.section] = true;
      for (const e of h.extra) sections[e] = true;
      for (const id of h.hide) inner[id] = false;
    }
  }
  return { sections, inner };
}

// ---------------------------------------------------------------- the camera

export interface Box {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** Most the camera zooms in, and how much of the viewport the house fills at the end. */
export const ZOOM_MAX = 4;
export const ZOOM_FILL = 0.8;

/**
 * The CSS transform (transform-origin 0 0 on the map box) that brings a hotspot's rectangle to
 * the middle of the viewport, filling about ZOOM_FILL of it. `null` in reduced motion: no zoom,
 * only a plain fade.
 */
export function zoomTransform(spot: Pick<Hotspot, "x" | "y" | "w" | "h">, box: Box, viewport: { width: number; height: number }, reduced: boolean): string | null {
  if (reduced) return null;
  const rw = (spot.w / 100) * box.width;
  const rh = (spot.h / 100) * box.height;
  if (!(rw > 0 && rh > 0)) return null;
  const r = (v: number): number => Math.round(v * 100) / 100;
  // round the scale first and place with the rounded scale, so the centre lands exactly
  const s = r(Math.min(ZOOM_MAX, Math.max(1, ZOOM_FILL * Math.min(viewport.width / rw, viewport.height / rh))));
  const cx = ((spot.x + spot.w / 2) / 100) * box.width;
  const cy = ((spot.y + spot.h / 2) / 100) * box.height;
  const tx = r(viewport.width / 2 - box.left - s * cx);
  const ty = r(viewport.height / 2 - box.top - s * cy);
  return `translate(${tx}px, ${ty}px) scale(${s})`;
}

// ---------------------------------------------------------------- visited houses

export function parseVisited(raw: string | null): Set<HouseId> {
  const out = new Set<HouseId>();
  if (!raw) return out;
  for (const part of raw.split(",")) if (houseById(part)) out.add(part as HouseId);
  return out;
}

export const formatVisited = (v: ReadonlySet<HouseId>): string => HOUSE_IDS.filter((id) => v.has(id)).join(",");
