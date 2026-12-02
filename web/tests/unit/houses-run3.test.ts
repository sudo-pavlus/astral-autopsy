/**
 * Houses run 3: the phone doors' view of the map, the narrator leaving a room for the hub, and
 * the live caption in the dialogue box.
 */
import { describe, expect, it } from "vitest";
import hotspotsFile from "../../public/houses/hotspots.json";
import { Narrator, type NarratorView } from "../../src/audio/narrator";
import type { AudioElementLike } from "../../src/audio/types";
import { BEATS } from "../../src/houses/beats";
import { DOOR_VIEW_RATIO, doorCrop } from "../../src/houses/controller";
import { createDialogue, type DEl } from "../../src/houses/dialogue";
import { FakeDocument } from "./fake-dom";

describe("doorCrop: a door's view of the map on phones", () => {
  const ratio = hotspotsFile.image_size.width / hotspotsFile.image_size.height;

  it("keeps every house whole inside its door's view, and the view inside the image", () => {
    for (const s of hotspotsFile.hotspots) {
      const c = doorCrop(s, ratio);
      const wf = 100 / c.size; // the window's width, as a share of the image's
      const hf = Math.min(1, (wf * ratio) / DOOR_VIEW_RATIO);
      const left = (c.x / 100) * (1 - wf);
      const top = (c.y / 100) * (1 - hf);
      expect(c.size, s.id).toBeGreaterThanOrEqual(100);
      expect(c.x, s.id).toBeGreaterThanOrEqual(0);
      expect(c.x, s.id).toBeLessThanOrEqual(100);
      expect(c.y, s.id).toBeGreaterThanOrEqual(0);
      expect(c.y, s.id).toBeLessThanOrEqual(100);
      const eps = 0.002; // the rounding to 0.1 %
      expect(s.x / 100, s.id).toBeGreaterThanOrEqual(left - eps);
      expect((s.x + s.w) / 100, s.id).toBeLessThanOrEqual(left + wf + eps);
      expect(s.y / 100, s.id).toBeGreaterThanOrEqual(top - eps);
      expect((s.y + s.h) / 100, s.id).toBeLessThanOrEqual(top + hf + eps);
    }
  });

  it("matches a hand-computed case", () => {
    // a house 40 % tall in the middle of a 2:1 image: window 52 % tall and 52 % wide, centred
    const c = doorCrop({ x: 40, y: 30, w: 20, h: 40 }, 2);
    expect(c.size).toBeCloseTo(192.3, 1);
    expect(c.x).toBe(50);
    expect(c.y).toBe(50);
    // a house taller than the window can be at full width: the whole image width
    expect(doorCrop({ x: 0, y: 0, w: 10, h: 90 }, 1).size).toBe(100);
  });
});

// ---------------------------------------------------------------- the narrator

interface FakeAudio extends AudioElementLike {
  playing: boolean;
  fire(type: "ended" | "timeupdate"): void;
}

function narratorRig(): { n: Narrator; views: NarratorView[]; audio: () => FakeAudio; run: () => void; flush: () => Promise<void> } {
  const timers = new Map<number, () => void>();
  let id = 0;
  let audio: FakeAudio | null = null;
  const views: NarratorView[] = [];
  const caps = { cues: [{ start: 0, end: 2, text: "One." }, { start: 2, end: 4, text: "Two." }] };
  const n = new Narrator({
    base: "narration/",
    fetchJson: (url) =>
      Promise.resolve(
        url.endsWith("index.json")
          ? { sections: { opening: { src: "opening.mp3", captions: "opening.json" }, astrologer: { src: "astrologer.mp3", captions: "astrologer.json" } } }
          : caps,
      ),
    createAudio: () => {
      const ls = new Map<string, () => void>();
      audio = {
        src: "",
        currentTime: 0,
        preload: "",
        playing: false,
        play() {
          this.playing = true;
          return Promise.resolve();
        },
        pause() {
          this.playing = false;
        },
        addEventListener(t, fn) {
          ls.set(t, fn);
        },
        fire(t) {
          ls.get(t)?.();
        },
      };
      return audio;
    },
    sink: { attachMedia: () => undefined, narrationLevel: () => undefined, duck: () => undefined },
    timers: {
      set: (fn) => {
        timers.set(++id, fn);
        return id;
      },
      clear: (k) => void timers.delete(k),
    },
    onView: (v) => views.push(v),
    log: () => undefined,
  });
  const run = (): void => {
    for (const [k, fn] of [...timers]) {
      timers.delete(k);
      fn();
    }
  };
  const flush = async (): Promise<void> => {
    for (let i = 0; i < 12; i++) await Promise.resolve();
  };
  return { n, views, audio: () => audio as FakeAudio, run, flush };
}

describe("narrator: leaving a room for the hub", () => {
  it("fades the room's narration out at once, then plays the hub's narration once", async () => {
    const r = narratorRig();
    r.n.enterAct("astrologer");
    r.n.setEnabled(true);
    await r.flush();
    expect(r.n.view).toMatchObject({ status: "playing", playing: "astrologer", caption: "One." });
    r.n.cutTo("opening");
    // no grace period: the only timer pending is the fade itself
    r.run();
    expect(r.audio().playing).toBe(false);
    await r.flush();
    expect(r.n.view).toMatchObject({ act: "opening", status: "playing", playing: "opening" });
    // the hub's narration has played once: the next return to the hub is silent
    r.audio().fire("ended");
    r.n.enterAct("astrologer");
    r.n.cutTo("opening");
    await r.flush();
    expect(r.n.view.status).toBe("done");
    expect(r.n.view.playing).toBeNull();
  });

  it("does nothing while muted", async () => {
    const r = narratorRig();
    r.n.enterAct("astrologer");
    r.n.cutTo("opening");
    await r.flush();
    expect(r.n.view).toMatchObject({ visible: false, status: "idle", playing: null });
  });
});

// ---------------------------------------------------------------- the live caption

function dialogueRig() {
  const doc = new FakeDocument();
  const root = doc.createElement("html");
  const mount = doc.createElement("div");
  const evidence = doc.createElement("h3");
  doc.body.append(mount, evidence);
  const d = createDialogue({
    doc: doc as unknown as { createElement(tag: string): DEl },
    root: root as unknown as DEl,
    mount: mount as unknown as DEl,
    evidence: evidence as unknown as DEl,
    title: null,
    heard: { read: () => null, write: () => undefined },
    cues: () => Promise.resolve(null),
    reduced: () => true,
  });
  return { d, mount };
}

describe("dialogue: the live caption", () => {
  it("shows the narrator's current cue of this room's own section while the voice plays, then the beats again", () => {
    const { d, mount } = dialogueRig();
    d.open("astrologer");
    const section = BEATS.astrologer.section!;
    const first = d.state().text;
    d.live("opening", "Another act's line.");
    expect(d.state().text).toBe(first);
    d.live(section, "The line being spoken.");
    expect(d.state()).toMatchObject({ index: 0, who: "Narrator", portrait: false, text: "The line being spoken." });
    expect(mount.byClass("dialogue__text")[0]!.getAttribute("aria-live")).toBe("off");
    d.live(section, "The next line.");
    expect(d.state().text).toBe("The next line.");
    d.live(null, null);
    expect(d.state()).toMatchObject({ index: 0, text: first, who: "The Astrologer" });
    expect(mount.byClass("dialogue__text")[0]!.getAttribute("aria-live")).toBe("polite");
  });

  it("gives way to the beats once the visitor moves them on", () => {
    const { d } = dialogueRig();
    d.open("astrologer");
    const section = BEATS.astrologer.section!;
    d.live(section, "Spoken.");
    d.next();
    expect(d.state().index).toBe(1);
    expect(d.state().text).not.toBe("Spoken.");
    d.live(section, "Spoken later.");
    expect(d.state().text).not.toBe("Spoken later.");
  });
});
