/**
 * Fixture coverage for the file types the acts render (Req 25.2 and the web task): a liquidated
 * 3x run, a spot run with spot_mapped, an untestable Chance file, a missing Chance file, a
 * synthetic aspect-window reason, a Family with pending Machine tests and descriptive spot
 * certificates after the Family. The fixtures are synthetic (fixture: true) and sealed.
 */
import { describe, expect, it } from "vitest";
import { dayIndex } from "../../src/data/dates";
import { certificateGroups, chancePath, runPath, tradeAt } from "../../src/data/lookup";
import type { ChanceFile, EventsFile, Manifest, MarketFile, RulesFile, RunFile, VerdictsFile } from "../../src/data/types";

const files = import.meta.glob("../fixtures/data/**/*.json", { eager: true, import: "default" }) as Record<string, unknown>;
const get = <T>(p: string): T => files[`../fixtures/data/${p}`] as T;
const manifest = get<Manifest>("manifest.json");
const has = (p: string): boolean => manifest.files.some((f) => f.path === p);

const RULE_WAX = "fixture-waxing-moon-long";
const RULE_MER = "fixture-mercury-retrograde-short";
const RULE_TRI = "fixture-jupiter-saturn-trine-long";

describe("manifest additions of the export design", () => {
  it("declares availability and method texts", () => {
    expect(manifest.availability).toMatchObject({ astrologer: "built", machine: "not_built", chance_machine: "not_built", menu: "not_built" });
    for (const k of ["fills_text", "costs_text", "futures_text", "funding_text", "leverage_text"]) {
      expect(typeof manifest.methods?.[k], k).toBe("string");
    }
  });

  it("lists the rules file under the export's schema name", () => {
    expect(manifest.files.find((f) => f.path === "astrologer/rules.json")?.schema).toBe("astral-autopsy/astrologer-rules");
    expect(get<RulesFile>("astrologer/rules.json").rules.map((r) => r.id)).toEqual([RULE_WAX, RULE_MER, RULE_TRI]);
  });
});

describe("a liquidated 3x futures run", () => {
  const run = get<RunFile>(runPath(RULE_WAX, "BTCUSDT", "futures"));
  const liq = run.dev.liquidation["3"];

  it("has a liquidation record at 3x only, with its generated sentence", () => {
    expect(run.dev.liquidation["1"]).toBeNull();
    expect(liq).not.toBeNull();
    expect(liq?.text).toContain(liq?.day ?? "?");
    expect(run.dev.summary["3"]?.text).toContain(liq?.day ?? "?");
  });

  it("keeps equity at zero from the liquidation day on and never negative", () => {
    const eq = run.dev.equity["3"] ?? [];
    const li = dayIndex(liq!.day, run.dev.start_day);
    expect(eq[li]).toBe(0);
    expect(eq.slice(li).every((v) => v === 0)).toBe(true);
    expect(eq.every((v) => v >= 0)).toBe(true);
    expect(run.dev.extent["3"]![0]).toBeGreaterThan(0);
  });

  it("marks trades after the liquidation as not opened at 3x, and one trade as liquidated", () => {
    const at3 = run.dev.trades.map((t) => tradeAt(t, "3"));
    expect(at3.some((t) => t === null)).toBe(true);
    expect(at3.filter((t) => t?.exit_reason === "liquidation")).toHaveLength(1);
    expect(run.dev.trades.every((t) => tradeAt(t, "1") !== null)).toBe(true);
  });
});

describe("a spot run with spot_mapped", () => {
  const run = get<RunFile>(runPath(RULE_MER, "BTCUSDT", "spot"));
  it("is always FLAT, never trades, keeps the rule's SHORT windows and is untestable", () => {
    expect(run.dev.spot_mapped).toBe(true);
    expect(run.dev.leverages).toEqual(["1"]);
    expect(run.dev.trades).toEqual([]);
    expect(run.dev.held.every(([, , c]) => c === 0)).toBe(true);
    expect(run.dev.rule_positions.some(([, , c]) => c === -1)).toBe(true);
    expect(run.dev.untestable).toBe(true);
  });

  it("has an untestable Chance file with its reason and no cloud", () => {
    const c = get<ChanceFile>(chancePath(RULE_MER, "BTCUSDT", "spot"));
    expect(c.dev).toMatchObject({ untestable: true, cloud: null, histogram: null, sharpes: [] });
    expect(c.dev.untestable_text).toBeTruthy();
  });
});

describe("Chance files", () => {
  it("leaves one featured run without a Chance file (the missing state)", () => {
    expect(has(runPath(RULE_TRI, "BTCUSDT", "futures"))).toBe(true);
    expect(has(chancePath(RULE_TRI, "BTCUSDT", "futures"))).toBe(false);
  });

  it("samples the oracle and the reference on the cloud's days and carries the futures caveat", () => {
    const c = get<ChanceFile>(chancePath(RULE_WAX, "BTCUSDT", "futures"));
    const cloud = c.dev.cloud!;
    expect(cloud.oracle_milli).toHaveLength(cloud.day_index.length);
    expect(cloud.buy_and_hold_milli).toHaveLength(cloud.day_index.length);
    expect(cloud.curves_milli.every((k) => k.length === cloud.day_index.length)).toBe(true);
    expect(cloud.day_index[cloud.day_index.length - 1]).toBe(1460);
    expect(cloud.buy_and_hold_caveat_text).toBeTruthy();
    expect(c.dev.histogram!.counts.reduce((a, b) => a + b, 0)).toBe(c.dev.n_null);
    expect(c.dev.rank_text).toContain(c.dev.real_sharpe_display!);
    expect(c.dev.rank_text).toContain(c.dev.median_display!);
  });

  it("gives every futures buy-and-hold a caveat and every spot one none", () => {
    const m = get<MarketFile>("market/dev.json");
    for (const [k, b] of Object.entries(m.buy_and_hold)) {
      if (k.endsWith("|futures")) expect(b.caveat_text, k).toBeTruthy();
      else expect(b.caveat_text ?? null, k).toBeNull();
    }
    expect(m.buy_and_hold["BTCUSDT|futures"]?.liquidation).not.toBeNull();
  });
});

describe("a synthetic aspect window as a trade reason", () => {
  it("resolves to an event marked synthetic whose label says no exact aspect occurred", () => {
    const run = get<RunFile>(runPath(RULE_TRI, "BTCUSDT", "futures"));
    const events = get<EventsFile>("events/dev.json").events;
    const reason = events.find((e) => e.id === run.dev.trades[0]?.reason_event_id);
    expect(reason?.synthetic).toBe(true);
    expect(reason?.label_text).toMatch(/no exact/);
  });

  it("resolves every trade reason of every fixture run", () => {
    const ids = new Set(get<EventsFile>("events/dev.json").events.map((e) => e.id));
    for (const f of manifest.files.filter((x) => x.schema === "astral-autopsy/run")) {
      for (const t of get<RunFile>(f.path).dev.trades) {
        if (t.reason_event_id) expect(ids.has(t.reason_event_id), `${f.path} #${t.trade_id}`).toBe(true);
        if (t.exit_reason_event_id) expect(ids.has(t.exit_reason_event_id), `${f.path} #${t.trade_id} exit`).toBe(true);
      }
    }
  });
});

describe("verdicts: Family order, pending Machine, descriptive spot certificates", () => {
  const v = get<VerdictsFile>("verdicts.json");
  const g = certificateGroups(v);

  it("lists the Family members in Family order, then the descriptive Tests", () => {
    const famKeys = v.family.keys.filter((k) => !v.family.pending.includes(k));
    expect(g.astrologer.map((c) => c.test_key)).toEqual(famKeys);
    expect(v.certificates.slice(0, famKeys.length).every((c) => c.in_family)).toBe(true);
    expect(g.descriptive.length).toBeGreaterThanOrEqual(2);
    expect(g.descriptive.every((c) => c.status === "descriptive" && c.mode === "spot" && c.lines.p_holm === null)).toBe(true);
    expect(g.descriptive.some((c) => c.untestable)).toBe(true);
  });

  it("has a pending Machine and no Machine certificate", () => {
    expect(v.family.family_complete).toBe(false);
    expect(v.family.pending.every((k) => k.startsWith("machine|"))).toBe(true);
    expect(v.family.pending).toHaveLength(2);
    expect(g.machine).toEqual([]);
    expect(v.family.text).toContain(String(v.family.m));
  });

  it("carries the Holm walk in rank order, pending last, with one stop at the first failure (export Req 19)", () => {
    const steps = v.family.holm_steps;
    expect(steps.map((s) => s.rank)).toEqual(steps.map((_, i) => i + 1));
    expect([...steps.map((s) => s.test_key)].sort()).toEqual([...v.family.keys].sort());
    expect(steps.slice(-v.family.pending.length).every((s) => s.pending && s.p === 1)).toBe(true);
    expect(steps.every((s) => s.divisor === v.family.m - s.rank + 1)).toBe(true);
    const stop = steps.findIndex((s) => s.stops_here);
    expect(steps.filter((s) => s.stops_here)).toHaveLength(steps.every((s) => s.passes) ? 0 : 1);
    if (stop >= 0) expect(steps.slice(stop).some((s) => s.passes)).toBe(false);
  });

  it("gives every testable in-family certificate a Holm bar and the others none (export Req 19.3)", () => {
    for (const c of v.certificates) {
      if (c.in_family && !c.untestable) expect(typeof c.holm_bar_sharpe_display, c.test_key).toBe("string");
      else expect(c.holm_bar_sharpe ?? null, c.test_key).toBeNull();
    }
  });

  it("words every certificate with the numbers on it (Req 4.5)", () => {
    for (const c of v.certificates) {
      if (c.lines.dev_sharpe && c.texts.rank && !c.untestable) expect(c.texts.rank, c.test_key).toContain(c.lines.dev_sharpe);
      if (c.lines.p && c.texts.verdict) expect(c.texts.verdict, c.test_key).toContain(c.lines.p);
      if (c.lines.detection && c.texts.detection) expect(c.texts.detection, c.test_key).toContain(c.lines.detection);
    }
  });
});
