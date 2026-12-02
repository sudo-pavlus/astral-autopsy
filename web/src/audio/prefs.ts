/**
 * The visitor's sound choice, remembered per viewer in the browser's local storage (Req 26.2;
 * the only other storage is the motion toggle's session storage, Req 21.7). Every access is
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

/** The browser's store, or null when it cannot be reached. */
function browserStore(): StoreLike | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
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
