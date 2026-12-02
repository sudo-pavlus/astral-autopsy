/**
 * A very small stand-in for the DOM, enough for components built with el()/svg(): elements,
 * attributes, children, text, listeners, focus and `#id` lookups. Tests run in Node (vitest
 * environment "node"); this keeps them offline and free of a DOM library.
 */

type Listener = (e: FakeEvent) => void;

export interface FakeEvent {
  type: string;
  key?: string;
  defaultPrevented: boolean;
  preventDefault(): void;
}

export function event(type: string, init: { key?: string } = {}): FakeEvent {
  return { type, ...init, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
}

class Listeners {
  private map = new Map<string, Listener[]>();
  addEventListener(type: string, fn: Listener): void {
    const l = this.map.get(type) ?? [];
    l.push(fn);
    this.map.set(type, l);
  }
  removeEventListener(type: string, fn: Listener): void {
    this.map.set(type, (this.map.get(type) ?? []).filter((f) => f !== fn));
  }
  dispatchEvent(e: FakeEvent): boolean {
    for (const fn of this.map.get(e.type) ?? []) fn(e);
    return !e.defaultPrevented;
  }
}

export class FakeText {
  parentNode: FakeElement | null = null;
  constructor(public data: string) {}
  get textContent(): string {
    return this.data;
  }
}

type Child = FakeElement | FakeText;

export class FakeElement extends Listeners {
  readonly attributes = new Map<string, string>();
  children: Child[] = [];
  parentNode: FakeElement | null = null;
  scrollTop = 0;
  constructor(public readonly tagName: string, private readonly doc: FakeDocument) {
    super();
  }
  setAttribute(k: string, v: string): void {
    this.attributes.set(k, String(v));
  }
  getAttribute(k: string): string | null {
    return this.attributes.get(k) ?? null;
  }
  hasAttribute(k: string): boolean {
    return this.attributes.has(k);
  }
  removeAttribute(k: string): void {
    this.attributes.delete(k);
  }
  get id(): string {
    return this.getAttribute("id") ?? "";
  }
  get className(): string {
    return this.getAttribute("class") ?? "";
  }
  get hidden(): boolean {
    return this.attributes.has("hidden");
  }
  set hidden(v: boolean) {
    if (v) this.attributes.set("hidden", "");
    else this.attributes.delete("hidden");
  }
  get dataset(): Record<string, string> {
    return {};
  }
  append(...nodes: (Child | string)[]): void {
    for (const n of nodes) {
      const c = typeof n === "string" ? new FakeText(n) : n;
      c.parentNode?.detach(c);
      c.parentNode = this;
      this.children.push(c);
    }
  }
  /** Insert before the first child, moving the node from where it was (as the DOM does). */
  prepend(...nodes: Child[]): void {
    for (const c of [...nodes].reverse()) {
      c.parentNode?.detach(c);
      c.parentNode = this;
      this.children.unshift(c);
    }
  }
  detach(c: Child): void {
    this.children = this.children.filter((k) => k !== c);
  }
  /** Inline style through the CSSOM (allowed by the CSP), enough for setProperty/removeProperty. */
  readonly styles = new Map<string, string>();
  readonly style = {
    setProperty: (k: string, v: string): void => void this.styles.set(k, v),
    removeProperty: (k: string): void => void this.styles.delete(k),
  };
  replaceChildren(...nodes: (Child | string)[]): void {
    for (const c of this.children) c.parentNode = null;
    this.children = [];
    this.append(...nodes);
  }
  get textContent(): string {
    return this.children.map((c) => c.textContent).join("");
  }
  set textContent(v: string) {
    this.replaceChildren(v);
  }
  get isConnected(): boolean {
    let n: FakeElement | null = this;
    while (n) {
      if (n === this.doc.body) return true;
      n = n.parentNode;
    }
    return false;
  }
  focus(): void {
    this.doc.activeElement = this;
  }
  click(): void {
    this.dispatchEvent(event("click"));
  }
  /** Descendant elements, depth first. */
  *walk(): Generator<FakeElement> {
    for (const c of this.children) {
      if (c instanceof FakeElement) {
        yield c;
        yield* c.walk();
      }
    }
  }
  querySelector(sel: string): FakeElement | null {
    if (!sel.startsWith("#")) throw new Error(`fake DOM: only #id selectors, got ${sel}`);
    const id = sel.slice(1);
    for (const e of this.walk()) if (e.id === id) return e;
    return null;
  }
  /** Elements whose class list contains `cls`. */
  byClass(cls: string): FakeElement[] {
    return [...this.walk()].filter((e) => e.className.split(/\s+/).includes(cls));
  }
}

export class FakeDocument extends Listeners {
  body: FakeElement;
  activeElement: FakeElement | null = null;
  constructor() {
    super();
    this.body = new FakeElement("body", this);
  }
  createElement(tag: string): FakeElement {
    return new FakeElement(tag, this);
  }
  createElementNS(_ns: string, tag: string): FakeElement {
    return new FakeElement(tag, this);
  }
  createTextNode(t: string): FakeText {
    return new FakeText(t);
  }
  getElementById(id: string): FakeElement | null {
    return this.body.querySelector(`#${id}`);
  }
}

export function installFakeDom(): FakeDocument {
  const doc = new FakeDocument();
  (globalThis as unknown as { document: FakeDocument }).document = doc;
  return doc;
}
