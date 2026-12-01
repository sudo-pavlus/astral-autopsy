import { describe, expect, it } from "vitest";
import { linearTicks, logTicks, moonMarkPlan, tickLabel, yearTicks } from "../../src/components/axes";
import { annulusPath } from "../../src/components/geometry";
import { mulberry32 } from "../../src/motion";

const logPos = (t: number, lo: number, hi: number, len: number): number => (len * (Math.log(t) - Math.log(lo))) / (Math.log(hi) - Math.log(lo));

function minGap(ticks: number[], lo: number, hi: number, len: number): number {
  let g = Infinity;
  for (let i = 1; i < ticks.length; i++) g = Math.min(g, logPos(ticks[i]!, lo, hi, len) - logPos(ticks[i - 1]!, lo, hi, len));
  return g;
}

describe("logTicks (review finding 3: price labels must not collide)", () => {
  it("keeps labels apart on a short phone chart and inside the domain", () => {
    const [lo, hi] = [3800, 69000];
    for (const len of [60, 120, 224, 400, 700]) {
      const t = logTicks(lo, hi, len, 27);
      expect(t.length, `len ${len}`).toBeGreaterThan(0);
      for (const v of t) expect(v >= lo && v <= hi).toBe(true);
      expect([...t].sort((a, b) => a - b)).toEqual(t);
      if (t.length >= 2) expect(minGap(t, lo, hi, len)).toBeGreaterThanOrEqual(27);
    }
  });

  it("gives more labels to a taller axis, never fewer", () => {
    const short = logTicks(3800, 69000, 120, 27).length;
    const tall = logTicks(3800, 69000, 700, 27).length;
    expect(tall).toBeGreaterThanOrEqual(short);
  });

  it("uses linear ticks for a narrow equity domain", () => {
    const t = logTicks(0.82, 1.31, 200, 24);
    expect(t.length).toBeGreaterThanOrEqual(2);
    for (const v of t) expect(v >= 0.82 && v <= 1.31).toBe(true);
    expect(minGap(t, 0.82, 1.31, 200)).toBeGreaterThanOrEqual(24);
  });

  it("holds the spacing for seeded random domains and lengths", () => {
    const rnd = mulberry32(7);
    for (let k = 0; k < 300; k++) {
      const lo = Math.exp(-3 + rnd() * 12);
      const hi = lo * (1.05 + rnd() * 400);
      const len = 40 + rnd() * 800;
      const t = logTicks(lo, hi, len, 24);
      for (const v of t) expect(v >= lo * (1 - 1e-12) && v <= hi * (1 + 1e-12)).toBe(true);
      if (t.length >= 2) expect(minGap(t, lo, hi, len)).toBeGreaterThanOrEqual(24 - 1e-9);
    }
  });

  it("returns nothing for an invalid domain", () => {
    expect(logTicks(0, 10, 100, 20)).toEqual([]);
    expect(logTicks(5, 5, 100, 20)).toEqual([]);
    expect(logTicks(5, 50, 0, 20)).toEqual([]);
  });
});

describe("linearTicks", () => {
  it("spaces labels by the available width", () => {
    const t = linearTicks(-2, 2, 300, 48);
    expect(t.length).toBeGreaterThanOrEqual(2);
    for (let i = 1; i < t.length; i++) expect(((t[i]! - t[i - 1]!) / 4) * 300).toBeGreaterThanOrEqual(48);
  });
});

describe("tickLabel", () => {
  it("writes axis labels with thousands separators and a true minus sign", () => {
    expect(tickLabel(50000)).toBe("50,000");
    expect(tickLabel(0.8)).toBe("0.8");
    expect(tickLabel(-1.5)).toBe("\u22121.5");
    expect(tickLabel(0)).toBe("0");
  });
});

describe("moonMarkPlan (review finding 3: the moon row must not become a solid bar)", () => {
  it("drops full moons and shrinks the dots on a phone", () => {
    const pxPerDay = 343 / 1460;
    const p = moonMarkPlan(pxPerDay, 3.5);
    expect(p.showFull).toBe(false);
    expect(p.showQuarter).toBe(false);
    // the gap between two new-moon dots is at least as wide as a dot
    expect(pxPerDay * 29.53 - 2 * p.r).toBeGreaterThanOrEqual(2 * p.r - 1e-9);
  });

  it("keeps full moons on a desktop stage and never lets marks touch", () => {
    const pxPerDay = 760 / 1460;
    const p = moonMarkPlan(pxPerDay, 3.5);
    expect(p.showFull).toBe(true);
    expect(2 * p.r).toBeLessThan((pxPerDay * 29.53) / 2);
  });

  it("never exceeds the marker token", () => {
    for (const ppd of [0.05, 0.2, 0.5, 1, 4]) expect(moonMarkPlan(ppd, 3.5).r).toBeLessThanOrEqual(3.5);
  });
});

describe("yearTicks", () => {
  it("spans the development period by calendar year, leap year included", () => {
    const y = yearTicks("2020-01-01", 1461);
    expect(y.map((t) => t.year)).toEqual([2020, 2021, 2022, 2023]);
    expect(y[0]).toEqual({ year: 2020, start: 0, end: 366 });
    expect(y[3]).toEqual({ year: 2023, start: 1096, end: 1460 });
  });
});

describe("annulusPath", () => {
  it("draws two closed circles for an even-odd ring", () => {
    const d = annulusPath(370, 480);
    expect(d.match(/Z/g)).toHaveLength(2);
    expect(d.startsWith("M480 0")).toBe(true);
    expect(d).toContain("M370 0");
  });
});
