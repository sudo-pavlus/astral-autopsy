/**
 * DOM wiring of the sound module: the header toggle, the narrator control and captions, the act
 * line (which section is current), the certificate tolls, visibility and the first gesture.
 * Everything that decides is in controller.ts, engine.ts and narrator.ts (unit-tested with fakes).
 */
import type { Store } from "../state";
import { setCueSink } from "./bus";
import { SoundController, type SoundState } from "./controller";
import { SoundEngine } from "./engine";
import { Narrator, type NarratorView } from "./narrator";
import { createPrefs } from "./prefs";
import type { ContextLike, Timers } from "./types";

/** Fired on document with { section, caption }: the narration line being spoken now. */
export const NARRATION_EVENT = "astral:narration";

/** The sections that have a narration and a drone colour, in page order. */
const SECTIONS = ["opening", "summoning", "astrologer", "machine", "chance", "autopsy", "vigil", "closing"];

const timers: Timers = {
  set: (fn, ms) => window.setTimeout(fn, ms),
  clear: (id) => window.clearTimeout(id),
};

let logged = false;
/** At most one debug line per visit about missing narration files (Req 26.10). */
function logOnce(message: string): void {
  if (logged) return;
  logged = true;
  console.debug(`[astral] sound: ${message}`);
}

async function fetchJson(url: string): Promise<unknown> {
  const res = await fetch(url, { cache: "no-cache" });
  if (!res.ok) throw new Error(String(res.status));
  return res.json();
}

function createContext(): ContextLike {
  const w = window as unknown as { AudioContext?: new () => ContextLike; webkitAudioContext?: new () => ContextLike };
  const Ctor = w.AudioContext ?? w.webkitAudioContext;
  if (!Ctor) throw new Error("no Web Audio");
  return new Ctor();
}

export function initSound(store: Store): void {
  const toggle = document.getElementById("sound-toggle") as HTMLButtonElement | null;
  const bar = document.getElementById("narrator");
  if (!toggle) return;
  const hasAudio = "AudioContext" in window || "webkitAudioContext" in window;
  if (!hasAudio) {
    // No Web Audio in this browser: the toggle stays visible but says so.
    toggle.disabled = true;
    toggle.title = "This browser cannot play the theatre's sound";
    return;
  }

  const engine = new SoundEngine({ createContext, now: () => performance.now(), timers });
  engine.setReduced(store.get().motion === "reduced");

  const caption = document.getElementById("narrator-caption");
  const skip = document.getElementById("narrator-skip") as HTMLButtonElement | null;
  const replay = document.getElementById("narrator-replay") as HTMLButtonElement | null;
  const replayText = replay?.querySelector(".narrator__button-text") ?? null;

  const renderView = (v: NarratorView): void => {
    if (!bar) return;
    bar.hidden = !v.visible;
    document.documentElement.dataset["narrator"] = v.visible ? "on" : "off";
    if (caption) {
      caption.textContent = v.caption ?? "";
      caption.hidden = !v.caption;
    }
    const speaking = v.status === "playing" || v.status === "loading";
    if (skip) skip.hidden = !speaking;
    if (replay && replayText) {
      replayText.textContent = v.played ? "Replay" : "Play";
      replay.setAttribute("aria-label", v.played ? "Replay the narration of this act" : "Play the narration of this act");
    }
    bar.dataset["status"] = v.status;
    // the houses' dialogue box shows the line being spoken in its own room (houses/index.ts)
    document.dispatchEvent(new CustomEvent(NARRATION_EVENT, { detail: { section: v.playing, caption: v.playing ? v.caption : null } }));
  };

  const narrator = new Narrator({
    base: "narration/",
    fetchJson,
    createAudio: () => new Audio(),
    sink: engine,
    timers,
    onView: renderView,
    log: logOnce,
  });

  const renderState = (s: SoundState): void => {
    toggle.setAttribute("aria-pressed", s.on ? "true" : "false");
    const label = toggle.querySelector(".sound-toggle__state");
    if (label) label.textContent = s.on ? "on" : "off";
    toggle.dataset["waiting"] = s.waiting ? "true" : "false";
    if (s.waiting) toggle.title = "Sound is on; it starts at your first click or key press";
    else toggle.removeAttribute("title");
  };

  const controller = new SoundController({ engine, narrator, prefs: createPrefs(), onState: renderState });
  controller.init();

  toggle.addEventListener("click", () => {
    try {
      controller.toggle();
    } catch {
      logOnce("the browser refused to start Web Audio");
    }
  });
  const gesture = (): void => {
    try {
      controller.interact();
    } catch {
      logOnce("the browser refused to start Web Audio");
    }
    window.removeEventListener("pointerdown", gesture, true);
    window.removeEventListener("keydown", gesture, true);
  };
  window.addEventListener("pointerdown", gesture, true);
  window.addEventListener("keydown", gesture, true);
  document.addEventListener("visibilitychange", () => controller.setHidden(document.visibilityState === "hidden"));

  skip?.addEventListener("click", () => {
    narrator.skip();
    replay?.focus();
  });
  replay?.addEventListener("click", () => narrator.replay());

  store.subscribe((n, p) => {
    if (n.motion !== p.motion) engine.setReduced(n.motion === "reduced");
  });

  setCueSink((kind) => {
    engine.cue(kind);
  });

  // ---- the current section: the one whose top has passed the line at one third of the viewport
  const sections = SECTIONS.map((id) => document.getElementById(id)).filter((s): s is HTMLElement => s !== null);
  const io = new IntersectionObserver(
    (entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        const id = e.target.id;
        engine.setAct(id);
        narrator.enterAct(id);
      }
    },
    { rootMargin: "-33% 0px -67% 0px", threshold: 0 },
  );
  for (const s of sections) io.observe(s);

  // ---- the houses: going back to the night ends the room's narration at once (no grace period)
  const html = document.documentElement;
  let houses = html.dataset["houses"] ?? "";
  new MutationObserver(() => {
    const now = html.dataset["houses"] ?? "";
    if (now === houses) return;
    const fromRoom = houses === "room";
    houses = now;
    if (now === "hub" && fromRoom) {
      engine.setAct("opening");
      narrator.cutTo("opening");
    }
  }).observe(html, { attributes: true, attributeFilter: ["data-houses"] });

  // ---- tolls: a certificate (once each) or the family banner coming into view
  const tolled = new WeakSet<Element>();
  const certIo = new IntersectionObserver(
    (entries) => {
      for (const e of entries) {
        if (!e.isIntersecting || tolled.has(e.target)) continue;
        tolled.add(e.target);
        engine.cue(e.target.id === "autopsy-family" ? "tollDeep" : "toll");
      }
    },
    { threshold: 0.5 },
  );
  const watch = (root: ParentNode): void => {
    root.querySelectorAll(".certificate, .lineup__rows").forEach((c) => certIo.observe(c));
  };
  const certs = document.getElementById("autopsy-certificates");
  if (certs) {
    watch(certs);
    new MutationObserver(() => watch(certs)).observe(certs, { childList: true, subtree: true });
  }
  const family = document.getElementById("autopsy-family");
  if (family) certIo.observe(family);
}
