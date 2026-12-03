/**
 * Entry point. Loads the manifest first (Req 2.1), then hands each act its loader.
 * The browser computes nothing: every act only looks values up and draws them.
 */
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/acts.css";
import "./styles/charts.css";
import "./styles/autopsy.css";
import "./styles/plates.css";
import "./styles/sound.css";
import "./styles/sky-map.css";
import "./styles/machine.css";
import "./styles/vigil.css";
import "./styles/houses.css";
import "./styles/menu.css";

import { byId } from "./el";
import { initHouses } from "./houses/index";
import { initMachineRoom } from "./houses/machine-room";
import type { DataError } from "./data/guards";
import { Loader, loadManifest } from "./data/loader";
import { initMotion } from "./motion";
import { initSound } from "./audio/ui";
import { createStore } from "./state";
import { initAstrologer } from "./acts/astrologer";
import { initAutopsy } from "./acts/autopsy";
import { initBelief } from "./acts/belief";
import { initChance } from "./acts/chance";
import { initClosing } from "./acts/closing";
import { initMachine } from "./acts/machine";
import { initSummoning } from "./acts/summoning";
import { initVigil } from "./acts/vigil";
import { errorBlock } from "./components/status";

const store = createStore();

function initChrome(): void {
  document.documentElement.classList.remove("no-js");
  document.documentElement.classList.add("js");
  initMotion(store, document.getElementById("motion-toggle") as HTMLButtonElement | null);
  initSound(store);
  initHouses(store);

  // Close the contents menu after a link is followed or on Escape.
  const toc = document.querySelector<HTMLDetailsElement>(".toc");
  if (toc) {
    toc.addEventListener("click", (e) => {
      if ((e.target as Element).closest("a")) toc.open = false;
    });
    toc.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && toc.open) {
        e.stopPropagation();
        toc.open = false;
        toc.querySelector("summary")?.focus();
      }
    });
  }
}

function showFixtureBanner(loader: Loader): void {
  const m = loader.manifest;
  byId("fixture-banner").hidden = !m.fixture;
  document.documentElement.dataset["fixture"] = m.fixture ? "true" : "false";
}

/** Static copy written for both states of the test period; the manifest's `test_period` picks one. */
function applyPeriodState(loader: Loader): void {
  const state = loader.manifest.test_period.status === "evaluated" ? "evaluated" : "sealed";
  document.documentElement.dataset["testPeriod"] = state;
  for (const node of document.querySelectorAll<HTMLElement>("[data-when]")) node.hidden = node.dataset["when"] !== state;
}

let started = false;

async function boot(): Promise<void> {
  const res = await loadManifest();
  let loader: Loader | null = null;
  let manifestError: DataError | null = null;
  if (res.ok) {
    loader = new Loader(res.value);
    showFixtureBanner(loader);
    applyPeriodState(loader);
  } else {
    manifestError = res.error;
  }
  initSummoning({ loader, manifestError, store, retryBoot: () => void boot() });
  initBelief(loader);
  if (!loader) {
    // Without a manifest no act can show a number; each act shows the same in-place error.
    const err = manifestError ?? { kind: "network" as const, path: "manifest.json", message: "manifest.json: the file could not be loaded." };
    for (const id of ["astro-chart", "chance-cloud", "autopsy-certificates"]) {
      document.getElementById(id)?.replaceChildren(errorBlock(err, () => void boot()));
    }
    return;
  }
  if (started) return;
  started = true;
  initAstrologer({ loader, store });
  initMachine(loader, store);
  initMachineRoom(loader);
  initChance({ loader, store });
  initAutopsy(loader, store);
  initVigil();
  initClosing(loader);
}

initChrome();
void boot();
