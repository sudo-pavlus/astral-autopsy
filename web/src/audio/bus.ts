/**
 * A one-way channel from the acts to the sound module. Components announce that something
 * happened on screen (a trade passed during playback, a method plate started); the sound module
 * decides whether a cue sounds. Without a sink (sound never set up) nothing happens.
 */
import type { CueKind } from "./types";

let sink: ((kind: CueKind) => void) | null = null;

export function setCueSink(fn: ((kind: CueKind) => void) | null): void {
  sink = fn;
}

export function emitCue(kind: CueKind): void {
  sink?.(kind);
}

/** True when some value v of an ascending list lies in (from, to]: the playhead passed it moving forward. */
export function crossed(sorted: readonly number[], from: number, to: number): boolean {
  if (!(to > from)) return false;
  let lo = 0;
  let hi = sorted.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (sorted[mid]! <= from) lo = mid + 1;
    else hi = mid;
  }
  return lo < sorted.length && sorted[lo]! <= to;
}
