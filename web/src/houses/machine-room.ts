/**
 * The House of the Machine's own evidence (houses run 2): a timeline strip of the walk-forward
 * design, and the Machine's test-period result as the data words it.
 *
 * The years in MACHINE_TIMELINE are labels of the design (fixed before any result: the warm-up
 * year, the monthly walk-forward exams, the sealed test period), not results. The test-period
 * result is the exported test block of each pre-registered Machine certificate in verdicts.json,
 * drawn by the existing testBlockView(): no number is computed and no word is chosen here.
 */
import { el } from "../el";
import { whenNear, type Loader } from "../data/loader";
import { assetName, modePlain } from "../data/lookup";
import type { Certificate, VerdictsFile } from "../data/types";
import { testBlockView } from "../components/certificate";

export interface TimelineStage {
  years: string;
  name: string;
  detail: string | null;
}

export const MACHINE_TIMELINE: readonly TimelineStage[] = [
  { years: "2020", name: "warm-up", detail: "it only learns" },
  { years: "2021–2023", name: "a new small exam each month", detail: "it learns from the past and trades the next month" },
  { years: "2024 – Oct 2026", name: "the final exam", detail: null },
];

export const IN_SAMPLE_LABEL = "trained with the answers in view, not a test";

export function timelineStrip(): HTMLElement {
  return el(
    "ol",
    { class: "mtimeline", "aria-label": "How the Machine was tested" },
    ...MACHINE_TIMELINE.map((s, i) =>
      el(
        "li",
        { class: `mtimeline__stage mtimeline__stage--${i === MACHINE_TIMELINE.length - 1 ? "final" : i === 0 ? "warm" : "monthly"}` },
        el("span", { class: "mtimeline__years num" }, s.years),
        el("span", { class: "mtimeline__name" }, s.detail ? `${s.name} (${s.detail})` : s.name),
      ),
    ),
  );
}

/** The pre-registered Machine direction certificates, in the file's order. */
export function machineCertificates(v: Pick<VerdictsFile, "certificates">): Certificate[] {
  return v.certificates.filter((c) => c.oracle === "machine" && c.in_family && c.question === "direction");
}

/** The final exam: each Machine certificate's test-period block, as exported. */
export function machineExam(v: Pick<VerdictsFile, "certificates">): HTMLElement {
  const certs = machineCertificates(v);
  if (certs.length === 0) return el("p", { class: "mexam__empty" }, "The Machine has no certificate in the data yet.");
  return el(
    "div",
    { class: "mexam__list" },
    ...certs.map((c) =>
      el("div", { class: "mexam__item" }, el("p", { class: "mexam__who" }, `${assetName(c.asset)}, ${modePlain(c.mode)}`), testBlockView(c.test)),
    ),
  );
}

/** Fills #machine-room-timeline and #machine-exam when the Machine's section comes near. */
export function initMachineRoom(loader: Loader): void {
  const strip = document.getElementById("machine-room-timeline");
  const exam = document.getElementById("machine-exam");
  const section = document.getElementById("machine");
  if (!strip || !exam || !section) return;
  strip.replaceChildren(timelineStrip());
  whenNear(section, () => {
    void loader.load("verdicts.json", "astral-autopsy/verdicts").then((res) => {
      exam.replaceChildren(res.ok ? machineExam(res.value) : el("p", { class: "mexam__empty" }, "The Machine's final exam could not be read from the data."));
    });
  });
}
