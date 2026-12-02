import { describe, expect, it } from "vitest";
import { NARRATION_FADE_MS, NARRATION_LEAVE_MS } from "../../src/audio/constants";
import { cueAt, Narrator, parseCaptions, parseIndex, type NarratorView } from "../../src/audio/narrator";
import { FakeAudio, FakeTimers, flush } from "./audio-fakes";

const INDEX = {
  sections: {
    summoning: { src: "summoning.mp3", captions: "summoning.json" },
    astrologer: { src: "astrologer.mp3", captions: "astrologer.json" },
    chance: { src: "chance.mp3", captions: "chance.json" },
  },
};
const CAPS = {
  cues: [
    { start: 0.4, end: 3, text: "First line." },
    { start: 3.5, end: 7, text: "Second line." },
  ],
};

function setup(files: Record<string, unknown> = { "narration/index.json": INDEX, "narration/summoning.json": CAPS, "narration/astrologer.json": CAPS, "narration/chance.json": CAPS }) {
  const timers = new FakeTimers();
  const audios: FakeAudio[] = [];
  const fetched: string[] = [];
  const logs: string[] = [];
  const sink = { calls: [] as string[], attached: [] as object[] };
  const views: NarratorView[] = [];
  const n = new Narrator({
    base: "narration/",
    fetchJson: (url) => {
      fetched.push(url);
      return url in files ? Promise.resolve(files[url]) : Promise.reject(new Error("404"));
    },
    createAudio: () => {
      const a = new FakeAudio();
      audios.push(a);
      return a;
    },
    sink: {
      attachMedia: (m) => sink.attached.push(m),
      narrationLevel: (l, ms) => sink.calls.push(`level:${l}:${ms}`),
      duck: (on) => sink.calls.push(`duck:${on}`),
    },
    timers,
    onView: (v) => views.push(v),
    log: (m) => logs.push(m),
  });
  return { n, timers, audios, fetched, logs, sink, views, audio: () => audios[0]! };
}

describe("narration files", () => {
  it("accepts plain file names only", () => {
    expect(parseIndex(INDEX)?.sections["summoning"]).toEqual({ src: "summoning.mp3", captions: "summoning.json" });
    expect(parseIndex({ sections: { x: { src: "../x.mp3", captions: "x.json" } } })).toBeNull();
    expect(parseIndex({ sections: { x: { src: "https://e.test/x.mp3", captions: "x.json" } } })).toBeNull();
    expect(parseIndex(null)).toBeNull();
    expect(parseCaptions({ cues: [{ start: 2, end: 1, text: "bad" }] })).toBeNull();
    expect(parseCaptions({ cues: [] })).toBeNull();
    expect(parseCaptions(CAPS)).toHaveLength(2);
  });

  it("cueAt shows the current line and holds it through the gap before the next", () => {
    const cues = CAPS.cues;
    expect(cueAt(cues, 0)).toBeNull();
    expect(cueAt(cues, 0.4)).toBe("First line.");
    expect(cueAt(cues, 3.2)).toBe("First line.");
    expect(cueAt(cues, 3.5)).toBe("Second line.");
    expect(cueAt(cues, 99)).toBe("Second line.");
  });
});

describe("narrator", () => {
  it("does nothing while sound is off, and loads nothing", async () => {
    const t = setup();
    t.n.enterAct("summoning");
    await flush();
    expect(t.fetched).toEqual([]);
    expect(t.audios).toHaveLength(0);
    expect(t.views.at(-1)?.visible).toBe(false);
  });

  it("starts the current act when sound is turned on, ducks the drone, and shows the captions in sync", async () => {
    const t = setup();
    t.n.enterAct("summoning");
    t.n.setEnabled(true);
    await flush();
    const a = t.audio();
    expect(a.src).toBe("narration/summoning.mp3");
    expect(a.plays).toBe(1);
    expect(t.sink.attached).toEqual([a]);
    expect(t.sink.calls).toContain("duck:true");
    expect(t.views.at(-1)).toMatchObject({ visible: true, act: "summoning", status: "playing", played: true });
    a.currentTime = 1;
    a.fire("timeupdate");
    expect(t.views.at(-1)?.caption).toBe("First line.");
    a.currentTime = 4;
    a.fire("timeupdate");
    expect(t.views.at(-1)?.caption).toBe("Second line.");
    a.fire("ended");
    expect(t.sink.calls.at(-1)).toBe("duck:false");
    expect(t.views.at(-1)).toMatchObject({ status: "done", caption: null });
  });

  it("plays each act once per visit", async () => {
    const t = setup();
    t.n.setEnabled(true);
    t.n.enterAct("summoning");
    await flush();
    t.audio().fire("ended");
    t.n.enterAct("astrologer");
    await flush();
    t.audio().fire("ended");
    t.n.enterAct("summoning");
    await flush();
    expect(t.audio().plays).toBe(2);
    expect(t.audio().src).toBe("narration/astrologer.mp3");
    // off and on again does not replay the current act either
    t.n.setEnabled(false);
    t.n.setEnabled(true);
    await flush();
    expect(t.audio().plays).toBe(2);
  });

  it("never plays two at once: another act waits, the current one fades out after 4 s, then the new one starts", async () => {
    const t = setup();
    t.n.setEnabled(true);
    t.n.enterAct("summoning");
    await flush();
    t.n.enterAct("astrologer");
    await flush();
    expect(t.audio().src).toBe("narration/summoning.mp3");
    expect(t.audios).toHaveLength(1);
    t.timers.advance(NARRATION_LEAVE_MS - 1);
    expect(t.sink.calls).not.toContain(`level:0:${NARRATION_FADE_MS}`);
    t.timers.advance(1);
    expect(t.sink.calls).toContain(`level:0:${NARRATION_FADE_MS}`);
    expect(t.audio().src).toBe("narration/summoning.mp3");
    t.timers.advance(NARRATION_FADE_MS + 20);
    await flush();
    expect(t.audio().src).toBe("narration/astrologer.mp3");
    expect(t.audio().plays).toBe(2);
  });

  it("lets the current narration finish when it ends before the 4 s, then starts the waiting act", async () => {
    const t = setup();
    t.n.setEnabled(true);
    t.n.enterAct("summoning");
    await flush();
    t.n.enterAct("chance");
    t.timers.advance(1000);
    t.audio().fire("ended");
    await flush();
    expect(t.audio().src).toBe("narration/chance.mp3");
    expect(t.timers.pending).toBe(0);
  });

  it("Skip fades out and stops; Replay plays the current act again", async () => {
    const t = setup();
    t.n.setEnabled(true);
    t.n.enterAct("summoning");
    await flush();
    t.n.skip();
    expect(t.sink.calls).toContain(`level:0:${NARRATION_FADE_MS}`);
    t.timers.advance(NARRATION_FADE_MS + 20);
    expect(t.audio().paused).toBe(true);
    expect(t.sink.calls.at(-1)).toBe("duck:false");
    expect(t.views.at(-1)).toMatchObject({ status: "done", played: true, caption: null });
    t.n.replay();
    await flush();
    expect(t.audio().plays).toBe(2);
    expect(t.audio().currentTime).toBe(0);
    expect(t.views.at(-1)?.status).toBe("playing");
  });

  it("stops at once when sound is turned off and shows no captions", async () => {
    const t = setup();
    t.n.setEnabled(true);
    t.n.enterAct("summoning");
    await flush();
    t.audio().currentTime = 1;
    t.audio().fire("timeupdate");
    t.n.setEnabled(false);
    expect(t.audio().paused).toBe(true);
    expect(t.views.at(-1)).toMatchObject({ visible: false, caption: null });
    t.n.replay();
    await flush();
    expect(t.audio().plays).toBe(1);
  });

  it("pauses while the tab is hidden and resumes after", async () => {
    const t = setup();
    t.n.setEnabled(true);
    t.n.enterAct("summoning");
    await flush();
    t.n.setHidden(true);
    expect(t.audio().paused).toBe(true);
    t.n.setHidden(false);
    expect(t.audio().plays).toBe(2);
  });

  it("stays silent with a single log line when the index is missing", async () => {
    const t = setup({});
    t.n.setEnabled(true);
    t.n.enterAct("summoning");
    await flush();
    t.n.enterAct("astrologer");
    await flush();
    expect(t.audios).toHaveLength(0);
    expect(t.logs).toHaveLength(1);
    expect(t.views.at(-1)?.visible).toBe(false);
    expect(t.fetched).toEqual(["narration/index.json"]);
  });

  it("does not play a narration whose captions are missing (sound never carries what the screen does not)", async () => {
    const t = setup({ "narration/index.json": INDEX, "narration/astrologer.json": CAPS });
    t.n.setEnabled(true);
    t.n.enterAct("summoning");
    await flush();
    expect(t.audios).toHaveLength(0);
    expect(t.views.at(-1)?.status).toBe("unavailable");
    expect(t.logs).toHaveLength(1);
    t.n.enterAct("astrologer");
    await flush();
    expect(t.audio().src).toBe("narration/astrologer.mp3");
  });

  it("gives up quietly when the MP3 cannot be played", async () => {
    const t = setup();
    t.n.setEnabled(true);
    t.n.enterAct("chance");
    await flush();
    t.audio().fire("error");
    expect(t.views.at(-1)?.status).toBe("unavailable");
    expect(t.sink.calls.at(-1)).toBe("duck:false");
    expect(t.logs).toHaveLength(1);
  });

  it("ignores acts without a narration", async () => {
    const t = setup();
    t.n.setEnabled(true);
    t.n.enterAct("machine");
    await flush();
    expect(t.audios).toHaveLength(0);
    expect(t.views.at(-1)?.visible).toBe(false);
  });
});
