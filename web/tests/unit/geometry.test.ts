import { describe, expect, it } from "vitest";
import { polar } from "../../src/components/geometry";

const close = (a: number, b: number): boolean => Math.abs(a - b) < 1e-9;

describe("sky-map geometry (Req 6.1)", () => {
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
});
