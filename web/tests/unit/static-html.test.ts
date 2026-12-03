import { describe, expect, it } from "vitest";
import html from "../../index.html?raw";
import manifest from "../fixtures/data/manifest.json";

const text = (s: string): string =>
  s
    .replace(/<[^>]+>/g, "")
    .replace(/\s+/g, " ")
    .trim();

describe("static shell (index.html)", () => {
  it("carries the full disclaimer of product.md three times (opening, act-5 menu, closing), word for word, equal to the manifest's", () => {
    const lists = [...html.matchAll(/<ul class="disclaimer__list" data-disclaimer="full">([\s\S]*?)<\/ul>/g)];
    expect(lists).toHaveLength(3);
    for (const [, inner] of lists) {
      const items = [...(inner ?? "").matchAll(/<li>([\s\S]*?)<\/li>/g)].map((m) => text(m[1] ?? ""));
      expect(items).toEqual(manifest.disclaimer.full);
    }
  });

  it("declares the CSP of the design", () => {
    expect(html).toContain(
      `content="default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'none'"`,
    );
  });

  it("has one h1, one h2 per act, the act anchors and a noscript block", () => {
    expect(html.match(/<h1[\s>]/g)).toHaveLength(1);
    for (const id of ["summoning", "astrologer", "machine", "chance", "autopsy", "belief", "vigil", "closing"]) {
      expect(html).toContain(`id="${id}"`);
      expect(html).toContain(`href="#${id}"`);
    }
    for (const id of ["summoning-title", "astrologer-title", "machine-title", "chance-title", "autopsy-title", "vigil-title"]) {
      expect(html).toMatch(new RegExp(`<h2 class="act__title" id="${id}"`));
    }
    expect(html).toContain("<noscript>");
    expect(html).toContain("Skip to content");
    expect(html.match(/Skip this act/g)?.length).toBe(6);
  });

  it("shows the short disclaimer at the end of every act", () => {
    expect(html.match(/<footer class="act__foot"><p>Entertainment only\. Not financial advice\. Paper trading only\./g)?.length).toBe(6);
  });

  it("stages act 3 as five Steps on one Stage, labels the in-sample plates and links the Machine's certificates", () => {
    const act3 = html.split('id="machine"')[1]?.split("</section>")[0] ?? "";
    expect(act3.match(/<article class="step"/g)).toHaveLength(5);
    expect(act3.match(/In-sample, descriptive, not tested/g)?.length).toBe(2);
    expect(act3).toContain('href="#cert-machine-title"');
    expect(act3).toMatch(/id="machine-reveal" aria-live="off" hidden/);
    expect(act3).toMatch(/id="machine-pick-status" role="status" aria-live="polite"/);
    expect(act3).not.toMatch(/not (yet )?been built|has not yet spoken/);
  });

  it("links a project favicon (no 404 on load) and keeps the stage ids the acts mount into", () => {
    expect(html).toMatch(/<link rel="icon" type="image\/svg\+xml" href="\.\/src\/assets\/favicon\.svg">/);
    for (const id of [
      "astro-chart", "astro-controls-stage", "astro-controls-flow", "astro-steps", "astro-trades", "astro-transport",
      "chance-cloud", "chance-histogram", "chance-steps", "chance-transport", "autopsy-certificates", "autopsy-family",
      "machine-stage", "machine-steps", "machine-controls-stage", "machine-controls-flow", "chance-mhist", "closing-build",
    ]) {
      expect(html, id).toContain(`id="${id}"`);
    }
  });

  it("gives every Step one 'more' expand and keeps the Step's visible text at about 40 words", () => {
    const steps = [...html.matchAll(/<article class="step"[^>]*>([\s\S]*?)<\/article>/g)];
    expect(steps).toHaveLength(19);
    for (const [, inner = ""] of steps) {
      expect(inner.match(/<details class="more[ "]/g), inner.slice(0, 120)).toHaveLength(1);
      // The expand is the Step's last block before the "next" link; drop it (greedy: it may nest a table view).
      const visible = text(inner.replace(/<details class="more[\s\S]*<\/details>/, ""));
      expect(visible.split(" ").length, visible).toBeLessThanOrEqual(45);
    }
  });

  it("puts a 'more' expand in the opening, act 3, act 5, the belief teaser and the closing", () => {
    const part = (id: string): string => html.split(`id="${id}"`)[1]?.split("</section>")[0] ?? "";
    for (const id of ["opening", "machine", "autopsy", "belief", "closing"]) {
      expect(part(id), id).toMatch(/<details class="more[ "]/);
    }
    // the trade list after act 2 has its own
    expect(html.split('class="act__after"')[1]?.split("</section>")[0]).toMatch(/<details class="more[ "]/);
  });

  it("holds the act-5 menu's mount points and the browsing caveat, always visible (no toggle)", () => {
    const belief = html.split('id="belief"')[1]?.split("</section>")[0] ?? "";
    expect(belief).not.toContain("in preparation");
    for (const id of ["menu-picker", "menu-result", "menu-caveat"]) expect(belief).toContain(`id="${id}"`);
    const caveat = belief.split('id="menu-caveat">')[1]?.split("</p>")[0];
    expect(caveat).toBe("A low p-value found by browsing is a reason for a new pre-registered test, not evidence.");
    // the caveat is not inside the "How this works" details
    expect(belief.indexOf('id="menu-caveat"')).toBeLessThan(belief.indexOf("<details"));
  });
});
