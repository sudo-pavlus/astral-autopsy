/**
 * Act 5, The Autopsy (Req 10): the Family banner, the certificates in Family order grouped by
 * oracle, then the descriptive Tests that are not in the Family, then (provisional) the
 * conviction certificates. Everything is looked up in verdicts.json; nothing is ranked,
 * sorted by value or decided here.
 */
import { byId, el } from "../el";
import type { Loader } from "../data/loader";
import { whenNear } from "../data/loader";
import { certificateGroups, parseTestKey } from "../data/lookup";
import type { Certificate, VerdictsFile } from "../data/types";
import { renderCertificate } from "../components/certificate";
import { more } from "../components/more";
import { errorBlock, placeholderBlock } from "../components/status";

export function initAutopsy(loader: Loader): void {
  whenNear(byId("autopsy"), () => void load(loader));
}

async function load(loader: Loader): Promise<void> {
  const mount = byId("autopsy-certificates");
  mount.setAttribute("aria-busy", "true");
  const res = await loader.load("verdicts.json", "astral-autopsy/verdicts");
  mount.setAttribute("aria-busy", "false");
  if (!res.ok) {
    mount.replaceChildren(errorBlock(res.error, () => void load(loader)));
    return;
  }
  render(res.value);
}

function grid(certs: readonly Certificate[]): HTMLElement {
  return el("div", { class: "certificates" }, ...certs.map((c) => renderCertificate(c)));
}

function keyText(key: string): string {
  const k = parseTestKey(key);
  if (!k) return key;
  const who = k.oracle === "machine" ? "The Machine" : k.ruleId;
  return `${who}, ${k.asset}, ${k.mode}, ${k.leverage}x, ${k.question}`;
}

function render(v: VerdictsFile): void {
  const fam = v.family;
  const banner = byId("autopsy-family");
  if (!fam.family_complete || fam.pending_owner) {
    banner.hidden = false;
    banner.replaceChildren(
      el("p", { class: "family-banner__text" }, "The pre-registered family is still open: the details say what is pending."),
      more(
        "The details",
        el("p", {}, fam.text),
        ...(fam.pending.length > 0
          ? [
            el(
              "div",
              { class: "family-banner__pending" },
              el("p", { class: "family-banner__label" }, "Pending tests"),
              el("ul", { class: "family-banner__list" }, ...fam.pending.map((k) => el("li", {}, keyText(k)))),
            )]
          : []),
      ),
    );
  } else {
    banner.hidden = true;
  }

  const g = certificateGroups(v);
  const mount = byId("autopsy-certificates");
  const groups: HTMLElement[] = [];

  const astro = el(
    "section",
    { class: "cert-group", "aria-labelledby": "cert-astrologer-title" },
    el("h3", { class: "cert-group__title", id: "cert-astrologer-title" }, el("span", { class: "oracle oracle--astrologer" }, "The Astrologer")),
    v.oracle_summary_text["astrologer"] ? el("p", { class: "cert-group__summary" }, v.oracle_summary_text["astrologer"]) : null,
    g.astrologer.length > 0 ? grid(g.astrologer) : placeholderBlock("No Astrologer certificate is in the data yet."),
  );
  groups.push(astro);

  const machinePending = fam.pending.filter((k) => parseTestKey(k)?.oracle === "machine");
  groups.push(
    el(
      "section",
      { class: "cert-group", "aria-labelledby": "cert-machine-title" },
      el("h3", { class: "cert-group__title", id: "cert-machine-title" }, el("span", { class: "oracle oracle--machine" }, "The Machine")),
      v.oracle_summary_text["machine"] ? el("p", { class: "cert-group__summary" }, v.oracle_summary_text["machine"]) : null,
      g.machine.length > 0
        ? grid(g.machine)
        : el(
            "div",
            { class: "plate plate--pending" },
            el("p", { class: "plate__lead" }, "The Machine has no certificate in the data yet."),
            machinePending.length > 0
              ? more("The details", el("ul", { class: "family-banner__list" }, ...machinePending.map((k) => el("li", {}, `${keyText(k)}: pending`))))
              : null,
          ),
    ),
  );

  if (g.descriptive.length > 0) {
    groups.push(
      el(
        "details",
        { class: "cert-group cert-group--descriptive", id: "cert-descriptive" },
        el("summary", {}, el("h3", { class: "cert-group__title", id: "cert-descriptive-title" }, "Not in the pre-registered family: spot runs, descriptive only")),
        el("p", { class: "cert-group__summary" }, "These tests were not part of the pre-registered family, so they share no Holm correction and receive no verdict. Each certificate says what that means for it."),
        grid(g.descriptive),
      ),
    );
  }

  if (g.conviction.length > 0) {
    groups.push(
      el(
        "section",
        { class: "cert-group cert-group--conviction", "aria-labelledby": "cert-conviction-title" },
        el("h3", { class: "cert-group__title", id: "cert-conviction-title" }, "Confidence"),
        el("p", { class: "cert-group__summary" }, "The second question: does the oracle know when it is right? These certificates are separate from the direction verdicts above."),
        grid(g.conviction),
      ),
    );
  }
  mount.replaceChildren(...groups);
}
