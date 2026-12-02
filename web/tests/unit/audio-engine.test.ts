import { describe, expect, it } from "vitest";
import * as K from "../../src/audio/constants";
import { SoundEngine } from "../../src/audio/engine";
import { crossed, emitCue, setCueSink } from "../../src/audio/bus";
import { FakeContext, FakeTimers } from "./audio-fakes";

function setup() {
  const timers = new FakeTimers();
  const contexts: FakeContext[] = [];
  const engine = new SoundEngine({
    createContext: () => {
      const c = new FakeContext();
      contexts.push(c);
      return c;
    },
    now: () => timers.now,
    timers,
  });
  return { engine, timers, contexts, ctx: () => contexts[0]! };
}

describe("sound engine", () => {
  it("creates no AudioContext and plays no cue before start()", () => {
    const { engine, contexts } = setup();
    engine.setAct("chance");
    engine.duck(true);
    engine.setHidden(false);
    expect(engine.cue("toll")).toBe(false);
    expect(engine.context).toBeNull();
    expect(contexts).toHaveLength(0);
  });

  it("creates one context on start, resumes it and fades the master in from 0", () => {
    const { engine, contexts, ctx } = setup();
    engine.start();
    engine.stop();
    engine.start();
    expect(contexts).toHaveLength(1);
    expect(ctx().resumes).toBe(2);
    const master = ctx().gains[0]!;
    expect(master.out).toContain(ctx().destination);
    expect(master.gain.calls[0]).toMatchObject({ op: "set", value: 0 });
    expect(master.gain.last).toBe(1);
    // the drone: three detuned voices (A1, E2, A2) and two slow LFOs, all started once
    const voices = ctx().oscs.filter((o) => (K.DRONE_FREQS as readonly number[]).includes(o.frequency.value));
    expect(voices.map((o) => o.frequency.value)).toEqual([55, 82.41, 110]);
    expect(ctx().oscs.every((o) => o.started.length === 1)).toBe(true);
  });

  it("fades out in about 300 ms on stop, then suspends the context (and a quick start cancels that)", () => {
    const { engine, timers, ctx } = setup();
    engine.start();
    const master = ctx().gains[0]!;
    engine.stop();
    const ramp = master.gain.calls.filter((c) => c.op === "linear").at(-1)!;
    expect(ramp).toMatchObject({ value: 0, time: K.FADE_OUT_S });
    timers.advance(200);
    expect(ctx().suspends).toBe(0);
    timers.advance(200);
    expect(ctx().suspends).toBe(1);

    engine.start();
    engine.stop();
    timers.advance(100);
    engine.start();
    timers.advance(1000);
    expect(ctx().suspends).toBe(1);
    expect(engine.running).toBe(true);
  });

  it("suspends when the tab is hidden and resumes when it is visible again", () => {
    const { engine, timers, ctx } = setup();
    engine.start();
    engine.setHidden(true);
    expect(engine.running).toBe(false);
    expect(engine.cue("toll")).toBe(false);
    timers.advance(K.HIDDEN_FADE_S * 1000 + K.SUSPEND_GRACE_MS + 1);
    expect(ctx().suspends).toBe(1);
    const before = ctx().resumes;
    engine.setHidden(false);
    expect(ctx().resumes).toBe(before + 1);
    expect(ctx().gains[0]!.gain.last).toBe(1);
    expect(engine.cue("toll")).toBe(true);
  });

  it("does not resume a hidden tab or a stopped engine", () => {
    const { engine, ctx } = setup();
    engine.start();
    engine.stop();
    const before = ctx().resumes;
    engine.setHidden(true);
    engine.setHidden(false);
    expect(ctx().resumes).toBe(before);
  });

  it("throttles tolls to one per 1.5 s and chimes to one per 250 ms, independently", () => {
    const { engine, timers } = setup();
    engine.start();
    expect(engine.cue("toll")).toBe(true);
    expect(engine.cue("toll")).toBe(false);
    expect(engine.cue("tollDeep")).toBe(false); // same group: no toll storm
    expect(engine.cue("chime")).toBe(true);
    timers.advance(100);
    expect(engine.cue("chime")).toBe(false);
    timers.advance(160);
    expect(engine.cue("chime")).toBe(true);
    timers.advance(1000);
    expect(engine.cue("toll")).toBe(false);
    timers.advance(300);
    expect(engine.cue("tollDeep")).toBe(true);
  });

  it("schedules click-free envelopes: every cue partial starts at 0 and ramps up", () => {
    const { engine, ctx } = setup();
    engine.start();
    const n = ctx().gains.length;
    engine.cue("toll");
    const envs = ctx().gains.slice(n);
    expect(envs).toHaveLength(K.BELL_PARTIALS.length);
    let peak = 0;
    for (const g of envs) {
      expect(g.gain.calls[0]).toMatchObject({ op: "set", value: 0 });
      expect(g.gain.calls[1]?.op).toBe("linear");
      expect(g.gain.calls[2]).toMatchObject({ op: "exp", value: K.SILENT });
      peak += g.gain.calls[1]!.value;
    }
    // the partials sum to the toll level before the cue bus
    expect(peak).toBeCloseTo(K.TOLL_LEVEL, 6);
  });

  it("in Reduced-motion mode keeps only the tolls and stops the swell", () => {
    const { engine, ctx } = setup();
    engine.start();
    const depthGains = ctx().gains.filter((g) => g.gain.calls[0]?.value === K.SWELL_FILTER_DEPTH || g.gain.calls[0]?.value === K.SWELL_DEPTH);
    expect(depthGains).toHaveLength(2);
    engine.setReduced(true);
    for (const g of depthGains) expect(g.gain.last).toBe(0);
    expect(engine.cue("chime")).toBe(false);
    expect(engine.cue("thud")).toBe(false);
    expect(engine.cue("shimmer")).toBe(false);
    expect(engine.cue("toll")).toBe(true);
    engine.setReduced(false);
    for (const g of depthGains) expect(g.gain.last).toBeGreaterThan(0);
  });

  it("starts without a swell when Reduced-motion mode was on before the first start", () => {
    const { engine, ctx } = setup();
    engine.setReduced(true);
    engine.start();
    const depth = ctx().gains.filter((g) => g.gain.calls[0]?.value === K.SWELL_FILTER_DEPTH || g.gain.calls[0]?.value === K.SWELL_DEPTH);
    expect(depth).toHaveLength(0);
  });

  it("crossfades the drone colour of an act over about 2 s", () => {
    const { engine, ctx } = setup();
    engine.start();
    const filter = ctx().filters[0]!;
    engine.setAct("autopsy");
    const last = filter.frequency.calls.at(-1)!;
    expect(last.op).toBe("target");
    expect(last.value).toBe(K.ACT_COLOURS["autopsy"]!.cutoff);
    expect(last.time).toBeCloseTo(K.ACT_XFADE_S / 3, 6);
    engine.setAct("no-such-act");
    expect(filter.frequency.last).toBe(K.ACT_COLOURS["autopsy"]!.cutoff);
  });

  it("ducks the drone by about 10 dB in 300 ms and brings it back", () => {
    const { engine, ctx } = setup();
    engine.start();
    const duck = ctx().gains[1]!;
    engine.duck(true);
    expect(duck.gain.calls.at(-1)).toMatchObject({ op: "linear", value: K.DUCK_LEVEL, time: K.DUCK_DOWN_S });
    expect(20 * Math.log10(K.DUCK_LEVEL)).toBeCloseTo(-10, 1);
    const count = duck.gain.calls.length;
    engine.duck(true);
    expect(duck.gain.calls).toHaveLength(count);
    engine.duck(false);
    expect(duck.gain.last).toBe(1);
  });

  it("routes a media element through the master once", () => {
    const { engine, ctx } = setup();
    const el = {};
    engine.attachMedia(el);
    engine.start();
    engine.attachMedia(el);
    engine.attachMedia(el);
    expect(ctx().media).toEqual([el]);
  });

  it("keeps the synthesized bed at or below about -24 dBFS by construction", () => {
    const worst = Math.max(...Object.values(K.ACT_COLOURS).map((c) => c.voices.reduce((s, v) => s + v, 0) + c.air));
    expect(worst).toBeLessThanOrEqual(K.DRONE_HEADROOM);
    expect((K.SWELL_BASE + K.SWELL_DEPTH) * worst * K.DRONE_BUS).toBeLessThanOrEqual(K.SYNTH_PEAK + 1e-9);
    expect(20 * Math.log10(K.SYNTH_PEAK)).toBeCloseTo(-24, 0);
  });
});

describe("cue bus", () => {
  it("passes cues to the sink, and does nothing without one", () => {
    const got: string[] = [];
    emitCue("chime");
    setCueSink((k) => got.push(k));
    emitCue("thud");
    setCueSink(null);
    emitCue("toll");
    expect(got).toEqual(["thud"]);
  });

  it("crossed() is true only when a value lies in (from, to] moving forward", () => {
    const days = [3, 10, 20];
    expect(crossed(days, 0, 3)).toBe(true);
    expect(crossed(days, 3, 9)).toBe(false);
    expect(crossed(days, 9, 10)).toBe(true);
    expect(crossed(days, 10, 9)).toBe(false);
    expect(crossed(days, 20, 30)).toBe(false);
    expect(crossed([], 0, 100)).toBe(false);
    expect(crossed(days, 5, 5)).toBe(false);
  });
});
