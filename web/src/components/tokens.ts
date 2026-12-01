/** Read size tokens from tokens.css so that scripts never carry raw sizes. */

function rootFontPx(): number {
  return parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
}

/** A length token ("1.5rem", "12px") in CSS pixels. */
export function tokenPx(name: string, el: Element = document.documentElement): number {
  const raw = getComputedStyle(el).getPropertyValue(name).trim();
  const n = parseFloat(raw);
  if (!Number.isFinite(n)) throw new Error(`token ${name} is not a length: "${raw}"`);
  if (raw.endsWith("rem")) return n * rootFontPx();
  if (raw.endsWith("em")) return n * (parseFloat(getComputedStyle(el).fontSize) || rootFontPx());
  return n;
}

/** A duration token ("400ms") in milliseconds. */
export function tokenMs(name: string): number {
  const raw = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const n = parseFloat(raw);
  if (!Number.isFinite(n)) return 0;
  return raw.endsWith("ms") ? n : n * 1000;
}
