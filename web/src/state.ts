/**
 * The selection store (design "State, loading and failure"). It holds selections only,
 * never a result. Components look their data up by the selection and re-render.
 */
import type { Asset, DayString, LeverageKey, Mode } from "./data/types";

export type MotionMode = "full" | "reduced";

export interface Selection {
  ruleId: string | null;
  asset: Asset;
  mode: Mode;
  leverage: LeverageKey;
  comboKey: string | null;
  /** The day the visitor asked for (their UTC today, or a picked date). */
  visitorDay: DayString | null;
  motion: MotionMode;
}

export type Listener = (next: Selection, prev: Selection) => void;

export interface Store {
  get(): Selection;
  set(patch: Partial<Selection>): Selection;
  subscribe(fn: Listener): () => void;
}

export const DEFAULT_SELECTION: Selection = {
  ruleId: null,
  asset: "BTCUSDT",
  mode: "futures",
  leverage: "1",
  comboKey: null,
  visitorDay: null,
  motion: "full",
};

/** Spot is 1x only (Req 13.1): any state in spot mode has leverage "1". */
export function normalise(s: Selection): Selection {
  return s.mode === "spot" && s.leverage !== "1" ? { ...s, leverage: "1" } : s;
}

export function leverageAllowed(s: Selection): boolean {
  return s.mode === "futures";
}

export function createStore(initial: Partial<Selection> = {}): Store {
  let state = normalise({ ...DEFAULT_SELECTION, ...initial });
  const listeners = new Set<Listener>();
  return {
    get: () => state,
    set(patch) {
      const prev = state;
      const next = normalise({ ...state, ...patch });
      const changed = (Object.keys(next) as (keyof Selection)[]).some((k) => next[k] !== prev[k]);
      if (!changed) return state;
      state = next;
      for (const fn of listeners) fn(next, prev);
      return state;
    },
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
  };
}
