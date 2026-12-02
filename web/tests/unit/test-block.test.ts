// Test-period blocks, sealed and evaluated. Fixture values only: the evaluated blocks below are made up here,
// shaped like the export's (export design R30); the real site stays sealed until the single final run.
import { describe, expect, it } from "vitest";
import { testBlockLines } from "../../src/data/guards";

const CERT = {
  status: "evaluated",
  test_key: "astrologer|fixture|BTCUSDT|futures|1|test|direction",
  sharpe_display: "0.12",
  chance_median_display: "\u22120.05",
  above_median: true,
  alive: false,
  dev_status: "dev_fail",
  cause_text: "chance",
  verdict_text: "Cause of death: chance. It failed the development stage, so the unseen years 2024\u20132026 cannot revive it.",
};
const RUN = {
  status: "evaluated",
  period: "test",
  summary: { "1": { sharpe_display: "0.30", text: "At 1x the account ends at 1.1000\u00d7." }, "3": { sharpe_display: "0.10", text: "At 3x ..." } },
  leverage_text: "The 2x and 3x views show risk only.",
};
const CHANCE = { status: "evaluated", real_sharpe_display: "0.30", median_display: "0.01", rank_text: "It is above the middle." };

describe("testBlockLines", () => {
  it("returns null while sealed, so the panel draws the seal", () => {
    expect(testBlockLines({ status: "sealed" })).toBeNull();
    expect(testBlockLines(null)).toBeNull();
    expect(testBlockLines({ status: "other" })).toBeNull();
  });
  it("reads a certificate's exported lines and words", () => {
    const l = testBlockLines(CERT)!;
    expect(l.sharpe).toBe("0.12");
    expect(l.median).toBe("\u22120.05");
    expect(l.texts[0]).toMatch(/^Cause of death: chance\./);
  });
  it("reads a run's 1x summary and the leverage note", () => {
    const l = testBlockLines(RUN)!;
    expect(l.sharpe).toBe("0.30");
    expect(l.median).toBeNull();
    expect(l.texts).toEqual(["At 1x the account ends at 1.1000\u00d7.", "The 2x and 3x views show risk only."]);
  });
  it("reads a Chance file's real Sharpe, median and rank text", () => {
    const l = testBlockLines(CHANCE)!;
    expect([l.sharpe, l.median, l.texts]).toEqual(["0.30", "0.01", ["It is above the middle."]]);
  });
});
