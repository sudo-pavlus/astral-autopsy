/**
 * Play, pause, jump to end and follow-the-scroll controls for a playhead (Req 5.6, 18.2).
 *
 * The playhead position is a frame index in [0, frames - 1] (a day index in act 2, a batch index
 * of the cloud reveal in act 4). It is animation state only; nothing here is a result.
 *
 * - "scroll" mode: the act's scroll progress sets the frame (setFromScroll).
 * - "manual" mode: entered by Play, Pause or Jump to end; scrolling no longer moves the frame
 *   until the visitor presses "Follow the scroll".
 * - Play runs a requestAnimationFrame loop started by the visitor (Req 18.6) and stops at the end.
 */
import { el } from "../el";

export type PlaybackMode = "scroll" | "manual";

export interface PlaybackOptions {
  /** accessible name of the control group */
  label: string;
  /** number of frames */
  frames: number;
  /** time a full play from frame 0 to the end takes */
  durationMs: number;
  onFrame: (frame: number) => void;
  /** offer the "Follow the scroll" button (acts whose playhead follows scrolling) */
  followsScroll: boolean;
}

export interface Playback {
  readonly root: HTMLElement;
  readonly frame: number;
  readonly mode: PlaybackMode;
  /** true while Play runs (the visitor started it); false while scrolling or paused */
  readonly playing: boolean;
  setFrames(frames: number): void;
  setFromScroll(frame: number): void;
  jumpTo(frame: number): void;
  play(): void;
  pause(): void;
  destroy(): void;
}

function button(cls: string, icon: string, text: string): HTMLButtonElement {
  return el(
    "button",
    { class: `button transport__button ${cls}`, type: "button" },
    el("span", { class: `transport__icon transport__icon--${icon}`, "aria-hidden": "true" }),
    el("span", { class: "transport__label" }, text),
  );
}

export function createPlayback(opts: PlaybackOptions): Playback {
  let frames = Math.max(1, opts.frames);
  let frame = 0;
  let mode: PlaybackMode = opts.followsScroll ? "scroll" : "manual";
  let lastScroll = 0;
  let raf = 0;
  let startedAt = 0;

  const playBtn = button("transport__play", "play", "Play");
  const endBtn = button("transport__end", "end", "Jump to end");
  const followBtn = opts.followsScroll ? button("transport__follow", "follow", "Follow the scroll") : null;
  const root = el("div", { class: "transport", role: "group", "aria-label": opts.label }, playBtn, endBtn, followBtn);

  const last = (): number => frames - 1;
  const clamp = (f: number): number => Math.min(last(), Math.max(0, Math.floor(f)));

  function sync(): void {
    const playing = raf !== 0;
    playBtn.setAttribute("aria-pressed", playing ? "true" : "false");
    const label = playBtn.querySelector(".transport__label");
    if (label) label.textContent = playing ? "Pause" : "Play";
    playBtn.querySelector(".transport__icon")?.classList.toggle("transport__icon--pause", playing);
    if (followBtn) followBtn.disabled = mode === "scroll";
    endBtn.disabled = frame >= last() && !playing;
  }

  function show(f: number, force = false): void {
    const next = clamp(f);
    if (!force && next === frame && frame !== 0) return;
    frame = next;
    opts.onFrame(frame);
    if (!raf) sync();
  }

  function stop(): void {
    if (raf) cancelAnimationFrame(raf);
    raf = 0;
  }

  function tick(now: number): void {
    const progress = (now - startedAt) / Math.max(1, opts.durationMs);
    const f = progress * last();
    if (f >= last()) {
      show(last());
      stop();
      sync();
      return;
    }
    show(f);
    raf = requestAnimationFrame(tick);
  }

  const api: Playback = {
    root,
    get frame() {
      return frame;
    },
    get mode() {
      return mode;
    },
    get playing() {
      return raf !== 0;
    },
    setFrames(n) {
      frames = Math.max(1, n);
      if (frame > last()) show(last());
      sync();
    },
    setFromScroll(f) {
      lastScroll = clamp(f);
      if (mode === "scroll") show(lastScroll);
    },
    jumpTo(f) {
      stop();
      mode = "manual";
      show(f, true);
      sync();
    },
    play() {
      mode = "manual";
      if (raf) return;
      const from = frame >= last() ? 0 : frame;
      // Run the remaining part of the period in the remaining share of the duration.
      startedAt = performance.now() - (from / Math.max(1, last())) * opts.durationMs;
      show(from);
      raf = requestAnimationFrame(tick);
      sync();
    },
    pause() {
      stop();
      mode = "manual";
      sync();
    },
    destroy() {
      stop();
      root.remove();
    },
  };

  playBtn.addEventListener("click", () => (raf ? api.pause() : api.play()));
  endBtn.addEventListener("click", () => api.jumpTo(last()));
  followBtn?.addEventListener("click", () => {
    stop();
    mode = "scroll";
    show(lastScroll);
    sync();
  });
  sync();
  return api;
}
