/**
 * Death certificates (Req 10) and the sealed test-period block (Req 3.2).
 *
 * Every number is a Display string from `lines` or an exported integer from `notes`; every
 * sentence is Generated text from `texts`. The colour of the cause comes from the exported
 * `status` (Req 4.6), and the cause is always also given in words (Req 10.5).
 */
import { el, glyph } from "../el";
import { isSealed } from "../data/guards";
import { assetName, modePlain } from "../data/lookup";
import type { Certificate, TestBlock } from "../data/types";
import { more } from "./more";

/** Exported status -> tone of the cause text. Only exported statuses are read. */
const TONE: Record<string, string> = {
  dev_fail: "blood",
  dev_pass: "gold",
};

const DETECTION_KIND: Record<string, string> = {
  permutation: "from the Chance spread",
  analytic: "analytic approximation",
};

const METHOD: Record<string, string> = {
  circular_shift: "circular shift of the calendar",
  label_shuffle: "label-shuffled retraining",
};

/** The wax seal shown wherever test-period content will appear (Req 3.2). No numbers, no axes. */
export function sealedBlock(): HTMLElement {
  return el(
    "div",
    { class: "sealed" },
    glyph("seal", { class: "glyph sealed__glyph" }),
    el("div", { class: "sealed__words" }, el("p", { class: "sealed__period" }, "The years 2024–2026"), el("p", { class: "sealed__text" }, "Sealed: opened once, at the end")),
  );
}

function str(v: unknown): string | null {
  return typeof v === "string" && v.length > 0 ? v : null;
}

/** A test-period block: the seal while sealed; the exported lines when evaluated (Req 3.3). */
export function testBlockView(block: TestBlock): HTMLElement {
  if (isSealed(block) || block.status !== "evaluated") return sealedBlock();
  const dl = el("dl", { class: "certificate__lines certificate__lines--test" });
  const pairs: [string, string | null][] = [
    ["Test-period Sharpe", str(block["sharpe_display"])],
    ["Test-period Chance median", str(block["chance_median_display"])],
  ];
  for (const [k, v] of pairs) if (v) dl.append(el("dt", {}, k), el("dd", { class: "num" }, v));
  const text = str(block["text"]);
  return el(
    "div",
    { class: "certificate__evaluated" },
    el("p", { class: "certificate__test-title" }, "Test period 2024–2026, unseen by every oracle"),
    dl,
    text ? el("p", { class: "certificate__text" }, text) : null,
  );
}

function line(term: string, value: string | null | undefined, extra?: string): HTMLElement[] {
  const v = value === null || value === undefined || value === "" ? null : value;
  return [
    el("dt", {}, term),
    el("dd", { class: v ? "num" : "num is-empty" }, v ?? "—", v && extra ? el("span", { class: "certificate__aside" }, extra) : null),
  ];
}

function intText(v: number | null | undefined): string | null {
  return typeof v === "number" && Number.isInteger(v) ? String(v) : null;
}

export interface CertificateOptions {
  /** the panel's heading takes focus: an h2 with this id and tabindex -1 */
  headingId?: string;
  /** show the p-values and the detection limit on the plate, not only behind the expand */
  linesOutside?: boolean;
}

export function renderCertificate(c: Certificate, opts: CertificateOptions = {}): HTMLElement {
  const t = c.texts;
  const l = c.lines;
  const tone = TONE[c.status] ?? "plain";
  const kind = l.detection_kind ? (DETECTION_KIND[l.detection_kind] ?? l.detection_kind) : undefined;

  // On the plate: the development Sharpe against Chance's median, and nothing else numeric.
  const figures = el(
    "dl",
    { class: "certificate__figures" },
    el("div", { class: "certificate__figure" }, el("dt", {}, "Its score (Sharpe), 2020–2023"), el("dd", { class: "num" }, l.dev_sharpe ?? "—")),
    el("div", { class: "certificate__figure" }, el("dt", {}, c.oracle === "machine" ? "Middle fake machine" : "Middle fake astrologer"), el("dd", { class: l.chance_median ? "num" : "num is-empty" }, l.chance_median ?? "—")),
  );

  // Behind the expand: every other line of the certificate.
  const lines = el(
    "dl",
    { class: "certificate__lines" },
    ...line("p-value, one-sided", l.p),
    ...(c.in_family ? line("Holm-adjusted p", l.p_holm, l.m ? ` across m = ${l.m}` : undefined) : []),
    ...line("Detection limit", l.detection, kind ? ` (${kind})` : undefined),
  );

  const n = c.notes;
  const notes = el("dl", { class: "certificate__notes-list" });
  const noteRows: [string, string | null][] = [
    ["Chance runs with a Sharpe at or above the rule's (k)", intText(n.k)],
    ["Chance runs (n_null)", intText(n.n_null)],
    [n.method === "label_shuffle" ? "Admissible rotation draws" : "Admissible shifts", intText(n.n_admissible)],
    ["Active days", intText(n.n_active)],
    ["Chance runs liquidated", intText(n.n_liquidated)],
    ["Method", n.method ? (METHOD[n.method] ?? n.method) : null],
    ["Detection limit as a fraction per active day", typeof n.detection_fraction === "number" ? n.detection_fraction.toFixed(6) : null],
    ["Test key", c.test_key],
  ];
  for (const [k, v] of noteRows) if (v !== null) notes.append(el("dt", {}, k), el("dd", { class: "num" }, v));
  const warnings =
    n.warnings.length > 0
      ? el("ul", { class: "certificate__warnings", "aria-label": "Warnings" }, ...n.warnings.map((w) => el("li", {}, w)))
      : el("p", { class: "certificate__no-warnings" }, "No warnings.");

  const heading = opts.headingId
    ? el("h2", { class: "certificate__heading", id: opts.headingId, tabindex: -1 }, c.rule_name || c.rule_id)
    : el("h4", { class: "certificate__heading" }, c.rule_name || c.rule_id);
  return el(
    "article",
    { class: `certificate certificate--${tone}`, "data-test-key": c.test_key },
    el(
      "header",
      { class: "certificate__head" },
      heading,
      el("p", { class: "certificate__meta" }, `${assetName(c.asset)} · ${modePlain(c.mode)}`),
    ),
    el(
      "div",
      { class: "certificate__cause" },
      t.cause_label ? el("p", { class: "certificate__cause-label" }, t.cause_label) : null,
      t.cause ? el("p", { class: `certificate__cause-text certificate__cause-text--${tone}` }, t.cause) : null,
    ),
    figures,
    el("p", { class: "certificate__short" }, t.short ?? t.rank ?? ""),
    opts.linesOutside ? lines : null,
    more(
      "The details",
      el("p", { class: "certificate__kind" }, c.in_family ? "In the pre-registered family" : "Not in the pre-registered family"),
      el("p", { class: "certificate__full-heading" }, t.heading ?? c.test_key),
      el("p", { class: "certificate__meta" }, `${c.rule_id} · ${assetName(c.asset)} · ${c.mode} · ${c.leverage}x · ${c.question}`),
      t.verdict ? el("p", { class: "certificate__text certificate__verdict" }, t.verdict) : null,
      opts.linesOutside ? null : lines,
      t.detection ? el("p", { class: "certificate__text certificate__detection" }, t.detection) : null,
      t.rank ? el("p", { class: "certificate__text certificate__rank" }, t.rank) : null,
      el("div", { class: "certificate__test" }, testBlockView(c.test)),
      el("p", { class: "certificate__notes-title" }, "Autopsy notes"),
      notes,
      warnings,
    ),
  );
}
