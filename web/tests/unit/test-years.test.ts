import { describe, expect, it } from "vitest";
import html from "../../index.html?raw";
import { certTestPoint, openedChanceTest, openedRunTest } from "../../src/data/guards";

describe("the opened test years (export R30)", () => {
  it("reads nothing from a sealed block", () => {
    const sealed = { status: "sealed" };
    expect(certTestPoint({ test: sealed })).toBeNull();
    expect(openedRunTest(sealed)).toBeNull();
    expect(openedChanceTest(sealed)).toBeNull();
  });

  it("reads a certificate's test-period point only with numbers and Display strings", () => {
    const test = { status: "evaluated", sharpe_value: 0.5, sharpe_display: "0.50", chance_median_value: 0.1, chance_median_display: "0.10" };
    expect(certTestPoint({ test })).toEqual({ sharpe: 0.5, sharpeDisplay: "0.50", median: 0.1, medianDisplay: "0.10" });
    expect(certTestPoint({ test: { ...test, chance_median_value: null, chance_median_display: null } })?.median).toBeNull();
    expect(certTestPoint({ test: { ...test, sharpe_value: "0.5" } })).toBeNull();
  });

  it("needs the 1x curve of an opened run block and the rank text of an opened Chance block", () => {
    expect(openedRunTest({ status: "evaluated", start_day: "2024-01-01", equity: { "1": [1] }, summary: {} })).not.toBeNull();
    expect(openedRunTest({ status: "evaluated", start_day: "2024-01-01", equity: {}, summary: {} })).toBeNull();
    expect(openedChanceTest({ status: "evaluated", rank_text: "x", cloud: null })).not.toBeNull();
    expect(openedChanceTest({ status: "evaluated", rank_text: "x", cloud: { day_index: [] } })).toBeNull();
  });

  it("shows the sealed words without JavaScript and keeps the evaluated words hidden until the manifest says so", () => {
    const sealed = [...html.matchAll(/<[^>]+data-when="sealed"[^>]*>/g)];
    const evaluated = [...html.matchAll(/<[^>]+data-when="evaluated"[^>]*>/g)];
    expect(sealed.length).toBeGreaterThan(0);
    expect(evaluated.length).toBe(sealed.length);
    for (const [tag] of sealed) expect(tag).not.toMatch(/\shidden/);
    for (const [tag] of evaluated) expect(tag).toMatch(/\shidden/);
  });
});
