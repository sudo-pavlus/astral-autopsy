/**
 * The dialogue layer of a room (houses redesign, run 2): the house master's portrait, a dialogue
 * box with one beat at a time, Back and Next, and a "Skip to the evidence" link. The last beat
 * leads into the evidence (the act's existing content, shown below the room's chrome). Whether a
 * room's beats were heard to the end is remembered (local storage through prefs.ts), and a
 * finished room opens on its evidence with "Hear it again".
 *
 * Keys, while the beats are shown: Enter or Space on the dialogue box (or on the room heading,
 * where focus lands on entering) goes on; Shift+Enter goes back; the Back and Next buttons and the
 * skip link work as ordinary controls. Every browser service is injected, so the flow is tested
 * in Node (tests/unit/dialogue.test.ts). Nothing here computes or words a result.
 */
import { BEATS, resolveBeats, type Beat, type HouseBeats } from "./beats";
import { formatVisited, parseVisited, type HouseId } from "./model";

/** The part of an element the dialogue uses (an HTMLElement, or the tests' fake element). */
export interface DEl {
  id: string;
  hidden: boolean;
  textContent: string | null;
  setAttribute(k: string, v: string): void;
  getAttribute(k: string): string | null;
  removeAttribute(k: string): void;
  append(...nodes: (DEl | string)[]): void;
  replaceChildren(...nodes: (DEl | string)[]): void;
  addEventListener(type: string, fn: (e: DEvent) => void): void;
  focus(opts?: { preventScroll?: boolean }): void;
}

export interface DEvent {
  key?: string;
  shiftKey?: boolean;
  target?: unknown;
  defaultPrevented?: boolean;
  preventDefault(): void;
}

export interface DialogueDeps {
  doc: { createElement(tag: string): DEl };
  /** <html>: carries data-room-stage ("dialogue" or "evidence") for the stylesheet. */
  root: DEl;
  /** #room-dialogue, inside the room's chrome. */
  mount: DEl;
  /** #room-evidence: the evidence's first element, focused when the beats end or are skipped. */
  evidence: DEl;
  /** #room-title: Enter and Space there also go on (focus lands on it when a room opens). */
  title: DEl | null;
  heard: { read(): string | null; write(v: string): void };
  /** The caption cues of a narration section, in file order; null when they cannot be read. */
  cues(section: string): Promise<string[] | null>;
  reduced(): boolean;
  /**
   * Beats taken from the data, appended after a house's own beats (the belief room's menu scene).
   * Resolves to null when there are none; the texts are the data's, built by menu-scene.ts.
   */
  extra?(house: HouseId): Promise<string[] | null>;
}

export type Stage = "dialogue" | "evidence";

export interface DialogueState {
  house: HouseId | null;
  stage: Stage;
  index: number;
  count: number;
  text: string;
  who: string;
  portrait: boolean;
  heard: boolean;
}

export interface Dialogue {
  /** A room opened. `evidence`: go straight to the evidence (an in-page link into the room). */
  open(house: HouseId, opts?: { evidence?: boolean }): void;
  /** The hub or the linear page is shown: no room stage any more. */
  close(): void;
  next(): void;
  back(): void;
  skip(): void;
  replay(): void;
  /**
   * The narrator's line being spoken now (`section` playing, or null). While the voice of this
   * room's own section speaks, its current cue is shown as the narrator's line; when the voice
   * ends (caption null) the beats continue where they were. Muted, nothing changes.
   */
  live(section: string | null, caption: string | null): void;
  onKey(e: DEvent): void;
  state(): DialogueState;
  /** Resolves when the latest caption load has been applied. */
  settled(): Promise<void>;
}

export const SKIP_TEXT = "Skip to the evidence";
export const REPLAY_TEXT = "Hear it again";
const NEXT_TEXT = "Next";
const LAST_TEXT = "To the evidence";
const NARRATOR = "Narrator";

export function createDialogue(deps: DialogueDeps): Dialogue {
  const { doc, root, mount } = deps;
  const heard = parseVisited(deps.heard.read());
  const make = (tag: string, cls: string, text?: string): DEl => {
    const e = doc.createElement(tag);
    e.setAttribute("class", cls);
    if (text !== undefined) e.append(text);
    return e;
  };

  // ---- the DOM, built once
  const portrait = make("figure", "dialogue__portrait");
  const img = make("img", "dialogue__portrait-img");
  img.setAttribute("width", "640");
  img.setAttribute("height", "640");
  img.setAttribute("decoding", "async");
  portrait.append(img);
  const who = make("p", "dialogue__who");
  const text = make("p", "dialogue__text");
  text.setAttribute("aria-live", "polite");
  const backBtn = make("button", "button dialogue__back", "Back");
  backBtn.setAttribute("type", "button");
  const nextBtn = make("button", "button dialogue__next", NEXT_TEXT);
  nextBtn.setAttribute("type", "button");
  const controls = make("div", "dialogue__controls");
  controls.append(backBtn, nextBtn);
  const box = make("div", "dialogue__box");
  box.setAttribute("tabindex", "0");
  box.setAttribute("role", "group");
  box.setAttribute("aria-label", "Dialogue. Enter or Space: next line. Shift and Enter: back.");
  box.append(who, text, controls);
  const skipLink = make("a", "dialogue__skip", SKIP_TEXT);
  skipLink.setAttribute("href", "#room-evidence");
  const scene = make("div", "dialogue__scene");
  scene.append(portrait, box);
  const replayBtn = make("button", "button dialogue__replay", REPLAY_TEXT);
  replayBtn.setAttribute("type", "button");
  const after = make("div", "dialogue__after");
  after.append(replayBtn);
  mount.replaceChildren(scene, skipLink, after);

  let house: HouseId | null = null;
  let spec: HouseBeats | null = null;
  let texts: string[] = [];
  let extraTexts: string[] = [];
  let index = 0;
  let stage: Stage = "dialogue";
  let flip = false;
  let loading: Promise<void> = Promise.resolve();
  let token = 0;
  // The narrator's line being spoken in this room (sound on), shown in place of the beat until the
  // voice ends or the visitor moves the beats on themselves.
  let live: string | null = null;
  let liveOff = false;

  function render(): void {
    if (!house || !spec) return;
    const inDialogue = stage === "dialogue";
    root.setAttribute("data-room-stage", stage);
    mount.hidden = false;
    scene.hidden = !inDialogue;
    skipLink.hidden = !inDialogue;
    after.hidden = inDialogue;
    if (!inDialogue) return;
    const beat = spec.beats[index]!;
    if (live !== null) {
      // the voice is speaking: the narrator's own line, synced to it, without a fade per cue
      portrait.hidden = true;
      who.textContent = NARRATOR;
      text.textContent = live;
      text.setAttribute("aria-live", "off");
      box.setAttribute("data-who", "narrator");
      box.setAttribute("data-live", "true");
      box.removeAttribute("data-animate");
    } else {
      const master = beat.who === "master" ? spec.master : null;
      portrait.hidden = master === null;
      if (master) {
        img.setAttribute("src", master.portrait);
        img.setAttribute("alt", master.alt);
      }
      who.textContent = master ? master.name : NARRATOR;
      text.textContent = texts[index] ?? beat.text;
      text.setAttribute("aria-live", "polite");
      box.setAttribute("data-who", beat.who);
      box.setAttribute("data-beat", beat.kind);
      box.removeAttribute("data-live");
      if (deps.reduced()) box.removeAttribute("data-animate");
      else {
        flip = !flip;
        box.setAttribute("data-animate", flip ? "a" : "b");
      }
    }
    backBtn.hidden = false;
    if (index === 0) backBtn.setAttribute("disabled", "");
    else backBtn.removeAttribute("disabled");
    nextBtn.textContent = index === spec.beats.length - 1 ? LAST_TEXT : NEXT_TEXT;
  }

  function toEvidence(remember: boolean, focus: boolean): void {
    if (!house) return;
    if (remember) {
      heard.add(house);
      deps.heard.write(formatVisited(heard));
    }
    stage = "evidence";
    render();
    if (focus) deps.evidence.focus({ preventScroll: false });
  }

  function open(h: HouseId, opts: { evidence?: boolean } = {}): void {
    if (h !== house) {
      house = h;
      spec = BEATS[h];
      index = 0;
      live = null;
      liveOff = false;
      extraTexts = [];
      texts = resolveBeats(h, null);
      stage = heard.has(h) || opts.evidence ? "evidence" : "dialogue";
      const my = ++token;
      const section = spec.section;
      const cueLoad = section
        ? deps.cues(section).then(
            (cues) => {
              if (my !== token || !cues) return;
              texts = [...resolveBeats(h, cues), ...extraTexts];
              if (stage === "dialogue" && live === null) text.textContent = texts[index] ?? "";
            },
            () => undefined,
          )
        : Promise.resolve();
      const extraLoad = deps.extra
        ? deps.extra(h).then(
            (more) => {
              if (my !== token || !more || more.length === 0 || !spec) return;
              extraTexts = more;
              spec = { ...spec, beats: [...BEATS[h].beats, ...more.map((t): Beat => ({ who: "narrator", kind: "data", text: t }))] };
              texts = [...texts.slice(0, BEATS[h].beats.length), ...more];
              if (stage === "dialogue") render();
            },
            () => undefined,
          )
        : Promise.resolve();
      loading = Promise.all([cueLoad, extraLoad]).then(() => undefined);
    } else if (opts.evidence) stage = "evidence";
    render();
  }

  function close(): void {
    house = null;
    spec = null;
    live = null;
    token++;
    root.removeAttribute("data-room-stage");
    mount.hidden = true;
  }

  /** The visitor moved the beats themselves: the live line gives way to the beats for this visit. */
  function takeOver(): void {
    live = null;
    liveOff = true;
  }

  function showLive(section: string | null, caption: string | null): void {
    const mine = spec?.section && section === spec.section && !liveOff ? caption : null;
    if (mine === live) return;
    live = mine;
    if (house && stage === "dialogue") render();
  }

  function next(): void {
    if (!spec || stage !== "dialogue") return;
    takeOver();
    if (index >= spec.beats.length - 1) toEvidence(true, true);
    else {
      index++;
      render();
    }
  }

  function back(): void {
    if (!spec || stage !== "dialogue" || index === 0) return;
    takeOver();
    index--;
    render();
  }

  /** Skipping shows the evidence but does not count the beats as heard. */
  function skip(): void {
    if (stage === "dialogue") {
      takeOver();
      toEvidence(false, true);
    }
  }

  function replay(): void {
    if (!spec) return;
    takeOver();
    index = 0;
    stage = "dialogue";
    render();
    box.focus({ preventScroll: true });
  }

  const isControl = (t: unknown): boolean => t === backBtn || t === nextBtn || t === skipLink || t === replayBtn;
  const inButton = (t: unknown): boolean => {
    let n: unknown = t;
    while (n && typeof n === "object") {
      if (n === backBtn || n === nextBtn) return true;
      if (n === box) return false;
      n = (n as { parentNode?: unknown }).parentNode;
    }
    return false;
  };

  box.addEventListener("click", (e) => {
    if (!inButton(e.target)) next();
  });
  nextBtn.addEventListener("click", () => next());
  backBtn.addEventListener("click", () => back());
  skipLink.addEventListener("click", (e) => {
    // handled here: the hash stays the room's route, and the beats are left as they are
    e.preventDefault();
    skip();
  });
  replayBtn.addEventListener("click", () => replay());

  function onKey(e: DEvent): void {
    if (!spec || stage !== "dialogue" || e.defaultPrevented) return;
    const t = e.target;
    const here = t === box || t === deps.title || t === backBtn || t === nextBtn;
    if (!here) return;
    if (e.key === "Enter" && e.shiftKey) {
      e.preventDefault();
      back();
      return;
    }
    if ((e.key === "Enter" || e.key === " ") && !e.shiftKey && !isControl(t)) {
      e.preventDefault();
      next();
    }
  }

  close();
  return {
    open,
    close,
    next,
    back,
    skip,
    replay,
    live: showLive,
    onKey,
    state: () => ({
      house,
      stage,
      index,
      count: spec?.beats.length ?? 0,
      text: text.textContent ?? "",
      who: who.textContent ?? "",
      portrait: !portrait.hidden,
      heard: house !== null && heard.has(house),
    }),
    settled: () => loading,
  };
}
