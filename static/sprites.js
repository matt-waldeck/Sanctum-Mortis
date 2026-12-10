"use strict";
// Sprite format and loader (v2.0.0). Needs palette.js.
//
// A sprite is a list of text rows, one character per pixel. The characters are palette glyphs
// (see palette.js); "." is transparent. Rows are all the same length, and a sprite that
// rotates must be square.
//
//   SM.Sprites.define("name", {
//     rows: [...],            // one frame facing east (right). Or frames: [[...], [...]] to animate.
//     diag: [...],            // optional: the same sprite facing south-east. Or an array of frames.
//     rotates: true,          // turrets and units: facings are made from the east/south-east art
//     fps: 4,                 // animation speed when there is more than one frame
//   });
//
// A rotating sprite has 8 facings, numbered clockwise from east: E SE S SW W NW N NE. The
// cardinal ones are the east art turned in 90 degree steps and the diagonal ones are the
// south-east art turned the same way. With no diag art a diagonal facing uses the nearest
// cardinal one, so a sprite is usable before its diagonals are drawn.
//
// Each sprite is baked once per palette variant (biome and player colour), frame and facing
// into a small canvas and cached, so drawing it in the frame loop is a single drawImage.
window.SM = window.SM || {};
(() => {
const Palette = window.SM.Palette;
const defs = new Map(), cache = new Map();
const QUARTER = Math.PI / 4;

const toGrid = rows => rows.map(r => [...r]);
function turn(grid) { // 90 degrees clockwise
  const n = grid.length;
  return grid.map((_, y) => grid.map((__, x) => grid[n - 1 - x][y]));
}

function checkGrid(name, label, rows, w, h) {
  if (!Array.isArray(rows) || !rows.length) throw new Error(`sprite ${name}: ${label} needs a list of rows`);
  if (rows.length !== h) throw new Error(`sprite ${name}: ${label} has ${rows.length} rows, expected ${h}`);
  rows.forEach((r, y) => {
    if (r.length !== w) throw new Error(`sprite ${name}: ${label} row ${y} is ${r.length} wide, expected ${w}`);
    for (const ch of r) if (ch !== "." && !Palette.has(ch)) throw new Error(`sprite ${name}: ${label} row ${y} uses unknown glyph '${ch}'`);
  });
}

function define(name, spec) {
  const frames = spec.frames || (spec.rows ? [spec.rows] : null);
  if (!frames || !frames.length) throw new Error(`sprite ${name}: needs rows or frames`);
  const h = frames[0].length, w = frames[0][0] ? frames[0][0].length : 0;
  frames.forEach((f, i) => checkGrid(name, `frame ${i}`, f, w, h));
  // diag is one list of rows, or (for an animated sprite) one list of rows per frame
  const diag = spec.diag ? (typeof spec.diag[0] === "string" ? [spec.diag] : spec.diag) : null;
  if (diag) {
    if (diag.length !== frames.length) throw new Error(`sprite ${name}: diag has ${diag.length} frames, expected ${frames.length}`);
    diag.forEach((f, i) => checkGrid(name, `diag ${i}`, f, w, h));
  }
  if (spec.rotates && w !== h) throw new Error(`sprite ${name}: a rotating sprite must be square (${w} x ${h})`);
  defs.set(name, Object.freeze({
    name, w, h, rotates: !!spec.rotates, fps: spec.fps || 0,
    frames: frames.map(toGrid), diag: diag && diag.map(toGrid),
  }));
  for (const key of [...cache.keys()]) if (key.startsWith(name + "|")) cache.delete(key);
}

const dirOf = angle => ((Math.round(angle / QUARTER) % 8) + 8) % 8;

function gridFor(def, frame, dir) {
  const base = def.frames[frame];
  if (!def.rotates) return base;
  let d = dir, art = base;
  if (d % 2) {
    if (def.diag) art = def.diag[frame];
    else d = (d + 1) % 8; // no diagonal art: use the next cardinal facing
  }
  let g = art;
  for (let i = 0; i < Math.floor(d / 2); i++) g = turn(g);
  return g;
}

function bake(def, pal, frame, dir) {
  const grid = gridFor(def, frame, dir);
  const c = document.createElement("canvas");
  c.width = def.w; c.height = def.h;
  const g = c.getContext("2d"), img = g.createImageData(def.w, def.h);
  grid.forEach((row, y) => row.forEach((ch, x) => {
    if (ch === ".") return;
    img.data.set(pal.colours.get(ch), (y * def.w + x) * 4);
  }));
  g.putImageData(img, 0, 0);
  return c;
}

// The baked canvas for a sprite. opts: biome, owner (a CSS colour), frame, angle (radians, 0 = east).
function get(name, opts = {}) {
  const def = defs.get(name);
  if (!def) throw new Error(`unknown sprite '${name}'`);
  const pal = Palette.variant(opts.biome || "ash", opts.owner || "#d8a93c");
  const frame = ((opts.frame || 0) % def.frames.length + def.frames.length) % def.frames.length;
  const dir = def.rotates ? dirOf(opts.angle || 0) : 0;
  const key = `${name}|${pal.key}|${frame}|${dir}`;
  let c = cache.get(key);
  if (!c) { c = bake(def, pal, frame, dir); cache.set(key, c); }
  return c;
}

function frameAt(name, time) {
  const def = defs.get(name);
  return def && def.fps && def.frames.length > 1 ? Math.floor(time * def.fps) % def.frames.length : 0;
}

// Draw a sprite centred on (cx, cy), both in buffer pixels, snapped to the pixel grid.
// opts as for get(), plus time (picks the animation frame) and alpha.
function draw(g, name, cx, cy, opts = {}) {
  const def = defs.get(name);
  if (!def) throw new Error(`unknown sprite '${name}'`);
  const frame = opts.frame !== undefined ? opts.frame : frameAt(name, opts.time || 0);
  const c = get(name, { ...opts, frame });
  const a = g.globalAlpha;
  if (opts.alpha !== undefined) g.globalAlpha = opts.alpha;
  g.drawImage(c, Math.round(cx - def.w / 2), Math.round(cy - def.h / 2));
  g.globalAlpha = a;
}

// Development aid: lay sprites out on a sheet, one row each (every facing of a rotating
// sprite, every frame of an animated one), at 1x. Scale it up with CSS or drawImage.
function preview(names, opts = {}) {
  const list = (names || [...defs.keys()]).map(n => defs.get(n)).filter(Boolean);
  const cell = Math.max(...list.map(d => Math.max(d.w, d.h))) + 2;
  const across = Math.max(...list.map(d => (d.rotates ? 8 : d.frames.length)));
  const c = document.createElement("canvas");
  c.width = cell * across + 2; c.height = cell * list.length + 2;
  const g = c.getContext("2d");
  list.forEach((d, row) => {
    const n = d.rotates ? 8 : d.frames.length;
    for (let i = 0; i < n; i++) {
      const sprite = get(d.name, { ...opts, frame: d.rotates ? 0 : i, angle: i * QUARTER });
      g.drawImage(sprite, 2 + i * cell, 2 + row * cell);
    }
  });
  return c;
}

// ---- reference sprites: the tower and enemy used to settle the art style ----
const bob = rows => ["................", ...rows.slice(0, 15)]; // the same art one pixel lower
const CULTIST = [
  "................",
  "................",
  "................",
  "......0000......",
  "....00IIII00....",
  "...0IIHHHHHH0...",
  "..0IHHHHHHHHG0..",
  "..0IHH0000HHG0..",
  "..0HH0NNNM0HG0..",
  "..0HH00NN0M0G0..",
  "..0GHH0MNM0HG0..",
  "...0GHH000HGG0..",
  "....00GHHGG00...",
  "......0000......",
  "................",
  "................",
];
define("sentry", {
  rotates: true,
  rows: [ // facing east; 5 and 6 are the player's colour
    "................",
    "....00000000....",
    "..00xxxxxxww00..",
    "..0xxwwwwwwww0..",
    ".0xww0000wwwvv0.",
    ".0xw0yyyx0wwvv0.",
    ".0w0yyxxww000000",
    ".0w0yx66wwyyyyy0",
    ".0w0xw55wwvwvwv0",
    ".0v0wwwwww000000",
    ".0vv0wwww0vvvv0.",
    ".0vvv0000vvvuu0.",
    "..0vvvvvvvvuu0..",
    "..00uvvvvuuu00..",
    "....00000000....",
    "................",
  ],
  diag: [ // facing south-east
    "................",
    "....00000000....",
    "..00xxxxxxww00..",
    "..0xxwwwwwwww0..",
    ".0xww0000wwwvv0.",
    ".0xw0yyyx0wwvv0.",
    ".0w0yyxxwwwwvv0.",
    ".0w0yx66w0wwvv0.",
    ".0w0xw55wy0wvv0.",
    ".0v0wwwwwxy0vv0.",
    ".0vv0wwwwwxy0v0.",
    ".0vvv00000wxy00.",
    "..0vvvvvvv0wxy0.",
    "..00uvvvvuu0wxy0",
    "....000000000wxy",
    "................",
  ],
});
define("cultist", { frames: [CULTIST, bob(CULTIST)], fps: 4 });

window.SM.Sprites = { define, get, draw, frameAt, preview, has: n => defs.has(n), names: () => [...defs.keys()],
  dirOf, clearCache: () => cache.clear() };
})();
