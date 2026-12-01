import { describe, expect, it } from "vitest";
import { angularDistance, assignLanes, polar, rotationToward } from "../../src/components/geometry";

const close = (a: number, b: number): boolean => Math.abs(a - b) < 1e-9;

describe("wheel geometry (Req 6.1)", () => {
  it("puts 0° Aries at 9 o'clock and runs counter-clockwise on screen (SVG y down)", () => {
    const [x0, y0] = polar(0, 100);
    expect(close(x0, -100) && close(y0, 0)).toBe(true); // left
    const [x90, y90] = polar(90, 100);
    expect(close(x90, 0) && close(y90, 100)).toBe(true); // bottom: counter-clockwise from the left
    const [x180, y180] = polar(180, 100);
    expect(close(x180, 100) && close(y180, 0)).toBe(true); // right
    const [x270, y270] = polar(270, 100);
    expect(close(x270, 0) && close(y270, -100)).toBe(true); // top
  });

  it("rotationToward points +x at the given longitude", () => {
    for (const lon of [0, 33.3, 90, 181.2, 270, 359.9]) {
      const a = (rotationToward(lon) * Math.PI) / 180;
      const [px, py] = polar(lon, 1);
      expect(Math.cos(a)).toBeCloseTo(px, 9);
      expect(Math.sin(a)).toBeCloseTo(py, 9);
    }
  });

  it("angular distance wraps at 0/360", () => {
    expect(angularDistance(359, 1)).toBe(2);
    expect(angularDistance(10, 350)).toBe(20);
    expect(angularDistance(0, 180)).toBe(180);
  });

  it("assigns lanes in input order without overlaps inside a lane", () => {
    const placed = assignLanes(
      [
        { id: "sun", lon: 100 },
        { id: "mercury", lon: 104 },
        { id: "venus", lon: 107 },
        { id: "mars", lon: 300 },
      ],
      [9.5, 11, 13],
    );
    expect(placed.map((p) => p.id)).toEqual(["sun", "mercury", "venus", "mars"]);
    expect(placed.map((p) => p.lane)).toEqual([0, 1, 2, 0]);
  });
});
