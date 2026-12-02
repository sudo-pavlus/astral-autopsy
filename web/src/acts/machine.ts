/**
 * Act 3, The Machine awakens: still a placeholder plate. It reads `manifest.availability`
 * (export R3, R27) and shows no number and no curve; the act itself is staged in a later run.
 */
import { byId } from "../el";
import type { Loader } from "../data/loader";
import { availability } from "../data/lookup";

export function initMachine(loader: Loader): void {
  const status = byId("machine-status");
  status.textContent =
    availability(loader.manifest, "machine") === "built"
      ? "Its tests and their Chance are in acts IV and V."
      : "Its wires are laid out on the table, but no current has passed through it yet. Until it is built and trained, its tests stand pending in the autopsy.";
}
