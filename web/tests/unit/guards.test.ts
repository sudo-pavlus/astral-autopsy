import { describe, expect, it } from "vitest";
import { checkFile, checkManifest, isSealed } from "../../src/data/guards";
import { SUPPORTED, type SchemaName } from "../../src/data/types";

const fixtures = import.meta.glob("../fixtures/data/**/*.json", { eager: true, import: "default" }) as Record<string, unknown>;
const manifest = fixtures["../fixtures/data/manifest.json"] as {
  build_id: string;
  fixture: boolean;
  test_period: { status: string };
  files: { path: string; schema: SchemaName | "astral-autopsy/licence-text"; schema_version: number }[];
};
const fixture = (p: string): Record<string, unknown> => structuredClone(fixtures[`../fixtures/data/${p}`]) as Record<string, unknown>;
const RUN = "runs/astrologer/fixture-waxing-moon-long/BTCUSDT-futures.json";

describe("isSealed", () => {
  it("is true only for exactly {status: sealed}", () => {
    expect(isSealed({ status: "sealed" })).toBe(true);
    expect(isSealed({ status: "sealed", sharpe_display: "0.1" })).toBe(false);
    expect(isSealed({ status: "evaluated" })).toBe(false);
    expect(isSealed({})).toBe(false);
    expect(isSealed(null)).toBe(false);
    expect(isSealed([{ status: "sealed" }])).toBe(false);
    expect(isSealed("sealed")).toBe(false);
  });
});

describe("checkManifest", () => {
  it("accepts the fixture manifest", () => {
    const r = checkManifest(fixtures["../fixtures/data/manifest.json"]);
    expect(r.ok).toBe(true);
  });

  it("rejects a wrong schema and an unsupported version, naming file and versions", () => {
    const m = fixture("manifest.json");
    const wrong = checkManifest({ ...m, schema: "astral-autopsy/run" });
    expect(wrong.ok).toBe(false);
    if (!wrong.ok) {
      expect(wrong.error.kind).toBe("schema");
      expect(wrong.error.message).toContain("manifest.json");
    }
    const v2 = checkManifest({ ...m, schema_version: 2 });
    expect(v2.ok).toBe(false);
    if (!v2.ok) {
      expect(v2.error.kind).toBe("version");
      expect(v2.error.message).toContain("version 2");
      expect(v2.error.message).toContain("version 1");
    }
  });

  it("rejects a manifest without the disclaimer or covered range", () => {
    const m = fixture("manifest.json");
    delete (m["sky"] as Record<string, unknown>)["covered_end_day"];
    const r = checkManifest(m);
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error.message).toContain("sky.covered_end_day");
  });
});

describe("checkFile: verdicts plate lines", () => {
  it("accepts the fixture verdicts and rejects a certificate without texts.short or a file without oracle_summary_display", () => {
    expect(checkFile("verdicts.json", fixture("verdicts.json"), "astral-autopsy/verdicts", manifest.build_id, true).ok).toBe(true);
    const v = fixture("verdicts.json");
    const certs = v["certificates"] as { texts: Record<string, unknown> }[];
    delete certs[1]!.texts["short"];
    const r = checkFile("verdicts.json", v, "astral-autopsy/verdicts", manifest.build_id, true);
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error.message).toContain("certificate 1");
    const w = fixture("verdicts.json");
    delete w["oracle_summary_display"];
    expect(checkFile("verdicts.json", w, "astral-autopsy/verdicts", manifest.build_id, true).ok).toBe(false);
  });
});

describe("checkFile", () => {
  const ok = (p: string, schema: SchemaName) => checkFile(p, fixture(p), schema, manifest.build_id, true);

  it("accepts every fixture file listed in the manifest with its listed schema", () => {
    expect(manifest.files.length).toBeGreaterThanOrEqual(17);
    for (const f of manifest.files) {
      if (f.schema === "astral-autopsy/licence-text") continue; // plain text, listed but never parsed
      const r = ok(f.path, f.schema as SchemaName);
      expect(r.ok, `${f.path}: ${r.ok ? "" : r.error.message}`).toBe(true);
    }
  });

  it("refuses a file from another build (Req 2.7)", () => {
    const r = checkFile(RUN, fixture(RUN), "astral-autopsy/run", "0".repeat(64), true);
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error.kind).toBe("build_id");
  });

  it("refuses the wrong schema for the slot", () => {
    const r = checkFile(RUN, fixture(RUN), "astral-autopsy/chance", manifest.build_id, true);
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error.kind).toBe("schema");
  });

  it("refuses every version this site does not support", () => {
    for (const v of [0, 2, 99, "1", null]) {
      const r = checkFile(RUN, { ...fixture(RUN), schema_version: v }, "astral-autopsy/run", manifest.build_id, true);
      expect(r.ok, String(v)).toBe(false);
      if (!r.ok) expect(r.error.kind).toBe("version");
    }
  });

  it("refuses a missing field a component reads", () => {
    const run = fixture(RUN);
    delete (run["dev"] as Record<string, unknown>)["held"];
    const r = checkFile(RUN, run, "astral-autopsy/run", manifest.build_id, true);
    expect(r.ok).toBe(false);
    if (!r.ok) {
      expect(r.error.kind).toBe("shape");
      expect(r.error.message).toContain("dev.held");
    }
  });

  it("refuses a test block that is not exactly sealed while the test period is sealed (Req 3.1)", () => {
    const run = { ...fixture(RUN), test: { status: "sealed", sharpe_display: "0.50" } };
    const r = checkFile(RUN, run, "astral-autopsy/run", manifest.build_id, true);
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error.kind).toBe("unsealed");
  });

  it("refuses non-objects", () => {
    for (const v of [null, [], "x", 3]) {
      expect(checkFile("x.json", v, "astral-autopsy/run", manifest.build_id, true).ok).toBe(false);
    }
  });
});

describe("fixture data (Req 25.1, 25.2)", () => {
  it("is marked fixture: true and sealed", () => {
    expect(manifest.fixture).toBe(true);
    expect(manifest.test_period).toEqual({ status: "sealed" });
  });

  it("lists every fixture file, each with a supported schema version", () => {
    const onDisk = Object.keys(fixtures).map((k) => k.replace("../fixtures/data/", "")).filter((p) => p !== "manifest.json").sort();
    const json = manifest.files.filter((f) => f.schema !== "astral-autopsy/licence-text");
    expect(json.map((f) => f.path).sort()).toEqual(onDisk);
    expect(manifest.files.filter((f) => f.schema === "astral-autopsy/licence-text").map((f) => f.path)).toEqual(["sky/LICENSE-d3-celestial.txt"]);
    for (const f of json) expect(SUPPORTED[f.schema as SchemaName] as readonly number[]).toContain(f.schema_version);
  });

  it("covers every in-scope file type", () => {
    const types = new Set(manifest.files.map((f) => f.schema));
    for (const s of Object.keys(SUPPORTED)) if (s !== "astral-autopsy/manifest") expect(types.has(s as SchemaName), s).toBe(true);
  });

  it("has every test block exactly sealed, anywhere in any file", () => {
    const walk = (v: unknown, where: string): void => {
      if (Array.isArray(v)) v.forEach((x, i) => walk(x, `${where}[${i}]`));
      else if (v && typeof v === "object") {
        for (const [k, x] of Object.entries(v)) {
          if (k === "test" && where !== "manifest.json.periods") expect(isSealed(x), `${where}.test`).toBe(true);
          walk(x, `${where}.${k}`);
        }
      }
    };
    for (const f of manifest.files) walk(fixtures[`../fixtures/data/${f.path}`], f.path);
  });

  it("includes a liquidated 3x run, a spot run with spot_mapped, an untestable chance file and a synthetic aspect window", () => {
    const run = fixture(RUN) as { dev: { liquidation: Record<string, unknown> } };
    expect(run.dev.liquidation["3"]).not.toBeNull();
    const spot = fixture("runs/astrologer/fixture-mercury-retrograde-short/BTCUSDT-spot.json") as {
      mode: string;
      dev: { spot_mapped: boolean; held: [number, number, number][] };
    };
    expect(spot.mode).toBe("spot");
    expect(spot.dev.spot_mapped).toBe(true);
    expect(spot.dev.held.every(([, , code]) => code === 0)).toBe(true);
    const untestable = fixture("chance/astrologer/fixture-mercury-retrograde-short/BTCUSDT-spot.json") as {
      dev: { untestable: boolean; cloud: unknown; histogram: unknown };
    };
    expect(untestable.dev).toMatchObject({ untestable: true, cloud: null, histogram: null });
    const events = fixture("events/dev.json") as { events: { synthetic: boolean }[] };
    expect(events.events.some((e) => e.synthetic)).toBe(true);
  });
});
