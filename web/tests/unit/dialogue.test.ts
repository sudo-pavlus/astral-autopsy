import { describe, expect, it } from "vitest";
import html from "../../index.html?raw";
import summoning from "../../public/narration/summoning.json";
import astrologer from "../../public/narration/astrologer.json";
import machine from "../../public/narration/machine.json";
import chance from "../../public/narration/chance.json";
import autopsy from "../../public/narration/autopsy.json";
import vigil from "../../public/narration/vigil.json";
import { BANNED_WORDS, BEATS, beatProblem, resolveBeats } from "../../src/houses/beats";
import { createDialogue, REPLAY_TEXT, SKIP_TEXT, type DEl, type DEvent } from "../../src/houses/dialogue";
import { HOUSE_IDS, type HouseId } from "../../src/houses/model";
import { FakeDocument, FakeElement } from "./fake-dom";

const CAPTIONS: Record<string, { cues: { text: string }[] }> = { summoning, astrologer, machine, chance, autopsy, vigil };
// The stylesheet as text (a CSS ?raw import is emptied by the test runner's CSS handling; the
// tests have no Node type definitions, so the module is loaded untyped).
const fsName = "node:fs";
const fs = (await import(/* @vite-ignore */ fsName)) as { readFileSync(u: URL, enc: string): string };
const housesCss = fs.readFileSync(new URL("../../src/styles/houses.css", import.meta.url), "utf8");
const cueTexts = (section: string): string[] => CAPTIONS[section]!.cues.map((c) => c.text);

describe("beats: the words", () => {
  it("gives every house four to eight beats", () => {
    for (const id of HOUSE_IDS) {
      const n = BEATS[id].beats.length;
      expect(n, id).toBeGreaterThanOrEqual(4);
      expect(n, id).toBeLessThanOrEqual(8);
    }
  });

  it("has no digit and no winner language in any beat, built in or resolved from the caption files", () => {
    for (const id of HOUSE_IDS) {
      const section = BEATS[id].section;
      const texts = [...BEATS[id].beats.map((b) => b.text), ...resolveBeats(id, section ? cueTexts(section) : null)];
      for (const t of texts) {
        expect(t, `${id}: ${t}`).not.toMatch(/\d/);
        for (const w of ["wins", "beats", "outperforms", "winner", ...BANNED_WORDS]) expect(t.toLowerCase().split(/[^a-z']+/), `${id}: ${t}`).not.toContain(w);
        expect(beatProblem(t)).toBeNull();
      }
    }
  });

  it("beatProblem catches digits and banned words", () => {
    expect(beatProblem("It wins.")).toMatch(/wins/);
    expect(beatProblem("This rule Beats chance")).toMatch(/beats/i);
    expect(beatProblem("Since 2020")).toMatch(/digit/);
    expect(beatProblem("The winner is luck")).toMatch(/winner/);
    expect(beatProblem("It outperforms")).toMatch(/outperforms/);
    expect(beatProblem("A heartbeat of the sky")).toBeNull();
  });

  it("keeps each cue beat's built-in text identical to the narration caption file, so voice and text agree", () => {
    for (const id of HOUSE_IDS) {
      const { section, beats } = BEATS[id];
      for (const b of beats) {
        if (b.kind !== "cue") continue;
        expect(section, id).not.toBeNull();
        const cues = cueTexts(section!);
        expect(b.cues!.map((i) => cues[i]).join(" "), `${id}`).toBe(b.text);
      }
    }
  });

  it("resolves cue beats from the loaded captions, and falls back when they are missing or break the rules", () => {
    const base = resolveBeats("chance", null);
    const changed = cueTexts("chance").slice();
    changed[0] = "Chance enters, masked.";
    expect(resolveBeats("chance", changed)[1]).toBe("Chance enters, masked.");
    changed[0] = "Chance wins 1000 times.";
    expect(resolveBeats("chance", changed)[1]).toBe(base[1]);
    expect(resolveBeats("chance", [])).toEqual(base);
  });

  it("gives the masters' portraits only to the houses of the three oracles, each with alt text", () => {
    const withMaster = HOUSE_IDS.filter((id) => BEATS[id].master !== null);
    expect(withMaster).toEqual(["astrologer", "machine", "chance"]);
    for (const id of withMaster) {
      const m = BEATS[id].master!;
      expect(m.portrait).toBe(`houses/portraits/${id}.jpg`);
      expect(m.alt.length).toBeGreaterThan(10);
    }
    for (const id of ["observatory", "theatre", "belief", "vigil"] as HouseId[]) expect(BEATS[id].beats.every((b) => b.who === "narrator"), id).toBe(true);
  });
});

// ---------------------------------------------------------------- the controller

interface Rig {
  d: ReturnType<typeof createDialogue>;
  doc: FakeDocument;
  root: FakeElement;
  mount: FakeElement;
  evidence: FakeElement;
  title: FakeElement;
  stored: { v: string | null };
  part: (cls: string) => FakeElement;
  key: (key: string, target: unknown, shiftKey?: boolean) => boolean;
}

function rig(opts: { stored?: string | null; reduced?: boolean; cues?: (s: string) => Promise<string[] | null> } = {}): Rig {
  const doc = new FakeDocument();
  const root = doc.createElement("html");
  const mount = doc.createElement("div");
  const evidence = doc.createElement("h3");
  const title = doc.createElement("h2");
  doc.body.append(title, mount, evidence);
  const stored = { v: opts.stored ?? null };
  const d = createDialogue({
    doc: doc as unknown as { createElement(tag: string): DEl },
    root: root as unknown as DEl,
    mount: mount as unknown as DEl,
    evidence: evidence as unknown as DEl,
    title: title as unknown as DEl,
    heard: { read: () => stored.v, write: (v) => void (stored.v = v) },
    cues: opts.cues ?? ((s) => Promise.resolve(cueTexts(s))),
    reduced: () => opts.reduced ?? false,
  });
  const part = (cls: string): FakeElement => {
    const e = mount.byClass(cls)[0];
    if (!e) throw new Error(`no .${cls}`);
    return e;
  };
  const key = (k: string, target: unknown, shiftKey = false): boolean => {
    const e: DEvent & { defaultPrevented: boolean } = {
      key: k,
      shiftKey,
      target,
      defaultPrevented: false,
      preventDefault() {
        this.defaultPrevented = true;
      },
    };
    d.onKey(e);
    return e.defaultPrevented;
  };
  return { d, doc, root, mount, evidence, title, stored, part, key };
}

describe("dialogue: advancing", () => {
  it("opens on the first beat, with the master's portrait and name on the master's lines", async () => {
    const r = rig();
    r.d.open("astrologer");
    await r.d.settled();
    const s = r.d.state();
    expect(s).toMatchObject({ house: "astrologer", stage: "dialogue", index: 0, who: "The Astrologer", portrait: true });
    expect(s.text).toBe(BEATS.astrologer.beats[0]!.text);
    expect(r.root.getAttribute("data-room-stage")).toBe("dialogue");
    expect(r.part("dialogue__portrait-img").getAttribute("alt")).toBe(BEATS.astrologer.master!.alt);
    r.d.next();
    expect(r.d.state()).toMatchObject({ index: 1, who: "Narrator", portrait: false });
  });

  it("goes on by click on the box, by Next, and by Enter or Space on the box or the room heading", () => {
    const r = rig();
    r.d.open("chance");
    const box = r.part("dialogue__box");
    box.click();
    expect(r.d.state().index).toBe(1);
    r.part("dialogue__next").click();
    expect(r.d.state().index).toBe(2);
    expect(r.key("Enter", box)).toBe(true);
    expect(r.d.state().index).toBe(3);
    expect(r.key(" ", box)).toBe(true);
    expect(r.d.state().index).toBe(4);
    expect(r.key(" ", r.title)).toBe(true);
    expect(r.d.state().index).toBe(5);
    // keys elsewhere on the page are left alone; Enter on a button is the button's own click
    expect(r.key("Enter", r.doc.createElement("input"))).toBe(false);
    expect(r.key("Enter", r.part("dialogue__next"))).toBe(false);
    expect(r.d.state().index).toBe(5);
  });

  it("goes back with Shift+Enter and the Back control, never before the first beat", () => {
    const r = rig();
    r.d.open("machine");
    r.d.next();
    r.d.next();
    expect(r.key("Enter", r.part("dialogue__box"), true)).toBe(true);
    expect(r.d.state().index).toBe(1);
    r.part("dialogue__back").click();
    expect(r.d.state().index).toBe(0);
    expect(r.part("dialogue__back").hasAttribute("disabled")).toBe(true);
    r.part("dialogue__back").click();
    expect(r.d.state().index).toBe(0);
  });

  it("leads from the last beat into the evidence, remembers the room as heard, and offers to hear it again", () => {
    const r = rig();
    r.d.open("theatre");
    const n = BEATS.theatre.beats.length;
    for (let i = 0; i < n - 1; i++) r.d.next();
    expect(r.part("dialogue__next").textContent).toBe("To the evidence");
    r.d.next();
    expect(r.d.state()).toMatchObject({ stage: "evidence", heard: true });
    expect(r.root.getAttribute("data-room-stage")).toBe("evidence");
    expect(r.doc.activeElement).toBe(r.evidence);
    expect(r.stored.v).toBe("theatre");
    expect(r.part("dialogue__scene").hidden).toBe(true);
    expect(r.part("dialogue__skip").hidden).toBe(true);
    const replay = r.part("dialogue__replay");
    expect(replay.textContent).toBe(REPLAY_TEXT);
    expect(r.part("dialogue__after").hidden).toBe(false);
    replay.click();
    expect(r.d.state()).toMatchObject({ stage: "dialogue", index: 0 });
    expect(r.doc.activeElement).toBe(r.part("dialogue__box"));
  });

  it("opens a heard room on its evidence, and a fresh visit to an unheard room on the first beat", () => {
    const r = rig({ stored: "vigil,nonsense" });
    r.d.open("vigil");
    expect(r.d.state().stage).toBe("evidence");
    r.d.close();
    expect(r.root.getAttribute("data-room-stage")).toBeNull();
    expect(r.mount.hidden).toBe(true);
    r.d.open("observatory");
    expect(r.d.state()).toMatchObject({ stage: "dialogue", index: 0, who: "Narrator", portrait: false });
  });

  it("skips to the evidence by the always-present link, without counting the beats as heard", () => {
    const r = rig();
    r.d.open("belief");
    const skip = r.part("dialogue__skip");
    expect(skip.textContent).toBe(SKIP_TEXT);
    expect(skip.getAttribute("href")).toBe("#room-evidence");
    expect(skip.hidden).toBe(false);
    r.d.next();
    expect(skip.hidden).toBe(false);
    const ev = { type: "click", defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
    skip.dispatchEvent(ev);
    expect(ev.defaultPrevented).toBe(true);
    expect(r.d.state()).toMatchObject({ stage: "evidence", heard: false });
    expect(r.doc.activeElement).toBe(r.evidence);
    expect(r.stored.v).toBeNull();
  });

  it("goes straight to the evidence for an in-page link into the room", () => {
    const r = rig();
    r.d.open("machine", { evidence: true });
    expect(r.d.state().stage).toBe("evidence");
  });

  it("shows the built-in text when the captions cannot be loaded", async () => {
    const r = rig({ cues: () => Promise.resolve(null) });
    r.d.open("vigil");
    await r.d.settled();
    expect(r.d.state().text).toBe(BEATS.vigil.beats[0]!.text);
  });

  it("animates a new beat only with motion on (reduced motion: the text simply changes)", () => {
    const on = rig();
    on.d.open("astrologer");
    const a = on.part("dialogue__box").getAttribute("data-animate");
    on.d.next();
    expect(a).not.toBeNull();
    expect(on.part("dialogue__box").getAttribute("data-animate")).not.toBe(a);
    const off = rig({ reduced: true });
    off.d.open("astrologer");
    off.d.next();
    expect(off.part("dialogue__box").getAttribute("data-animate")).toBeNull();
    expect(housesCss).toMatch(/\[data-animate="a"\]/);
  });
});

describe("dialogue: focus order inside a room", () => {
  it("is heading, then dialogue, then skip, then evidence, in the page and in the dialogue's own markup", () => {
    const at = (s: string): number => {
      const i = html.indexOf(s);
      expect(i, s).toBeGreaterThan(-1);
      return i;
    };
    expect(at('id="room-title"')).toBeLessThan(at('id="room-dialogue"'));
    expect(at('id="room-dialogue"')).toBeLessThan(at('id="room-evidence"'));
    // the room's chrome comes before every act section, so the evidence follows it
    expect(at('id="room-evidence"')).toBeLessThan(at('id="opening"'));
    const r = rig();
    r.d.open("chance");
    const order = [...r.mount.walk()].map((e) => e.className).filter((c) => /dialogue__(box|back|next|skip|replay)\b/.test(c));
    expect(order.map((c) => c.replace(/^button /, ""))).toEqual(["dialogue__box", "dialogue__back", "dialogue__next", "dialogue__skip", "dialogue__replay"]);
    expect(r.part("dialogue__box").getAttribute("tabindex")).toBe("0");
  });

  it("hides the evidence only while the beats are shown, and only in a room", () => {
    expect(housesCss).toContain('[data-houses="room"][data-room-stage="dialogue"] .room ~ :not(.act__foot)');
    expect(housesCss).toContain('html:not([data-houses="room"]) .room-only');
  });
});
