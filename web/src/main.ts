/**
 * Entry point. Loads the manifest first (Req 2.1), then hands each act its loader.
 * The browser computes nothing: every act only looks values up and draws them.
 */
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/acts.css";

import { byId } from "./el";
import type { DataError } from "./data/guards";
import { Loader, loadManifest } from "./data/loader";
import { initMotion } from "./motion";
import { createStore } from "./state";
import { initSummoning } from "./acts/summoning";

const store = createStore();

function initChrome(): void {
  document.documentElement.classList.remove("no-js");
  document.documentElement.classList.add("js");
  initMotion(store, document.getElementById("motion-toggle") as HTMLButtonElement | null);

  // Close the contents menu after a link is followed or on Escape.
  const toc = document.querySelector<HTMLDetailsElement>(".toc");
  if (toc) {
    toc.addEventListener("click", (e) => {
      if ((e.target as Element).closest("a")) toc.open = false;
    });
    toc.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && toc.open) {
        toc.open = false;
        toc.querySelector("summary")?.focus();
      }
    });
  }
}

function showBuildInfo(loader: Loader): void {
  const m = loader.manifest;
  byId("build-id").textContent = `${m.build_id.slice(0, 12)}…${m.fixture ? " (fixture)" : ""}`;
  byId("contract-version").textContent = `version ${m.contract_version}`;
  byId("test-status").textContent =
    m.test_period.status === "sealed" ? "Sealed until the final evaluation" : "Evaluated";
  const banner = byId("fixture-banner");
  banner.hidden = !m.fixture;
  document.documentElement.dataset["fixture"] = m.fixture ? "true" : "false";
}

async function boot(): Promise<void> {
  const res = await loadManifest();
  let loader: Loader | null = null;
  let manifestError: DataError | null = null;
  if (res.ok) {
    loader = new Loader(res.value);
    showBuildInfo(loader);
  } else {
    manifestError = res.error;
  }
  initSummoning({ loader, manifestError, store, retryBoot: () => void boot() });
}

initChrome();
void boot();
