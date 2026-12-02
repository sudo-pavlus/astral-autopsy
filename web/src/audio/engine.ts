/**
 * The synthesized sound of the theatre (design "Sound"): a dark drone and a few sparse cues,
 * all made with the Web Audio API (no audio files, no network). The narrator's media element is
 * routed through the same master gain.
 *
 * Graph:
 *   voices (3 oscillators) -> low-pass -> swell -> drone bus -> duck -> master -> destination
 *   noise loop -> band-pass -> air gain -> drone bus
 *   LFO -> depth -> low-pass frequency;  LFO -> depth -> swell gain
 *   cues -> cue bus -> master;  media element -> narration fade -> narration bus -> master
 *
 * The context is created only by start(), which the controller calls inside a visitor gesture.
 * Every level change is a ramp, so nothing clicks.
 */
import { mulberry32 } from "../motion";
import * as K from "./constants";
import type { BufferLike, ContextLike, CueKind, FilterLike, GainLike, OscLike, ParamLike, Timers } from "./types";

export interface EngineDeps {
  createContext: () => ContextLike;
  /** a monotonic clock in ms, for the cue throttles */
  now: () => number;
  timers: Timers;
}

interface Graph {
  master: GainLike;
  duck: GainLike;
  voices: { osc: OscLike; gain: GainLike }[];
  filter: FilterLike;
  air: GainLike;
  filterDepth: GainLike;
  swellDepth: GainLike;
  cues: GainLike;
  narration: GainLike;
  narrationFade: GainLike;
  noise: BufferLike;
}

const GROUP: Record<CueKind, keyof typeof K.THROTTLE_MS> = {
  toll: "toll",
  tollDeep: "toll",
  chime: "chime",
  thud: "thud",
  shimmer: "shimmer",
};

/** Move a parameter to a value from now on, cancelling what was scheduled, with no jump. */
function rampTo(p: ParamLike, value: number, t: number, seconds: number): void {
  p.cancelScheduledValues(t);
  p.setValueAtTime(p.value, t);
  if (seconds <= 0) p.setValueAtTime(value, t);
  else p.linearRampToValueAtTime(value, t + seconds);
}

/** Glide towards a value with a time constant (~95 % after `seconds`). */
function glideTo(p: ParamLike, value: number, t: number, seconds: number): void {
  p.cancelScheduledValues(t);
  p.setValueAtTime(p.value, t);
  p.setTargetAtTime(value, t, Math.max(0.01, seconds / 3));
}

export class SoundEngine {
  private ctx: ContextLike | null = null;
  private g: Graph | null = null;
  private enabled = false;
  private hidden = false;
  private reduced = false;
  private act: string = K.DEFAULT_ACT;
  private ducked = false;
  private suspendTimer = 0;
  private readonly last = new Map<string, number>();
  private attached = new WeakSet<object>();

  constructor(private readonly deps: EngineDeps) {}

  /** The context, or null before the first start() (tests and the controller read this). */
  get context(): ContextLike | null {
    return this.ctx;
  }

  /** True while sound may be heard: started, not stopped, tab visible. */
  get running(): boolean {
    return this.enabled && !this.hidden && this.ctx !== null;
  }

  /** Create the context on first use (inside a gesture), resume it and fade in. */
  start(): void {
    if (!this.ctx) {
      this.ctx = this.deps.createContext();
      this.g = this.build(this.ctx);
    }
    this.enabled = true;
    this.cancelSuspend();
    if (!this.hidden) this.wake();
  }

  /** Fade to silence, then suspend the context. */
  stop(): void {
    this.enabled = false;
    this.sleep(K.FADE_OUT_S);
  }

  setHidden(hidden: boolean): void {
    if (hidden === this.hidden) return;
    this.hidden = hidden;
    if (!this.ctx) return;
    if (hidden) this.sleep(K.HIDDEN_FADE_S);
    else if (this.enabled) {
      this.cancelSuspend();
      this.wake();
    }
  }

  setReduced(reduced: boolean): void {
    this.reduced = reduced;
    if (!this.ctx || !this.g) return;
    const t = this.ctx.currentTime;
    glideTo(this.g.filterDepth.gain, reduced ? 0 : K.SWELL_FILTER_DEPTH, t, K.SWELL_SETTLE_S);
    glideTo(this.g.swellDepth.gain, reduced ? 0 : K.SWELL_DEPTH, t, K.SWELL_SETTLE_S);
  }

  /** Crossfade the drone to the colour of an act (~2 s). */
  setAct(act: string): void {
    this.act = K.ACT_COLOURS[act] ? act : this.act;
    if (!this.ctx || !this.g) return;
    this.colour(this.ctx.currentTime, K.ACT_XFADE_S);
  }

  /** Lower the drone by about 10 dB while the narrator speaks. */
  duck(on: boolean): void {
    if (on === this.ducked) return;
    this.ducked = on;
    if (!this.ctx || !this.g) return;
    rampTo(this.g.duck.gain, on ? K.DUCK_LEVEL : 1, this.ctx.currentTime, on ? K.DUCK_DOWN_S : K.DUCK_UP_S);
  }

  get isDucked(): boolean {
    return this.ducked;
  }

  /** Route a media element (the narrator) through the master gain; once per element. */
  attachMedia(media: object): void {
    if (!this.ctx || !this.g || this.attached.has(media)) return;
    this.attached.add(media);
    this.ctx.createMediaElementSource(media as never).connect(this.g.narrationFade);
  }

  /** Fade the narration to a level (0..1) over ms. */
  narrationLevel(level: number, ms: number): void {
    if (!this.ctx || !this.g) return;
    rampTo(this.g.narrationFade.gain, level, this.ctx.currentTime, ms / 1000);
  }

  /**
   * Play a cue if sound is running, the cue's throttle allows it, and Reduced-motion mode does not
   * exclude it (only tolls remain then). Returns whether it sounded.
   */
  cue(kind: CueKind): boolean {
    if (!this.running || !this.ctx || !this.g) return false;
    if (this.reduced && kind !== "toll" && kind !== "tollDeep") return false;
    const group = GROUP[kind];
    const now = this.deps.now();
    const prev = this.last.get(group);
    if (prev !== undefined && now - prev < K.THROTTLE_MS[group]) return false;
    this.last.set(group, now);
    const t = this.ctx.currentTime + 0.02;
    if (kind === "toll") this.bell(t, K.TOLL_HZ);
    else if (kind === "tollDeep") this.bell(t, K.TOLL_DEEP_HZ);
    else if (kind === "chime") this.chime(t);
    else if (kind === "thud") this.thud(t);
    else this.shimmer(t);
    return true;
  }

  // ---------------------------------------------------------------- internals

  private wake(): void {
    if (!this.ctx || !this.g) return;
    void this.ctx.resume().catch(() => undefined);
    rampTo(this.g.master.gain, 1, this.ctx.currentTime, K.FADE_IN_S);
  }

  private sleep(seconds: number): void {
    if (!this.ctx || !this.g) return;
    rampTo(this.g.master.gain, 0, this.ctx.currentTime, seconds);
    this.cancelSuspend();
    this.suspendTimer = this.deps.timers.set(() => {
      this.suspendTimer = 0;
      if (this.running) return;
      void this.ctx?.suspend().catch(() => undefined);
    }, seconds * 1000 + K.SUSPEND_GRACE_MS);
  }

  private cancelSuspend(): void {
    if (this.suspendTimer) this.deps.timers.clear(this.suspendTimer);
    this.suspendTimer = 0;
  }

  private colour(t: number, seconds: number): void {
    const g = this.g;
    if (!g) return;
    const c = K.ACT_COLOURS[this.act] ?? K.ACT_COLOURS[K.DEFAULT_ACT]!;
    glideTo(g.filter.frequency, c.cutoff, t, seconds);
    g.voices.forEach((v, i) => glideTo(v.gain.gain, c.voices[i] ?? 0, t, seconds));
    glideTo(g.air.gain, c.air, t, seconds);
  }

  private build(ctx: ContextLike): Graph {
    const t = ctx.currentTime;
    const gain = (v: number): GainLike => {
      const n = ctx.createGain();
      n.gain.setValueAtTime(v, t);
      n.gain.value = v;
      return n;
    };
    const master = gain(0);
    master.connect(ctx.destination);
    const duck = gain(1);
    duck.connect(master);
    const droneBus = gain(K.DRONE_BUS);
    droneBus.connect(duck);

    // voices -> low-pass -> swell -> drone bus
    const swell = gain(K.SWELL_BASE);
    swell.connect(droneBus);
    const filter = ctx.createBiquadFilter();
    filter.type = "lowpass";
    filter.Q.setValueAtTime(K.DRONE_Q, t);
    filter.frequency.setValueAtTime(K.ACT_COLOURS[K.DEFAULT_ACT]!.cutoff, t);
    filter.connect(swell);
    const voices = K.DRONE_FREQS.map((f, i) => {
      const osc = ctx.createOscillator();
      osc.type = K.DRONE_TYPES[i] ?? "sine";
      osc.frequency.setValueAtTime(f, t);
      osc.detune.setValueAtTime(K.DRONE_DETUNE[i] ?? 0, t);
      const g = gain(0);
      osc.connect(g);
      g.connect(filter);
      osc.start(t);
      return { osc, gain: g };
    });

    // the very slow swell (no swell in Reduced-motion mode)
    const filterLfo = ctx.createOscillator();
    filterLfo.type = "sine";
    filterLfo.frequency.setValueAtTime(K.SWELL_FILTER_HZ, t);
    const filterDepth = gain(this.reduced ? 0 : K.SWELL_FILTER_DEPTH);
    filterLfo.connect(filterDepth);
    filterDepth.connect(filter.frequency);
    filterLfo.start(t);
    const gainLfo = ctx.createOscillator();
    gainLfo.type = "sine";
    gainLfo.frequency.setValueAtTime(K.SWELL_GAIN_HZ, t);
    const swellDepth = gain(this.reduced ? 0 : K.SWELL_DEPTH);
    gainLfo.connect(swellDepth);
    swellDepth.connect(swell.gain);
    gainLfo.start(t);

    // air: a seeded noise loop through a band-pass (the site's seeded PRNG, never global randomness)
    const len = Math.max(1, Math.round(ctx.sampleRate * K.NOISE_SECONDS));
    const noise = ctx.createBuffer(1, len, ctx.sampleRate);
    const data = noise.getChannelData(0);
    const rnd = mulberry32(K.NOISE_SEED);
    for (let i = 0; i < data.length; i++) data[i] = rnd() * 2 - 1;
    const src = ctx.createBufferSource();
    src.buffer = noise;
    src.loop = true;
    const band = ctx.createBiquadFilter();
    band.type = "bandpass";
    band.frequency.setValueAtTime(K.AIR_CENTRE, t);
    band.Q.setValueAtTime(K.AIR_Q, t);
    const air = gain(0);
    src.connect(band);
    band.connect(air);
    air.connect(droneBus);
    src.start(t);

    const cues = gain(K.CUE_BUS);
    cues.connect(master);
    const narration = gain(K.NARRATION_BUS);
    narration.connect(master);
    const narrationFade = gain(1);
    narrationFade.connect(narration);

    this.g = { master, duck, voices, filter, air, filterDepth, swellDepth, cues, narration, narrationFade, noise };
    // the act colour fades in with the master
    this.colour(t, K.ACT_XFADE_S);
    if (this.ducked) duck.gain.setValueAtTime(K.DUCK_LEVEL, t);
    return this.g;
  }

  /** One sine partial with a click-free attack and an exponential decay. */
  private partial(t: number, freq: number, amp: number, attack: number, decay: number, out: GainLike | FilterLike): void {
    const ctx = this.ctx!;
    const osc = ctx.createOscillator();
    osc.type = "sine";
    osc.frequency.setValueAtTime(freq, t);
    const env = ctx.createGain();
    env.gain.setValueAtTime(0, t);
    env.gain.linearRampToValueAtTime(amp, t + attack);
    env.gain.exponentialRampToValueAtTime(K.SILENT, t + attack + decay);
    osc.connect(env);
    env.connect(out);
    osc.start(t);
    osc.stop(t + attack + decay + 0.05);
  }

  private bell(t: number, f0: number): void {
    const sum = K.BELL_PARTIALS.reduce((s, p) => s + p[1], 0);
    for (const [ratio, amp, decay] of K.BELL_PARTIALS) {
      this.partial(t, f0 * ratio, (amp / sum) * K.TOLL_LEVEL, K.ATTACK_S, decay, this.g!.cues);
    }
  }

  private chime(t: number): void {
    for (const [f, amp] of K.CHIME_PARTIALS) this.partial(t, f, amp * K.CHIME_LEVEL, K.ATTACK_S, K.CHIME_DECAY_S, this.g!.cues);
  }

  private thud(t: number): void {
    const ctx = this.ctx!;
    const g = this.g!;
    const muffle = ctx.createBiquadFilter();
    muffle.type = "lowpass";
    muffle.frequency.setValueAtTime(K.THUD_LOWPASS, t);
    muffle.connect(g.cues);
    const osc = ctx.createOscillator();
    osc.type = "sine";
    osc.frequency.setValueAtTime(K.THUD_FROM_HZ, t);
    osc.frequency.exponentialRampToValueAtTime(K.THUD_TO_HZ, t + K.THUD_DROP_S);
    const env = ctx.createGain();
    env.gain.setValueAtTime(0, t);
    env.gain.linearRampToValueAtTime(K.THUD_TONE * K.THUD_LEVEL, t + K.ATTACK_S);
    env.gain.exponentialRampToValueAtTime(K.SILENT, t + K.ATTACK_S + K.THUD_DECAY_S);
    osc.connect(env);
    env.connect(muffle);
    osc.start(t);
    osc.stop(t + K.THUD_DECAY_S + 0.1);
    // the knock: a short slice of the noise loop, low-passed hard
    const src = ctx.createBufferSource();
    src.buffer = g.noise;
    const knockLp = ctx.createBiquadFilter();
    knockLp.type = "lowpass";
    knockLp.frequency.setValueAtTime(K.THUD_KNOCK_LOWPASS, t);
    const knockEnv = ctx.createGain();
    knockEnv.gain.setValueAtTime(0, t);
    knockEnv.gain.linearRampToValueAtTime(K.THUD_KNOCK * K.THUD_LEVEL, t + K.ATTACK_S);
    knockEnv.gain.exponentialRampToValueAtTime(K.SILENT, t + K.ATTACK_S + K.THUD_KNOCK_DECAY_S);
    src.connect(knockLp);
    knockLp.connect(knockEnv);
    knockEnv.connect(muffle);
    src.start(t, 0);
    src.stop(t + K.THUD_KNOCK_DECAY_S + 0.05);
  }

  private shimmer(t: number): void {
    const amp = K.SHIMMER_LEVEL / K.SHIMMER_FREQS.length;
    K.SHIMMER_FREQS.forEach((f, i) => this.partial(t + i * K.SHIMMER_STAGGER_S, f, amp, K.SHIMMER_ATTACK_S, K.SHIMMER_DECAY_S, this.g!.cues));
  }
}
