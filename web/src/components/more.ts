/**
 * The "more" expand: one native <details class="more"> per section, Step or certificate, holding
 * everything beyond the visible lead (method detail, extra numbers, caveats, sources). Native
 * details/summary keeps it keyboard accessible; the look (hairline, small-caps label, drawn
 * chevron) is in base.css. The static sections in index.html use the same markup.
 */
import { el } from "../el";

type Child = Node | string | null | undefined | false;

export function more(summary: string, ...children: Child[]): HTMLDetailsElement {
  return el(
    "details",
    { class: "more" },
    el("summary", { class: "more__summary" }, summary),
    el("div", { class: "more__body" }, ...children),
  );
}
