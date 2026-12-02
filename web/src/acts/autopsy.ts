/**
 * Act 5, The Autopsy (Req 10): the Family banner, the certificates in Family order grouped by
 * oracle, then the descriptive Tests that are not in the Family, then (provisional) the
 * conviction certificates. Everything is looked up in verdicts.json; nothing is ranked,
 * sorted by value or decided here.
 */
import { byId, el } from "../el";
import type { Loader } from "../data/loader";
import { whenNear } from "../data/loader";
import { assetPlain, certificateGroups, chancePathFor, parseTestKey } from "../data/lookup";
import type { Certificate, VerdictsFile } from "../data/types";
import type { Store } from "../state";
import { renderCertificate } from "../components/certificate";
import { renderLineup } from "../components/lineup";
import { createMethodPlate } from "../components/method-plate";
import { more } from "../components/more";
import { detectionScene } from "../components/plate-detection";
import { holmScene } from "../components/plate-holm";
import { errorBlock, placeholderBlock } from "../components/status";

export function initAutopsy(loader: Loader, store: Store): void {
  whenNear(byId("autopsy"), () => void load(loader, store));
}

async function load(loader: Loader, store: Store): Promise<void> {
  const mount = byId("autopsy-certificates");
  mount.setAttribute("aria-busy", "true");
  const res = await loader.load("verdicts.json", "astral-autopsy/verdicts");
  mount.setAttribute("aria-busy", "false");
  if (!res.ok) {
    mount.replaceChildren(errorBlock(res.error, () => void load(loader, store)));
    return;
  }
  render(res.value);
  renderPlates(loader, store, res.value);
}

let platesMounted = false;

/** Method plates 3 and 4: the Holm walk and the detection limit (design round, step 3). */
function renderPlates(loader: Loader, store: Store, v: VerdictsFile): void {
  if (platesMounted) return;
  platesMounted = true;
  const fam = v.family;
  const steps = fam.holm_steps ?? [];

  const holm = createMethodPlate({
    id: "plate-holm",
    eyebrow: "A higher bar when many rules are tried (Holm)",
    caption:
      steps.length >= 2
        ? `Run ${fam.m} tests and one may look good by luck alone, so the bar rises: the lowest p must be under ${fam.alpha_display}/${steps[0]!.divisor}, the next under ${fam.alpha_display}/${steps[1]!.divisor}, and so on. The first test that misses stops the walk.`
        : "One correction for every test written down before testing: the first miss stops the walk.",
    replayLabel: "Play again: the Holm walk",
    store,
  });
  byId("holm-plate").append(holm.root);
  const built = holmScene(fam);
  if (built) {
    holm.setScene(built.scene);
    holm.setNote(built.note);
    holm.setExtra(
      el(
        "ul",
        { class: "method-plate__legend" },
        el("li", {}, el("span", { class: "method-plate__swatch", "aria-hidden": "true" }), "one test's p"),
        el("li", {}, el("span", { class: "method-plate__swatch method-plate__swatch--line", "aria-hidden": "true" }), "the bar it must get under"),
        steps.some((s) => s.pending)
          ? el("li", {}, el("span", { class: "method-plate__swatch method-plate__swatch--sealed", "aria-hidden": "true" }), "not built yet, counts as p = 1")
          : null,
        el("li", {}, el("span", { class: "method-plate__swatch method-plate__swatch--fail", "aria-hidden": "true" }), "first miss: the walk stops"),
      ),
      built.table,
    );
  } else {
    holm.setMessage("The Holm walk is not in this data.");
  }

  const det = createMethodPlate({
    id: "plate-detection",
    eyebrow: "How small a wound can the autopsy see?",
    caption: "To pass the higher bar, the rule's score had to reach the far edge of the fake astrologers' scores.",
    replayLabel: "Play again: the Holm bar",
    store,
  });
  byId("detection-plate").append(det.root);
  const certs = v.certificates.filter((c) => c.in_family && !c.untestable && typeof c.holm_bar_sharpe === "number");
  if (certs.length === 0) {
    det.setMessage("No certificate in this data carries a Holm bar.");
    return;
  }
  const select = el(
    "select",
    { class: "control__select", id: "plate-detection-select" },
    ...certs.map((c, i) => el("option", { value: String(i) }, `${c.rule_name || c.rule_id}, ${assetPlain(c.asset)}`)),
  );
  det.setControl(
    el("div", { class: "control" }, el("label", { class: "control__label", for: "plate-detection-select" }, "Rule and coin"), select),
  );
  const pick = (): number => {
    const s = store.get();
    const i = certs.findIndex((c) => c.rule_id === s.ruleId && c.asset === s.asset && c.mode === s.mode);
    const j = certs.findIndex((c) => c.rule_id === s.ruleId && c.asset === s.asset);
    return i >= 0 ? i : j >= 0 ? j : 0;
  };
  let token = 0;
  const show = async (i: number): Promise<void> => {
    const my = ++token;
    const c = certs[i]!;
    select.value = String(i);
    const path = chancePathFor(c);
    if (!loader.has(path)) {
      det.setMessage(`No Chance file of ${c.rule_name || c.rule_id} on ${c.asset} is in the data.`);
      det.setNote(c.texts.detection ?? null);
      return;
    }
    const res = await loader.load(path, "astral-autopsy/chance");
    if (my !== token) return;
    const scene = res.ok ? detectionScene(c, res.value.dev) : null;
    if (!scene) {
      det.setMessage("The Chance histogram of this certificate could not be read.");
      det.setNote(c.texts.detection ?? null);
      return;
    }
    det.setScene(scene.scene);
    det.setNote(scene.note);
  };
  select.addEventListener("change", () => void show(Number(select.value)));
  store.subscribe((n, p) => {
    if (n.ruleId !== p.ruleId || n.asset !== p.asset || n.mode !== p.mode) void show(pick());
  });
  void show(pick());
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
  const verdict = byId("autopsy-verdict");
  verdict.textContent = fam.final?.verdict_text ?? "";
  verdict.hidden = !fam.final;
  const banner = byId("autopsy-family");
  if (!fam.family_complete || fam.pending_owner) {
    banner.hidden = false;
    banner.replaceChildren(
      el("p", { class: "family-banner__text" }, "Some tests written down before testing are still pending; the details list them."),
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

  const lineup = renderLineup(v);
  if (lineup) groups.push(lineup);
  else {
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
  }

  if (g.descriptive.length > 0) {
    groups.push(
      el(
        "details",
        { class: "cert-group cert-group--descriptive", id: "cert-descriptive" },
        el("summary", {}, el("h3", { class: "cert-group__title", id: "cert-descriptive-title" }, "Not part of the verdict: buy-only (spot) runs, for information")),
        el("p", { class: "cert-group__summary" }, "These runs were not on the list written down before testing (the pre-registered family), so they share no Holm correction and receive no verdict. Each certificate says what that means for it."),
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
