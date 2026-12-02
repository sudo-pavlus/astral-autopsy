// Generates the project-made parchment grain texture (web/src/assets/grain.png).
// Seeded and deterministic: the same seed writes the same bytes. No dependencies.
// Run: node web/scripts/make-textures.mjs
//
// The tile is RGBA with a constant cool violet-grey colour (the palette's --c-muted, read from
// tokens.css) and a fine, noisy alpha whose maximum equals --grain-alpha-max in tokens.css, so
// the composite background stays inside the contrast limit that check-contrast.mjs tests.
// It is drawn 1:1 (128 px tile at --grain-size 8rem), so the grain is one device pixel fine.
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";

const WEB = path.resolve(import.meta.dirname, "..");
const OUT = path.join(WEB, "src/assets/grain.png");
const SIZE = 128;
const SEED = 0x5eed_9a2;

const css = fs.readFileSync(path.join(WEB, "src/styles/tokens.css"), "utf8");

function tokenAlphaMax() {
  const m = css.match(/--grain-alpha-max:\s*([0-9.]+)/);
  if (!m) throw new Error("--grain-alpha-max not found in tokens.css");
  return Number(m[1]);
}

function tokenColour(name) {
  const m = css.match(new RegExp(`${name}:\\s*#([0-9a-f]{6})\\s*;`, "i"));
  if (!m) throw new Error(`${name} not found in tokens.css`);
  return [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16));
}

const COLOUR = tokenColour("--c-muted");

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Tileable value noise: a lattice that wraps at the tile edge, smoothstep-interpolated.
function lattice(rand, n) {
  const g = new Float64Array(n * n);
  for (let i = 0; i < g.length; i++) g[i] = rand();
  return (x, y) => {
    const fx = (x / SIZE) * n, fy = (y / SIZE) * n;
    const x0 = Math.floor(fx), y0 = Math.floor(fy);
    const tx = fx - x0, ty = fy - y0;
    const sx = tx * tx * (3 - 2 * tx), sy = ty * ty * (3 - 2 * ty);
    const at = (i, j) => g[((j % n) + n) % n * n + (((i % n) + n) % n)];
    const a = at(x0, y0), b = at(x0 + 1, y0), c = at(x0, y0 + 1), d = at(x0 + 1, y0 + 1);
    return a + (b - a) * sx + (c - a) * sy + (a - b - c + d) * sx * sy;
  };
}

const rand = mulberry32(SEED);
const coarse = lattice(rand, 16);   // a faint, small-scale clouding (no large blotches)
const medium = lattice(rand, 64);
const maxA = Math.round(tokenAlphaMax() * 255);

const raw = Buffer.alloc((SIZE * 4 + 1) * SIZE);
for (let y = 0; y < SIZE; y++) {
  const row = y * (SIZE * 4 + 1);
  raw[row] = 0; // filter: none
  for (let x = 0; x < SIZE; x++) {
    const fine = rand();
    let v = 0.2 * coarse(x, y) + 0.3 * medium(x, y) + 0.5 * fine;
    v = Math.max(0, Math.min(1, (v - 0.3) / 0.55));
    const o = row + 1 + x * 4;
    raw[o] = COLOUR[0];
    raw[o + 1] = COLOUR[1];
    raw[o + 2] = COLOUR[2];
    raw[o + 3] = Math.round(v * v * maxA);
  }
}

function chunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length);
  const td = Buffer.concat([Buffer.from(type, "ascii"), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(zlib.crc32(td) >>> 0);
  return Buffer.concat([len, td, crc]);
}

const ihdr = Buffer.alloc(13);
ihdr.writeUInt32BE(SIZE, 0);
ihdr.writeUInt32BE(SIZE, 4);
ihdr[8] = 8;  // bit depth
ihdr[9] = 6;  // RGBA
ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
const png = Buffer.concat([
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
  chunk("IHDR", ihdr),
  chunk("IDAT", zlib.deflateSync(raw, { level: 9 })),
  chunk("IEND", Buffer.alloc(0)),
]);
fs.mkdirSync(path.dirname(OUT), { recursive: true });
fs.writeFileSync(OUT, png);
console.log(`make-textures: wrote ${path.relative(WEB, OUT)} (${png.length} bytes, colour --c-muted, max alpha ${maxA}/255)`);
