/**
 * Act 3, The Machine awakens: a placeholder until the Machine is built (Req 8.5, 2.8). It reads
 * `manifest.availability.machine` (export R3) and shows no number and no curve.
 */
import { byId } from "../el";
import type { Loader } from "../data/loader";
import { availability } from "../data/lookup";

export function initMachine(loader: Loader): void {
  const status = byId("machine-status");
  status.textContent =
    availability(loader.manifest, "machine") === "built"
      ? "The Machine's files are in the lab, but this theatre does not stage them yet. Until it does, the Machine stays silent here."
      : "Its wires are laid out on the table and its sky features are labelled, but no current has passed through it yet. Until it is built and trained, its tests stand pending in the autopsy.";
}
