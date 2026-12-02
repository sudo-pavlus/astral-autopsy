/**
 * Loads what the sky map draws: sky/index.json, sky/chart.json (optional: without it the map has no
 * stars and draws the bodies on the ecliptic) and the sky/<year>.json files, one year at a time.
 * Frames are looked up synchronously once their years are loaded (sky-frames.ts does the blend).
 */
import { addDays, dayFromNumber, dayNumber, yearOf } from "./dates";
import type { DataError } from "./guards";
import type { Loader } from "./loader";
import { blend, snapshotOf, type SkyFrame, type SkySnapshot } from "./sky-frames";
import type { DayString, SkyChart, SkyIndex, SkyYear } from "./types";

export const CHART_PATH = "sky/chart.json";

export class SkySource {
  index: SkyIndex | null = null;
  chart: SkyChart | null = null;
  private readonly years = new Map<number, SkyYear>();
  private readonly pending = new Map<number, Promise<DataError | null>>();
  private initP: Promise<DataError | null> | null = null;

  constructor(private readonly loader: Loader) {}

  /** Loads the index and the chart once; resolves to the index's error, if any (the chart is optional). */
  init(): Promise<DataError | null> {
    if (!this.initP) {
      this.initP = (async () => {
        const [idx, chart] = await Promise.all([
          this.loader.load("sky/index.json", "astral-autopsy/sky-index"),
          this.loader.has(CHART_PATH) ? this.loader.load(CHART_PATH, "astral-autopsy/sky-chart") : Promise.resolve(null),
        ]);
        if (chart && chart.ok) this.chart = chart.value;
        if (!idx.ok) {
          this.initP = null;
          return idx.error;
        }
        this.index = idx.value;
        return null;
      })();
    }
    return this.initP;
  }

  /** Loads the year files that cover [from, to] (inclusive); resolves to the first error, if any. */
  async ensure(from: DayString, to: DayString = from): Promise<DataError | null> {
    const err = await this.init();
    if (err || !this.index) return err;
    let first: DataError | null = null;
    for (let y = yearOf(from); y <= yearOf(to); y++) {
      const e = await this.ensureYear(y);
      if (e && !first) first = e;
    }
    return first;
  }

  private ensureYear(y: number): Promise<DataError | null> {
    if (this.years.has(y)) return Promise.resolve(null);
    const hit = this.pending.get(y);
    if (hit) return hit;
    const entry = this.index?.years.find((e) => e.year === y);
    if (!entry) return Promise.resolve({ kind: "missing", path: `sky/${y}.json`, message: `sky/index.json lists no sky file for ${y}.` });
    const p = this.loader.load(entry.path, "astral-autopsy/sky-year").then((r) => {
      this.pending.delete(y);
      if (!r.ok) return r.error;
      this.years.set(y, r.value);
      return null;
    });
    this.pending.set(y, p);
    return p;
  }

  /** The exported snapshot of a day whose year is loaded, else null. */
  snapshot(day: DayString): SkySnapshot | null {
    if (!this.index) return null;
    const y = this.years.get(yearOf(day));
    return y ? snapshotOf(this.index, y, this.chart, day) : null;
  }

  /** The frame at a fractional day number (days since 1970-01-01, 00:00 UTC). */
  frameAt(t: number): SkyFrame | null {
    const n = Math.floor(t);
    const day = dayFromNumber(n);
    const a = this.snapshot(day);
    if (!a) return null;
    const b = t > n ? this.snapshot(addDays(day, 1)) : null;
    return blend(a, b, t - n);
  }

  /** Day number of a day string (a thin re-export so callers need not import dates.ts). */
  static dayNumber(day: DayString): number {
    return dayNumber(day);
  }
}
