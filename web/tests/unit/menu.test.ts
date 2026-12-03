/**
 * The belief room's menu: guards for menu/index.json and the Combo files, the picker's disabled
 * states and reasons, loading one Combo only when it is chosen, and the scene "the best of the
 * menu" (beat order, digits only through the data's fields, no winner language).
 */
import { describe, expect, it } from "vitest";
import htmlRaw from "../../index.html?raw";
import beliefSrc from "../../src/acts/belief.ts?raw";
import menuSrc from "../../src/data/menu.ts?raw";
import sceneSrc from "../../src/houses/menu-scene.ts?raw";
import { BANNED_WORDS, BEATS } from "../../src/houses/beats";
import { checkFile } from "../../src/data/guards";
import { Loader } from "../../src/data/loader";
import {
  BROWSING_CAVEAT,
  MAPPING_PLAIN,
  checkCombo,
  checkMenuIndex,
  choices,
  comboView,
  defaultSelection,
  lookup,
  menuKey,
  stateGroups,
  type ComboFile,
  type MenuIndex,
} from "../../src/data/menu";
import { SCENE_TITLE, sceneBeats } from "../../src/houses/menu-scene";
import type { Manifest } from "../../src/data/types";

const fixFiles = import.meta.glob("../fixtures/data/**/*.json", { eager: true, import: "default" }) as Record<string, unknown>;
const realIndexFiles = import.meta.glob("../../data/menu/index.json", { eager: true, import: "default" }) as Record<string, unknown>;
const realCombos = import.meta.glob("../../data/menu/combos/*.json", { import: "default" }) as Record<string, () => Promise<unknown>>;
const FIX = "fix";
const REAL_INDEX = realIndexFiles["../../data/menu/index.json"];
const HAS_REAL = REAL_INDEX !== undefined;
const read = (_dir: string, rel: string): unknown => {
  const v = fixFiles[`../fixtures/data/${rel}`];
  if (v === undefined) throw new Error(`no fixture ${rel}`);
  return v;
};
const fixIndex = (): MenuIndex => {
  const r = checkMenuIndex("menu/index.json", read(FIX, "menu/index.json"));
  if (!r.ok) throw new Error(r.error.message);
  return r.value;
};
const fixCombo = (key: string): ComboFile => {
  const idx = fixIndex();
  const r = checkCombo(idx.combos[key]!.path, read(FIX, idx.combos[key]!.path), key);
  if (!r.ok) throw new Error(r.error.message);
  return r.value;
};
const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v)) as T;
const BEST = /best/i;
const winnerProblem = (s: string): string | null => {
  for (const w of BANNED_WORDS) if (new RegExp(`(?<![a-z])${w}(?![a-z])`, "i").test(s)) return w;
  const stripped = s.split(SCENE_TITLE).join("");
  return BEST.test(stripped) ? "best" : null;
};

describe("menu guards", () => {
  it("accepts the fixture index and every fixture Combo", () => {
    const idx = fixIndex();
    for (const [k, e] of Object.entries(idx.combos)) {
      const raw = read(FIX, e.path);
      expect(checkFile(e.path, raw, "astral-autopsy/combo", (read(FIX, "manifest.json") as Manifest).build_id, true).ok).toBe(true);
      const r = checkCombo(e.path, raw, k);
      expect(r.ok, r.ok ? "" : r.error.message).toBe(true);
    }
  });

  it("rejects a grid key that is neither a Combo nor unavailable, or both", () => {
    const raw = clone(read(FIX, "menu/index.json")) as Record<string, Record<string, unknown>>;
    const k = Object.keys(raw["combos"]!)[0]!;
    delete raw["combos"]![k];
    expect(checkMenuIndex("x", raw).ok).toBe(false);
    const raw2 = clone(read(FIX, "menu/index.json")) as Record<string, Record<string, unknown>>;
    raw2["unavailable"]![k] = { code: "same_as", text: "t", same_as: null };
    expect(checkMenuIndex("x", raw2).ok).toBe(false);
  });

  it("rejects a reason without text, a same_as outside the grid, a pick that is not a Combo", () => {
    const base = read(FIX, "menu/index.json") as Record<string, Record<string, Record<string, unknown>>>;
    const u = Object.keys(base["unavailable"]!)[0]!;
    const a = clone(base);
    a["unavailable"]![u]!["text"] = "";
    expect(checkMenuIndex("x", a).ok).toBe(false);
    const b = clone(base);
    b["unavailable"]![u]!["same_as"] = "nowhere|long-in|BTCUSDT|spot";
    expect(checkMenuIndex("x", b).ok).toBe(false);
    const c = clone(base) as unknown as Record<string, Record<string, unknown>>;
    c["pick"]!["key"] = u;
    expect(checkMenuIndex("x", c).ok).toBe(false);
  });

  it("rejects a Combo with a verdict, a test p-value, or the wrong key", () => {
    const idx = fixIndex();
    const k = Object.keys(idx.combos)[0]!;
    const raw = read(FIX, idx.combos[k]!.path) as ComboFile;
    expect(checkCombo("x", raw, "other|key|BTCUSDT|spot").ok).toBe(false);
    const a = clone(raw);
    (a.dev.certificate as Record<string, unknown>)["alive"] = true;
    expect(checkCombo("x", a, k).ok).toBe(false);
    const b = clone(raw) as unknown as Record<string, unknown>;
    b["test"] = { status: "computed", text: "t", sharpe_display: "0.10", null_median_display: "0.00", vs_median: "above", p_display: "0.5" };
    expect(checkCombo("x", b, k).ok).toBe(false);
    const c = clone(raw) as unknown as Record<string, unknown>;
    c["test"] = { status: "computed", text: "t", sharpe_display: "0.10", null_median_display: "0.00", vs_median: "maybe" };
    expect(checkCombo("x", c, k).ok).toBe(false);
  });

  it("the loader's sealed check refuses a computed menu test block while the test period is sealed", () => {
    const idx = fixIndex();
    const k = Object.keys(idx.combos)[0]!;
    const raw = clone(read(FIX, idx.combos[k]!.path)) as Record<string, unknown>;
    raw["test"] = { status: "computed", text: "t", sharpe_display: "0.10", null_median_display: "0.00", vs_median: "above" };
    const r = checkFile("x", raw, "astral-autopsy/combo", raw["build_id"] as string, true);
    expect(r.ok ? "" : r.error.kind).toBe("unsealed");
  });

  it.skipIf(!HAS_REAL)("accepts the real index and the Combo it names as the pick", async () => {
    const r = checkMenuIndex("menu/index.json", REAL_INDEX);
    expect(r.ok, r.ok ? "" : r.error.message).toBe(true);
    if (!r.ok || !r.value.pick) return;
    const e = r.value.combos[r.value.pick.key]!;
    const c = checkCombo(e.path, await realCombos[`../../data/${e.path}`]!(), r.value.pick.key);
    expect(c.ok, c.ok ? "" : c.error.message).toBe(true);
  });
});

describe("the picker", () => {
  it("groups the sky states as the file groups them, in file order, with plain names", () => {
    const idx = fixIndex();
    const g = stateGroups(idx);
    expect(g.map((x) => x.id)).toEqual(["moon", "mercury"]);
    expect(g[0]!.options.map((o) => o.id)).toEqual(["fixture-waxing", "fixture-waning"]);
    expect(g.every((x) => x.label !== x.id)).toBe(true);
  });

  it("names the mappings in plain words", () => {
    expect(MAPPING_PLAIN).toEqual({
      "long-in": "long while it holds",
      "short-in": "short while it holds",
      "long-in-short-out": "long while it holds, short otherwise",
      "short-in-long-out": "short while it holds, long otherwise",
    });
  });

  it("starts with no sky state, so no Combo is looked up", () => {
    const idx = fixIndex();
    expect(lookup(idx, defaultSelection(idx)).kind).toBe("none");
  });

  it("disables spot's impossible bets with the data's reasons", () => {
    const idx = fixIndex();
    const sel = { sky_state: "fixture-waxing", mapping: "long-in", asset: "BTCUSDT", mode: "spot" };
    const cs = choices(idx, sel, "mapping");
    const byId = Object.fromEntries(cs.map((c) => [c.id, c]));
    expect(byId["long-in"]!.disabled).toBe(false);
    expect(byId["short-in"]!.disabled).toBe(true);
    expect(byId["short-in"]!.reason).toBe(idx.unavailable[menuKey("fixture-waxing", "short-in", "BTCUSDT", "spot")]!.text);
    expect(byId["long-in-short-out"]!.disabled).toBe(true);
    expect(byId["long-in-short-out"]!.sameAs).toBe(menuKey("fixture-waxing", "long-in", "BTCUSDT", "spot"));
    expect(byId["short-in-long-out"]!.disabled).toBe(false);
  });

  it("disables a complement state's mirror bets and names the same rule", () => {
    const idx = fixIndex();
    const sel = { sky_state: "fixture-waning", mapping: "long-in", asset: "ETHUSDT", mode: "futures" };
    const cs = choices(idx, sel, "mapping");
    const d = cs.filter((c) => c.disabled).map((c) => c.id);
    expect(d).toEqual(["long-in-short-out", "short-in-long-out"]);
    expect(cs.find((c) => c.id === "long-in-short-out")!.sameAs).toBe(menuKey("fixture-waxing", "short-in-long-out", "ETHUSDT", "futures"));
    // the market: spot long-in of a complement state is the same rule as a Combo of its partner
    const modes = choices(idx, sel, "mode");
    expect(modes.find((c) => c.id === "spot")!.disabled).toBe(true);
    expect(modes.find((c) => c.id === "spot")!.reason).toMatch(/same daily positions/);
  });

  it("never disables the checked choice; an unavailable combination shows its reason instead", () => {
    const idx = fixIndex();
    const sel = { sky_state: "fixture-waning", mapping: "long-in-short-out", asset: "BTCUSDT", mode: "futures" };
    const cs = choices(idx, sel, "mapping");
    expect(cs.find((c) => c.checked)!.disabled).toBe(false);
    const r = lookup(idx, sel);
    expect(r.kind).toBe("unavailable");
    if (r.kind === "unavailable") expect(r.sameAsLabel).toContain("FIXTURE waxing Moon");
  });

  it("loads one Combo file only when it is chosen, through the manifest", async () => {
    const manifest = read(FIX, "manifest.json") as Manifest;
    const loader = new Loader(manifest);
    const urls: string[] = [];
    const orig = globalThis.fetch;
    globalThis.fetch = (async (u: string) => {
      urls.push(u);
      const rel = u.replace(/^data\//, "").split("?")[0]!;
      return new Response(JSON.stringify(read(FIX, rel)), { status: 200 });
    }) as typeof fetch;
    try {
      const idxRes = await loader.load("menu/index.json", "astral-autopsy/menu-index");
      expect(idxRes.ok).toBe(true);
      expect(urls.filter((u) => u.includes("menu/combos/"))).toEqual([]);
      const idx = fixIndex();
      const r = lookup(idx, { sky_state: "fixture-mercury-rx", mapping: "long-in", asset: "BTCUSDT", mode: "futures" });
      expect(r.kind).toBe("combo");
      if (r.kind !== "combo") return;
      const c = await loader.load(r.entry.path, "astral-autopsy/combo");
      expect(c.ok).toBe(true);
      expect(urls.filter((u) => u.includes("menu/combos/"))).toHaveLength(1);
      expect(urls.find((u) => u.includes("menu/combos/"))).toMatch(new RegExp(`^data/${r.entry.path}\\?v=[0-9a-f]{12}$`));
    } finally {
      globalThis.fetch = orig;
    }
  });
});

describe("a Combo's certificate", () => {
  it("takes every line from the file's Display and text fields", () => {
    const k = menuKey("fixture-mercury-rx", "long-in", "BTCUSDT", "futures");
    const c = fixCombo(k);
    const v = comboView(c);
    expect(v.dev.sharpe).toBe(c.dev.certificate.sharpe_display);
    expect(v.dev.median).toBe(c.dev.chance.median_display);
    expect(v.dev.p).toBe(c.dev.certificate.p_display);
    expect(v.dev.verdict).toBe(c.dev.certificate.verdict);
    expect(v.caveat).toBe(c.dev.multiple_testing.text);
    expect(v.test.kind).toBe("sealed");
  });

  it("shows a computed test block as Sharpe, median and above/below only", () => {
    const c = clone(fixCombo(menuKey("fixture-mercury-rx", "long-in", "BTCUSDT", "futures")));
    (c as unknown as Record<string, unknown>)["test"] = { status: "computed", text: "In the unseen years its Sharpe is below the median.", sharpe_display: "S", null_median_display: "M", vs_median: "below" };
    const v = comboView(c);
    expect(v.test).toEqual({ kind: "computed", sharpe: "S", median: "M", side: "below", text: "In the unseen years its Sharpe is below the median." });
  });

  it("takes the detection limit (m = 1) from the certificate's Display and text, or says it is missing", () => {
    const c = clone(fixCombo(menuKey("fixture-mercury-rx", "long-in", "BTCUSDT", "futures")));
    const cert = c.dev.certificate as Record<string, unknown>;
    delete cert["detection_display"];
    delete cert["detection_text"];
    expect([comboView(c).dev.detection, comboView(c).dev.detectionText]).toEqual([null, null]);
    cert["detection_display"] = "D per active day";
    cert["detection_text"] = "This autopsy cannot see wounds smaller than D per active day.";
    const v = comboView(c);
    expect([v.dev.detection, v.dev.detectionText]).toEqual([cert["detection_display"], cert["detection_text"]]);
    expect(beliefSrc).toContain("detectionRow(v.dev.detection, v.dev.detectionText)");
  });

  it.runIf(HAS_REAL)("every real Combo file carries a detection limit", async () => {
    for (const load of Object.values(realCombos)) {
      const cert = ((await load()) as ComboFile).dev.certificate;
      expect(typeof cert.detection_text).toBe("string");
      expect(cert.detection_m_display).toBe("1");
    }
  });

  it("marks a twin, whose note is in its verdict text", () => {
    const c = fixCombo(menuKey("fixture-waxing", "long-in-short-out", "BTCUSDT", "futures"));
    const v = comboView(c);
    expect(v.twin).toBe(true);
    expect(v.dev.verdict).toMatch(/exactly the positions of the pre-registered rule/);
  });
});

describe("the scene “the best of the menu”", () => {
  const idx = fixIndex();
  const pick = fixCombo(idx.pick!.key);

  it("uses the pick the index names, and nothing when the Combo is another", () => {
    expect(sceneBeats(idx, pick)).not.toBeNull();
    const other = fixCombo(menuKey("fixture-mercury-rx", "long-in", "BTCUSDT", "futures"));
    expect(sceneBeats(idx, other)).toBeNull();
    expect(sceneBeats({ ...idx, pick: null }, pick)).toBeNull();
  });

  it("states how the pick was found before any result, then the development years, then the test years", () => {
    const beats = sceneBeats(idx, pick)!;
    expect(beats.map((b) => b.step)).toEqual(["title", "caveat", "dev", "test"]);
    expect(beats[1]!.text).toBe(idx.pick!.before_reveal_text);
    expect(beats[1]!.text).toContain(idx.multiple_testing.expected_display);
    // nothing of the result before the caveat
    for (const b of beats.slice(0, 2)) {
      expect(b.text).not.toContain(pick.dev.certificate.sharpe_display);
    }
    expect(beats[2]!.text).toContain(pick.dev.certificate.sharpe_display);
    expect(beats[2]!.text).toContain(pick.dev.certificate.p_display);
  });

  it("shows the test block whatever it is", () => {
    const below = clone(pick);
    (below as unknown as Record<string, unknown>)["test"] = { status: "computed", text: "DATA TEXT below", sharpe_display: "S", null_median_display: "M", vs_median: "below" };
    expect(sceneBeats(idx, below)!.at(-1)!.text).toBe("DATA TEXT below");
    const above = clone(pick);
    (above as unknown as Record<string, unknown>)["test"] = { status: "computed", text: "DATA TEXT above", sharpe_display: "S", null_median_display: "M", vs_median: "above" };
    expect(sceneBeats(idx, above)!.at(-1)!.text).toBe("DATA TEXT above");
    expect(sceneBeats(idx, pick)!.at(-1)!.text).toMatch(/sealed/);
  });

  it("has no digit outside the data's own fields", () => {
    for (const b of sceneBeats(idx, pick)!) {
      for (const p of b.parts) if ("lit" in p) expect(p.lit).not.toMatch(/\d/);
    }
    for (const b of BEATS.belief.beats) expect(b.text).not.toMatch(/\d/);
  });

  it("uses no winner language; “best” appears only inside the quoted scene title", () => {
    expect(SCENE_TITLE).toBe("“the best of the menu”");
    const lits = sceneBeats(idx, pick)!.flatMap((b) => b.parts.flatMap((p) => ("lit" in p ? [p.lit] : [])));
    for (const s of [...lits, ...BEATS.belief.beats.map((b) => b.text), BROWSING_CAVEAT, ...Object.values(MAPPING_PLAIN)]) {
      expect(winnerProblem(s), s).toBeNull();
    }
    expect(lits.join(" ")).toContain(SCENE_TITLE);
    // the web copy of the menu (index.html's belief section, the act, the picker and the scene)
    const html = htmlRaw;
    const belief = html.slice(html.indexOf('<section class="belief"'), html.indexOf("</section>", html.indexOf('<section class="belief"')));
    expect(winnerProblem(belief.replace(/<[^>]+>/g, " "))).toBeNull();
    for (const [f, src] of [["src/acts/belief.ts", beliefSrc], ["src/data/menu.ts", menuSrc], ["src/houses/menu-scene.ts", sceneSrc]] as const) {
      const strings = [...src.matchAll(/"([^"\n]*)"|`([^`]*)`/g)].map((m) => m[1] ?? m[2] ?? "").filter((s) => !s.startsWith("astral-autopsy/") && !/^[a-z_-]+$/.test(s));
      for (const s of strings) expect(winnerProblem(s), `${f}: ${s}`).toBeNull();
    }
  });

  it.skipIf(!HAS_REAL)("on the real data: caveat first, with the index's expected count, and no winner language in the beats", async () => {
    const r = checkMenuIndex("menu/index.json", REAL_INDEX);
    if (!r.ok || !r.value.pick) throw new Error("no real pick");
    const e = r.value.combos[r.value.pick.key]!;
    const c = checkCombo(e.path, await realCombos[`../../data/${e.path}`]!(), r.value.pick.key);
    if (!c.ok) throw new Error(c.error.message);
    const beats = sceneBeats(r.value, c.value)!;
    expect(beats[1]!.text).toContain(r.value.multiple_testing.expected_display);
    expect(beats[1]!.text).toContain(r.value.multiple_testing.n_display);
    for (const b of beats) expect(winnerProblem(b.text), b.text).toBeNull();
    // a Sun-sign pick says it is a calendar, after the caveat and before the reveal
    const steps = beats.map((b) => b.step);
    if (r.value.pick.calendar_text) {
      expect(steps.indexOf("calendar")).toBeGreaterThan(steps.indexOf("caveat"));
      expect(steps.indexOf("calendar")).toBeLessThan(steps.indexOf("dev"));
    }
    const test = beats.find((b) => b.step === "test")!;
    expect(test.text).toContain(c.value.test.status === "computed" ? "went from" : "sealed");
  });
});
