/** The polite live region (Req 19.7): announces exported sentences after a control change. */
export function announce(text: string | null | undefined): void {
  if (!text) return;
  const live = document.getElementById("live");
  if (!live) return;
  // Clear first so that the same sentence is announced again after a round trip.
  live.textContent = "";
  window.setTimeout(() => {
    live.textContent = text;
  }, 50);
}
