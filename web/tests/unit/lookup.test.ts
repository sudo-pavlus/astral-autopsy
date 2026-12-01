import { describe, expect, it } from "vitest";
import {
  availability,
  certificateGroups,
  chancePath,
  eventDays,
  eventsByDay,
  exitReasonText,
  lastDayAtOrBefore,
  logDomain,
  marketExtent,
  parseTestKey,
  phaseLabel,
  positiveExtent,
  runPath,
  segmentsOf,
  tradeAt,
  unionExtent,
} from "../../src/data/lookup";
import type { Certificate, MarketFile, RunLength, SkyEventEntry, Trade } from "../../src/data/types";

const ev = (id: string, day: number): SkyEventEntry => ({
  id, synthetic: false, ts_utc: "2020-01-01T00:00:00Z", day, kind: "moon_phase", subtype: "new", bodies: ["moon", "sun"], lon10: {}, label_text: id,
});

describe("file paths from the contract's patterns", () => {
  it("builds run and Chance paths of a featured Test", () => {
    expect(runPath("waxing-moon-long", "BTCUSDT", "futures")).toBe("runs/astrologer/waxing-moon-long/BTCUSDT-futures.json");
    expect(chancePath("waxing-moon-long", "ETHUSDT", "spot")).toBe("chance/astrologer/waxing-moon-long/ETHUSDT-spot.json");
  });
});

describe("phaseLabel", () => {
  it("reads the export's {id, name} objects and the older plain strings", () => {
    expect(phaseLabel({ id: "full", name: "Full Moon" })).toBe("Full Moon");
    expect(phaseLabel("waxing crescent")).toBe("waxing crescent");
    expect(phaseLabel(undefined)).toBeUndefined();
  });
});

describe("availability (export R3)", () => {
  it("is built only when the manifest says so; absent counts as not built", () => {
    expect(availability({ availability: { machine: "built" } }, "machine")).toBe("built");
    expect(availability({ availability: { machine: "not_built" } }, "machine")).toBe("not_built");
    expect(availability({}, "machine")).toBe("not_built");
    expect(availability({ availability: { menu: "built" } }, "machine")).toBe("not_built");
  });
});

describe("extents (axis extents only)", () => {
  const market = (assets: MarketFile["assets"], extent?: MarketFile["extent"]): MarketFile => ({
    schema: "astral-autopsy/market", schema_version: 1, build_id: "x", start_day: "2020-01-01", assets, buy_and_hold: {},
    ...(extent ? { extent } : {}),
  });

  it("prefers assets[a].extent and falls back to the top-level extent", () => {
    expect(marketExtent(market({ BTCUSDT: { close: [1], extent: [2, 3] } }, { BTCUSDT: [9, 9] }), "BTCUSDT")).toEqual([2, 3]);
    expect(marketExtent(market({ BTCUSDT: { close: [1] } }, { BTCUSDT: [4, 5] }), "BTCUSDT")).toEqual([4, 5]);
    expect(marketExtent(market({}), "ETHUSDT")).toBeUndefined();
  });

  it("ignores zeros (equity after a liquidation) for a log axis", () => {
    expect(positiveExtent([1, 1.2, 0.7, 0, 0])).toEqual([0.7, 1.2]);
    expect(positiveExtent([0, 0])).toBeNull();
  });

  it("joins two extents and widens a flat one", () => {
    expect(unionExtent([0.8, 1.5], [0.5, 1.2])).toEqual([0.5, 1.5]);
    expect(unionExtent(null, [1, 2])).toEqual([1, 2]);
    expect(unionExtent(undefined, null)).toBeNull();
    const [lo, hi] = logDomain([1, 1]);
    expect(lo).toBeLessThan(1);
    expect(hi).toBeGreaterThan(1);
    expect(logDomain([0.5, 3])).toEqual([0.5, 3]);
  });
});

describe("events by day", () => {
  it("groups in file order, drops days outside the period (export R8) and finds the last event day", () => {
    const by = eventsByDay([ev("a", -1), ev("b", 3), ev("c", 3), ev("d", 10), ev("e", 12)], 0, 12);
    expect([...by.keys()]).toEqual([3, 10]);
    expect(by.get(3)?.map((e) => e.id)).toEqual(["b", "c"]);
    const days = eventDays(by);
    expect(lastDayAtOrBefore(days, 2)).toBe(-1);
    expect(lastDayAtOrBefore(days, 3)).toBe(3);
    expect(lastDayAtOrBefore(days, 9)).toBe(3);
    expect(lastDayAtOrBefore(days, 11)).toBe(10);
  });

  it("applies the offset between the events file and the run", () => {
    const by = eventsByDay([ev("a", 5)], -5, 10);
    expect([...by.keys()]).toEqual([0]);
  });
});

describe("segmentsOf", () => {
  it("returns the LONG and SHORT runs of a run-length list", () => {
    const rl: RunLength[] = [[0, 3, 0], [3, 2, 1], [5, 4, -1], [9, 1, 1]];
    expect(segmentsOf(rl, 1)).toEqual([[3, 2], [9, 1]]);
    expect(segmentsOf(rl, -1)).toEqual([[5, 4]]);
  });
});

describe("trades across leverages (export R7)", () => {
  const trade: Trade = {
    trade_id: 4, position: "LONG", entry_decision_day: "2021-01-01", entry_day: "2021-01-02", exit_decision_day: null, exit_day: null,
    entry_fill_price_display: "1.00", exit_fill_price_display: null, reason_event_id: null, exit_reason_event_id: null, seance_text: "",
    by_leverage: { "1": { exists: true, exit_reason: "open_at_end", pnl_display: "+1.00% of equity" }, "3": { exists: false } },
  };

  it("returns the leverage block only where the trade opened", () => {
    expect(tradeAt(trade, "1")?.pnl_display).toBe("+1.00% of equity");
    expect(tradeAt(trade, "3")).toBeNull();
    expect(tradeAt(trade, "2")).toBeNull();
  });

  it("words the exit reasons without inventing new ones", () => {
    expect(exitReasonText("liquidation")).toBe("liquidation");
    expect(exitReasonText("open_at_end")).toContain("still open");
    expect(exitReasonText("some_new_reason")).toBe("some new reason");
    expect(exitReasonText(undefined)).toBe("not recorded");
  });
});

describe("test keys and certificate groups", () => {
  it("parses the report's seven-part key", () => {
    expect(parseTestKey("astrologer|r|BTCUSDT|futures|1|dev|direction")).toEqual({
      oracle: "astrologer", ruleId: "r", asset: "BTCUSDT", mode: "futures", leverage: "1", period: "dev", question: "direction",
    });
    expect(parseTestKey("astrologer|r|BTCUSDT")).toBeNull();
  });

  it("keeps Family order inside each oracle and puts descriptive Tests after the Family", () => {
    const c = (key: string, oracle: "astrologer" | "machine", inFamily: boolean): Certificate =>
      ({ test_key: key, oracle, in_family: inFamily } as unknown as Certificate);
    const g = certificateGroups({
      certificates: [c("a2", "astrologer", true), c("a1", "astrologer", true), c("m1", "machine", true), c("s1", "astrologer", false), c("a3", "astrologer", true)],
    });
    expect(g.astrologer.map((x) => x.test_key)).toEqual(["a2", "a1", "a3"]);
    expect(g.machine.map((x) => x.test_key)).toEqual(["m1"]);
    expect(g.descriptive.map((x) => x.test_key)).toEqual(["s1"]);
    expect(g.conviction).toEqual([]);
  });
});
