/**
 * Sound design constants (design "Sound"). Audio gains, frequencies and durations live here, not in
 * tokens.css: they are not CSS values. Times are in seconds unless the name ends in _MS.
 *
 * Levels: the synthesized bed and cues are scaled so that their sum of partial amplitudes times
 * the bus gain stays at or below SYNTH_PEAK (about -24 dBFS). This is a bound by construction,
 * not a measurement.
 */

/** -24 dBFS as a linear amplitude. */
export const SYNTH_PEAK = 0.063;

// ---------- master envelope
export const FADE_IN_S = 0.6;
export const FADE_OUT_S = 0.3;
/** fade before the context is suspended because the tab went hidden */
export const HIDDEN_FADE_S = 0.1;
/** extra time after a fade before suspend(), so the ramp has reached zero */
export const SUSPEND_GRACE_MS = 30;

// ---------- the drone
/** A1, E2, A2 (Hz) */
export const DRONE_FREQS = [55, 82.41, 110] as const;
export const DRONE_TYPES: readonly OscillatorType[] = ["sawtooth", "sawtooth", "triangle"];
/** detune in cents, so the voices beat slowly against each other */
export const DRONE_DETUNE = [0, 4, -5] as const;
/** Largest sum of voice gains in ACT_COLOURS (astrologer: 1.11) plus the air; the bus divides by it. */
export const DRONE_HEADROOM = 1.16;
export const DRONE_BUS = SYNTH_PEAK / DRONE_HEADROOM;
export const DRONE_Q = 0.7;
/** the slow swell: filter cutoff and level, two unrelated very slow LFOs */
export const SWELL_FILTER_HZ = 0.031;
export const SWELL_FILTER_DEPTH = 90;
export const SWELL_GAIN_HZ = 0.019;
export const SWELL_BASE = 0.85;
export const SWELL_DEPTH = 0.15;
/** time for LFO depths to settle when Reduced-motion mode changes */
export const SWELL_SETTLE_S = 0.5;
/** band-passed noise "air" */
export const AIR_CENTRE = 2400;
export const AIR_Q = 0.8;
export const NOISE_SECONDS = 2;
export const NOISE_SEED = 0x5eed1e;
/** crossfade between act colours: ~95 % of the way after this time */
export const ACT_XFADE_S = 2;

export interface ActColour {
  /** low-pass cutoff (Hz) */
  cutoff: number;
  /** gains of the A1, E2 and A2 voices */
  voices: readonly [number, number, number];
  /** gain of the noise air */
  air: number;
}

export const ACT_COLOURS: Record<string, ActColour> = {
  opening: { cutoff: 360, voices: [0.5, 0.32, 0.18], air: 0.022 },
  summoning: { cutoff: 380, voices: [0.5, 0.32, 0.2], air: 0.026 },
  // a little warmer: more of the upper voice, a more open filter
  astrologer: { cutoff: 520, voices: [0.45, 0.36, 0.3], air: 0.018 },
  machine: { cutoff: 430, voices: [0.42, 0.3, 0.26], air: 0.03 },
  // colder and thinner: little bass, a darker filter, more air
  chance: { cutoff: 300, voices: [0.22, 0.3, 0.12], air: 0.045 },
  // the lowest: the A1 voice, almost nothing above it
  autopsy: { cutoff: 220, voices: [0.62, 0.26, 0.06], air: 0.014 },
  // a long night watch: low and still, a little air
  vigil: { cutoff: 260, voices: [0.52, 0.28, 0.1], air: 0.03 },
  closing: { cutoff: 330, voices: [0.48, 0.28, 0.14], air: 0.02 },
};
export const DEFAULT_ACT = "opening";

// ---------- ducking under the narrator
/** -10 dB */
export const DUCK_LEVEL = 0.316;
export const DUCK_DOWN_S = 0.3;
export const DUCK_UP_S = 0.8;

// ---------- narration
/**
 * The narration MP3s are loudness-normalised offline (-20 LUFS, true peak -3 dBFS). This bus gain
 * puts the voice peaks near -12 dBFS: above the bed, still quiet.
 */
export const NARRATION_BUS = 0.35;
export const NARRATION_FADE_MS = 300;
/** another act was entered: the current narration may go on this long, then fades out */
export const NARRATION_LEAVE_MS = 4000;

// ---------- cues
export const CUE_BUS = SYNTH_PEAK;
/** minimum time between two cues of the same group */
export const THROTTLE_MS = {
  toll: 1500,
  chime: 250,
  thud: 1000,
  shimmer: 1500,
} as const;

/** a click-free attack */
export const ATTACK_S = 0.008;
/** exponential ramps end here instead of 0 */
export const SILENT = 0.0001;

/** Bell partials: [ratio to the strike tone, amplitude, decay seconds]. Inharmonic, minor-third bell. */
export const BELL_PARTIALS: readonly (readonly [number, number, number])[] = [
  [0.5, 0.35, 7.0], // hum
  [1, 0.3, 5.5], // strike
  [1.183, 0.14, 4.0], // minor third
  [1.506, 0.1, 3.2], // fifth
  [2.0, 0.12, 3.0], // nominal
  [2.514, 0.06, 2.2],
  [2.662, 0.05, 2.0],
  [3.011, 0.04, 1.6],
];
/** G2 for a certificate, D2 (deeper) for the family banner */
export const TOLL_HZ = 98;
export const TOLL_DEEP_HZ = 73.42;
export const TOLL_LEVEL = 1;

/** E6 and B6, soft */
export const CHIME_PARTIALS: readonly (readonly [number, number])[] = [
  [1318.5, 0.6],
  [1975.5, 0.4],
];
export const CHIME_DECAY_S = 1.1;
export const CHIME_LEVEL = 0.4;

/** a low sine that drops in pitch, under a muffling low-pass, with a short noise knock */
export const THUD_FROM_HZ = 70;
export const THUD_TO_HZ = 38;
export const THUD_DROP_S = 0.3;
export const THUD_DECAY_S = 0.45;
export const THUD_LOWPASS = 400;
export const THUD_KNOCK_LOWPASS = 180;
export const THUD_KNOCK_DECAY_S = 0.2;
export const THUD_TONE = 0.65;
export const THUD_KNOCK = 0.35;
export const THUD_LEVEL = 0.8;

/** glassy: four high sines entering one after another */
export const SHIMMER_FREQS = [2093, 2637, 3136, 3951] as const;
export const SHIMMER_STAGGER_S = 0.07;
export const SHIMMER_ATTACK_S = 0.08;
export const SHIMMER_DECAY_S = 1.6;
export const SHIMMER_LEVEL = 0.25;
