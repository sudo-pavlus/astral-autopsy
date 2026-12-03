/**
 * The houses in the browser: wires createHouses() and the dialogue layer to the real document,
 * the hash, the keyboard, the motion setting and the hotspot file. Loads only the site's own
 * houses/hotspots.json and narration caption files.
 */
import { menuScene } from "../acts/belief";
import { createStoredText, HEARD_KEY, VISITED_KEY } from "../audio/prefs";
import { parseCaptions } from "../audio/narrator";
import { NARRATION_EVENT } from "../audio/ui";
import { tokenMs } from "../components/tokens";
import type { Store } from "../state";
import { createHouses, type El } from "./controller";
import { createDialogue, type DEl } from "./dialogue";
import { checkHotspots } from "./model";

type ViewTransitionDoc = Document & { startViewTransition?: (cb: () => void) => unknown };

const captionCache = new Map<string, Promise<string[] | null>>();
function loadCues(section: string): Promise<string[] | null> {
  let p = captionCache.get(section);
  if (!p) {
    p = fetch(`narration/${section}.json`, { cache: "no-cache" })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((json: unknown) => parseCaptions(json)?.map((c) => c.text) ?? null)
      .catch(() => null);
    captionCache.set(section, p);
  }
  return p;
}

export function initHouses(store: Store): void {
  if (!document.getElementById("hub") || !document.getElementById("room")) return;
  const reduced = (): boolean => store.get().motion === "reduced";
  const vt = document as ViewTransitionDoc;
  const mount = document.getElementById("room-dialogue");
  const evidence = document.getElementById("room-evidence");
  const dialogue =
    mount && evidence
      ? createDialogue({
          doc: document as unknown as { createElement(tag: string): DEl },
          root: document.documentElement as unknown as DEl,
          mount: mount as unknown as DEl,
          evidence: evidence as unknown as DEl,
          title: document.getElementById("room-title") as unknown as DEl | null,
          heard: createStoredText(HEARD_KEY),
          cues: loadCues,
          reduced,
          extra: (h) => (h === "belief" ? menuScene() : Promise.resolve(null)),
        })
      : undefined;
  const houses = createHouses({
    doc: document as unknown as { getElementById(id: string): El | null; createElement(tag: string): El },
    root: document.documentElement as unknown as El,
    nav: {
      hash: () => window.location.hash,
      push: (h) => {
        window.location.hash = h;
      },
      replace: (h) => history.replaceState(history.state, "", h),
    },
    env: {
      reduced,
      zoomMs: () => tokenMs("--d-zoom"),
      viewport: () => ({ width: window.innerWidth, height: window.innerHeight }),
      rectOf: (el) => (el as unknown as HTMLElement).getBoundingClientRect(),
      shown: (el) => (el as unknown as HTMLElement).getClientRects().length > 0,
      wait: (ms) => new Promise((r) => window.setTimeout(r, ms)),
      get transition() {
        if (reduced() || typeof vt.startViewTransition !== "function") return null;
        return (swap: () => void) => {
          vt.startViewTransition?.(swap);
        };
      },
      scrollTop: () => window.scrollTo({ top: 0, behavior: "instant" }),
      scrollTo: (el) => (el as unknown as HTMLElement).scrollIntoView({ block: "start", behavior: "instant" }),
    },
    visited: createStoredText(VISITED_KEY),
    dialogue,
  });

  window.addEventListener("hashchange", () => houses.onHash());
  document.addEventListener(NARRATION_EVENT, (e) => {
    const d = (e as CustomEvent<{ section: string | null; caption: string | null }>).detail;
    dialogue?.live(d.section, d.caption);
  });
  // On window, so that the panels' own Escape handlers on document run first and mark the event.
  window.addEventListener("keydown", (e) => {
    dialogue?.onKey(e);
    houses.onKey(e);
  });
  houses.start();

  fetch("houses/hotspots.json", { cache: "no-cache" })
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
    .then((json: unknown) => houses.setHotspots(checkHotspots(json)))
    .catch(() => houses.setHotspots({ ok: false, problems: ["houses/hotspots.json could not be loaded"] }));
}
