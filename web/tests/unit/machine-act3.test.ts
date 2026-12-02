import { describe, expect, it } from "vitest";
import { checkFile } from "../../src/data/guards";
import type { MachineAct3 } from "../../src/data/types";
import { chanceView } from "../../src/acts/chance-view";
import fixtureManifest from "../fixtures/data/manifest.json";
import fixtureAct3 from "../fixtures/data/machine/act3.json";
import {
  act3Problems,
  answerShown,
  bookName,
  cellName,
  REVEAL_START,
  revealFor,
  revealReducer,
  revealStatus,
  ruleCondition,
  strongestCells,
} from "../../src/acts/machine-lookup";

const manifest = fixtureManifest as { build_id: string };
const act3 = (): Record<string, any> => JSON.parse(JSON.stringify(fixtureAct3));
const check = (data: unknown) => checkFile("machine/act3.json", data, "astral-autopsy/machine-act3", manifest.build_id, true);

describe("act-3 data guards", () => {
  it("accepts the fixture act3 file", () => {
    expect(check(act3()).ok).toBe(true);
  });

  it("refuses a Book that carries the answer", () => {
    const d = act3();
    const asset = Object.keys(d["assets"])[0]!;
    d["assets"][asset].book.books[0].is_real = true;
    const r = check(d);
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error.message).toMatch(/carries the answer/);
  });

  it("refuses a coin without a stored reveal", () => {
    const d = act3();
    const asset = Object.keys(d["assets"])[0]!;
    delete d["book_reveal"][asset];
    const r = check(d);
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error.message).toMatch(/no Book reveal/);
  });

  it("refuses an incomplete Book", () => {
    const d = act3();
    const asset = Object.keys(d["assets"])[0]!;
    delete d["assets"][asset].book.books[1].doctrine;
    expect(check(d).ok).toBe(false);
  });

  it("refuses a coin block without its in-sample label", () => {
    const d = act3();
    const asset = Object.keys(d["assets"])[0]!;
    d["assets"][asset].in_sample.sample = "walk_forward";
    expect(check(d).ok).toBe(false);
  });

  it("act3Problems is empty for the fixture coin and names a missing coin", () => {
    const d = act3() as unknown as MachineAct3;
    const asset = Object.keys(d.assets)[0]!;
    expect(act3Problems(d, asset)).toEqual([]);
    expect(act3Problems(d, "NOPEUSDT")[0]).toMatch(/no block/);
  });

  it("act3Problems flags more than 8 leaves and a Book with an answer-like field", () => {
    const d = act3() as any;
    const asset = Object.keys(d.assets)[0]!;
    const rule = d.assets[asset].horoscope.rules[0];
    d.assets[asset].horoscope.rules = Array.from({ length: 9 }, () => rule);
    d.assets[asset].book.books[2].chance_offset = 5;
    const p = act3Problems(d, asset);
    expect(p.some((x) => /at most 8/.test(x))).toBe(true);
    expect(p.some((x) => /give the answer away/.test(x))).toBe(true);
  });
});

describe("the Book reveal", () => {
  const data = { book_reveal: { BTCUSDT: { real_book_number: 2, chance_offsets_display: ["1", "2"], reveal_text: "Book 2 is the real one." } } } as Pick<MachineAct3, "book_reveal">;

  it("shows nothing before a pick or Reveal", () => {
    expect(answerShown(REVEAL_START)).toBe(false);
    expect(revealFor(data, "BTCUSDT", REVEAL_START)).toBeNull();
    expect(revealStatus(REVEAL_START)).toBe("");
  });

  it("a pick shows the answer and the status never judges it", () => {
    const s = revealReducer(REVEAL_START, { type: "pick", book: 3 });
    expect(s).toEqual({ pick: 3, revealed: true });
    expect(revealFor(data, "BTCUSDT", s)?.reveal_text).toBe("Book 2 is the real one.");
    const status = revealStatus(s);
    expect(status).toContain("Book III");
    expect(status).not.toMatch(/right|wrong|correct/i);
  });

  it("Reveal without a pick shows the answer; later picks change nothing", () => {
    const s = revealReducer(REVEAL_START, { type: "reveal" });
    expect(s).toEqual({ pick: null, revealed: true });
    expect(revealReducer(s, { type: "pick", book: 1 })).toBe(s);
    expect(revealFor(data, "BTCUSDT", s)?.real_book_number).toBe(2);
  });

  it("a first pick is final and reset starts over", () => {
    const s = revealReducer(REVEAL_START, { type: "pick", book: 1 });
    expect(revealReducer(s, { type: "pick", book: 2 }).pick).toBe(1);
    expect(revealReducer(s, { type: "reset" })).toEqual(REVEAL_START);
  });

  it("returns null for a coin without a reveal", () => {
    expect(revealFor(data, "ETHUSDT", { pick: 1, revealed: true })).toBeNull();
  });
});

describe("act-3 labels", () => {
  it("names cells in words", () => {
    expect(cellName("mercury:capricorn")).toBe("Mercury in Capricorn");
    expect(cellName("moon_phase:waxing_crescent")).toBe("Waxing crescent Moon");
    expect(cellName("odd")).toBe("odd");
    expect(bookName(3)).toBe("Book III");
  });

  it("cuts a rule's condition before the bet and keeps the whole text otherwise", () => {
    expect(ruleCondition({ rule_text: "When the Moon wanes, the Machine bets on a rise (LONG)." })).toBe("When the Moon wanes");
    expect(ruleCondition({ rule_text: "No marker here." })).toBe("No marker here.");
  });

  it("strongest cells follow the doctrine order and read labels from the cells", () => {
    const book = {
      book_number: 1,
      n_strong: 2,
      t_threshold_display: "2",
      doctrine_empty_text: null,
      cells: [
        { cell: "sun:leo", n: 10, mean_display: "+1%", label: "benefic", strong: true },
        { cell: "moon:aries", n: 9, mean_display: "−1%", label: "malefic", strong: true },
      ],
      doctrine: [
        { cell: "moon:aries", n: 9, mean_display: "−1%", t_display: "3.0", sentence_text: "x" },
        { cell: "sun:leo", n: 10, mean_display: "+1%", t_display: "2.5", sentence_text: "y" },
      ],
    } as const;
    const s = strongestCells(book as any, 5);
    expect(s.map((c) => c.cell)).toEqual(["moon:aries", "sun:leo"]);
    expect(s.map((c) => c.label)).toEqual(["malefic", "benefic"]);
  });
});

describe("act-4 Stage view", () => {
  it("shows the Machine's histogram on the Machine Step and switches back on scrolling up", () => {
    expect(chanceView(0, "ok")).toBe("cloud");
    expect(chanceView(1, "ok")).toBe("cloud");
    expect(chanceView(2, "ok")).toBe("histogram");
    expect(chanceView(3, "ok")).toBe("mhist");
    expect(chanceView(2, "ok")).toBe("histogram");
  });

  it("the Machine Step ignores the Astrologer Test's state; other Steps show it", () => {
    expect(chanceView(3, "untestable")).toBe("mhist");
    expect(chanceView(3, "missing")).toBe("mhist");
    expect(chanceView(2, "untestable")).toBe("untestable");
    expect(chanceView(0, "missing")).toBe("missing");
  });
});
