/** In-place error and placeholder blocks (Req 2.3, 2.4, 2.8). Plain text only. */
import { el } from "../el";
import type { DataError } from "../data/guards";

export function errorBlock(error: DataError, onRetry: (() => void) | null): HTMLElement {
  const box = el(
    "div",
    { class: "data-error", role: "alert" },
    el("p", { class: "data-error__title" }, "This part of the séance could not be shown."),
    el("p", { class: "data-error__message" }, error.message),
  );
  // Version and schema mismatches do not heal on retry; network and parse errors might.
  if (onRetry && (error.kind === "network" || error.kind === "parse")) {
    const b = el("button", { class: "button", type: "button" }, "Retry");
    b.addEventListener("click", onRetry, { once: true });
    box.append(b);
  }
  return box;
}

export function placeholderBlock(text: string): HTMLElement {
  return el("p", { class: "placeholder-note" }, text);
}
