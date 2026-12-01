/**
 * Manifest-first loading (Req 2.1, 2.6, 22.4).
 *
 * - manifest.json is fetched with `cache: "no-cache"`; every other file through its manifest
 *   entry, as `data/<path>?v=<sha256[0:12]>`, so a visitor never mixes two builds.
 * - Every URL is relative to the page, so the Site works under any base path.
 * - Results are memoised per path; a failed load is forgotten so that "Retry" refetches.
 */
import { checkFile, checkManifest, type Checked, type DataError } from "./guards";
import type { Manifest, ManifestFile, SchemaMap, SchemaName } from "./types";

const DATA_DIR = "data/";

async function fetchJson(url: string, path: string, init?: RequestInit): Promise<Checked<unknown>> {
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch {
    return { ok: false, error: { kind: "network", path, message: `${path}: the file could not be loaded.` } };
  }
  if (!res.ok) {
    return { ok: false, error: { kind: "network", path, message: `${path}: the file could not be loaded (HTTP ${res.status}).` } };
  }
  try {
    return { ok: true, value: (await res.json()) as unknown };
  } catch {
    return { ok: false, error: { kind: "parse", path, message: `${path}: the file is not valid JSON.` } };
  }
}

export async function loadManifest(): Promise<Checked<Manifest>> {
  const raw = await fetchJson(`${DATA_DIR}manifest.json`, "manifest.json", { cache: "no-cache" });
  if (!raw.ok) return raw;
  return checkManifest(raw.value);
}

export class Loader {
  readonly manifest: Manifest;
  private readonly entries: Map<string, ManifestFile>;
  private readonly memo = new Map<string, Promise<Checked<unknown>>>();

  constructor(manifest: Manifest) {
    this.manifest = manifest;
    this.entries = new Map(manifest.files.map((f) => [f.path, f]));
  }

  get sealed(): boolean {
    return this.manifest.test_period.status === "sealed";
  }

  has(path: string): boolean {
    return this.entries.has(path);
  }

  /** Cache-keyed URL for a manifest entry (exported for tests and the network check). */
  static urlFor(entry: Pick<ManifestFile, "path" | "sha256">): string {
    return `${DATA_DIR}${entry.path}?v=${entry.sha256.slice(0, 12)}`;
  }

  load<S extends SchemaName>(path: string, schema: S): Promise<Checked<SchemaMap[S]>> {
    const hit = this.memo.get(path);
    if (hit) return hit as Promise<Checked<SchemaMap[S]>>;
    const p = this.fetchChecked(path, schema);
    this.memo.set(path, p);
    void p.then((r) => {
      if (!r.ok) this.memo.delete(path);
    });
    return p;
  }

  private async fetchChecked<S extends SchemaName>(path: string, schema: S): Promise<Checked<SchemaMap[S]>> {
    const entry = this.entries.get(path);
    if (!entry) {
      const error: DataError = { kind: "missing", path, message: `${path}: the file is not listed in the manifest.` };
      return { ok: false, error };
    }
    if (entry.schema !== schema) {
      const error: DataError = {
        kind: "schema",
        path,
        message: `${path}: the manifest lists schema "${entry.schema}", expected "${schema}".`,
      };
      return { ok: false, error };
    }
    const raw = await fetchJson(Loader.urlFor(entry), path);
    if (!raw.ok) return raw;
    return checkFile(path, raw.value, schema, this.manifest.build_id, this.sealed);
  }
}

/**
 * Run `fn` once when `target` comes within one viewport of the screen (Req 22.4).
 * Falls back to running immediately when IntersectionObserver is missing.
 */
export function whenNear(target: Element, fn: () => void): void {
  if (!("IntersectionObserver" in window)) {
    fn();
    return;
  }
  const io = new IntersectionObserver(
    (entries) => {
      if (entries.some((e) => e.isIntersecting)) {
        io.disconnect();
        fn();
      }
    },
    { rootMargin: "100% 0px" },
  );
  io.observe(target);
}
