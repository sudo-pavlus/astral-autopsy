import { describe, expect, it } from "vitest";
import { createStore, DEFAULT_SELECTION, leverageAllowed, normalise } from "../../src/state";

describe("selection store", () => {
  it("defaults to BTCUSDT, futures, 1x and no rule (file order decides later)", () => {
    const s = createStore().get();
    expect(s).toEqual(DEFAULT_SELECTION);
    expect(s.leverage).toBe("1");
  });

  it("spot forces 1x (Req 13.1)", () => {
    const store = createStore();
    store.set({ leverage: "3" });
    expect(store.get().leverage).toBe("3");
    store.set({ mode: "spot" });
    expect(store.get()).toMatchObject({ mode: "spot", leverage: "1" });
    expect(leverageAllowed(store.get())).toBe(false);
  });

  it("cannot set leverage above 1x while in spot mode, even in the same patch", () => {
    const store = createStore({ mode: "spot" });
    store.set({ leverage: "2" });
    expect(store.get().leverage).toBe("1");
    store.set({ mode: "spot", leverage: "3" });
    expect(store.get().leverage).toBe("1");
    expect(createStore({ mode: "spot", leverage: "3" }).get().leverage).toBe("1");
  });

  it("does not restore a previous leverage when switching back to futures", () => {
    const store = createStore({ leverage: "3" });
    store.set({ mode: "spot" });
    store.set({ mode: "futures" });
    expect(store.get()).toMatchObject({ mode: "futures", leverage: "1" });
    expect(leverageAllowed(store.get())).toBe(true);
  });

  it("notifies subscribers only on change, with next and previous selections", () => {
    const store = createStore();
    const calls: [string, string][] = [];
    const off = store.subscribe((n, p) => calls.push([n.asset, p.asset]));
    store.set({ asset: "BTCUSDT" });
    expect(calls).toEqual([]);
    store.set({ asset: "ETHUSDT" });
    expect(calls).toEqual([["ETHUSDT", "BTCUSDT"]]);
    off();
    store.set({ asset: "BTCUSDT" });
    expect(calls).toHaveLength(1);
  });

  it("normalise is idempotent", () => {
    const s = normalise({ ...DEFAULT_SELECTION, mode: "spot", leverage: "2" });
    expect(normalise(s)).toEqual(s);
  });
});
