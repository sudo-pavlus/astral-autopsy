import { describe, expect, it } from "vitest";
import { SoundController, type SoundState } from "../../src/audio/controller";
import { createPrefs, SOUND_KEY, type StoreLike } from "../../src/audio/prefs";

function memoryStore(initial: Record<string, string> = {}): StoreLike & { data: Record<string, string> } {
  const data = { ...initial };
  return { data, getItem: (k) => data[k] ?? null, setItem: (k, v) => void (data[k] = v) };
}

function setup(store: () => StoreLike | null) {
  const calls: string[] = [];
  const states: SoundState[] = [];
  const c = new SoundController({
    engine: { start: () => calls.push("start"), stop: () => calls.push("stop"), setHidden: (h) => calls.push(`engine-hidden:${h}`) },
    narrator: { setEnabled: (on) => calls.push(`narrator:${on}`), setHidden: (h) => calls.push(`narrator-hidden:${h}`) },
    prefs: createPrefs(store),
    onState: (s) => states.push(s),
  });
  return { c, calls, states };
}

describe("sound toggle state", () => {
  it("is off by default and starts nothing", () => {
    const store = memoryStore();
    const { c, calls, states } = setup(() => store);
    c.init();
    expect(states.at(-1)).toEqual({ on: false, waiting: false });
    c.interact();
    expect(calls).toEqual([]);
  });

  it("starts the engine and the narrator on the first click of the toggle, and remembers the choice", () => {
    const store = memoryStore();
    const { c, calls, states } = setup(() => store);
    c.init();
    c.toggle();
    expect(calls).toEqual(["start", "narrator:true"]);
    expect(store.data[SOUND_KEY]).toBe("on");
    expect(states.at(-1)).toEqual({ on: true, waiting: false });
    c.toggle();
    expect(calls.slice(2)).toEqual(["narrator:false", "stop"]);
    expect(store.data[SOUND_KEY]).toBe("off");
    expect(states.at(-1)).toEqual({ on: false, waiting: false });
  });

  it("shows a remembered 'on' but waits for the first interaction before anything sounds", () => {
    const store = memoryStore({ [SOUND_KEY]: "on" });
    const { c, calls, states } = setup(() => store);
    c.init();
    expect(states.at(-1)).toEqual({ on: true, waiting: true });
    expect(calls).toEqual([]);
    c.interact();
    expect(calls).toEqual(["start", "narrator:true"]);
    expect(states.at(-1)).toEqual({ on: true, waiting: false });
    c.interact();
    expect(calls).toHaveLength(2);
  });

  it("passes the tab's visibility to the engine and the narrator", () => {
    const { c, calls } = setup(() => memoryStore());
    c.setHidden(true);
    expect(calls).toEqual(["engine-hidden:true", "narrator-hidden:true"]);
  });

  it("works when storage throws or is unavailable", () => {
    const throwing: StoreLike = {
      getItem: () => {
        throw new Error("SecurityError");
      },
      setItem: () => {
        throw new Error("QuotaExceededError");
      },
    };
    for (const store of [() => throwing, () => null, () => { throw new Error("blocked"); }]) {
      const { c, calls, states } = setup(store as () => StoreLike | null);
      expect(() => c.init()).not.toThrow();
      expect(states.at(-1)).toEqual({ on: false, waiting: false });
      expect(() => c.toggle()).not.toThrow();
      expect(calls).toEqual(["start", "narrator:true"]);
    }
  });

  it("ignores a stored value it does not know", () => {
    const prefs = createPrefs(() => memoryStore({ [SOUND_KEY]: "loud" }));
    expect(prefs.read()).toBeNull();
  });
});
