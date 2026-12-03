/**
 * The dialogue beats of each house (houses redesign, run 2): what is said in a room before its
 * evidence is shown. One or two short sentences per beat, four to eight beats per house.
 *
 * Where the words come from (no new claim, and no digit anywhere: numbers appear only in the
 * evidence, through the data's own templates):
 * - `cue` beats are the narrator's spoken captions (public/narration/<section>.json). The caption
 *   file is loaded at runtime, so the voice and the text agree; `text` is the same caption,
 *   used only if the file cannot be read (a unit test keeps the two identical).
 * - `lead` beats repeat an existing lead or explanation of index.html, word for word or shortened.
 * - `frame` beats are the house master's short in-character lines. They frame; they claim nothing
 *   that the page does not already say.
 *
 * Voices: the Astrologer solemn and sure of the tradition, the Machine dry and literal, Chance a
 * playful gambler. The Observatory, the Theatre, the belief room and the Vigil belong to the
 * narrator alone. No verdict is worded here, and no winner language is used (see BANNED_WORDS).
 */
import type { HouseId } from "./model";

export type Speaker = "master" | "narrator";

export interface Beat {
  who: Speaker;
  kind: "cue" | "lead" | "frame" | "data";
  /** For cue beats: the caption cues joined into this beat (indices into the section's cues). */
  cues?: readonly number[];
  text: string;
}

export interface Master {
  name: string;
  portrait: string;
  alt: string;
}

export interface HouseBeats {
  /** The narration section whose captions the cue beats quote (null: no narration). */
  section: string | null;
  /** The house master; null when the room is the narrator's alone. */
  master: Master | null;
  beats: readonly Beat[];
}

/** Words never used in a beat (whole words, any case). */
export const BANNED_WORDS = ["win", "wins", "winning", "winner", "winners", "beat", "beats", "beating", "outperform", "outperforms", "outperformed"] as const;

const cue = (cues: number[], text: string): Beat => ({ who: "narrator", kind: "cue", cues, text });
const lead = (text: string, who: Speaker = "narrator"): Beat => ({ who, kind: "lead", text });
const frame = (text: string): Beat => ({ who: "master", kind: "frame", text });

export const BEATS: Record<HouseId, HouseBeats> = {
  observatory: {
    section: "summoning",
    master: null,
    beats: [
      cue([0], "Draw the curtains, light the candle, and look up."),
      cue([1], "This is the real sky, drawn from the same tables that guide spacecraft, moving night by night as the dates go by."),
      lead("The gold circle is the path of the Sun through the year (the ecliptic), where the Moon and the planets wander."),
      cue([2], "Find the Moon, the wandering planets, and the sky of the day you arrived."),
      lead("The Moon is drawn with its real phase, lit on the side that faces the Sun."),
      cue([3], "Beneath them runs the price of Bitcoin, and the sky keeps its own rhythm, whatever the market does."),
      lead("Three oracles will be asked the same question: does the sky know which way the market moves?"),
    ],
  },
  astrologer: {
    section: "astrologer",
    master: { name: "The Astrologer", portrait: "houses/portraits/astrologer.jpg", alt: "The Astrologer: a hooded, bearded old man holding a candle and a brass astrolabe under the stars" },
    beats: [
      frame("Sit, traveller. I read the sky as the old books taught it."),
      cue([0], "The Astrologer steps forward, carrying rules from old tradition and published studies."),
      cue([1], "Each rule was written down and sealed before a single trade was tested, so none can be bent to fit the past."),
      frame("The tradition is old, and its rules are fixed. I will not bend them now."),
      cue([2], "Watch the sky events light up the map, and the bets fall onto the chart."),
      cue([3, 4], "It all looks plausible, even ordinary. That is exactly why it must be tested."),
      frame("Would any calendar have done as well? Only Chance can say."),
    ],
  },
  machine: {
    section: "machine",
    master: { name: "The Machine", portrait: "houses/portraits/machine.jpg", alt: "The Machine: a brass automaton with an orrery under a glass dome for a head, writing signs in an open book" },
    beats: [
      frame("I have no tradition. I have rows of sky and rows of prices."),
      cue([0], "Now the Machine awakens, and it knows no tradition at all."),
      cue([1], "It searches four years of sky and prices, and writes an astrology of its own: a new doctrine, rule by rule."),
      frame("Each rule I wrote says how often it held. I do not round them up."),
      lead("The solid line is the tested Machine: each day decided by a tree that never saw it. The dashed line was trained on the answers."),
      cue([2, 3], "But beware. Search through enough pairings of sky and price, and some astrology will always appear."),
      cue([4], "The question is whether this one is anything more than that."),
      frame("The record follows. I do not argue with it."),
    ],
  },
  chance: {
    section: "chance",
    master: { name: "Chance", portrait: "houses/portraits/chance.jpg", alt: "Chance: a blindfolded woman in a pale robe letting dice fall, before a cracked zodiac wheel" },
    beats: [
      frame("Step up, step up. Every calendar is a throw of the dice, and I throw blind."),
      cue([0], "Chance enters, wearing a thousand masks."),
      cue([1], "Each fake astrologer makes the very same bets, on dates moved at random."),
      frame("Same bets, same prices, same costs. Only the dates are mine to roll."),
      cue([2], "Together they show what luck alone can do with these prices."),
      cue([3], "Now the real oracle takes its place among them."),
      cue([4], "If it hides inside the pale crowd, its gift may be no gift at all."),
      frame("Place your bets, friend, and watch where the gold line lands."),
    ],
  },
  theatre: {
    section: "autopsy",
    master: null,
    beats: [
      cue([0], "The last act is the autopsy."),
      lead("Each pre-registered test receives a certificate. Its words are generated by the lab from its numbers, never written by hand."),
      lead("To be counted alive, a test must clear two bars."),
      cue([2], "Then the sealed years, which no oracle has ever seen, are opened once, and only once."),
      cue([3], "Whatever they hold, the verdict is written by the numbers, never by us."),
    ],
  },
  belief: {
    section: null,
    master: null,
    beats: [
      lead("Do you have a belief?"),
      lead("Pick a sky state, a bet, a coin and a market, and read its precomputed autopsy."),
      lead("Every belief on the menu is tested like the Astrologer's rules: the same prices, the same costs, against its own Chance."),
      lead("None of them was written down before testing, so none receives a verdict. These are autopsy notes."),
    ],
  },
  vigil: {
    section: "vigil",
    master: null,
    beats: [
      cue([0], "When the sealed years have spoken, the watch does not end."),
      cue([1], "Each night the oracles will place their bets again, on paper, for a day that has not yet come."),
      cue([2], "Chance keeps a twin beside each of them, and a public coin decides which way the twin will lean."),
      cue([3], "A few weeks prove nothing; a small effect would need more days than any of us will live."),
      cue([4], "So we keep the vigil, and let the days speak slowly."),
      lead("After the sealed years are opened, the three oracles keep trading on paper, one new day at a time."),
    ],
  },
};

/** Why a beat's text would break the rules above, or null. */
export function beatProblem(text: string): string | null {
  if (/\d/.test(text)) return "contains a digit";
  for (const w of BANNED_WORDS) if (new RegExp(`(?<![a-z])${w}(?![a-z])`, "i").test(text)) return `uses the word "${w}"`;
  return null;
}

/**
 * The beats' texts, with each cue beat taken from the loaded caption cues (`cues`, in file order).
 * A cue beat keeps its built-in text when the captions are missing, too short, or would break the
 * beat rules (a digit or a banned word), so a changed caption file can never put one on screen.
 */
export function resolveBeats(house: HouseId, cues: readonly string[] | null): string[] {
  return BEATS[house].beats.map((b) => {
    if (b.kind !== "cue" || !cues || !b.cues) return b.text;
    const parts = b.cues.map((i) => cues[i]);
    if (parts.some((p) => typeof p !== "string" || p.trim() === "")) return b.text;
    const joined = parts.map((p) => (p as string).trim()).join(" ");
    return beatProblem(joined) ? b.text : joined;
  });
}
