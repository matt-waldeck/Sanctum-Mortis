"use strict";
// Terrain painter (v2.0.0). Needs pixel.js, palette.js and sprites.js.
//
// SM.Terrain.render(map, opts) paints a whole battlefield into pictures that are PX pixels per
// tile and returns { base, water, deck }:
//   base   everything that never moves: ground, roads, ruins, relics, gates and the solo citadel
//   water  three frames of animated water (a shimmer), or null when the map has none
//   deck   bridges, drawn over the water, or null
// The caller draws base, then one water frame, then deck, then units and effects.
//
// Tile characters: "." ground, "#" road, "x" obstacle, "*" relic, "~" water, "=" bridge.
// Anything else is treated as ground. Everything is a pure function of the map and its seed, so
// every player sees the same scenery, and nothing here needs the server: a map built by hand
// renders just the same, which is how the water and bridge art is tested.
//
// Art comes from palette slots (ground a-e, road f-j, rock k-o, liquid p-t), so a new biome is a
// palette entry. Biomes that need different props or bridge styles add a row to OBSTACLES or
// DECKS below.
window.SM = window.SM || {};
(() => {
const { PX, pixelLine, pixelDisc, pixelPoly } = window.SM.Pixel;
const Palette = window.SM.Palette, Sprites = window.SM.Sprites;
const WATER_FRAMES = 3;

// ---------------------------------------------------------------- utilities
const canvasOf = (w, h) => { const c = document.createElement("canvas"); c.width = w; c.height = h; return c; };
function hash(x, y, s) { // deterministic value in [0, 1) for a whole-number point
  let h = Math.imul(x | 0, 374761393) ^ Math.imul(y | 0, 668265263) ^ Math.imul(s | 0, 1274126177);
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}
function noise(x, y, cell, s) { // smooth value noise: the same at every tile edge, so scenery flows across tiles
  const gx = Math.floor(x / cell), gy = Math.floor(y / cell), fx = x / cell - gx, fy = y / cell - gy;
  const sx = fx * fx * (3 - 2 * fx), sy = fy * fy * (3 - 2 * fy);
  const a = hash(gx, gy, s), b = hash(gx + 1, gy, s), c = hash(gx, gy + 1, s), d = hash(gx + 1, gy + 1, s);
  return a + (b - a) * sx + (c - a) * sy + (a - b - c + d) * sx * sy;
}
function seeded(seed) { // mulberry32
  return () => {
    seed = (seed + 0x6D2B79F5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const LITTLE = new Uint8Array(new Uint32Array([1]).buffer)[0] === 1;
const pack = ([r, g, b]) => LITTLE ? ((255 << 24) | (b << 16) | (g << 8) | r) >>> 0 : ((r << 24) | (g << 16) | (b << 8) | 255) >>> 0;

// A picture written pixel by pixel (much faster than a fillRect each).
class Raster {
  constructor(w, h) { this.w = w; this.h = h; this.img = new ImageData(w, h); this.u = new Uint32Array(this.img.data.buffer); }
  set(x, y, c) { if (x >= 0 && y >= 0 && x < this.w && y < this.h) this.u[y * this.w + x] = c; }
  canvas() { const c = canvasOf(this.w, this.h); c.getContext("2d").putImageData(this.img, 0, 0); return c; }
}

// Colours for one biome: css strings by glyph (C.a ... C[0]) and packed numbers (U.a ...).
function colours(biome, owner) {
  const pal = Palette.variant(biome, owner), C = {}, U = {};
  for (const [g, css] of pal.css) C[g] = css;
  for (const [g, rgba] of pal.colours) U[g] = pack(rgba);
  return { C, U, pal };
}

// ---------------------------------------------------------------- tile queries
const tileAt = (map, x, y) => map.tiles[y] && map.tiles[y][x];
// Off the map counts as water (no shore at the map's edge) and as road (a lane runs off the edge).
const isWater = (map, x, y) => { const c = tileAt(map, x, y); return c === undefined || c === "~" || c === "="; };
const isRoad = (map, x, y) => { const c = tileAt(map, x, y); return c === undefined || c === "#" || c === "="; };
const citadelsOf = map => map.citadels || (map.citadel ? [map.citadel] : []);

// ---------------------------------------------------------------- hand-drawn props
// Rock ramp k-o, shadow a, ink 0. Biomes that want other props list them in OBSTACLES.
const PROPS = {
  ruin_arch: [
    "................", "................", "...000..........", "..0nnm0...000...",
    ".0nnmmm0.0nmm0..", ".0nmmmmm00mmml0.", ".0nmmmmmmmmmml0.", ".0mmmllmmmmmll0.",
    ".0mmm0000lmmll0.", ".0mm0kkkk0mmll0.", ".0mm0kkkk0mmlk0.", ".0lm0kkkk0lmlk0.",
    ".0lm0kkkk0lllk0.", ".0llllllllllkk0.", "..0000000000000.", ".aaaaaaaaaaaaaa.",
  ],
  ruin_wall: [
    "................", "................", "................", "................",
    "....000.........", "...0nnm0..00....", "..0nmmmm00nm0...", "..0nmmlmmmmm0...",
    ".0nmmlmmmlmml0..", ".0nmlm0mmlmml0..", ".0nmmmmmmmmml0..", ".0lmmlmmmllml0..",
    ".0lllmlllmllk0..", ".0kkllllllkkk0..", "..0000000000000.", ".aaaaaaaaaaaaaa.",
  ],
  spire: [
    "................", "................", ".......00.......", "......0nn0......",
    "......0nm0......", ".....0nmml0.....", ".....0nmml0.....", "....0nmmmll0....",
    "....0nmmmll0....", "...0nmmlmmll0...", "...0nmmmmmlk0...", "..0nmmlmmmllk0..",
    "..0nmmmmmmllk0..", ".0nmmmmmlmlllk0.", ".0000000000000..", "aaaaaaaaaaaaaaa.",
  ],
  machine_stack: [
    "................", "................", "..00000000000...", ".0nnnnnnnnnnm0..",
    ".0nmmmmmmmmmm0..", ".0nm0u0u0u0mm0..", ".0nmvuvuvuvml0..", ".0nm0u0u0u0ml0..",
    ".0nmmmmmmmmll0..", ".0mmmDDmmmmll0..", ".0mmmDEmmmmlk0..", ".0mlmmmmmmllk0..",
    ".0lllllllllkk0..", ".0kkkkkkkkkkk0..", "..0000000000000.", ".aaaaaaaaaaaaaa.",
  ],
};
for (const [name, rows] of Object.entries(PROPS)) Sprites.define(name, { rows });

// Props drawn by code, because every one should come out a little different. (g, ox, oy) is the
// tile's top-left corner on the base picture.
function boulder(g, ox, oy, C, rnd) {
  const cx = 8 + (rnd() - 0.5) * 2, cy = 8.5 + (rnd() - 0.5) * 2, rx = 4.5 + rnd() * 2.5, ry = 3.8 + rnd() * 2.5, phase = rnd() * 6;
  const shape = (x, y, dx = 0, dy = 0) => {
    const nx = (x + 0.5 - cx - dx) / rx, ny = (y + 0.5 - cy - dy) / ry, w = 1 + 0.14 * Math.sin(Math.atan2(ny, nx) * 3 + phase);
    return nx * nx + ny * ny <= w * w ? [nx, ny] : null;
  };
  for (let y = 0; y < 16; y++) for (let x = 0; x < 16; x++) if (shape(x, y, 2, 2)) { g.fillStyle = C.a; g.fillRect(ox + x, oy + y, 1, 1); }
  for (let y = 0; y < 16; y++) for (let x = 0; x < 16; x++) {
    const s = shape(x, y);
    if (!s) continue;
    const edge = !shape(x - 1, y) || !shape(x + 1, y) || !shape(x, y - 1) || !shape(x, y + 1);
    const nz = Math.sqrt(Math.max(0, 1 - s[0] * s[0] - s[1] * s[1])), light = -0.55 * s[0] - 0.6 * s[1] + 0.58 * nz;
    const level = Math.max(0, Math.min(4, Math.round((light + 0.35) / 1.1 * 4 + (hash(x, y, 3) - 0.5) * 0.8)));
    g.fillStyle = edge ? C[0] : C["klmno"[level]];
    g.fillRect(ox + x, oy + y, 1, 1);
  }
}
function dune(g, ox, oy, C, rnd) {
  const rx = 7 + rnd() * 0.8, ry = 4.4, base = 12, crest = 6 + (rnd() * 3 | 0);
  for (let y = 0; y < 16; y++) for (let x = 0; x < 16; x++) {
    const nx = (x + 0.5 - 8) / rx, h = base - Math.max(0, Math.sqrt(Math.max(0, 1 - nx * nx))) * 7.5;
    if (y < h || y > base) continue;
    const lit = x < crest, rim = y - h < 1;
    g.fillStyle = rim ? C.e : lit ? (((x + y) & 1) ? C.e : C.d) : (((x + y) & 1) ? C.b : C.a);
    g.fillRect(ox + x, oy + y, 1, 1);
  }
  g.fillStyle = C.a; for (let x = 2; x < 15; x++) if (x % 3) g.fillRect(ox + x, oy + base + 1, 1, 1);
  g.fillStyle = C.d; for (const [x, y] of [[4, 11], [5, 11], [9, 10], [10, 10], [11, 11]]) g.fillRect(ox + x, oy + y, 1, 1);
}
function pipes(g, ox, oy, C, rnd) {
  for (const x0 of [1, 6, 11]) {
    const h = 5 + (rnd() * 6 | 0), top = 14 - h;
    for (let y = top; y < 14; y++) {
      g.fillStyle = C[0]; g.fillRect(ox + x0 - 1, oy + y, 1, 1); g.fillRect(ox + x0 + 4, oy + y, 1, 1);
      for (let i = 0; i < 4; i++) { g.fillStyle = C["yxwv"[i]]; g.fillRect(ox + x0 + i, oy + y, 1, 1); }
      if ((14 - y) % 5 === 0) { g.fillStyle = C.D; g.fillRect(ox + x0, oy + y, 3, 1); g.fillStyle = C.B; g.fillRect(ox + x0 + 3, oy + y, 1, 1); }
    }
    g.fillStyle = C[0]; g.fillRect(ox + x0 - 1, oy + top - 1, 6, 1);
    g.fillStyle = C.y; g.fillRect(ox + x0, oy + top, 2, 1);
  }
  g.fillStyle = C[0]; g.fillRect(ox, oy + 14, 16, 1);
  g.fillStyle = C.a; for (let x = 0; x < 16; x++) if (x & 1) g.fillRect(ox + x, oy + 15, 1, 1);
}
const PAINTED = { boulder, dune, pipes };

// What a biome puts on its obstacle ("x") tiles: [name, weight]. A name is a hand-drawn sprite
// above or a painter just above this table. The default also serves ash, ice, rust and blight.
const OBSTACLES = {
  default: [["ruin_arch", 0.2], ["ruin_wall", 0.25], ["boulder", 0.55]],
  desert: [["dune", 0.5], ["spire", 0.3], ["boulder", 0.2]],
  factory: [["machine_stack", 0.5], ["pipes", 0.5]],
};
function pickObstacle(biome, r) {
  let list = OBSTACLES[biome] || OBSTACLES.default, acc = 0;
  for (const [name, w] of list) if (r < (acc += w)) return name;
  return list[list.length - 1][0];
}

function relic(g, ox, oy, C) { // a marked tile that boosts a tower's range
  g.fillStyle = C.b;
  for (let y = 3; y < 13; y++) for (let x = 3; x < 13; x++) if ((x + y) & 1) g.fillRect(ox + x, oy + y, 1, 1);
  for (let i = 2; i < 14; i++) {
    g.fillStyle = C.E; g.fillRect(ox + i, oy + 2, 1, 1); g.fillRect(ox + 2, oy + i, 1, 1);
    g.fillStyle = C.B; g.fillRect(ox + i, oy + 13, 1, 1); g.fillRect(ox + 13, oy + i, 1, 1);
  }
  g.fillStyle = C.D; g.fillRect(ox + 2, oy + 2, 1, 1); g.fillRect(ox + 13, oy + 13, 1, 1);
  pixelDisc(g, ox + 8, oy + 8, 4, C.D, true);
  g.fillStyle = C.D;
  for (let i = 3; i < 13; i++) if (i < 5 || i > 10) { g.fillRect(ox + 8, oy + i, 1, 1); g.fillRect(ox + i, oy + 8, 1, 1); }
  g.fillStyle = C.E; g.fillRect(ox + 8, oy + 8, 1, 1);
}

// ---------------------------------------------------------------- ground, roads
function paintGround(R, map, U, seed) {
  const W = map.w * PX, H = map.h * PX;
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const r = hash(x, y, seed), patch = noise(x, y, 7, seed + 1), dither = (x + y) & 1;
    let c = U.c;
    if (patch > 0.64 && !dither) c = U.b;          // darker mottling, dithered so it stays pixel-art
    else if (patch < 0.26 && !dither) c = U.d;
    if (r < 0.07) c = U.d; else if (r < 0.11) c = U.b; else if (r > 0.992) c = U.e;
    R.u[y * W + x] = c;
  }
  const rnd = seeded(seed ^ 0x51ed);
  for (let i = 0; i < 14; i++) { // craters: a dithered dark floor with a lighter rim
    const cx = rnd() * W, cy = rnd() * H, r = 6 + rnd() * 16;
    for (let y = Math.floor(cy - r - 1); y <= cy + r + 1; y++) for (let x = Math.floor(cx - r - 1); x <= cx + r + 1; x++) {
      const d = Math.hypot(x - cx, (y - cy) * 1.15);
      if (d < r - 1) { if (!((x + y) & 1)) R.set(x, y, U.b); } else if (d <= r && hash(x, y, seed + 9) < 0.7) R.set(x, y, U.d);
    }
  }
  for (let ty = 0; ty < map.h; ty++) for (let tx = 0; tx < map.w; tx++) { // a dot at each buildable tile's corner
    const c = map.tiles[ty][tx];
    if (c === "." || c === "*") R.set(tx * PX, ty * PX, U.a);
  }
}
function paintClaims(R, map, owners, seatColour) { // each player's ground, tinted in their colour (one pixel in six)
  const tint = new Map();
  map.claims.forEach((row, ty) => [...row].forEach((c, tx) => {
    if (c === ".") return;
    if (!tint.has(c)) tint.set(c, pack(hexRgb(seatColour(+c))));
    for (let y = 0; y < PX; y += 2) for (let x = 0; x < PX; x += 3) R.set(tx * PX + x + (y & 2 ? 1 : 0), ty * PX + y, tint.get(c));
  }));
}
function hexRgb(h) { return [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)); }

function paintRoads(R, map, U, seed) {
  for (let ty = 0; ty < map.h; ty++) for (let tx = 0; tx < map.w; tx++) {
    if (map.tiles[ty][tx] !== "#") continue;
    const n = !isRoad(map, tx, ty - 1), e = !isRoad(map, tx + 1, ty), s = !isRoad(map, tx, ty + 1), w = !isRoad(map, tx - 1, ty);
    const notch = { nw: !n && !w && !isRoad(map, tx - 1, ty - 1), ne: !n && !e && !isRoad(map, tx + 1, ty - 1),
                    sw: !s && !w && !isRoad(map, tx - 1, ty + 1), se: !s && !e && !isRoad(map, tx + 1, ty + 1) };
    for (let y = 0; y < PX; y++) for (let x = 0; x < PX; x++) {
      const fx = PX - 1 - x, fy = PX - 1 - y;
      if ((n && w && x + y < 3) || (n && e && fx + y < 3) || (s && w && x + fy < 3) || (s && e && fx + fy < 3)) continue; // rounded outer corners
      let d = Math.min(n ? y : 99, s ? fy : 99, w ? x : 99, e ? fx : 99);
      if (notch.nw && x <= 2 && y <= 2) d = Math.min(d, Math.max(x, y));
      if (notch.ne && fx <= 2 && y <= 2) d = Math.min(d, Math.max(fx, y));
      if (notch.sw && x <= 2 && fy <= 2) d = Math.min(d, Math.max(x, fy));
      if (notch.se && fx <= 2 && fy <= 2) d = Math.min(d, Math.max(fx, fy));
      const wx = tx * PX + x, wy = ty * PX + y;
      let c;
      if (d === 0) c = U.f; else if (d === 1) c = U.g;
      else {
        const r = hash(wx, wy, seed + 7);
        c = r < 0.08 ? U.i : r < 0.14 ? U.g : r > 0.985 ? U.j : U.h;
        if ((n && y === 2) || (w && x === 2)) c = U.i;       // a lit lip on the top and left edges
        else if ((s && y === PX - 3) || (e && x === PX - 3)) c = U.g; // a shaded lip on the bottom and right
      }
      R.set(wx, wy, c);
    }
  }
}

// ---------------------------------------------------------------- water and bridges
const SHORE_ROWS = [-1, 0, 1];
function paintWater(map, U, seed) {
  let any = false;
  const frames = Array.from({ length: WATER_FRAMES }, () => new Raster(map.w * PX, map.h * PX));
  for (let ty = 0; ty < map.h; ty++) for (let tx = 0; tx < map.w; tx++) {
    const c = map.tiles[ty][tx];
    if (c !== "~" && c !== "=") continue;
    any = true;
    const land = [];
    for (const dy of SHORE_ROWS) for (const dx of SHORE_ROWS) if ((dx || dy) && !isWater(map, tx + dx, ty + dy)) land.push([dx, dy]);
    for (let y = 0; y < PX; y++) for (let x = 0; x < PX; x++) {
      const wx = tx * PX + x, wy = ty * PX + y;
      let d = 99;
      for (const [dx, dy] of land) d = Math.min(d, Math.hypot(dx < 0 ? x + 1 : dx > 0 ? PX - x : 0, dy < 0 ? y + 1 : dy > 0 ? PX - y : 0));
      const edge = 2 + 2.4 * noise(wx, wy, 6, seed + 3); // the shoreline wobbles, and does so across tile borders
      for (let f = 0; f < WATER_FRAMES; f++) {
        let col;
        if (d <= edge - 1.1) col = hash(wx, wy, seed + 5) < 0.35 ? U.c : U.b;         // wet bank
        else if (d <= edge) col = hash(wx, wy, seed + 15 + f) < 0.3 ? U.t : U.s;      // foam
        else if (d <= edge + 2.5) col = (wx + wy + f) % 3 === 0 ? U.s : U.r;          // shallows
        else {
          col = ((wx >> 1) + (wy >> 1)) & 1 ? U.r : U.q;                               // deep water
          if (hash(Math.floor((wx + f) / 3), wy, seed + 9) < 0.06) col = U.s;          // ripples
          else if (hash(wx, wy, seed + 11 + f) < 0.01) col = U.t;                      // glints
        }
        frames[f].u[wy * frames[f].w + wx] = col;
      }
    }
  }
  return any ? frames.map(r => r.canvas()) : null;
}

// Bridge decks by biome: "planks" is wood in the road colours, "plating" is riveted metal with hazard stripes.
const DECKS = { default: "planks", factory: "plating" };
function paintDeck(map, U, biome, seed) {
  let any = false;
  const R = new Raster(map.w * PX, map.h * PX), style = DECKS[biome] || DECKS.default;
  for (let ty = 0; ty < map.h; ty++) for (let tx = 0; tx < map.w; tx++) {
    if (map.tiles[ty][tx] !== "=") continue;
    any = true;
    const horizontal = isRoad(map, tx - 1, ty) || isRoad(map, tx + 1, ty);
    // Draw as if the bridge runs left to right; a vertical bridge swaps the two axes.
    const put = (lx, ly, c) => horizontal ? R.set(tx * PX + lx, ty * PX + ly, c) : R.set(tx * PX + ly, ty * PX + lx, c);
    for (let lx = 0; lx < PX; lx++) {
      const wx = (horizontal ? tx : ty) * PX + lx;
      for (let ly = 2; ly <= 13; ly++) {
        let c;
        if (style === "plating") {
          const seam = lx % 8 === 7, rivet = (lx % 8 === 0 || lx % 8 === 6) && (ly === 4 || ly === 11);
          c = ly <= 3 ? ((lx >> 2) & 1 ? U.C : U[0]) : ly >= 12 ? ((lx >> 2) & 1 ? U[0] : U.C)  // hazard-striped rails
            : seam ? U.u : rivet ? U.y : hash(wx, ly, seed + 13) < 0.1 ? U.x : U.w;
        } else {
          const gap = lx % 5 === 4, g = hash(wx, ly, seed + 13);
          c = ly === 2 ? U.n : ly === 3 ? U.l : ly === 12 ? U.l : ly === 13 ? U.k           // rails
            : gap ? U.f : g < 0.15 ? U.g : g > 0.9 ? U.i : U.h;
          if ((ly <= 3 || ly >= 12) && lx % 8 < 2) c = ly <= 3 ? U.o : U.m;                  // posts
        }
        put(lx, ly, c);
      }
      put(lx, 14, U.p); if (lx & 1) put(lx, 15, U.p);                                          // its shadow on the water
    }
  }
  return any ? R.canvas() : null;
}

// ---------------------------------------------------------------- gates and citadels
const baked = new Map();
function bake(key, w, h, paint) {
  let c = baked.get(key);
  if (!c) { c = canvasOf(w, h); paint(c.getContext("2d")); baked.set(key, c); }
  return c;
}
const GATE = 34;
function gateCanvas(biome) {
  return bake(`gate|${biome}`, GATE, GATE, g => {
    const { C } = colours(biome), c = GATE / 2;
    pixelDisc(g, c, c, 11, C.F);
    pixelDisc(g, c, c, 11, C.H, true); pixelDisc(g, c, c, 10, C.H, true);
    for (let i = 0; i < 8; i++) { // eight spikes round the ring
      const a = i * Math.PI / 4, at = (r, da) => [c + Math.cos(a + da) * r, c + Math.sin(a + da) * r];
      pixelPoly(g, [at(10, -0.3), at(15.5, 0), at(10, 0.3)], C.G);
      const [tx, ty] = at(14, 0); g.fillStyle = C.H; g.fillRect(Math.round(tx), Math.round(ty), 1, 1);
    }
    pixelDisc(g, c, c, 5, C.I); pixelDisc(g, c, c, 3, C.J);
    g.fillStyle = C[9]; g.fillRect(c - 2, c - 2, 2, 1);
  });
}
const CIT = 46, CIT_C = 22;
function citadelCanvas(biome, owner) {
  return bake(`citadel|${biome}|${owner}`, CIT, CIT, g => {
    const { C } = colours(biome, owner), c = CIT_C;
    g.fillStyle = C[0]; // shadow, dithered
    for (let y = 4; y < CIT; y++) for (let x = 4; x < CIT; x++) if (!((x + y) & 1)) g.fillRect(x, y, 1, 1);
    g.fillStyle = C.v; g.fillRect(1, 1, 42, 42);                    // flagstone floor
    for (let y = 1; y < 43; y++) for (let x = 1; x < 43; x++) {
      if ((x - 1) % 7 === 0 || (y - 1) % 7 === 0) { g.fillStyle = C.u; g.fillRect(x, y, 1, 1); }
      else if (hash(x, y, 77) < 0.1) { g.fillStyle = C.w; g.fillRect(x, y, 1, 1); }
    }
    for (let i = 0; i < 42; i++) { // border: ink, then two pixels of the owner's colour, lit top-left and shaded bottom-right
      for (const [x, y, k] of [[1 + i, 1, 0], [1 + i, 42, 0], [1, 1 + i, 0], [42, 1 + i, 0],
                               [1 + i, 2, 1], [1 + i, 41, 2], [2, 1 + i, 1], [41, 1 + i, 2]]) {
        g.fillStyle = k === 0 ? C[0] : k === 1 ? C[7] : C[6]; g.fillRect(x, y, 1, 1);
      }
      g.fillStyle = C[5]; g.fillRect(1 + i, 40, 1, 1); g.fillRect(40, 1 + i, 1, 1);
    }
    for (const sx of [-1, 1]) for (const sy of [-1, 1]) { // corner turrets with red caps
      const x = c + sx * 17, y = c + sy * 17;
      pixelDisc(g, x, y, 6, C.w); pixelDisc(g, x, y, 6, C[0], true);
      g.fillStyle = C.x; g.fillRect(x - 3, y - 3, 2, 2);
      pixelPoly(g, [[x - 3, y + 2], [x, y - 8], [x + 3, y + 2]], C.H);
      pixelLine(g, x - 3, y + 2, x, y - 8, C[0]); pixelLine(g, x + 3, y + 2, x, y - 8, C[0]); pixelLine(g, x - 3, y + 2, x + 3, y + 2, C[0]);
      g.fillStyle = C.I; g.fillRect(x - 1, y - 4, 1, 4);
    }
    const keep = [[c - 11, c + 14], [c - 11, c - 5], [c, c - 19], [c + 11, c - 5], [c + 11, c + 14]];
    pixelPoly(g, keep, C.v);
    pixelPoly(g, [[c - 11, c + 14], [c - 11, c - 5], [c, c - 19], [c, c + 14]], C.w);   // the lit half
    keep.forEach((p, i) => { const q = keep[(i + 1) % keep.length]; pixelLine(g, p[0], p[1], q[0], q[1], C[0]); });
    pixelLine(g, c - 10, c - 5, c, c - 18, C[7]); pixelLine(g, c + 10, c - 5, c, c - 18, C[6]);
    pixelDisc(g, c, c - 2, 5, C.D); pixelDisc(g, c, c - 2, 5, C[0], true); // sun emblem
    for (let i = 0; i < 4; i++) {
      const a = i * Math.PI / 4;
      pixelLine(g, c - Math.cos(a) * 5, c - 2 - Math.sin(a) * 5, c + Math.cos(a) * 5, c - 2 + Math.sin(a) * 5, C[0]);
    }
    g.fillStyle = C.E; g.fillRect(c - 2, c - 4, 2, 1);
    g.fillStyle = C[0]; g.fillRect(c - 4, c + 9, 9, 6); pixelDisc(g, c, c + 9, 4, C[0]); // arched door
  });
}

// ---------------------------------------------------------------- public
// Where a gate goes: its tile's centre, kept a little inside the map like the old art.
function gatePixel(map, x, y) {
  const cx = Math.min(map.w - 0.7, Math.max(0.7, x + 0.5)), cy = Math.min(map.h - 0.7, Math.max(0.7, y + 0.5));
  return [Math.round(cx * PX), Math.round(cy * PX)];
}
function drawGate(g, map, x, y, biome) {
  const [px, py] = gatePixel(map, x, y);
  g.drawImage(gateCanvas(biome), px - GATE / 2, py - GATE / 2);
}
// The picture for a citadel design: "classic" (or nothing) is the original above, a whole number is the citadel generated from that
// seed by citadels.js. Both are CIT pixels square with the same middle, so either goes anywhere the other does.
function citadelPicture(biome, owner, design) {
  return Number.isFinite(design) ? window.SM.Citadels.canvas(biome, owner, design) : citadelCanvas(biome, owner);
}
// Draw a citadel for the tile (tx, ty); g may have any transform (it is reset and restored).
function drawCitadel(g, tx, ty, owner, biome, design = "classic") {
  g.save(); g.setTransform(1, 0, 0, 1, 0, 0);
  g.drawImage(citadelPicture(biome, owner, design), Math.round((tx + 0.5) * PX) - CIT_C, Math.round((ty + 0.5) * PX) - CIT_C);
  g.restore();
}

function render(map, opts = {}) {
  const biome = map.biome, seed = map.seed | 0, { U, C } = colours(biome);
  const R = new Raster(map.w * PX, map.h * PX);
  paintGround(R, map, U, seed);
  if (map.claims && opts.seatColour) paintClaims(R, map, null, opts.seatColour);
  paintRoads(R, map, U, seed);
  const base = R.canvas(), g = base.getContext("2d"), rnd = seeded(seed);
  const cits = citadelsOf(map);
  for (let ty = 0; ty < map.h; ty++) for (let tx = 0; tx < map.w; tx++) {
    const c = map.tiles[ty][tx];
    if (c === "x" && !cits.some(([cx, cy]) => Math.max(Math.abs(tx - cx), Math.abs(ty - cy)) <= 1)) {
      const name = pickObstacle(biome, rnd());
      if (PAINTED[name]) PAINTED[name](g, tx * PX, ty * PX, C, rnd);
      else g.drawImage(Sprites.get(name, { biome }), tx * PX, ty * PX);
    } else if (c === "*") relic(g, tx * PX, ty * PX, C);
  }
  if (map.citadels) for (const [x, y] of map.gates || []) drawGate(g, map, x, y, biome);
  else {
    for (const path of map.paths || []) drawGate(g, map, path[0][0], path[0][1], biome);
    if (map.citadel) drawCitadel(g, map.citadel[0], map.citadel[1], opts.citadelColour || "#c29b52", biome, (map.designs || [])[0]);
  }
  return { base, water: paintWater(map, U, seed), deck: paintDeck(map, U, biome, seed) };
}

window.SM.Terrain = { render, drawGate, drawCitadel, citadelPicture, OBSTACLES, DECKS, WATER_FRAMES };
})();
