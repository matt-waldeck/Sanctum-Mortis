"use strict";
// Tower art (v2.0.0). Needs pixel.js, palette.js and sprites.js.
//
// Every tower is one 16 x 16 picture: an octagonal plate with a rim in the owner's colour, the
// tower's own head on top, and one stud per upgrade rank along the bottom edge. Heads that aim
// (sentry, pyre, mortar, lance) are drawn in code for each of the 8 facings so barrels stay
// clean pixel lines at every angle; heads that animate (flame, pulse, spinning arms, coins) have
// a few frames. Each picture is baked once and cached by kind, owner colour, facing, frame and
// ranks, so drawing a tower in the frame loop is a single drawImage.
//
//   SM.Towers.draw(g, kind, x, y, ranks, angle, owner, time, broken, biome, tracks)   tracks: which of [speed, power, range] the tower has
// x and y are the tile's centre in tile units and g has the usual world transform; ranks is
// [speed, power, range]; angle is where it aims, in radians.
window.SM = window.SM || {};
(() => {
const { pixelLine, pixelPoly, blob, localFrame } = window.SM.Pixel;
const Palette = window.SM.Palette, Sprites = window.SM.Sprites;
const QUARTER = Math.PI / 4;

// How each kind animates: frames and speed in frames per second.
const ANIM = { pyre: [3, 7], obelisk: [4, 1.6], storm: [8, 3], tithe: [4, 1] };
const AIMS = new Set(["sentry", "pyre", "mortar", "lance"]);

// ---- small drawing kit; everything works on whole pixels of a 16 x 16 canvas ----
const disc = blob;
function dot(g, x, y, colour, w = 1, h = 1) { g.fillStyle = colour; g.fillRect(x, y, w, h); }
const frameOf = angle => localFrame(angle, 8, 8);

function plate(g, C) {
  const oct = [[4, 1], [12, 1], [15, 4], [15, 12], [12, 15], [4, 15], [1, 12], [1, 4]];
  pixelPoly(g, oct, C.u);
  pixelPoly(g, [[5, 3], [11, 3], [13, 5], [13, 11], [11, 13], [5, 13], [3, 11], [3, 5]], C.v); // a slightly lighter inner plate
  oct.forEach((p, i) => {
    const q = oct[(i + 1) % 8], lit = i === 0 || i === 6 || i === 7;
    pixelLine(g, p[0], p[1], q[0], q[1], lit ? C[7] : C[6]);
  });
  dot(g, 4, 14, C[5], 8); dot(g, 14, 4, C[5], 1, 8);                                        // shaded bottom and right edges
}

// ---- the seven heads ----
const HEADS = {
  sentry(g, C, o) {
    const f = frameOf(o.angle), three = o.barrels === 3;
    disc(g, 8, 8, 3.2, C[0]); disc(g, 8, 8, 2.6, C.w);
    for (const [v, w] of three ? [[-2.5, 1], [0, 2], [2.5, 1]] : [[-1.5, 1], [1.5, 1]]) {
      f.bar(g, 1, 7.5, v, w, C.y); f.bar(g, 6.5, 7.5, v, w, C.x);
    }
    disc(g, 8, 8, 2, C.x); dot(g, 7, 7, C[6], 2, 2);
  },
  pyre(g, C, o) {
    const f = frameOf(o.angle);
    disc(g, 8, 8, 4.2, C[0]); disc(g, 8, 8, 3.6, C.B); disc(g, 8, 8, 3.6, C.D, true);
    const r = [2.6, 3.1, 2.3][o.frame];
    disc(g, 8, 8, r, C[2]); disc(g, 8, 8, r - 1, C[3]); disc(g, 8, 8, 1.2, C[4]);
    f.bar(g, 3, 7.5, 0, 2, C.D); f.bar(g, 6.5, 7.5, 0, 2, C.E);
  },
  mortar(g, C, o) {
    const f = frameOf(o.angle);
    disc(g, 8, 8, 4.6, C[0]); disc(g, 8, 8, 4, C.U); disc(g, 8, 8, 2.4, C.T);
    f.bar(g, -1, 5.5, 0, 4, C.w); f.bar(g, -1, 5.5, -1.5, 1, C.x); f.bar(g, -1, 5.5, 1.5, 1, C.v);
    const [mx, my] = f.P(6, 0);
    disc(g, mx, my, 2.3, C.y); disc(g, mx, my, 1.7, C[0]);
  },
  lance(g, C, o) {
    const f = frameOf(o.angle);
    f.poly(g, [[-4.6, -3.6], [2, -2.6], [2, 2.6], [-4.6, 3.6]], C[0]);
    f.poly(g, [[-4, -3], [1.6, -2.2], [1.6, 2.2], [-4, 3]], C.C);
    f.bar(g, -4, 1.6, -2.5, 1, C.D);
    f.bar(g, 0, 8, 0, 2, C.E);
    for (const u of [3, 5]) f.bar(g, u, u + 1, 0, 5, C.C);
    const [gx, gy] = f.P(-1.5, 0);
    disc(g, gx, gy, 1.6, C[9]);
  },
  obelisk(g, C, o) {
    disc(g, 8, 8, [5, 6, 7, 6][o.frame], C.Q, true);
    const d = [[8, 1.5], [11.5, 8], [8, 14.5], [4.5, 8]];
    pixelPoly(g, d, C.P);
    pixelPoly(g, [[8, 1.5], [11.5, 8], [8, 14.5]], C.Q);                                       // the lit-from-the-left half is the darker one
    d.forEach((p, i) => { const q = d[(i + 1) % 4]; pixelLine(g, p[0], p[1], q[0], q[1], i === 3 || i === 0 ? C.S : C.R); });
    dot(g, 7, 7, C.S, 2, 2);
  },
  storm(g, C, o) {
    disc(g, 8, 8, 4.6, C.C, true); disc(g, 8, 8, 3.6, C.X);
    const turn = o.frame * (Math.PI * 2 / 3) / 8;
    for (let i = 0; i < 3; i++) {
      const a = i * Math.PI * 2 / 3 + turn, tx = 8 + Math.cos(a) * 5.4, ty = 8 + Math.sin(a) * 5.4;
      pixelLine(g, 8, 8, tx, ty, C.Z);
      disc(g, tx, ty, 1.1, C.z);
    }
    disc(g, 8, 8, 2, C.z); dot(g, 7, 7, C[9]);
  },
  tithe(g, C, o) {
    pixelPoly(g, [[3, 14], [4, 10.5], [12, 10.5], [13, 14]], C.A);
    dot(g, 4, 11, C.B, 8); dot(g, 3, 13, C.B, 10);
    disc(g, 8, 7.5, 3.8, C[0]); disc(g, 8, 7.5, 3.2, C.C);
    disc(g, 8, 7.5, [2, 2.4, 2.8, 2.4][o.frame], C.D); dot(g, 7, 6, C.E, 2, 1);
    const rise = [0, 1, 2, 1][o.frame];
    dot(g, 5, 3 - rise, C.E); dot(g, 10, 4 - rise, C.E);
  },
};

// Upgrade gauge: a dark strip along the bottom of the plate with one row of separate bars per track, one bar per rank. The colours are
// fixed, not taken from the owner or the biome, and no player colour is close to them, so the bars read the same on every tower. The
// UI draws its rank pips from the same colours, so a track looks the same on the tower and in the upgrade panel.
const GAUGE_EMPTY = "#3b3944";
const GAUGE = { power: "#ff3355", speed: "#5fe0f0", range: "#a8e060" };
// A rank of -1 means the tower has no such track, so that row is left out; the rows that remain sit together at the bottom of the strip.
function studs(g, C, ranks) {
  const [speed = 0, power = 0, range = 0] = ranks;
  if (!(speed > 0 || power > 0 || range > 0)) return;
  const rows = [[power, GAUGE.power], [speed, GAUGE.speed], [range, GAUGE.range]].filter(r => r[0] >= 0);
  const top = 15 - 2 * (rows.length - 1);
  if (top < 15) dot(g, 3, top, C[0], 10, 15 - top);                         // the dark strip behind the bars
  dot(g, 4, 15, C[0], 8);
  rows.forEach(([n, colour], k) => { for (let i = 0; i < 3; i++) dot(g, 4 + i * 3, top + 2 * k, i < n ? colour : GAUGE_EMPTY, 2); });   // unbought ranks show dim
}

const cache = new Map();
function bake(kind, owner, dir, barrels, frame, ranks, biome) {
  const key = `${kind}|${owner}|${dir}|${barrels}|${frame}|${ranks.join(",")}|${biome}`;
  let c = cache.get(key);
  if (c) return c;
  c = document.createElement("canvas"); c.width = c.height = 16;
  const g = c.getContext("2d"), pal = Palette.variant(biome, owner), C = {};
  for (const [glyph, css] of pal.css) C[glyph] = css;
  plate(g, C);
  (HEADS[kind] || HEADS.sentry)(g, C, { angle: dir * QUARTER, barrels, frame });
  studs(g, C, ranks);
  cache.set(key, c);
  return c;
}

// The baked picture for a tower. o: ranks, angle, owner, time, phase (a per-tower number so
// neighbouring towers do not animate in step), biome.
function canvas(kind, o = {}) {
  const ranks = o.ranks || [0, 0, 0], [frames, fps] = ANIM[kind] || [1, 0], has = o.tracks || [true, true, true];
  const frame = frames > 1 ? (Math.floor((o.time || 0) * fps) + (o.phase || 0)) % frames : 0;
  const dir = AIMS.has(kind) ? Sprites.dirOf(o.angle || 0) : 0;
  const barrels = kind === "sentry" && ranks[0] + ranks[1] >= 3 ? 3 : 2;
  return bake(kind, Palette.normalise(o.owner), dir, barrels, frame, [0, 1, 2].map(i => has[i] ? ranks[i] || 0 : -1), o.biome || "ash");
}

// Draw a tower centred on tile coordinates (x, y). A broken tower is dimmed, crossed out in red
// and smoking.
function draw(g, kind, x, y, ranks, angle, owner, time, broken = false, biome = "ash", tracks = null) {
  const c = canvas(kind, { ranks, angle, owner, time, phase: Math.floor(x * 3 + y * 5), biome, tracks });
  g.imageSmoothingEnabled = false;
  if (!broken) { g.drawImage(c, x - 0.5, y - 0.5, 1, 1); return; }
  const a = g.globalAlpha;
  g.globalAlpha = a * 0.45; g.drawImage(c, x - 0.5, y - 0.5, 1, 1); g.globalAlpha = a;
  const pal = Palette.variant(biome, owner), red = pal.css.get("I"), px = 1 / 16, ox = x - 0.5, oy = y - 0.5;
  g.fillStyle = red;
  for (let i = 3; i <= 12; i++) for (const [sx, sy] of [[i, i], [i, 15 - i]]) g.fillRect(ox + sx * px, oy + sy * px, 2 * px, px);
  for (let i = 0; i < 3; i++) { // smoke puffs rise and fade
    const k = (time * 0.6 + i / 3) % 1, r = (1 + k * 1.5) * px, sx = x + Math.sin(time * 2 + i * 2) * 0.1, sy = y - 0.2 - k * 0.7;
    g.globalAlpha = a * 0.6 * (1 - k); g.fillStyle = pal.css.get("w");
    g.fillRect(Math.round((sx - r) * 16) / 16, Math.round((sy - r) * 16) / 16, Math.max(px, Math.round(2 * r * 16) / 16), Math.max(px, Math.round(2 * r * 16) / 16));
  }
  g.globalAlpha = a;
}

window.SM.Towers = { draw, canvas, kinds: Object.keys(HEADS), gauge: GAUGE, clearCache: () => cache.clear() };
})();
