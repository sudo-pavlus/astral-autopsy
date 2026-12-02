// Real-data check of act 3 on web/data (shape only; no result is read). When web/data has no
// act-3 file the check runs on nothing and passes trivially.
// Note: this file's name is a leftover of a session that could not rename or delete files;
// it may be renamed to machine-act3-real.test.ts.
import { describe, expect, it } from "vitest";
import { checkFile } from "../../src/data/guards";
import type { MachineAct3 } from "../../src/data/types";
import { act3Problems } from "../../src/acts/machine-lookup";

const files = import.meta.glob<{ default: unknown }>(["../../data/manifest.json", "../../data/machine/act3.json"], { eager: true });
const manifest = files["../../data/manifest.json"]?.default as { build_id: string; test_period: { status: string } } | undefined;
const act3 = files["../../data/machine/act3.json"]?.default;

describe("act 3 on the exported data", () => {
  it("passes the guards and every coin block is usable", () => {
    if (!manifest || !act3) return;
    const r = checkFile("machine/act3.json", act3, "astral-autopsy/machine-act3", manifest.build_id, manifest.test_period.status === "sealed");
    expect(r.ok).toBe(true);
    const a3 = act3 as MachineAct3;
    for (const asset of Object.keys(a3.assets)) expect(act3Problems(a3, asset)).toEqual([]);
  });
});
