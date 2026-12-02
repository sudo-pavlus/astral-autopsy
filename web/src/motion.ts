/**
 * Reduced-motion state and the decorative PRNG (design "Motion tokens", Req 18).
 *
 * - The mode starts from `prefers-reduced-motion` and the header toggle overrides it for the
 *   session (sessionStorage; the only other storage is the sound choice in src/audio/prefs.ts, Req 21.7).
 * - The PRNG is the only randomness in the Site. It drives decoration (candle flicker phase)
 *   and never touches data.
 */
import type { MotionMode, Store } from "./state";

const SESSION_KEY = "astral-autopsy:motion";

/** mulberry32: small, seeded, deterministic. Returns floats in [0, 1). */
export function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export const decorRandom = mulberry32(0x0a57a1);

function readSession(): MotionMode | null {
  try {
    const v = window.sessionStorage.getItem(SESSION_KEY);
    return v === "full" || v === "reduced" ? v : null;
  } catch {
    return null;
  }
}

function writeSession(v: MotionMode): void {
  try {
    window.sessionStorage.setItem(SESSION_KEY, v);
  } catch {
    // storage unavailable (private mode): the toggle still works for this page view
  }
}

export function systemPrefersReduced(): boolean {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Reflect the mode on <html data-motion> (CSS reads it) and on the header toggle. */
function apply(mode: MotionMode, toggle: HTMLButtonElement | null): void {
  document.documentElement.dataset["motion"] = mode;
  if (toggle) {
    const on = mode === "full";
    toggle.setAttribute("aria-pressed", on ? "true" : "false");
    const label = toggle.querySelector(".motion-toggle__state");
    if (label) label.textContent = on ? "on" : "off";
  }
}

export function initMotion(store: Store, toggle: HTMLButtonElement | null): void {
  const initial = readSession() ?? (systemPrefersReduced() ? "reduced" : "full");
  store.set({ motion: initial });
  apply(initial, toggle);

  toggle?.addEventListener("click", () => {
    const next: MotionMode = store.get().motion === "full" ? "reduced" : "full";
    writeSession(next);
    store.set({ motion: next });
  });

  // A change of the system setting applies unless the visitor chose explicitly this session.
  window.matchMedia("(prefers-reduced-motion: reduce)").addEventListener("change", (e) => {
    if (readSession() === null) store.set({ motion: e.matches ? "reduced" : "full" });
  });

  store.subscribe((next, prev) => {
    if (next.motion !== prev.motion) apply(next.motion, toggle);
  });

  // Candle flicker: a seeded phase offset so the light does not start in lockstep with the wheel.
  document.documentElement.style.setProperty("--flicker-delay", `${-Math.floor(decorRandom() * 2000)}ms`);
}

export function isReduced(store: Store): boolean {
  return store.get().motion === "reduced";
}
