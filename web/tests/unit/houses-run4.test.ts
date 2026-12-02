/**
 * Houses run 4: the inked frame, the hotspots' minimum hit area, the phone doors, the
 * illustrations' credit in the footer, and no README hero image in the rooms.
 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import hotspotsFile from "../../public/houses/hotspots.json";
import indexHtml from "../../index.html?raw";

const readCss = (name: string): string => readFileSync(new URL(`../../src/styles/${name}`, import.meta.url), "utf8");
const housesCss = readCss("houses.css");
const css = housesCss.replace(/\/\*[\s\S]*?\*\//g, "");
const tokens = readCss("tokens.css");

/** The declarations of the first rule whose selector list is exactly `selector`, inside `text`. */
function rule(text: string, selector: string): string {
  const esc = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const m = new RegExp(`(?:^|\\n)${esc}\\s*\\{([^}]*)\\}`).exec(text);
  if (!m) throw new Error(`no rule for ${selector}`);
  return m[1]!;
}

/** The text of the @media block that starts with `query`. */
function media(text: string, query: string): string {
  const start = text.indexOf(`@media ${query}`);
  if (start < 0) throw new Error(`no @media ${query}`);
  let depth = 0;
  for (let i = text.indexOf("{", start); i < text.length; i++) {
    if (text[i] === "{") depth++;
    else if (text[i] === "}" && --depth === 0) return text.slice(start, i + 1);
  }
  throw new Error("unbalanced");
}

describe("hotspots: a hit area of at least 44 x 44 px at any width", () => {
  it("the target token is 44 px", () => {
    expect(tokens).toMatch(/--target-min:\s*2\.75rem;/);
  });

  it("every hotspot's ::before is at least the target, centred on the drawn rectangle", () => {
    const before = rule(css, ".hub__spot::before");
    expect(before).toMatch(/content:\s*""/);
    expect(before).toMatch(/position:\s*absolute/);
    expect(before).toMatch(/left:\s*50%/);
    expect(before).toMatch(/top:\s*50%/);
    expect(before).toMatch(/width:\s*max\(100%,\s*var\(--target-min\)\)/);
    expect(before).toMatch(/height:\s*max\(100%,\s*var\(--target-min\)\)/);
    expect(before).toMatch(/translate:\s*-50%\s+-50%/);
    expect(before).not.toMatch(/pointer-events:\s*none/);
  });

  it("no rule shrinks or moves that area, and the link keeps the drawn rectangle", () => {
    // only one ::before rule for the spots, and nothing sizes the link itself off-centre
    expect(css.match(/\.hub__spot::before/g)).toHaveLength(1);
    expect(rule(css, ".hub__spot")).not.toMatch(/min-(width|height)/);
    expect(media(css, "(max-width: 959px)")).not.toMatch(/\.hub__spot[^{]*\{[^}]*min-(width|height)/);
  });

  it("matches a hand-computed case: the vigil tower on a 375 px map", () => {
    // the tower is 4.7 % of 375 px = 17.6 px wide: the area grows to 44 px, centred on it
    const s = hotspotsFile.hotspots.find((h) => h.id === "vigil")!;
    const w = (s.w / 100) * 375;
    const cx = ((s.x + s.w / 2) / 100) * 375;
    const hit = Math.max(w, 44);
    expect(w).toBeCloseTo(17.6, 1);
    expect(cx - hit / 2).toBeCloseTo(324.7, 1);
    expect(cx + hit / 2).toBeCloseTo(368.7, 1);
    expect(cx + hit / 2).toBeLessThanOrEqual(375); // still inside the map
  });
});

describe("phones: the labelled doors are always used", () => {
  it("shows the doors under the map on phones and tall screens, and hides the map's labels", () => {
    const phone = media(css, "(max-width: 959px), (max-aspect-ratio: 1/1)");
    expect(phone).toMatch(/\[data-map="ok"\] \.hub__doors\s*\{[^}]*display:\s*grid/);
    expect(phone).toMatch(/\.hub__spot-label\s*\{[^}]*clip-path:\s*inset\(50%\)/);
  });
});

describe("the inked frame", () => {
  it("gives the dialogue box, the portrait and the hub labels a heavy dark stroke, the gold hairline inside, square corners, no glow", () => {
    expect(tokens).toMatch(/--ink-w:\s*3px;/);
    expect(tokens).toMatch(/--ink-inner:\s*inset 0 0 0 var\(--hair\) var\(--c-gold\);/);
    for (const sel of [".dialogue__box", ".dialogue__portrait"]) {
      const r = rule(css, sel);
      expect(r, sel).toMatch(/border:\s*var\(--ink-w\) solid var\(--c-ink\)/);
      expect(r, sel).toMatch(/border-radius:\s*var\(--r-0\)/);
      expect(r, sel).not.toMatch(/--frame-mat/);
    }
    expect(rule(css, ".dialogue__box")).toMatch(/box-shadow:\s*var\(--ink-inner\);/);
    expect(rule(css, ".dialogue__portrait::after")).toMatch(/box-shadow:\s*var\(--ink-inner\), var\(--portrait-vignette\)/);
    expect(css).toMatch(/\.hub__spot-line\s*\{[^}]*border:\s*var\(--ink-w\) solid var\(--c-ink\)[^}]*box-shadow:\s*var\(--ink-inner\)/);
  });

  it("inks the painterly portraits in CSS only", () => {
    expect(rule(css, ".dialogue__portrait-img")).toMatch(/filter:\s*var\(--portrait-ink\)/);
    expect(tokens).toMatch(/--portrait-ink:\s*contrast\(1\.\d+\) saturate\(0\.\d+\);/);
  });
});

describe("the site's footer", () => {
  const html = indexHtml;
  it("carries the illustrations' credit as plain text, outside main, so both modes show it", () => {
    const after = html.slice(html.indexOf("</main>"));
    const foot = /<footer class="site-foot"[^>]*>([\s\S]*?)<\/footer>/.exec(after);
    expect(foot).not.toBeNull();
    expect(foot![1]).toContain("Illustrations generated with Google Gemini for this project.");
    expect(foot![1]).not.toMatch(/<a\b/);
  });
});

describe("no README hero image in the rooms", () => {
  const images = Object.keys(import.meta.glob("../../public/houses/**/*.{jpg,jpeg,png,webp,avif}"));
  const sources = import.meta.glob<string>("../../src/houses/*.ts", { query: "?raw", import: "default", eager: true });

  it("ships no hero image and no source or page refers to one", () => {
    expect(images.length).toBeGreaterThanOrEqual(11); // the map, seven interiors, three portraits
    expect(images.filter((f) => /hero/i.test(f))).toEqual([]);
    const texts: [string, string][] = [...Object.entries(sources), ["houses.css", housesCss], ["index.html", indexHtml]];
    expect(texts.length).toBeGreaterThan(2);
    for (const [f, t] of texts) expect(t, f).not.toMatch(/hero/i);
  });
});
