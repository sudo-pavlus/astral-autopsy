/**
 * Daily sky snapshots for the sky map, and the in-between frames that make it move.
 *
 * Every position is looked up: longitudes from sky/<year>.json (sign × 30 + tenths of a degree,
 * the same value-to-angle step the wheel used), latitudes from sky/chart.json (development
 * period only), retrograde flags and the Moon's phase angle from sky/<year>.json. The only
 * arithmetic is a linear blend between two exported midnights, for smooth motion (a Rendering
 * operation): longitude and phase angle across the 360° → 0° wrap, latitude plainly. No ephemeris,
 * no sign derivation, no retrograde test: those are all exported. Pure functions, unit-tested.
 */
import { dayIndex } from "./dates";
import { phaseLabel } from "./lookup";
import type { DayString, SkyChart, SkyIndex, SkyYear } from "./types";

export interface MapBody {
  id: string;
  name: string;
  /** degrees, [0, 360) */
  lon: number;
  /** degrees; null when the chart has no latitude for this day (outside 2020–2023) */
  lat: number | null;
  retro: boolean;
}

export interface SkySnapshot {
  day: DayString;
  bodies: MapBody[];
  /** exported elongation, integer degrees 0..359 */
  moonPhaseDeg: number | null;
  /** exported phase name ("Full Moon", ...) */
  moonPhaseName: string | null;
}

/** A frame between two snapshots: `day` is the earlier midnight; `f` in [0, 1) the share of the day. */
export interface SkyFrame extends SkySnapshot {
  f: number;
  /** true when every drawn latitude comes from the data */
  latKnown: boolean;
}

/** a + the short way to b, times f, in [0, 360). */
export function wrapLerp(a: number, b: number, f: number): number {
  let d = (b - a) % 360;
  if (d > 180) d -= 360;
  if (d < -180) d += 360;
  const v = (a + d * f) % 360;
  return v < 0 ? v + 360 : v;
}

/** The chart's latitude of `body` on `day` in degrees, or null outside its days. */
export function chartLat(chart: SkyChart | null, body: string, day: DayString): number | null {
  if (!chart) return null;
  const arr = chart.bodies.lat10[body];
  if (!arr) return null;
  const i = dayIndex(day, chart.bodies.start_day);
  if (i < 0 || i >= chart.bodies.n_days) return null;
  const v = arr[i];
  return v === undefined ? null : v / 10;
}

/**
 * The snapshot of one day from its year file; null when a value is missing or out of range.
 * The Sun is drawn on the ecliptic: the ecliptic is, by definition, the Sun's path (its exported
 * latitude would be under 0.001°, and the chart does not carry it).
 */
export function snapshotOf(index: SkyIndex, year: SkyYear, chart: SkyChart | null, day: DayString): SkySnapshot | null {
  const i = dayIndex(day, year.start_day);
  if (i < 0 || i >= year.n_days) return null;
  const bodies: MapBody[] = [];
  for (const b of index.bodies) {
    const sign = year.sign[b.id]?.[i];
    const deg10 = year.deg10[b.id]?.[i];
    if (sign === undefined && deg10 === undefined) continue;
    if (sign === undefined || deg10 === undefined || sign < 0 || sign > 11 || deg10 < 0 || deg10 > 299) return null;
    bodies.push({
      id: b.id,
      name: b.name,
      lon: sign * 30 + deg10 / 10,
      lat: b.id === "sun" ? 0 : chartLat(chart, b.id, day),
      retro: year.retro[b.id]?.[i] === 1,
    });
  }
  const deg = year.moon_phase_deg[i];
  const nameIdx = year.moon_phase_name[i];
  return {
    day,
    bodies,
    moonPhaseDeg: deg ?? null,
    moonPhaseName: nameIdx === undefined ? null : phaseLabel(index.moon_phase_names[nameIdx]) ?? null,
  };
}

/** Blend two consecutive snapshots; `b` may be null (the last covered day): then `a` is shown as is. */
export function blend(a: SkySnapshot, b: SkySnapshot | null, f: number): SkyFrame {
  const t = b ? Math.min(Math.max(f, 0), 1) : 0;
  const next = new Map((b?.bodies ?? []).map((x) => [x.id, x]));
  let latKnown = true;
  const bodies = a.bodies.map((x) => {
    const y = next.get(x.id);
    const lon = y ? wrapLerp(x.lon, y.lon, t) : x.lon;
    const lat = x.lat !== null && y && y.lat !== null ? x.lat + (y.lat - x.lat) * t : x.lat;
    if (lat === null) latKnown = false;
    return { ...x, lon, lat };
  });
  const moonPhaseDeg =
    a.moonPhaseDeg !== null && b && b.moonPhaseDeg !== null ? wrapLerp(a.moonPhaseDeg, b.moonPhaseDeg, t) : a.moonPhaseDeg;
  return { ...a, bodies, moonPhaseDeg, f: t, latKnown };
}

/** The map's accessible name: the day, the Moon's exported phase name, the bodies and the retrograde ones. */
export function skyLabel(frame: SkySnapshot, lead?: string | null): string {
  const names = frame.bodies.map((b) => (b.id === "moon" && frame.moonPhaseName ? `Moon (${frame.moonPhaseName})` : b.name));
  const retro = frame.bodies.filter((b) => b.retro).map((b) => b.name);
  const head = `Sky on ${frame.day}: ${lead ? `${lead}. ` : ""}`;
  return `${head}${names.join(", ")}${retro.length ? `. Retrograde: ${retro.join(", ")}.` : ". None retrograde."}`;
}
