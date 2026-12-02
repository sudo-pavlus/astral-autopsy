/** Fakes of the Web Audio and media APIs for the sound tests (no browser, no sound). */
import type { AudioElementLike, BufferLike, ContextLike, GainLike, NodeLike, ParamLike, Timers } from "../../src/audio/types";

export interface ParamCall {
  op: string;
  value: number;
  time: number;
}

export class FakeParam implements ParamLike {
  value: number;
  calls: ParamCall[] = [];
  constructor(v = 0) {
    this.value = v;
  }
  setValueAtTime(value: number, time: number): void {
    this.calls.push({ op: "set", value, time });
    this.value = value;
  }
  linearRampToValueAtTime(value: number, time: number): void {
    this.calls.push({ op: "linear", value, time });
    this.value = value;
  }
  exponentialRampToValueAtTime(value: number, time: number): void {
    this.calls.push({ op: "exp", value, time });
    this.value = value;
  }
  setTargetAtTime(value: number, time: number, c: number): void {
    this.calls.push({ op: "target", value, time: time + c });
    this.value = value;
  }
  cancelScheduledValues(time: number): void {
    this.calls.push({ op: "cancel", value: Number.NaN, time });
  }
  /** the last value scheduled */
  get last(): number {
    const c = [...this.calls].reverse().find((x) => x.op !== "cancel");
    return c ? c.value : this.value;
  }
}

class FakeNode implements NodeLike {
  out: unknown[] = [];
  connect(t: unknown): unknown {
    this.out.push(t);
    return t;
  }
  disconnect(): void {
    this.out = [];
  }
}

export class FakeGain extends FakeNode implements GainLike {
  gain = new FakeParam(1);
}

export class FakeOsc extends FakeNode {
  type: OscillatorType = "sine";
  frequency = new FakeParam(440);
  detune = new FakeParam(0);
  started: number[] = [];
  stopped: number[] = [];
  start(t = 0): void {
    this.started.push(t);
  }
  stop(t = 0): void {
    this.stopped.push(t);
  }
}

export class FakeFilter extends FakeNode {
  type: BiquadFilterType = "lowpass";
  frequency = new FakeParam(350);
  Q = new FakeParam(1);
}

export class FakeSource extends FakeNode {
  buffer: BufferLike | null = null;
  loop = false;
  start(): void {}
  stop(): void {}
}

export class FakeContext implements ContextLike {
  currentTime = 0;
  sampleRate = 8000;
  state = "suspended";
  destination = new FakeNode();
  gains: FakeGain[] = [];
  oscs: FakeOsc[] = [];
  filters: FakeFilter[] = [];
  media: unknown[] = [];
  resumes = 0;
  suspends = 0;
  createGain(): FakeGain {
    const g = new FakeGain();
    this.gains.push(g);
    return g;
  }
  createOscillator(): FakeOsc {
    const o = new FakeOsc();
    this.oscs.push(o);
    return o;
  }
  createBiquadFilter(): FakeFilter {
    const f = new FakeFilter();
    this.filters.push(f);
    return f;
  }
  createBuffer(_c: number, length: number): BufferLike {
    const data = new Float32Array(length);
    return { getChannelData: () => data };
  }
  createBufferSource(): FakeSource {
    return new FakeSource();
  }
  createMediaElementSource(media: never): NodeLike {
    this.media.push(media);
    return new FakeNode();
  }
  resume(): Promise<void> {
    this.resumes++;
    this.state = "running";
    return Promise.resolve();
  }
  suspend(): Promise<void> {
    this.suspends++;
    this.state = "suspended";
    return Promise.resolve();
  }
}

/** Manual timers: run them by advancing the clock. */
export class FakeTimers implements Timers {
  now = 0;
  private next = 1;
  private queue = new Map<number, { at: number; fn: () => void }>();
  set(fn: () => void, ms: number): number {
    const id = this.next++;
    this.queue.set(id, { at: this.now + ms, fn });
    return id;
  }
  clear(id: number): void {
    this.queue.delete(id);
  }
  advance(ms: number): void {
    const end = this.now + ms;
    for (;;) {
      let first: [number, { at: number; fn: () => void }] | null = null;
      for (const e of this.queue) if (e[1].at <= end && (!first || e[1].at < first[1].at)) first = e;
      if (!first) break;
      this.queue.delete(first[0]);
      this.now = first[1].at;
      first[1].fn();
    }
    this.now = end;
  }
  get pending(): number {
    return this.queue.size;
  }
}

export class FakeAudio implements AudioElementLike {
  src = "";
  currentTime = 0;
  preload = "";
  paused = true;
  plays = 0;
  failPlay = false;
  private listeners = new Map<string, (() => void)[]>();
  play(): Promise<void> {
    this.plays++;
    if (this.failPlay) return Promise.reject(new Error("blocked"));
    this.paused = false;
    return Promise.resolve();
  }
  pause(): void {
    this.paused = true;
  }
  addEventListener(type: string, fn: () => void): void {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn]);
  }
  fire(type: "ended" | "error" | "timeupdate"): void {
    for (const fn of this.listeners.get(type) ?? []) fn();
  }
}

/** Let pending promise callbacks run. */
export async function flush(): Promise<void> {
  for (let i = 0; i < 5; i++) await Promise.resolve();
}
