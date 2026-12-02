/**
 * Act 3 lookups and the Book game's state (Req 27). Pure functions, unit-tested.
 * Nothing here computes a result: labels are word lookups, the reveal is read from the data's
 * separate `book_reveal` block only once the visitor has asked for it, and no pick is judged.
 */
import type { BookCell, MachineAct3, MachineBook, HoroscopeRule } from "../data/types";

// ---------- the Book game

export interface RevealState {
  /** the Book number the visitor picked, or null */
  pick: number | null;
  /** the visitor pressed "Reveal" without picking */
  revealed: boolean;
}

export type RevealAction = { type: "pick"; book: number } | { type: "reveal" } | { type: "reset" };

export const REVEAL_START: RevealState = { pick: null, revealed: false };

/** A pick is final until the coin changes (reset): the answer is never undone by a second click. */
export function revealReducer(s: RevealState, a: RevealAction): RevealState {
  switch (a.type) {
    case "pick":
      return s.pick !== null || s.revealed ? s : { pick: a.book, revealed: true };
    case "reveal":
      return s.revealed ? s : { pick: s.pick, revealed: true };
    case "reset":
      return REVEAL_START;
  }
}

export function answerShown(s: RevealState): boolean {
  return s.revealed;
}

const ROMAN = ["", "I", "II", "III", "IV", "V"];
export function bookName(n: number): string {
  return `Book ${ROMAN[n] ?? String(n)}`;
}

/** The polite status line: confirms the visitor's action and never says whether a pick was right. */
export function revealStatus(s: RevealState): string {
  if (!s.revealed) return "";
  if (s.pick !== null) return `You chose ${bookName(s.pick)}. The answer is shown below the Books.`;
  return "The answer is shown below the Books.";
}

/** The reveal block for a coin, read only once the answer may be shown. */
export function revealFor(data: Pick<MachineAct3, "book_reveal">, asset: string, s: RevealState): { real_book_number: number; reveal_text: string } | null {
  if (!answerShown(s)) return null;
  const r = data.book_reveal[asset as keyof MachineAct3["book_reveal"]];
  return r ? { real_book_number: r.real_book_number, reveal_text: r.reveal_text } : null;
}

// ---------- labels (words, not results)

const BODY: Record<string, string> = {
  sun: "Sun",
  moon: "Moon",
  mercury: "Mercury",
  venus: "Venus",
  mars: "Mars",
  jupiter: "Jupiter",
  saturn: "Saturn",
};

const cap = (s: string): string => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);

/** "mercury:capricorn" -> "Mercury in Capricorn"; "moon_phase:waxing_crescent" -> "Waxing crescent Moon". */
export function cellName(cell: string): string {
  const [body, value] = cell.split(":");
  if (!body || !value) return cell;
  if (body === "moon_phase") return `${cap(value.replace(/_/g, " "))} Moon`;
  return `${BODY[body] ?? cap(body)} in ${cap(value.replace(/_/g, " "))}`;
}

export function bodyName(body: string): string {
  return BODY[body] ?? cap(body.replace(/_/g, " "));
}

/** The label of a cell in a Book (file lookup); "silent" when the cell is not in the Book. */
export function cellLabel(book: Pick<MachineBook, "cells">, cell: string): BookCell["label"] {
  return book.cells.find((c) => c.cell === cell)?.label ?? "silent";
}

/** The strongest cells of a Book: its doctrine, in the exported order, at most `n`. */
export function strongestCells(book: MachineBook, n = 5): { cell: string; name: string; label: BookCell["label"]; n: number; mean_display: string; t_display: string }[] {
  return book.doctrine.slice(0, n).map((d) => ({ cell: d.cell, name: cellName(d.cell), label: cellLabel(book, d.cell), n: d.n, mean_display: d.mean_display, t_display: d.t_display }));
}

/**
 * The condition clause of a rule's Generated text, cut before ", the Machine bets" (the rest says
 * the bet and the counts, which the plate shows apart). The whole text when the marker is absent.
 */
export function ruleCondition(rule: Pick<HoroscopeRule, "rule_text">): string {
  const i = rule.rule_text.indexOf(", the Machine bets");
  return i > 0 ? rule.rule_text.slice(0, i) : rule.rule_text;
}

/** At most this many leaves on the engraved plate (Req 27.1); a deeper tree is listed in the expand only. */
export const MAX_LEAVES = 8;

/** Act-3 data problems that make a Step unrenderable; empty when the coin's block is usable. */
export function act3Problems(data: MachineAct3, asset: string): string[] {
  const out: string[] = [];
  const a = data.assets[asset as keyof MachineAct3["assets"]];
  if (!a) return [`machine/act3.json has no block for ${asset}.`];
  if (a.horoscope.rules.length === 0) out.push("The horoscope has no rule.");
  if (a.horoscope.rules.length > MAX_LEAVES) out.push(`The horoscope has ${a.horoscope.rules.length} rules; the plate shows at most ${MAX_LEAVES}.`);
  if (a.book.books.length !== 3) out.push(`Expected three Books, found ${a.book.books.length}.`);
  for (const b of a.book.books) {
    for (const k of Object.keys(b)) if (/real|reveal|chance|offset/i.test(k)) out.push(`Book ${b.book_number} carries a field "${k}" that could give the answer away.`);
  }
  if (!data.book_reveal[asset as keyof MachineAct3["book_reveal"]]) out.push(`No reveal is stored for ${asset}.`);
  return out;
}
