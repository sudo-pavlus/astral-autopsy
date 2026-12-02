// Guard for the removal of the old zodiac wheel (wheel.ts): no stylesheet keeps its selectors
// or its tokens. (File name left by a headless run that could not rename files; rename freely.)
import { describe, expect, it } from "vitest";

const sheets = import.meta.glob<string>("../../src/styles/*.css", { query: "?raw", import: "default", eager: true });

describe("the removed wheel leaves no CSS behind", () => {
  it("has no .wheel / .wheel__* selectors, wheel keyframes or wheel-only tokens", () => {
    expect(Object.keys(sheets).length).toBeGreaterThan(5);
    for (const [file, css] of Object.entries(sheets)) {
      expect(css, file).not.toMatch(/\.wheel(__|--|\s*\{|\[)/);
      expect(css, file).not.toMatch(/wheel-turn|--c-plate-[ab]\b|--c-brass-|--c-hatch-dark/);
    }
  });
});
