/**
 * Moves a small sky map to a day: it glides there over --d-sky-tween (animation state only), or
 * jumps when motion is reduced, when the token is 0 or when the jump is longer than a month.
 * The frames come from SkySource (exported midnights, blended linearly); nothing is computed here.
 */
import { dayNumber } from "../data/dates";
import { skyLabel } from "../data/sky-frames";
import type { SkySource } from "../data/sky-source";
import type { DayString } from "../data/types";
import type { SkyMap } from "./sky-map";
import { tokenMs } from "./tokens";

const MAX_GLIDE_DAYS = 31;

export interface SkyFollower {
  /** Show `day`; `lead` is an exported text placed first in the map's accessible name. */
  goTo(day: DayString, lead?: string | null): void;
}

export function createSkyFollower(map: SkyMap, source: SkySource, reduced: () => boolean): SkyFollower {
  let shown: number | null = null;
  let raf = 0;
  let token = 0;

  const draw = (t: number, label: string): boolean => {
    const f = source.frameAt(t);
    if (!f) return false;
    map.setFrame(f, label);
    return true;
  };

  return {
    goTo(day, lead) {
      const my = ++token;
      const target = dayNumber(day);
      void source.ensure(day).then(() => {
        if (my !== token) return;
        const snap = source.snapshot(day);
        if (!snap) return;
        const label = `Small sky map, ${skyLabel(snap, lead)}`;
        if (raf) cancelAnimationFrame(raf);
        raf = 0;
        const ms = tokenMs("--d-sky-tween");
        const from = shown;
        if (reduced() || ms <= 0 || from === null || Math.abs(target - from) > MAX_GLIDE_DAYS || from === target) {
          if (draw(target, label)) shown = target;
          return;
        }
        const start = performance.now();
        const tick = (now: number): void => {
          const k = Math.min(1, (now - start) / ms);
          const t = from + (target - from) * k;
          if (draw(t, label)) shown = t;
          raf = k < 1 ? requestAnimationFrame(tick) : 0;
        };
        raf = requestAnimationFrame(tick);
      });
    },
  };
}
