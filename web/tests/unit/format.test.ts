import { describe, expect, it } from "vitest";
import { formatBodyLine, formatDeg10, formatLongitude } from "../../src/format";

const SIGNS = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"];

describe("act-1 longitude formatting (design: pinned act-1 formatting)", () => {
  it("formats every deg10 value 0..299 like an independent decimal formatter", () => {
    // Independent oracle: an integer of tenths divided by ten and printed with one decimal.
    // (The Python reference table from the export tests is not available to this suite yet.)
    for (let deg10 = 0; deg10 <= 299; deg10++) {
      const whole = Math.trunc(deg10 / 10);
      const tenth = deg10 - whole * 10;
      const expected = `${whole}.${tenth}°`;
      expect(formatDeg10(deg10)).toBe(expected);
      expect(formatDeg10(deg10)).toBe(`${(deg10 / 10).toFixed(1)}°`);
    }
  });

  it("produces 300 distinct strings per sign, all with one decimal and no rounding to 30.0", () => {
    for (let s = 0; s < 12; s++) {
      const seen = new Set<string>();
      for (let deg10 = 0; deg10 <= 299; deg10++) {
        const t = formatLongitude(s, deg10, SIGNS);
        expect(t).toMatch(/^([0-9]|[12][0-9])\.[0-9]° [A-Z][a-z]+$/);
        expect(t.endsWith(` ${SIGNS[s]}`)).toBe(true);
        seen.add(t);
      }
      expect(seen.size).toBe(300);
      expect(seen.has(`30.0° ${SIGNS[s]}`)).toBe(false);
    }
  });

  it("matches the examples of the design", () => {
    expect(formatLongitude(2, 142, SIGNS)).toBe("14.2° Gemini");
    expect(formatLongitude(0, 0, SIGNS)).toBe("0.0° Aries");
    expect(formatLongitude(0, 299, SIGNS)).toBe("29.9° Aries");
    expect(formatLongitude(11, 5, SIGNS)).toBe("0.5° Pisces");
    expect(formatBodyLine("Mars", true, 2, 142, SIGNS)).toBe("Mars, retrograde, 14.2° Gemini");
    expect(formatBodyLine("Sun", false, 9, 102, SIGNS)).toBe("Sun, 10.2° Capricorn");
  });

  it("refuses values the export never writes", () => {
    for (const bad of [-1, 300, 1.5, Number.NaN]) expect(() => formatDeg10(bad)).toThrow(RangeError);
    for (const bad of [-1, 12, 0.5]) expect(() => formatLongitude(bad, 0, SIGNS)).toThrow(RangeError);
  });
});
