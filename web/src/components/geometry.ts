/**
 * Value-to-screen geometry for the zodiac wheel (Rendering operations only).
 *
 * Wheel convention (Req 6.1): 0° Aries at the left (9 o'clock), ecliptic longitude increasing
 * counter-clockwise on screen. SVG's y axis points down, so a longitude L maps to
 * (x, y) = (-r cos L, r sin L): L = 90° lands at the bottom, which is counter-clockwise from the left.
 */

const RAD = Math.PI / 180;

export function polar(lonDeg: number, r: number): [number, number] {
  return [-r * Math.cos(lonDeg * RAD), r * Math.sin(lonDeg * RAD)];
}

/**
 * The sky map's projection (a planisphere): azimuthal equidistant, centred on the north pole of the
 * ecliptic. The radius grows linearly from the pole (latitude 90°) to the map edge (latitude latMin);
 * the ecliptic (latitude 0) is a circle. Longitude runs as on the wheel: 0° at the left,
 * counter-clockwise, which is the sky seen from inside, looking up at the pole.
 */
export function planisphere(lonDeg: number, latDeg: number, rEdge: number, latMin: number): [number, number] {
  return polar(lonDeg, (rEdge * (90 - latDeg)) / (90 - latMin));
}

/** Radius of a latitude circle on the planisphere. */
export function latRadius(latDeg: number, rEdge: number, latMin: number): number {
  return (rEdge * (90 - latDeg)) / (90 - latMin);
}

const f = (n: number): string => (Math.round(n * 100) / 100).toString();

/** Annular sector from longitude a to b (a < b), between radii r1 < r2. */
export function sectorPath(a: number, b: number, r1: number, r2: number): string {
  const [x1, y1] = polar(a, r2);
  const [x2, y2] = polar(b, r2);
  const [x3, y3] = polar(b, r1);
  const [x4, y4] = polar(a, r1);
  const large = b - a > 180 ? 1 : 0;
  // Increasing longitude is counter-clockwise on screen: sweep-flag 0 on the outer arc.
  return `M${f(x1)} ${f(y1)}A${r2} ${r2} 0 ${large} 0 ${f(x2)} ${f(y2)}L${f(x3)} ${f(y3)}A${r1} ${r1} 0 ${large} 1 ${f(x4)} ${f(y4)}Z`;
}

/** Ring between radii r1 < r2 as one path; fill it with fill-rule="evenodd". */
export function annulusPath(r1: number, r2: number): string {
  const ring = (r: number): string => `M${r} 0A${r} ${r} 0 1 0 ${-r} 0A${r} ${r} 0 1 0 ${r} 0Z`;
  return ring(r2) + ring(r1);
}

/** Radial tick marks every `step` degrees from r1 to r2, as one path. */
export function ticksPath(step: number, r1: number, r2: number, skipEvery = 0): string {
  let d = "";
  for (let lon = 0; lon < 360; lon += step) {
    if (skipEvery > 0 && lon % skipEvery === 0) continue;
    const [x1, y1] = polar(lon, r1);
    const [x2, y2] = polar(lon, r2);
    d += `M${f(x1)} ${f(y1)}L${f(x2)} ${f(y2)}`;
  }
  return d;
}

/** Screen rotation (SVG degrees, clockwise positive) that points +x toward longitude L. */
export function rotationToward(lonDeg: number): number {
  return 180 - lonDeg;
}

/**
 * Lit part of the Moon for an exported elongation angle (Moon − Sun, integer degrees 0..359),
 * drawn with its lit limb toward +x; the caller rotates it toward the Sun. Only the terminator
 * shape is derived from the angle; no illumination value is computed or shown.
 */
export function moonLitPath(elongationDeg: number, r: number): string {
  const c = Math.cos(elongationDeg * RAD);
  const rx = Math.abs(c) * r;
  // Crescent (cos > 0): the terminator bulges toward the lit side; gibbous: toward the dark side.
  const sweep = c > 0 ? 0 : 1;
  return `M0 ${-r}A${r} ${r} 0 0 1 0 ${r}A${f(rx)} ${r} 0 0 ${sweep} 0 ${-r}Z`;
}

export interface Placed {
  id: string;
  lon: number;
  lane: number;
}

/**
 * Glyph lanes so that close bodies do not overlap. Bodies are placed in the given (file)
 * order, each in the first lane with no earlier body within that lane's angular gap.
 * No sorting by value (Req 1.6).
 */
export function assignLanes(items: { id: string; lon: number }[], gaps: readonly number[]): Placed[] {
  const placed: Placed[] = [];
  for (const it of items) {
    let lane = 0;
    for (; lane < gaps.length; lane++) {
      const gap = gaps[lane] ?? 0;
      const clash = placed.some((p) => p.lane === lane && angularDistance(p.lon, it.lon) < gap);
      if (!clash) break;
    }
    placed.push({ id: it.id, lon: it.lon, lane: lane < gaps.length ? lane : 0 });
  }
  return placed;
}

export function angularDistance(a: number, b: number): number {
  const d = Math.abs(a - b) % 360;
  return d > 180 ? 360 - d : d;
}
