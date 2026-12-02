import { describe, expect, it } from "vitest";
import html from "../../index.html?raw";
import licence from "../../data/sky/LICENSE-d3-celestial.txt?raw";
import { blend, chartLat, skyLabel, snapshotOf, wrapLerp, type SkySnapshot } from "../../src/data/sky-frames";
import { checkFile } from "../../src/data/guards";
import { latRadius, planisphere, polar } from "../../src/components/geometry";
import type { Manifest, SkyChart, SkyIndex, SkyYear } from "../../src/data/types";

const files = import.meta.glob("../fixtures/data/**/*.json", { eager: true, import: "default" }) as Record<string, unknown>;
const get = <T>(p: string): T => files[`../fixtures/data/${p}`] as T;
const index = get<SkyIndex>("sky/index.json");
const y2021 = get<SkyYear>("sky/2021.json");
const y2024 = get<SkyYear>("sky/2024.json");
const chart = get<SkyChart>("sky/chart.json");
const manifest = get<Manifest>("manifest.json");

describe("blending two exported midnights (Rendering operation)", () => {
  it("wraps longitude the short way across 360° → 0°", () => {
    expect(wrapLerp(359, 1, 0.5)).toBeCloseTo(0, 9);
    expect(wrapLerp(359, 1, 0.25)).toBeCloseTo(359.5, 9);
    expect(wrapLerp(1, 359, 0.5)).toBeCloseTo(0, 9);
    expect(wrapLerp(10, 20, 0.3)).toBeCloseTo(13, 9);
    // a retrograde step goes backwards
    expect(wrapLerp(20, 19, 0.5)).toBeCloseTo(19.5, 9);
    for (const [a, b] of [[0, 0], [350, 10], [10, 350], [179, 181]]) {
      expect(wrapLerp(a!, b!, 0)).toBeCloseTo(a! % 360, 9);
      expect(wrapLerp(a!, b!, 1)).toBeCloseTo(b! % 360, 9);
    }
  });

  it("interpolates latitude linearly and keeps the earlier day's retrograde flag", () => {
    const a: SkySnapshot = { day: "2021-03-01", moonPhaseDeg: 350, moonPhaseName: "New Moon", bodies: [{ id: "moon", name: "Moon", lon: 355, lat: 4, retro: false }, { id: "mars", name: "Mars", lon: 10, lat: 1, retro: true }] };
    const b: SkySnapshot = { day: "2021-03-02", moonPhaseDeg: 2, moonPhaseName: "New Moon", bodies: [{ id: "moon", name: "Moon", lon: 8, lat: 5, retro: false }, { id: "mars", name: "Mars", lon: 9.5, lat: 1.2, retro: false }] };
    const f = blend(a, b, 0.5);
    expect(f.bodies[0]!.lon).toBeCloseTo(1.5, 9);
    expect(f.bodies[0]!.lat).toBeCloseTo(4.5, 9);
    expect(f.bodies[1]!.retro).toBe(true);
    expect(f.moonPhaseDeg).toBeCloseTo(356, 9);
    expect(f.latKnown).toBe(true);
    // the last covered day: no next snapshot, the day is shown as exported
    expect(blend(a, null, 0.7).bodies[0]!.lon).toBe(355);
  });
});

describe("snapshots looked up from the year files and the chart", () => {
  it("reads sign × 30 + tenths, the exported flags and phase, and the chart's latitude in 2020–2023 only", () => {
    const s = snapshotOf(index, y2021, chart, "2021-05-26")!;
    const i = 145; // 2021-05-26 is day 145 of 2021
    const mars = s.bodies.find((b) => b.id === "mars")!;
    expect(mars.lon).toBeCloseTo(y2021.sign["mars"]![i]! * 30 + y2021.deg10["mars"]![i]! / 10, 9);
    expect(mars.retro).toBe(y2021.retro["mars"]![i] === 1);
    expect(s.moonPhaseDeg).toBe(y2021.moon_phase_deg[i]);
    const di = (Date.UTC(2021, 4, 26) - Date.UTC(2020, 0, 1)) / 86_400_000;
    expect(s.bodies.find((b) => b.id === "moon")!.lat).toBe(chart.bodies.lat10["moon"]![di]! / 10);
    expect(s.bodies.find((b) => b.id === "sun")!.lat).toBe(0);
    const later = snapshotOf(index, y2024, chart, "2024-06-01")!;
    expect(later.bodies.filter((b) => b.id !== "sun").every((b) => b.lat === null)).toBe(true);
    expect(chartLat(chart, "moon", "2023-12-31")).not.toBeNull();
    expect(chartLat(chart, "moon", "2024-01-01")).toBeNull();
    expect(snapshotOf(index, y2021, chart, "2022-01-01")).toBeNull();
  });

  it("names the day, the Moon's exported phase name and the retrograde bodies", () => {
    const s: SkySnapshot = { day: "2021-05-26", moonPhaseDeg: 180, moonPhaseName: "Full Moon", bodies: [{ id: "moon", name: "Moon", lon: 1, lat: 0, retro: false }, { id: "mercury", name: "Mercury", lon: 1, lat: 0, retro: true }] };
    expect(skyLabel(s, "Total lunar eclipse")).toBe("Sky on 2021-05-26: Total lunar eclipse. Moon (Full Moon), Mercury. Retrograde: Mercury.");
    expect(skyLabel({ ...s, bodies: [s.bodies[0]!] })).toBe("Sky on 2021-05-26: Moon (Full Moon). None retrograde.");
  });
});

describe("the planisphere projection", () => {
  it("puts the pole at the centre, the ecliptic on a circle and latitude −40° on the edge", () => {
    const [cx, cy] = planisphere(123, 90, 468, -40);
    expect(Math.hypot(cx, cy)).toBe(0);
    for (const lon of [0, 45, 90, 200, 359]) {
      const [x, y] = planisphere(lon, 0, 468, -40);
      expect(Math.hypot(x, y)).toBeCloseTo(latRadius(0, 468, -40), 9);
      const [ex, ey] = planisphere(lon, -40, 468, -40);
      expect(Math.hypot(ex, ey)).toBeCloseTo(468, 9);
      // same direction as the old wheel: 0° at the left, counter-clockwise
      const [px, py] = polar(lon, 1);
      expect(x / Math.hypot(x, y)).toBeCloseTo(px, 9);
      expect(y / Math.hypot(x, y)).toBeCloseTo(py, 9);
    }
  });
});

describe("the fixture chart", () => {
  it("passes the guard, lists stars brightest first and covers the development period only", () => {
    const r = checkFile("sky/chart.json", chart, "astral-autopsy/sky-chart", manifest.build_id, true);
    expect(r.ok).toBe(true);
    const mags = chart.stars.map((s) => s[2]);
    expect(mags).toEqual([...mags].sort((a, b) => a - b));
    expect(chart.bodies.start_day).toBe("2020-01-01");
    expect(chart.bodies.n_days).toBe(1461);
    expect(Object.values(chart.bodies.lat10).every((a) => a.length === 1461)).toBe(true);
    expect(manifest.files.find((f) => f.path === "sky/LICENSE-d3-celestial.txt")?.schema).toBe("astral-autopsy/licence-text");
  });
});

describe("the d3-celestial licence", () => {
  it("is reproduced word for word in the closing's credits", () => {
    const norm = (s: string): string => s.replace(/<br>/g, " ").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
    const block = html.split('id="licence-d3-celestial"')[1]?.split("</details>")[0] ?? "";
    const body = block.split('class="licence-text__body">')[1] ?? "";
    expect(norm(body)).toBe(norm(licence));
    expect(licence).toContain("Olaf Frohn");
  });
});
