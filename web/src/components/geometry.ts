/**
 * Value-to-screen geometry for the sky map (Rendering operations only).
 *
 * Convention (Req 6.1): 0° Aries at the left (9 o'clock), ecliptic longitude increasing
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
