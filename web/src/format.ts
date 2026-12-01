/**
 * The only number formatting the Site does (design "Pinned act-1 formatting").
 * Input is an already rounded integer (tenths of a degree within a sign) plus a sign index;
 * the export rounded the full longitude first, so the Site never derives a sign or rounds.
 */

/** "14.2°" from deg10 = 142. Integer-to-string only. */
export function formatDeg10(deg10: number): string {
  if (!Number.isInteger(deg10) || deg10 < 0 || deg10 > 299) {
    throw new RangeError(`deg10 must be an integer in 0..299, got ${deg10}`);
  }
  return String(Math.floor(deg10 / 10)) + "." + String(deg10 % 10) + "°";
}

/** "14.2° Gemini": the pinned format, String(floor(deg10/10)) + "." + String(deg10 % 10) + "° " + name. */
export function formatLongitude(sign: number, deg10: number, signNames: readonly string[]): string {
  if (!Number.isInteger(sign) || sign < 0 || sign > 11) throw new RangeError(`sign must be 0..11, got ${sign}`);
  const name = signNames[sign];
  if (name === undefined) throw new RangeError(`no sign name for index ${sign}`);
  return formatDeg10(deg10) + " " + name;
}

/** "Mars, retrograde, 14.2° Gemini" / "Sun, 10.2° Capricorn" (Req 6.10, 19.9). */
export function formatBodyLine(
  bodyName: string,
  retrograde: boolean,
  sign: number,
  deg10: number,
  signNames: readonly string[],
): string {
  return `${bodyName}${retrograde ? ", retrograde" : ""}, ${formatLongitude(sign, deg10, signNames)}`;
}
