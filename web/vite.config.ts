/// <reference types="vitest/config" />
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, type Plugin } from "vite";

const WEB = path.dirname(fileURLToPath(import.meta.url));
const REAL_DATA = path.join(WEB, "data");
const FIXTURE_DATA = path.join(WEB, "tests/fixtures/data");

/** web/data when the export step has written a manifest, otherwise the synthetic fixtures. */
export function dataRoot(): { dir: string; fixture: boolean } {
  return fs.existsSync(path.join(REAL_DATA, "manifest.json"))
    ? { dir: REAL_DATA, fixture: false }
    : { dir: FIXTURE_DATA, fixture: true };
}

/**
 * Dev server only: serves /data/* read-only from web/data/ or the fixtures, and
 * relaxes the CSP just enough for Vite's dev client (injected <style> tags, HMR socket).
 * The production CSP in index.html is left untouched by `vite build`.
 */
function devData(): Plugin {
  return {
    name: "astral-dev-data",
    apply: "serve",
    configureServer(server) {
      const { dir, fixture } = dataRoot();
      server.config.logger.info(
        `[astral] serving /data/ from ${path.relative(WEB, dir)}${fixture ? " (FIXTURE DATA)" : ""}`,
      );
      server.middlewares.use((req, res, next) => {
        const url = req.url ?? "";
        if (!url.startsWith("/data/")) return next();
        const rel = decodeURIComponent(url.slice("/data/".length).split("?")[0] ?? "");
        const file = path.resolve(dir, rel);
        if (!file.startsWith(dir + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
          res.statusCode = 404;
          res.end("not found");
          return;
        }
        res.setHeader("Content-Type", file.endsWith(".json") ? "application/json; charset=utf-8" : "application/octet-stream");
        res.setHeader("Cache-Control", "no-cache");
        fs.createReadStream(file).pipe(res);
      });
    },
    transformIndexHtml(html) {
      return html.replace(
        "style-src 'self'",
        "style-src 'self' 'unsafe-inline'",
      ).replace("connect-src 'self'", "connect-src 'self' ws: wss:");
    },
  };
}

export default defineConfig({
  root: WEB,
  base: "./",
  publicDir: "public",
  plugins: [devData()],
  build: {
    outDir: "dist",
    emptyOutDir: true,
    target: "es2022",
    assetsInlineLimit: 0,
    modulePreload: { polyfill: false },
    sourcemap: false,
  },
  server: {
    fs: { allow: [WEB] },
  },
  test: {
    include: ["tests/unit/**/*.test.ts"],
    environment: "node",
  },
});
