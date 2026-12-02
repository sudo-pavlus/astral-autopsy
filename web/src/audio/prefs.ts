/**
 * The visitor's sound choice, remembered per viewer in the browser's local storage (Req 26.2;
 * the only other storage is the motion toggle's session storage, Req 21.7), and the houses the
 * visitor has entered (the hub's candles, houses redesign). Every access is
 * wrapped: private modes and blocked storage throw, and the page then works without memory.
 * This is the only file allowed to name that storage (check-static.mjs).
 */

export const SOUND_KEY = "astral-autopsy:sound";
export type SoundPref = "on" | "off";

export interface StoreLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

export interface Prefs {
  read(): SoundPref | null;
  write(v: SoundPref): void;
}

/** The houses the viewer has entered (the hub's candles), remembered the same way. */
export const VISITED_KEY = "astral-autopsy:visited";

/** The rooms whose dialogue the viewer has heard to the end (houses run 2), remembered the same way. */
export const HEARD_KEY = "astral-autopsy:heard";

/** The browser's store, or null when it cannot be reached. */
export function browserStore(): StoreLike | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

/** One remembered text value under `key`; every access wrapped, as for the sound choice. */
export function createStoredText(key: string, store: () => StoreLike | null = browserStore): { read(): string | null; write(v: string): void } {
  return {
    read() {
      try {
        return store()?.getItem(key) ?? null;
      } catch {
        return null;
      }
    },
    write(v) {
      try {
        store()?.setItem(key, v);
      } catch {
        // storage full or blocked: the candles hold for this page view only
      }
    },
  };
}

export function createPrefs(store: () => StoreLike | null = browserStore): Prefs {
  return {
    read() {
      try {
        const v = store()?.getItem(SOUND_KEY) ?? null;
        return v === "on" || v === "off" ? v : null;
      } catch {
        return null;
      }
    },
    write(v) {
      try {
        store()?.setItem(SOUND_KEY, v);
      } catch {
        // storage full or blocked: the choice holds for this page view only
      }
    },
  };
}
