import { beforeAll, describe, expect, it } from "vitest";
import fixtureVerdicts from "../fixtures/data/verdicts.json";
import { checkBand, checkLineupAxis } from "../../src/data/guards";
import { axisPercent, lineupRows } from "../../src/data/lookup";
import type { Certificate, VerdictsFile } from "../../src/data/types";
import { closeCertPanel, isCertPanelOpen, PANEL_ID, renderLineup } from "../../src/components/lineup";
import { event, installFakeDom, type FakeDocument, type FakeElement } from "./fake-dom";

const verdicts = (): VerdictsFile => JSON.parse(JSON.stringify(fixtureVerdicts)) as VerdictsFile;

const band = { q05: -0.6, q50: 0.01, q95: 0.7 };
const display = { q05: "−0.60", q50: "0.01", q95: "0.70" };
const cert = (over: Record<string, unknown> = {}): Record<string, unknown> => ({
  dev_sharpe_value: 0.31, chance_band: band, chance_band_display: display, lines: { dev_sharpe: "0.31" }, ...over,
});

describe("the band guard", () => {
  it("passes a finite, ordered band with its Display strings and the test's own Sharpe", () => {
    expect(checkBand(cert())).toEqual({ values: band, display, dot: 0.31, dotDisplay: "0.31" });
  });

  it("draws no band when a number is missing, not finite or out of order, or a Display string is missing", () => {
    expect(checkBand(cert({ chance_band: null }))).toBeNull();
    expect(checkBand(cert({ chance_band: { ...band, q95: Number.NaN } }))).toBeNull();
    expect(checkBand(cert({ chance_band: { ...band, q05: 0.8 } }))).toBeNull();
    expect(checkBand(cert({ chance_band_display: { ...display, q50: "" } }))).toBeNull();
    expect(checkBand(cert({ dev_sharpe_value: null }))).toBeNull();
    expect(checkBand(cert({ lines: {} }))).toBeNull();
    expect(checkBand(null)).toBeNull();
  });

  it("checks the shared axis", () => {
    const ax = { min: -1, max: 1.5, ticks: [-1, 0, 1], ticks_display: ["−1.00", "0.00", "1.00"], label_text: "score", quantile_method: "linear" };
    expect(checkLineupAxis(ax)).toBe(ax);
    expect(checkLineupAxis({ ...ax, max: -1 })).toBeNull();
    expect(checkLineupAxis({ ...ax, ticks_display: ["a"] })).toBeNull();
    expect(checkLineupAxis(undefined)).toBeNull();
  });
});

describe("the line-up data", () => {
  it("has one row per in-family certificate, Astrologer first, Machine second, in file order", () => {
    const v = verdicts();
    const rows = lineupRows(v);
    const fam = v.certificates.filter((c) => c.in_family);
    expect([...rows.astrologer, ...rows.machine].map((r) => r.cert.test_key)).toEqual([
      ...fam.filter((c) => c.oracle === "astrologer").map((c) => c.test_key),
      ...fam.filter((c) => c.oracle === "machine").map((c) => c.test_key),
    ]);
    expect(rows.machine.every((r) => r.name === "The Machine")).toBe(true);
    expect(rows.astrologer.every((r) => r.band !== null && r.coin === "Bitcoin")).toBe(true);
    // descriptive (not in the family) certificates never enter the line-up
    expect([...rows.astrologer, ...rows.machine].some((r) => !r.cert.in_family)).toBe(false);
  });

  it("places values on the shared axis as a clamped percentage", () => {
    const ax = { min: -1, max: 1 };
    expect(axisPercent(ax, -1)).toBe(0);
    expect(axisPercent(ax, 0)).toBe(50);
    expect(axisPercent(ax, 0.5)).toBe(75);
    expect(axisPercent(ax, 3)).toBe(100);
    expect(axisPercent(ax, -3)).toBe(0);
  });

  it("every exported band and dot of the fixtures lies inside the exported axis", () => {
    const v = verdicts();
    const ax = checkLineupAxis(v.lineup_axis)!;
    for (const r of [...lineupRows(v).astrologer, ...lineupRows(v).machine]) {
      if (!r.band) continue;
      for (const x of [r.band.values.q05, r.band.values.q95, r.band.dot]) {
        expect(x).toBeGreaterThanOrEqual(ax.min);
        expect(x).toBeLessThanOrEqual(ax.max);
      }
    }
  });
});

describe("row -> panel -> focus return", () => {
  let doc: FakeDocument;
  let root: FakeElement;
  beforeAll(() => {
    doc = installFakeDom();
    root = renderLineup(verdicts()) as unknown as FakeElement;
    doc.body.append(root);
  });

  const rows = (): FakeElement[] => root.byClass("lineup__row");
  const panel = (): FakeElement => doc.getElementById(PANEL_ID)!;

  it("renders the rows as buttons that control the panel, with a table of the same numbers", () => {
    const v = verdicts();
    const n = v.certificates.filter((c) => c.in_family).length;
    expect(rows()).toHaveLength(n);
    for (const r of rows()) {
      expect(r.tagName).toBe("button");
      expect(r.getAttribute("type")).toBe("button");
      expect(r.getAttribute("aria-controls")).toBe(PANEL_ID);
      expect(r.getAttribute("aria-expanded")).toBe("false");
    }
    const first = v.certificates.find((c) => c.in_family) as Certificate;
    const table = root.querySelector("#lineup-table")!;
    expect(table.textContent).toContain(first.chance_band_display!.q05);
    expect(table.textContent).toContain(first.lines.p_holm!);
  });

  it("opens the certificate on click, focuses its heading, and returns focus on Escape", () => {
    const row = rows()[1]!;
    row.click();
    expect(isCertPanelOpen()).toBe(true);
    expect(panel().hidden).toBe(false);
    expect(row.getAttribute("aria-expanded")).toBe("true");
    const heading = panel().querySelector("#cert-panel-title")!;
    expect(doc.activeElement).toBe(heading);
    expect(heading.tagName).toBe("h2");
    expect(panel().getAttribute("aria-labelledby")).toBe("cert-panel-title");
    // the certificate's lines are on the plate: raw p, Holm p and the detection limit
    const key = row.getAttribute("data-test-key");
    const c = verdicts().certificates.find((x) => x.test_key === key)!;
    const text = panel().textContent;
    for (const s of [c.texts.cause, c.lines.dev_sharpe, c.lines.chance_median, c.texts.short, c.lines.p, c.lines.p_holm, c.lines.detection]) {
      expect(text).toContain(s);
    }
    doc.dispatchEvent(event("keydown", { key: "Escape" }));
    expect(isCertPanelOpen()).toBe(false);
    expect(row.getAttribute("aria-expanded")).toBe("false");
    expect(doc.activeElement).toBe(row);
  });

  it("keeps one panel: a second row replaces the first, and the close button returns focus to it", () => {
    const [a, b] = rows();
    a!.click();
    b!.click();
    expect(a!.getAttribute("aria-expanded")).toBe("false");
    expect(b!.getAttribute("aria-expanded")).toBe("true");
    expect(panel().textContent).toContain(verdicts().certificates.find((x) => x.test_key === b!.getAttribute("data-test-key"))!.texts.short!);
    panel().byClass("cert-panel__close")[0]!.click();
    expect(isCertPanelOpen()).toBe(false);
    expect(doc.activeElement).toBe(b);
    closeCertPanel(); // closing twice is harmless
    expect(doc.activeElement).toBe(b);
  });

  it("toggles closed when its own row is chosen again", () => {
    const r = rows()[0]!;
    r.click();
    r.click();
    expect(isCertPanelOpen()).toBe(false);
    expect(doc.activeElement).toBe(r);
  });
});
