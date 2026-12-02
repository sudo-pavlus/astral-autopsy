import { describe, expect, it } from "vitest";
import { clearY, seriesSpan } from "../../src/components/label-place";

describe("direct label placement", () => {
  it("keeps the preferred position when it is clear", () => {
    expect(clearY([{ lo: 80, hi: 120 }], 20, 0, 200, 40)).toBe(40);
  });

  it("moves the label off a curve into the nearest gap", () => {
    // the curve occupies 90..130; preferred centre 100 is on it; the gap above ends at 90
    expect(clearY([{ lo: 90, hi: 130 }], 20, 0, 200, 100)).toBe(80);
    expect(clearY([{ lo: 90, hi: 130 }], 20, 0, 200, 125)).toBe(140);
  });

  it("returns null when no gap is tall enough", () => {
    expect(clearY([{ lo: 0, hi: 95 }, { lo: 105, hi: 200 }], 20, 0, 200, 100)).toBeNull();
  });

  it("keeps the label inside the plot", () => {
    expect(clearY([], 20, 50, 150, 0)).toBe(60);
    expect(clearY([], 20, 50, 150, 999)).toBe(140);
  });

  it("measures a series' span over a range of indices, skipping values that are not drawn", () => {
    const y = (v: number): number => 100 - v;
    expect(seriesSpan([1, 5, 0, 9, 2], 1, 3, y, 2)).toEqual({ lo: 89, hi: 97 });
    expect(seriesSpan([0, 0], 0, 1, y, 2)).toBeNull();
  });
});
