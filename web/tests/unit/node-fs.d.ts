// The one Node API the unit tests use to read stylesheets as text (Vite's ?raw gives CSS as an
// empty string under Vitest). The project has no @types/node; this is the part it needs.
declare module "node:fs" {
  export function readFileSync(path: URL, encoding: "utf8"): string;
}
