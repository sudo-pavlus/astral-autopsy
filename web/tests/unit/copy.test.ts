import { describe, expect, it } from "vitest";
import html from "../../index.html?raw";

const sources = import.meta.glob("../../src/**/*.{ts,css}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

// Phrases only Generated text may contain (Req 4.2), and wording the export spec forbids
// ("Text rules", forbidden phrases): leverage changes risk, it is never said to leave Sharpe unchanged.
const FORBIDDEN = [
  ["cause", "of death"],
  ["alive,", "for now"],
  ["cannot change", "sharpe"],
  ["can't change", "sharpe"],
  ["does not change", "sharpe"],
  ["leverage", "cannot"],
  ["beat the", "market"],
  ["move", "markets"],
].map((p) => p.join(" "));

describe("static copy is result-neutral (Req 4.2, 4.3)", () => {
  it("finds the sources to scan", () => {
    expect(Object.keys(sources).length).toBeGreaterThan(20);
  });

  for (const phrase of FORBIDDEN) {
    it(`never says "${phrase}" in the site's source or HTML`, () => {
      for (const [file, text] of Object.entries(sources)) expect(text.toLowerCase().includes(phrase), file).toBe(false);
      expect(html.toLowerCase().includes(phrase)).toBe(false);
    });
  }

  it("never formats a P/L, Sharpe or p-value in TypeScript (Display strings only, Req 1.5)", () => {
    for (const [file, text] of Object.entries(sources)) {
      if (!file.endsWith(".ts")) continue;
      expect(/\b(pnl|sharpe|p_holm|median)\w*\s*\.\s*toFixed\(/i.test(text), file).toBe(false);
      expect(/\b(pnl|sharpe|median)\w*\s*\*\s*100\b/i.test(text), file).toBe(false);
    }
  });
});
