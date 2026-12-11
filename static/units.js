"use strict";
// Enemy and troop art (v2.0.0). Needs pixel.js and palette.js.
//
// Each unit is a small picture drawn in code, facing the way it walks (8 facings) with four walk
// frames. Most are 16 x 16 pixels, one tile; the boss and the walker are 32 x 32. Troops carry
// their owner's colour in the owner glyphs, enemies do not. Pictures are baked once per kind,
// owner colour, facing and frame, and drawn with a single drawImage at a whole pixel position.
//
//   SM.Units.draw(g, kind, x, y, angle, time, id, owner)   x, y: the unit's centre in tile units
//   SM.Units.bar(g, x, y, hp, big)                         a health bar over it, hp from 0 to 1
//   SM.Units.status(g, x, y, flags, time, id)              marks for slowed (1) and burning (2)
window.SM = window.SM || {};
(() => {
const { PX, blob, localFrame, pixelLine } = window.SM.Pixel;
const Palette = window.SM.Palette;
const QUARTER = Math.PI / 4;
const WALK = [0, 1, 0, -1];       // how far a limb swings on each of the four walk frames
const WALK_FPS = 6;
const BIG = new Set(["boss", "walker"]);
const sizeOf = kind => (BIG.has(kind) ? 32 : 16);

// Each painter gets the canvas context, the colours by glyph, a local frame (see pixel.js) and
// the walk swing w. Shadows are drawn before the body, unrotated, by shadow() below.
const PAINT = {
  // ---------------------------------------------------------------- enemies
  cultist(g, C, f, w) {
    f.poly(g, [[4.2, 0], [-2.2, -3.9 - w], [-4.4, 0], [-2.2, 3.9 - w]], C[0]);
    f.poly(g, [[3.4, 0], [-1.8, -3.1 - w], [-3.6, 0], [-1.8, 3.1 - w]], C.H);
    f.poly(g, [[3.4, 0], [-1.8, -3.1 - w], [-3.6, 0], [-0.5, 0]], C.I);
    f.bar(g, 1, 5.2, 3.3, 1, C.x); f.bar(g, 4.2, 5.2, 3.3, 1, C.y);
    f.blob(g, 0.8, 0, 2.1, C[0]); f.blob(g, 0.8, 0, 1.6, C.N);
  },
  skitter(g, C, f, w) {
    for (const s of [-1, 1]) for (let i = -1; i <= 1; i++) {
      const sw = w * i * s;
      f.line(g, i * 1.2, s * 1.2, i * 2.4 + sw, s * 4.6, C.Z);
      f.line(g, i * 2.4 + sw, s * 4.6, i * 2.4 + sw + 0.8, s * 5.4, C.Y);
    }
    f.blob(g, -0.6, 0, 2.7, C[0]); f.blob(g, -0.6, 0, 2.2, C.Y);
    f.blob(g, 1.6, 0, 2.2, C[0]); f.blob(g, 1.6, 0, 1.7, C.Z);
    f.blob(g, 2.8, 0, 0.9, C.z);
  },
  brute(g, C, f, w) {
    f.blob(g, -0.4, 0, 5, C[0]); f.blob(g, -0.4, 0, 4.4, C.H); f.blob(g, -1.2, -1, 2.4, C.I);
    f.line(g, -3, -2.5, 0, 2.2, C.G);
    for (const s of [-1, 1]) { f.blob(g, 3 + w * 0.7 * s, s * 4.6, 2.4, C[0]); f.blob(g, 3 + w * 0.7 * s, s * 4.6, 1.9, C.J); }
    f.blob(g, 3, 0, 2.4, C[0]); f.blob(g, 3, 0, 1.9, C.N);
  },
  husk(g, C, f, w) {
    for (const s of [-1, 1]) {
      f.bar(g, -6, 6, s * 5, 3, C[0]); f.bar(g, -5.6, 5.6, s * 5, 2, C.u);
      for (let u = -5; u <= 5; u += 2) f.bar(g, u + (w > 0 ? 1 : 0), u + 1 + (w > 0 ? 1 : 0), s * 5, 2, C.v);
    }
    f.poly(g, [[5.6, -2.8], [5.6, 2.8], [2.2, 4.2], [-5.6, 4], [-5.6, -4], [2.2, -4.2]], C[0]);
    f.poly(g, [[5, -2.2], [5, 2.2], [1.9, 3.5], [-5, 3.4], [-5, -3.4], [1.9, -3.5]], C.w);
    f.poly(g, [[5, -2.2], [1.9, -3.5], [-5, -3.4], [-5, -1.5], [5, -1.5]], C.x);
    f.blob(g, -0.6, 0, 2.8, C[0]); f.blob(g, -0.6, 0, 2.2, C.v);
    f.bar(g, 0.6, 7.8, 0, 2, C[0]); f.bar(g, 1, 7.4, 0, 1, C.u);
    f.blob(g, 7, 0, 1, C.J);
  },
  choir(g, C, f, w) {
    f.blob(g, 0, 0, 6.2 + w * 0.4, C.U, true);
    f.poly(g, [[3.6, -2], [3.6, 2], [-4.8, 4.6], [-4.8, -4.6]], C[0]);
    f.poly(g, [[3, -1.5], [3, 1.5], [-4.2, 3.9], [-4.2, -3.9]], C.U);
    f.poly(g, [[3, -1.5], [3, 1.5], [-4.2, 3.9], [-4.2, 0]], C.T);
    f.blob(g, 1, 0, 2.5, C[0]); f.blob(g, 1, 0, 2, C.V);
    for (const s of [-1, 1]) { const [x, y] = f.P(2.2, s * 0.9); g.fillStyle = C[0]; g.fillRect(Math.floor(x), Math.floor(y), 1, 1); }
  },
  boss(g, C, f, w) {
    for (const s of [-1, 1]) for (const u of [-6.5, -2.5, 1.5, 5]) {
      const sw = w * s * (u > -3 ? 1 : -1) * 1.5;
      f.line(g, u, s * 3, u + 4 + sw, s * 12.5, C.F); f.line(g, u + 1, s * 3, u + 5 + sw, s * 12.5, C.F);
    }
    f.blob(g, -1.5, 0, 9, C[0]); f.blob(g, -1.5, 0, 8.3, C.G); f.blob(g, -3, -2.5, 4.4, C.H);
    for (let i = 0; i < 4; i++) f.blob(g, -7 + i * 3.2, Math.sin(i * 2.4) * 4, 1.7, C.I);
    f.blob(g, 6.2, 0, 5, C[0]); f.blob(g, 6.2, 0, 4.4, C.H); f.blob(g, 5.4, -1.2, 2.2, C.I);
    for (const s of [-1, 1]) {
      f.poly(g, [[7.6, s * 2.4], [15, s * 7.4], [5.8, s * 4.8]], C[0]);
      f.poly(g, [[8, s * 2.8], [14, s * 6.8], [6.4, s * 4.8]], C.N);
      f.blob(g, 8.4, s * 1.6, 1.1, C.D);
    }
  },
  // ---------------------------------------------------------------- troops
  conscript(g, C, f, w) {
    f.poly(g, [[3.6, 0], [-2.2, -3.6 - w], [-3.8, 0], [-2.2, 3.6 - w]], C[0]);
    f.poly(g, [[2.9, 0], [-1.8, -2.9 - w], [-3.1, 0], [-1.8, 2.9 - w]], C.w);
    f.bar(g, -2, -0.6, 0, 5.4, C[6]);
    f.bar(g, 0.5, 6, 3, 1, C.x);
    f.blob(g, 0.9, 0, 1.9, C[0]); f.blob(g, 0.9, 0, 1.4, C.N);
  },
  outrider(g, C, f, w) {
    for (const x of [-4.2, 4.2]) { f.blob(g, x, 0, 2.4, C[0]); f.blob(g, x, 0, 1.4, C.x); }
    f.bar(g, -4, 4.2, 0, 2.4, C[0]); f.bar(g, -3.6, 3.8, 0, 1.4, C.v);
    f.blob(g, -0.4, 0, 2.6, C[0]); f.blob(g, -0.4, 0, 2.1, C.w);
    f.bar(g, -2.2, -0.6, 0, 3.4, C[6]);                      // the owner's colour across the rider's back
    f.blob(g, 0.6, 0, 1.2, C.x);
    f.bar(g, -7, -3, w, 1.5, C[6]); f.bar(g, -7, -5, w, 0.6 + 0.4, C[7]); // a streamer that flutters behind
  },
  zealot(g, C, f, w) {
    f.poly(g, [[3.4, -2.2], [3.4, 2.2], [-5, 4.8 + w], [-5, -4.8 - w]], C[0]);
    f.poly(g, [[2.8, -1.7], [2.8, 1.7], [-4.4, 4.2 + w], [-4.4, -4.2 - w]], C.G);
    f.poly(g, [[2.8, -1.7], [2.8, 1.7], [-4.4, 4.2 + w], [-4.4, 0]], C.H);
    f.bar(g, -2.6, -1.2, 0, 7.6, C[6]);
    f.blob(g, 1, 0, 2.1, C[0]); f.blob(g, 1, 0, 1.6, C.N);
    f.line(g, 2, 2.4, 6, 5 + w, C.x);
    f.blob(g, 6, 5 + w, 1.9, C[1]); f.blob(g, 6, 5 + w, 1.3, C[3]);
  },
  legionary(g, C, f, w) {
    for (const s of [-1, 1]) { f.blob(g, w * s, s * 4.4, 2.8, C[0]); f.blob(g, w * s, s * 4.4, 2.3, C[6]); f.blob(g, w * s - 0.4, s * 4, 1, C[7]); }
    f.bar(g, 1, 8.6, 3, 1.8, C[0]); f.bar(g, 1.4, 8.2, 3, 1, C.u);
    f.blob(g, -0.4, 0, 4.7, C[0]); f.blob(g, -0.4, 0, 4.2, C.w); f.blob(g, -1.2, -1.2, 2, C.x);
    f.blob(g, 0.8, 0, 2.4, C[0]); f.blob(g, 0.8, 0, 1.9, C.y);
    f.bar(g, 1.2, 3.4, 0, 1, C.H);
  },
  walker(g, C, f, w) {
    for (const s of [-1, 1]) for (const u of [-5, 3]) {
      const sw = w * s * (u > 0 ? 1 : -1) * 1.5;
      f.line(g, u, s * 5, u + 3.5 + sw, s * 12, C[0]); f.line(g, u + 1, s * 5, u + 4.5 + sw, s * 12, C.u);
      f.blob(g, u + 4 + sw, s * 12, 1.4, C.v);
    }
    f.poly(g, [[9, -4.4], [9, 4.4], [4.4, 8], [-8.2, 7.2], [-8.2, -7.2], [4.4, -8]], C[0]);
    f.poly(g, [[8.4, -3.8], [8.4, 3.8], [4.1, 7.2], [-7.6, 6.6], [-7.6, -6.6], [4.1, -7.2]], C.w);
    f.poly(g, [[8.4, -3.8], [4.1, -7.2], [-7.6, -6.6], [-7.6, -3], [8.4, -3]], C.x);
    f.bar(g, -6.6, 1.6, 0, 4.6, C[6]); f.bar(g, -6.6, 1.6, -2, 1, C[7]);
    f.bar(g, 1.6, 14, 0, 3.6, C[0]); f.bar(g, 2, 13.6, 0, 2.6, C.u); f.bar(g, 2, 13.6, -0.8, 1, C.v);
    f.blob(g, -0.8, 0, 3.4, C[0]); f.blob(g, -0.8, 0, 2.8, C.v);
    f.blob(g, 14, 0, 1.8, C[2]); f.blob(g, 14, 0, 1, C[4]);
  },
};

// A dithered shadow under the unit, fixed to the picture whatever way the unit faces.
function shadow(g, size, kind) {
  const c = size / 2, rx = size * (BIG.has(kind) ? 0.36 : 0.32), ry = rx * 0.7;
  g.fillStyle = Palette.variant("ash").css.get("0");
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const nx = (x + 0.5 - c - 1) / rx, ny = (y + 0.5 - c - 2) / ry;
    if (nx * nx + ny * ny <= 1 && (x & 1) === 0 && (y & 1) === 1) g.fillRect(x, y, 1, 1);
  }
}

const cache = new Map();
function bake(kind, owner, dir, frame) {
  const key = `${kind}|${owner}|${dir}|${frame}`;
  let c = cache.get(key);
  if (c) return c;
  const size = sizeOf(kind), paint = PAINT[kind] || PAINT.cultist;
  c = document.createElement("canvas"); c.width = c.height = size;
  const g = c.getContext("2d"), C = {};
  for (const [glyph, css] of Palette.variant("ash", owner).css) C[glyph] = css;
  shadow(g, size, kind);
  paint(g, C, localFrame(dir * QUARTER, size / 2, size / 2), WALK[frame]);
  cache.set(key, c);
  return c;
}

// The baked picture for a unit. o: angle (radians, 0 = east), time, id (so a column of units
// does not step in unison), owner (a CSS colour; ignored by enemies).
function canvas(kind, o = {}) {
  const dir = ((Math.round((o.angle || 0) / QUARTER) % 8) + 8) % 8;
  const frame = (Math.floor((o.time || 0) * WALK_FPS) + (o.id || 0)) & 3;
  return bake(kind, Palette.normalise(o.owner), dir, frame);
}

// Draw a unit centred on tile coordinates (x, y), snapped to a whole pixel. With fit, the unit
// is shrunk into one tile (for icons).
function draw(g, kind, x, y, angle, time, id, owner, fit = false) {
  const c = canvas(kind, { angle, time, id, owner }), size = c.width;
  g.imageSmoothingEnabled = false;
  if (fit) { g.drawImage(c, x - 0.5, y - 0.5, 1, 1); return; }
  g.drawImage(c, Math.round(x * PX - size / 2) / PX, Math.round(y * PX - size / 2) / PX, size / PX, size / PX);
}

// A health bar, in whole pixels, over the unit at tile coordinates (x, y).
function bar(g, x, y, hp, big) {
  const C = Palette.variant("ash").css, w = big ? 26 : 10, x0 = Math.round(x * PX - w / 2), y0 = Math.round((y - (big ? 0.75 : 0.4)) * PX);
  g.save(); g.setTransform(1, 0, 0, 1, 0, 0);
  g.fillStyle = C.get("0"); g.fillRect(x0 - 1, y0 - 1, w + 2, 4);
  g.fillStyle = C.get("u"); g.fillRect(x0, y0, w, 2);
  g.fillStyle = hp > 0.5 ? C.get("V") : hp > 0.25 ? C.get("D") : C.get("I");
  g.fillRect(x0, y0, Math.max(1, Math.round(w * hp)), 2);
  g.fillStyle = C.get("W"); g.fillRect(x0, y0, Math.max(1, Math.round(w * hp)), 1); // a lit top row
  g.restore();
}

// Marks on a unit: a dithered cyan ring when slowed, a flickering flame when burning.
function status(g, x, y, flags, time, id) {
  if (!flags) return;
  const C = Palette.variant("ash").css, cx = Math.round(x * PX), cy = Math.round(y * PX);
  g.save(); g.setTransform(1, 0, 0, 1, 0, 0);
  if (flags & 1) {
    g.fillStyle = C.get("R");
    for (let py = cy - 7; py <= cy + 7; py++) for (let px = cx - 7; px <= cx + 7; px++) {
      const d = Math.hypot(px + 0.5 - cx, py + 0.5 - cy);
      if (d <= 6.5 && d > 5.4 && ((px + py) & 1) === 0) g.fillRect(px, py, 1, 1);
    }
  }
  if (flags & 2) {
    const k = (Math.floor(time * 12) + id) % 3, fx = cx - 1 + (k === 1 ? 1 : 0), fy = cy - 9 - (k === 2 ? 1 : 0);
    g.fillStyle = C.get("3"); g.fillRect(fx, fy, 2, 3);
    g.fillStyle = C.get("4"); g.fillRect(fx, fy + 1, 1, 2);
    g.fillStyle = C.get("2"); g.fillRect(fx - 1, fy + 2, 1, 1); g.fillRect(fx + 2, fy + 2, 1, 1);
  }
  g.restore();
}

window.SM.Units = { draw, canvas, bar, status, enemies: ["cultist", "skitter", "brute", "husk", "choir", "boss"],
  troops: ["conscript", "outrider", "zealot", "legionary", "walker"], clearCache: () => cache.clear() };
})();
