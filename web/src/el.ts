/**
 * The only DOM construction helpers. Text goes in through `textContent`, never as markup
 * (Req 21.5). Event-handler attributes and the `style` attribute are refused: handlers are
 * added with addEventListener, styles through classes or the CSSOM.
 */

export const SVG_NS = "http://www.w3.org/2000/svg";

type AttrValue = string | number | boolean | null | undefined;
export type Attrs = Record<string, AttrValue>;
type Child = Node | string | null | undefined | false;

function setAttrs(node: Element, attrs: Attrs): void {
  for (const [key, value] of Object.entries(attrs)) {
    const k = key.toLowerCase();
    if (k.startsWith("on")) throw new Error(`el(): inline handler attribute "${key}" is not allowed`);
    if (k === "style") throw new Error("el(): the style attribute is not allowed (CSP); use a class");
    if (value === null || value === undefined || value === false) continue;
    node.setAttribute(key, value === true ? "" : String(value));
  }
}

function append(node: Element, children: Child[]): void {
  for (const c of children) {
    if (c === null || c === undefined || c === false) continue;
    node.append(typeof c === "string" ? document.createTextNode(c) : c);
  }
}

/** HTML element. */
export function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  attrs: Attrs = {},
  ...children: Child[]
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  setAttrs(node, attrs);
  append(node, children);
  return node;
}

/** SVG element. */
export function svg<K extends keyof SVGElementTagNameMap>(
  tag: K,
  attrs: Attrs = {},
  ...children: Child[]
): SVGElementTagNameMap[K] {
  const node = document.createElementNS(SVG_NS, tag);
  setAttrs(node, attrs);
  append(node, children);
  return node;
}

/** Replace all children with plain text. */
export function setText(node: Element, text: string): void {
  node.textContent = text;
}

export function clear(node: Element): void {
  node.replaceChildren();
}

/** A sprite reference to web/public/glyphs.svg, hidden from assistive tech (the text equivalent is elsewhere). */
export function glyph(id: string, attrs: Attrs = {}): SVGSVGElement {
  return svg(
    "svg",
    { class: "glyph", "aria-hidden": "true", focusable: "false", viewBox: "0 0 32 32", ...attrs },
    svg("use", { href: `glyphs.svg#${id}` }),
  );
}

export function byId<T extends HTMLElement = HTMLElement>(id: string): T {
  const node = document.getElementById(id);
  if (!node) throw new Error(`missing #${id} in index.html`);
  return node as T;
}
