import { describe, expect, it } from "vitest";
import html from "../../index.html?raw";
import verdicts from "../fixtures/data/verdicts.json";
import { IN_SAMPLE_LABEL, MACHINE_TIMELINE, machineCertificates, machineExam, timelineStrip } from "../../src/houses/machine-room";
import type { Certificate, VerdictsFile } from "../../src/data/types";
import { installFakeDom, type FakeElement } from "./fake-dom";

const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v)) as T;

describe("the Machine's room: the timeline strip", () => {
  it("is the design's three stages, fixed labels and not results", () => {
    expect(MACHINE_TIMELINE).toEqual([
      { years: "2020", name: "warm-up", detail: "it only learns" },
      { years: "2021–2023", name: "a new small exam each month", detail: "it learns from the past and trades the next month" },
      { years: "2024 – Oct 2026", name: "the final exam", detail: null },
    ]);
  });

  it("draws one item per stage, in order", () => {
    installFakeDom();
    const ol = timelineStrip() as unknown as FakeElement;
    const items = ol.byClass("mtimeline__stage");
    expect(items.map((i) => i.textContent)).toEqual([
      "2020warm-up (it only learns)",
      "2021–2023a new small exam each month (it learns from the past and trades the next month)",
      "2024 – Oct 2026the final exam",
    ]);
  });

  it("labels the dashed in-sample curve in the room only", () => {
    expect(IN_SAMPLE_LABEL).toBe("trained with the answers in view, not a test");
    expect(html).toMatch(new RegExp(`class="mflag room-only">Dashed line: ${IN_SAMPLE_LABEL}<`));
    expect(html).toContain('class="machine-room room-only"');
  });
});

describe("the Machine's room: the final exam, from the data", () => {
  const file = verdicts as unknown as VerdictsFile;

  it("picks the pre-registered Machine direction certificates only", () => {
    const certs = machineCertificates(file);
    expect(certs.length).toBeGreaterThan(0);
    expect(certs.every((c) => c.oracle === "machine" && c.in_family && c.question === "direction")).toBe(true);
  });

  it("shows each exported test block as the data words it (an evaluated block)", () => {
    installFakeDom();
    const f = clone(file);
    const c = machineCertificates(f)[0] as Certificate;
    (c as unknown as { test: unknown }).test = {
      status: "evaluated",
      sharpe_display: "S-DISPLAY",
      chance_median_display: "M-DISPLAY",
      verdict_text: "The generated verdict text.",
    };
    const root = machineExam({ certificates: [c] }) as unknown as FakeElement;
    const text = root.textContent;
    expect(text).toContain("S-DISPLAY");
    expect(text).toContain("M-DISPLAY");
    expect(text).toContain("The generated verdict text.");
    expect(text).toContain("Test period 2024–2026, evaluated once");
    expect(text).not.toMatch(/\b(wins?|beats?|outperforms?|winner)\b/i);
  });

  it("shows the seal while the block is sealed (the fixtures), and a plain line without a certificate", () => {
    installFakeDom();
    const sealed = machineExam(file) as unknown as FakeElement;
    expect(sealed.textContent).toContain("Sealed: opened once, at the end");
    const none = machineExam({ certificates: [] }) as unknown as FakeElement;
    expect(none.textContent).toBe("The Machine has no certificate in the data yet.");
  });
});
