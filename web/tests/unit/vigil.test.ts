import { beforeAll, describe, expect, it } from "vitest";
import html from "../../index.html?raw";
import vigilSource from "../../src/acts/vigil.ts?raw";
import realDetectionRaw from "../../data/live/detection.json?raw";
import realIndex from "../../data/live/index.json";
import realDetection from "../../data/live/detection.json";
import preIndex from "../fixtures/data/live/index.json";
import preDetection from "../fixtures/data/live/detection.json";
import liveIndex from "../fixtures/live-on/index.json";
import liveBtc from "../fixtures/live-on/BTCUSDT.json";
import liveEth from "../fixtures/live-on/ETHUSDT.json";
import liveTomorrow from "../fixtures/live-on/tomorrow.json";
import liveDetection from "../fixtures/live-on/detection.json";
import {
  chartPlayers, checkLiveAsset, checkLiveDetection, checkPreliveDetection, checkTomorrow, detectionBars, forbiddenWordsIn,
  isFixture, liveUrl, logX, splitProvisional, vigilState, type LiveAsset, type LiveIndex,
} from "../../src/data/vigil";
import { FIXTURE_STAMP, PROVISIONAL_LABEL, renderDetectionChart, renderEquityChart, renderLive, renderPreliveDetails, renderTomorrow, skyFrameOf } from "../../src/acts/vigil";
import { installFakeDom, type FakeElement } from "./fake-dom";

const clone = <T>(x: T): T => JSON.parse(JSON.stringify(x)) as T;

function strings(v: unknown, out: string[] = []): string[] {
  if (typeof v === "string") out.push(v);
  else if (Array.isArray(v)) v.forEach((x) => strings(x, out));
  else if (v && typeof v === "object") Object.values(v).forEach((x) => strings(x, out));
  return out;
}

describe("act 6: which state", () => {
  it("the real site is in the before-go-live state, with no live number", () => {
    expect(vigilState(realIndex)).toBe("not_started");
    expect(isFixture(realIndex as never)).toBe(false);
    const det = checkPreliveDetection(realDetection);
    expect(det).not.toBeNull();
    expect(det!.status).toBe("not_started");
    // no live data: no equity, no decision, no ledger in the real files
    const text = JSON.stringify(realIndex) + JSON.stringify(realDetection);
    for (const k of ["equity", "chain_tip", "decision_day_utc", "ledger"]) expect(text).not.toContain(`"${k}"`);
  });

  it("names the pre-live detection file by its hash and size", () => {
    const entry = (realIndex as { files: { path: string; sha256: string; size: number }[] }).files[0]!;
    const bytes = new TextEncoder().encode(realDetectionRaw);
    expect(bytes.length).toBe(entry.size);
    expect(liveUrl("data/live/", entry)).toBe(`data/live/detection.json?v=${entry.sha256.slice(0, 12)}`);
  });

  it("is live only for a Vigil index, and invalid for anything else", () => {
    expect(vigilState(preIndex)).toBe("not_started");
    expect(vigilState(liveIndex)).toBe("live");
    expect(vigilState(null)).toBe("invalid");
    expect(vigilState({ ...clone(preIndex), status: "live" })).toBe("invalid");
    expect(vigilState({ ...clone(liveIndex), files: [{ path: "../x.json", sha256: "0".repeat(64), size: 1 }] })).toBe("invalid");
    expect(vigilState({ ...clone(liveIndex), status: "paused" })).toBe("invalid");
  });
});

describe("act 6 before go-live", () => {
  beforeAll(() => installFakeDom());

  it("draws one bar per rule and coin in file order, with the exported labels and ticks", () => {
    const det = checkPreliveDetection(preDetection)!;
    const bars = detectionBars(det);
    const want = det.rules.filter((r) => r.assets).flatMap((r) => Object.keys(r.assets!).map((a) => `${r.rule_id}|${a}`));
    expect(bars.map((b) => `${b.rule.rule_id}|${b.asset}`)).toEqual(want);
    const node = renderDetectionChart(det) as unknown as FakeElement;
    expect(node.byClass("vigil-detect__bar")).toHaveLength(bars.length);
    const text = node.textContent;
    for (const b of bars) expect(text).toContain(b.bar.label_text);
    for (const t of det.axis.ticks_display) expect(text).toContain(t);
    for (const m of det.axis.markers) expect(text).toContain(m.label_text);
  });

  it("places days on the exported log axis (a rendering step) and clamps", () => {
    const ax = { min: 10, max: 1_000_000 };
    expect(logX(ax, 10)).toBe(0);
    expect(logX(ax, 1000)).toBeCloseTo(0.4, 12);
    expect(logX(ax, 1_000_000)).toBe(1);
    expect(logX(ax, 1)).toBe(0);
    expect(logX(ax, 1e9)).toBe(1);
  });

  it("puts every exported text into the expand, and says a few weeks prove nothing", () => {
    const det = checkPreliveDetection(realDetection)!;
    const text = renderPreliveDetails(det).map((n) => (n as unknown as FakeElement).textContent).join(" ");
    expect(text).toContain(det.few_weeks_text);
    expect(det.few_weeks_text).toMatch(/few weeks/i);
    for (const f of Object.values(det.few_weeks)) expect(text).toContain(f.text);
    for (const r of det.rules) if (r.text) expect(text).toContain(r.text);
    expect(text).toContain(det.machine_text);
  });

  it("refuses a detection file that is not the pre-live shape", () => {
    expect(checkPreliveDetection({ ...clone(preDetection), status: "live" })).toBeNull();
    expect(checkPreliveDetection({ ...clone(preDetection), axis: { ...clone(preDetection.axis), min: 0 } })).toBeNull();
    expect(checkPreliveDetection(liveDetection)).toBeNull();
  });
});

describe("act 6 live (synthetic fixtures)", () => {
  beforeAll(() => installFakeDom());
  const btc = (): LiveAsset => checkLiveAsset(clone(liveBtc))!;

  it("every live fixture is stamped as a fixture", () => {
    expect(FIXTURE_STAMP).toBe("FIXTURE DATA — not results");
    for (const d of [liveIndex, liveBtc, liveEth, liveTomorrow, liveDetection]) {
      expect((d as { fixture?: boolean }).fixture).toBe(true);
      expect((d as { fixture_text?: string }).fixture_text).toBe(FIXTURE_STAMP);
    }
    expect(isFixture(liveIndex as never)).toBe(true);
  });

  it("splits Final days from the Provisional tail at the last Final day", () => {
    expect(splitProvisional([])).toEqual({ final: null, tail: null });
    expect(splitProvisional([false, false, false])).toEqual({ final: [0, 2], tail: null });
    expect(splitProvisional([false, false, true, true])).toEqual({ final: [0, 1], tail: [1, 3] });
    expect(splitProvisional([false, true])).toEqual({ final: [0, 0], tail: [0, 1] });
    const a = btc();
    const s = splitProvisional(a.provisional);
    expect(a.provisional[s.tail![0]]).toBe(false);
    expect(a.provisional.slice(s.tail![0] + 1).every(Boolean)).toBe(true);
  });

  it("draws the five accounts solid and dashed, labels the tail, and reports the 3x liquidation", () => {
    const a = btc();
    const node = renderEquityChart(a, "fixture-mercury-retrograde-short", "3") as unknown as FakeElement;
    expect(node.byClass("vigil-equity__line")).toHaveLength(10);
    expect(node.byClass("vigil-equity__line--provisional")).toHaveLength(5);
    expect(node.textContent).toContain(PROVISIONAL_LABEL);
    expect(node.textContent).toContain("liquidated");
    const one = renderEquityChart(a, "fixture-mercury-retrograde-short", "1") as unknown as FakeElement;
    expect(one.byClass("vigil-equity__liq")).toHaveLength(0);
    for (const p of chartPlayers(a, "fixture-mercury-retrograde-short")) expect(one.textContent).toContain(p.latest["1"]!.display);
  });

  it("keeps a fixed account order whatever the results", () => {
    const a = btc();
    const order = chartPlayers(a, "fixture-waxing-moon-long").map((p) => p.id);
    expect(order).toEqual(["astrologer|fixture-waxing-moon-long", "chance|fixture-waxing-moon-long", "machine|machine", "chance|machine", "reference|buy-and-hold"]);
    const b = btc();
    for (const p of b.players) p.equity["1"] = p.equity["1"]!.map((v, i) => (p.id.startsWith("chance") ? v * 10 : v) + i);
    expect(chartPlayers(b, "fixture-waxing-moon-long").map((p) => p.id)).toEqual(order);
  });

  it("shows tomorrow's decisions with their reasons, the coin for a twin, and a pending decision", () => {
    const t = checkTomorrow(clone(liveTomorrow))!;
    const btcNode = renderTomorrow(t, "BTCUSDT", "fixture-mercury-retrograde-short", false) as unknown as FakeElement;
    const twin = t.assets["BTCUSDT"]!.players.find((p) => p.id === "chance|fixture-mercury-retrograde-short")!;
    expect(btcNode.textContent).toContain(twin.text!);
    expect(btcNode.textContent).toContain((twin as unknown as { coin: { message: string } }).coin.message);
    const eth = renderTomorrow(t, "ETHUSDT", "fixture-mercury-retrograde-short", false) as unknown as FakeElement;
    expect(eth.textContent).toContain("not decided yet");
    expect(eth.textContent).toContain("ETHUSDT-1d-2027-01-01.zip");
  });

  it("turns the exported sky into a frame without computing a sign or a phase", () => {
    const t = checkTomorrow(clone(liveTomorrow))!;
    const a = t.assets["BTCUSDT"]!;
    const f = skyFrameOf(a.sky!, a.decision_day_utc);
    const moon = f.bodies.find((b) => b.id === "moon")!;
    expect(moon.lon).toBe(a.sky!.sign["moon"]! * 30 + a.sky!.deg10["moon"]! / 10);
    expect(f.moonPhaseDeg).toBe(a.sky!.moon_phase_deg);
  });

  it("renders the whole live act from the fixtures, with the detection line and the ledger tips", () => {
    const doc = installFakeDom();
    const root = doc.createElement("div");
    doc.body.append(root);
    const view = {
      index: liveIndex as unknown as LiveIndex,
      assets: { BTCUSDT: checkLiveAsset(clone(liveBtc))!, ETHUSDT: checkLiveAsset(clone(liveEth))! },
      tomorrow: checkTomorrow(clone(liveTomorrow)),
      detection: checkLiveDetection(clone(liveDetection)),
    };
    renderLive(root as unknown as HTMLElement, view, "data/live/", false);
    const text = root.textContent;
    expect(root.byClass("vigil-card")).toHaveLength(3);
    expect(text).toContain(view.detection!.assets["BTCUSDT"]!.players[0]!.current.text);
    for (const v of Object.values(view.index.assets)) expect(text).toContain(v.chain_tip!);
    expect(root.byClass("vigil-equity__line--provisional").length).toBeGreaterThan(0);
  });
});

describe("act 6 language (vigil Req 15.2)", () => {
  it("the matcher finds whole words only", () => {
    expect(forbiddenWordsIn("the twins hold LONG")).toEqual([]);
    expect(forbiddenWordsIn("The Machine leads")).toEqual(["leads"]);
    expect(forbiddenWordsIn(["Cause", "of", "Death"].join(" "))).toHaveLength(1);
  });

  it("no winner word in the act's static copy, its rendered copy, or any act-6 data file", () => {
    const section = html.match(/<section[^>]*\bid="vigil"[\s\S]*?<\/section>/)![0];
    expect(forbiddenWordsIn(section)).toEqual([]);
    expect(forbiddenWordsIn(vigilSource)).toEqual([]);
    for (const d of [realIndex, realDetection, preIndex, preDetection, liveIndex, liveBtc, liveEth, liveTomorrow, liveDetection]) {
      for (const s of strings(d)) expect(forbiddenWordsIn(s), s).toEqual([]);
    }
  });

  it("before go-live the act's copy names no live number and says when it begins", () => {
    const section = html.match(/<section[^>]*\bid="vigil"[\s\S]*?<\/section>/)![0];
    expect(section).toContain("The Vigil begins after the sealed years are opened.");
    expect(section).not.toMatch(/\d+(\.\d+)?\s*%/);
    expect(html.indexOf('id="vigil"')).toBeGreaterThan(html.indexOf('id="belief"'));
    expect(html.indexOf('id="vigil"')).toBeLessThan(html.indexOf('id="closing"'));
    expect(html).toContain('href="#vigil"');
  });
});
