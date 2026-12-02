/**
 * Which view act 4's Stage shows (design "Act 3 … Act 4 fix"). Pure, unit-tested.
 * - Step 3 ("The Machine's fakes") always shows the Machine's own histogram.
 * - Otherwise an untestable or missing Astrologer Test shows its message.
 * - Otherwise Steps 0–1 show the cloud and Step 2 the Astrologer's histogram.
 */
export type AstroState = "ok" | "untestable" | "missing";
export type ChanceViewName = "cloud" | "histogram" | "mhist" | "untestable" | "missing";

export const MACHINE_STEP = 3;

export function chanceView(step: number, astro: AstroState): ChanceViewName {
  if (step === MACHINE_STEP) return "mhist";
  if (astro !== "ok") return astro;
  return step >= 2 ? "histogram" : "cloud";
}
