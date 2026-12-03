/**
 * The scene “the best of the menu” inside the belief room's dialogue (menu amendment, Req 15).
 *
 * The index names the pick (the menu's smallest development p-value among the futures Combos);
 * the browser selects nothing. The order is fixed: first how the pick was found, with the
 * expected count of chance hits (the index's own before-reveal text), then its development
 * result, then its test block, whatever it is.
 *
 * Every beat is built from parts: `lit` parts are written here and hold no digit and no winner
 * language (tested); `data` parts are the files' Display and text fields, as they are. The word
 * for the top of a ranking appears only inside the quoted scene title.
 */
import type { ComboFile, MenuIndex } from "../data/menu";

export type ScenePart = { lit: string } | { data: string };
export interface SceneBeat {
  step: "title" | "calendar" | "caveat" | "dev" | "test";
  parts: ScenePart[];
  text: string;
}

export const SCENE_TITLE = "“the best of the menu”";

const beat = (step: SceneBeat["step"], ...parts: ScenePart[]): SceneBeat => ({
  step,
  parts,
  text: parts.map((p) => ("lit" in p ? p.lit : p.data)).join(""),
});

/**
 * The scene's beats in order, or null when the index names no pick or the loaded Combo is not
 * the pick (then the scene is left out; nothing is guessed).
 */
export function sceneBeats(index: MenuIndex | null, combo: ComboFile | null): SceneBeat[] | null {
  const pick = index?.pick;
  if (!index || !pick || !combo || combo.key !== pick.key) return null;
  const cert = combo.dev.certificate;
  const median = combo.dev.chance.median_display;
  const out: SceneBeat[] = [
    beat("title", { lit: `One last scene, which a browser might call ${SCENE_TITLE}. It is named here for what it is: ` }, { data: pick.heading }, { lit: "." }),
    beat("caveat", { data: pick.before_reveal_text }),
    ...(pick.calendar_text ? [beat("calendar", { data: pick.calendar_text })] : []),
    beat(
      "dev",
      { lit: "The rule: " },
      { data: combo.labels.combo },
      { lit: ". In the development years its Sharpe was " },
      { data: cert.sharpe_display },
      ...(median ? [{ lit: ", against its own Chance median of " }, { data: median }] : []),
      { lit: "; one-sided p = " },
      { data: cert.p_display },
      { lit: "." },
    ),
  ];
  const t = combo.test;
  if (t.status === "computed") out.push(beat("test", { data: t.text }));
  else out.push(beat("test", { lit: "Its unseen years are still sealed; nothing about them is shown." }));
  return out;
}
