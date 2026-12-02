/**
 * The narrator (design "Sound", Req 26.6-26.10): pre-rendered MP3s with caption cues, listed in
 * narration/index.json. The browser only plays them; speechSynthesis is never used.
 *
 * - Plays only while sound is on; each section's narration starts at most once per visit, when
 *   its act is entered. Never two at once: one media element.
 * - Entering another act while one plays lets it go on for NARRATION_LEAVE_MS, then fades it out
 *   and starts the new act's narration (if it has not played yet).
 * - Skip fades out and stops; Replay restarts the current act's narration.
 * - Captions follow the cues; without captions a narration does not play (sound never carries
 *   information that is not on screen).
 * - A missing or broken index, caption file or MP3 leaves the site silent (one debug line).
 */
import { NARRATION_FADE_MS, NARRATION_LEAVE_MS } from "./constants";
import type { AudioElementLike, Timers } from "./types";

export interface Cue {
  start: number;
  end: number;
  text: string;
}

export interface NarrationSection {
  src: string;
  captions: string;
}

export interface NarrationIndex {
  sections: Record<string, NarrationSection>;
}

export interface NarrationSink {
  attachMedia(media: object): void;
  narrationLevel(level: number, ms: number): void;
  duck(on: boolean): void;
}

export type NarratorStatus = "idle" | "loading" | "playing" | "done" | "unavailable";

export interface NarratorView {
  /** the control and captions are shown */
  visible: boolean;
  act: string | null;
  /** state of the one narration channel (it may still be finishing the previous act) */
  status: NarratorStatus;
  caption: string | null;
  /** this act's narration has already started once in this visit */
  played: boolean;
  /** the section whose voice is playing now (the captions belong to it), or null */
  playing: string | null;
}

export interface NarratorDeps {
  /** folder of the narration files, relative to the page, ending in "/" */
  base: string;
  /** resolves to the parsed JSON, rejects on any failure */
  fetchJson(url: string): Promise<unknown>;
  createAudio(): AudioElementLike;
  sink: NarrationSink;
  timers: Timers;
  onView(view: NarratorView): void;
  log(message: string): void;
}

const FILE = /^[a-z0-9_-]+\.(mp3|json)$/;

function isObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

/** Validate index.json; null when it is not usable. File names must be plain names in the folder. */
export function parseIndex(raw: unknown): NarrationIndex | null {
  if (!isObject(raw) || !isObject(raw["sections"])) return null;
  const sections: Record<string, NarrationSection> = {};
  for (const [id, s] of Object.entries(raw["sections"])) {
    if (!isObject(s)) continue;
    const src = s["src"];
    const captions = s["captions"];
    if (typeof src === "string" && typeof captions === "string" && FILE.test(src) && FILE.test(captions)) sections[id] = { src, captions };
  }
  return Object.keys(sections).length > 0 ? { sections } : null;
}

/** Validate a caption file; null when it is not usable. */
export function parseCaptions(raw: unknown): Cue[] | null {
  if (!isObject(raw) || !Array.isArray(raw["cues"])) return null;
  const cues: Cue[] = [];
  for (const c of raw["cues"]) {
    if (!isObject(c)) return null;
    const { start, end, text } = c;
    if (typeof start !== "number" || typeof end !== "number" || typeof text !== "string" || !(end >= start)) return null;
    cues.push({ start, end, text });
  }
  return cues.length > 0 ? cues : null;
}

/**
 * The caption shown at time t: the cue that contains t, or the last cue already begun while
 * in the short gap before the next one (so the line does not flicker between sentences).
 */
export function cueAt(cues: readonly Cue[], t: number): string | null {
  let shown: string | null = null;
  for (const c of cues) {
    if (t < c.start) break;
    shown = c.text;
  }
  return shown;
}

export class Narrator {
  private enabled = false;
  private hidden = false;
  private index: NarrationIndex | null = null;
  private indexState: "none" | "loading" | "ready" | "failed" = "none";
  private act: string | null = null;
  private readonly played = new Set<string>();
  private status: NarratorStatus = "idle";
  private playingId: string | null = null;
  private cues: Cue[] = [];
  private caption: string | null = null;
  private pending: string | null = null;
  private leaveTimer = 0;
  private fadeTimer = 0;
  private token = 0;
  private audio: AudioElementLike | null = null;
  private pausedForHidden = false;

  constructor(private readonly deps: NarratorDeps) {}

  get view(): NarratorView {
    const has = this.act !== null && this.index?.sections[this.act] !== undefined;
    return {
      visible: this.enabled && has,
      act: this.act,
      status: this.status,
      caption: this.enabled ? this.caption : null,
      played: this.act !== null && this.played.has(this.act),
      playing: this.enabled && this.status === "playing" ? this.playingId : null,
    };
  }

  setEnabled(on: boolean): void {
    if (on === this.enabled) return;
    this.enabled = on;
    if (!on) {
      this.halt();
      this.emit();
      return;
    }
    this.emit();
    void this.ensureIndex().then(() => {
      if (this.enabled && this.act) this.maybeStart(this.act);
      this.emit();
    });
  }

  /** The visitor entered a section (its heading reached the upper third of the viewport). */
  enterAct(id: string): void {
    if (id === this.act) return;
    this.act = id;
    if (this.enabled && this.index) this.maybeStart(id);
    this.emit();
  }

  /**
   * The houses: the visitor left a room for the hub (section `id`). Unlike enterAct there is no
   * grace period: the room's narration fades out now, and the hub's own narration may then play
   * once (if it has not played in this visit).
   */
  cutTo(id: string): void {
    this.act = id;
    const busy = this.status === "playing" || this.status === "loading";
    if (busy && this.playingId === id) {
      this.emit();
      return;
    }
    if (!busy) {
      if (this.enabled && this.index) this.maybeStart(id);
      this.emit();
      return;
    }
    this.clearLeave();
    this.pending = id;
    if (this.status === "loading") {
      this.token++;
      this.finish("done");
      this.startPending();
      return;
    }
    this.fadeOut(() => this.startPending());
    this.emit();
  }

  skip(): void {
    if (this.status !== "playing" && this.status !== "loading") return;
    this.pending = null;
    this.clearLeave();
    this.token++;
    if (this.status === "loading") {
      this.status = "done";
      this.emit();
      return;
    }
    this.fadeOut(() => undefined);
  }

  replay(): void {
    const id = this.act;
    if (!this.enabled || !id || !this.index?.sections[id]) return;
    this.pending = null;
    this.clearLeave();
    this.clearFade();
    this.token++;
    this.audio?.pause();
    void this.start(id);
  }

  /** The tab went hidden or came back: pause and resume the voice with it. */
  setHidden(hidden: boolean): void {
    this.hidden = hidden;
    if (hidden && this.status === "playing" && this.audio) {
      this.audio.pause();
      this.pausedForHidden = true;
    } else if (!hidden && this.pausedForHidden) {
      this.pausedForHidden = false;
      if (this.status === "playing" && this.enabled) this.audio?.play().catch(() => this.fail("narration could not resume"));
    }
  }

  // ---------------------------------------------------------------- internals

  private emit(): void {
    this.deps.onView(this.view);
  }

  private async ensureIndex(): Promise<void> {
    if (this.indexState === "ready" || this.indexState === "failed" || this.indexState === "loading") return;
    this.indexState = "loading";
    try {
      this.index = parseIndex(await this.deps.fetchJson(`${this.deps.base}index.json`));
    } catch {
      this.index = null;
    }
    this.indexState = this.index ? "ready" : "failed";
    if (!this.index) this.deps.log("narration index missing or invalid; the narrator stays silent");
  }

  private maybeStart(id: string): void {
    if (this.played.has(id) || !this.index?.sections[id]) return;
    if (this.status === "playing" || this.status === "loading") {
      if (this.playingId === id) return;
      this.pending = id;
      this.armLeave();
      return;
    }
    void this.start(id);
  }

  private armLeave(): void {
    if (this.leaveTimer) return;
    this.leaveTimer = this.deps.timers.set(() => {
      this.leaveTimer = 0;
      if (this.status === "playing") this.fadeOut(() => this.startPending());
      else this.startPending();
    }, NARRATION_LEAVE_MS);
  }

  private clearLeave(): void {
    if (this.leaveTimer) this.deps.timers.clear(this.leaveTimer);
    this.leaveTimer = 0;
  }

  private clearFade(): void {
    if (this.fadeTimer) this.deps.timers.clear(this.fadeTimer);
    this.fadeTimer = 0;
  }

  private startPending(): void {
    const p = this.pending;
    this.pending = null;
    if (p && this.enabled && !this.played.has(p) && this.status !== "playing" && this.status !== "loading") void this.start(p);
  }

  private ensureAudio(): AudioElementLike {
    if (this.audio) return this.audio;
    const a = this.deps.createAudio();
    a.preload = "auto";
    a.addEventListener("timeupdate", () => this.onTime());
    a.addEventListener("ended", () => this.onEnded());
    a.addEventListener("error", () => {
      if (this.status === "playing") this.fail("a narration file could not be played");
    });
    this.audio = a;
    return a;
  }

  private async start(id: string): Promise<void> {
    const section = this.index?.sections[id];
    if (!section) return;
    const my = ++this.token;
    this.clearFade();
    this.played.add(id);
    this.playingId = id;
    this.status = "loading";
    this.cues = [];
    this.caption = null;
    this.emit();
    let cues: Cue[] | null = null;
    try {
      cues = parseCaptions(await this.deps.fetchJson(`${this.deps.base}${section.captions}`));
    } catch {
      cues = null;
    }
    if (my !== this.token || !this.enabled) return;
    if (!cues) {
      this.status = "unavailable";
      this.playingId = null;
      this.deps.log(`captions for "${id}" missing or invalid; that narration stays silent`);
      this.emit();
      this.startPending();
      return;
    }
    this.cues = cues;
    const a = this.ensureAudio();
    this.deps.sink.attachMedia(a);
    a.src = `${this.deps.base}${section.src}`;
    a.currentTime = 0;
    this.deps.sink.narrationLevel(1, 0);
    this.deps.sink.duck(true);
    this.status = "playing";
    this.caption = cueAt(cues, 0);
    this.emit();
    if (this.hidden) {
      this.pausedForHidden = true;
      return;
    }
    a.play().catch(() => {
      if (my === this.token) this.fail("a narration file could not be played");
    });
  }

  private onTime(): void {
    if (this.status !== "playing" || !this.audio) return;
    const next = cueAt(this.cues, this.audio.currentTime);
    if (next !== this.caption) {
      this.caption = next;
      this.emit();
    }
  }

  private onEnded(): void {
    if (this.status !== "playing") return;
    this.finish("done");
    this.clearLeave();
    this.startPending();
  }

  private finish(status: NarratorStatus): void {
    this.status = status;
    this.playingId = null;
    this.caption = null;
    this.cues = [];
    this.deps.sink.duck(false);
    this.emit();
  }

  private fadeOut(then: () => void): void {
    const my = ++this.token;
    this.deps.sink.narrationLevel(0, NARRATION_FADE_MS);
    this.clearFade();
    this.fadeTimer = this.deps.timers.set(() => {
      this.fadeTimer = 0;
      if (my !== this.token) return;
      this.audio?.pause();
      this.finish("done");
      then();
    }, NARRATION_FADE_MS + 20);
  }

  private fail(message: string): void {
    this.deps.log(message);
    this.audio?.pause();
    this.finish("unavailable");
    this.startPending();
  }

  /** Sound was turned off: stop at once (the master gain is already fading). */
  private halt(): void {
    this.token++;
    this.clearLeave();
    this.clearFade();
    this.pending = null;
    this.pausedForHidden = false;
    this.audio?.pause();
    if (this.status === "playing" || this.status === "loading") this.finish("done");
    this.caption = null;
  }
}
