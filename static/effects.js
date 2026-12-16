"use strict";
// Effects and overlays (v2.0.0). Needs pixel.js and palette.js.
//
// Everything here is drawn in whole pixels with palette colours: no alpha blending, no antialiased
// arcs. Things fade by dithering (drawing fewer and fewer of their pixels) or by shrinking. Every
// function takes tile coordinates like the rest of the game and converts them itself, whatever
// transform the context has, and puts the context back afterwards.
//
// It also holds a small bitmap font (3 x 5 pixels, capitals, digits and a little punctuation) for
// the labels that float over the battlefield, so they stay crisp at any scale.
window.SM = window.SM || {};
(() => {
const { PX, pixelLine, blob } = window.SM.Pixel;
const Palette = window.SM.Palette;
const C = Palette.variant("ash").css, col = glyph => C.get(glyph);
const T = v => Math.round(v * PX);

function raw(g, fn) { g.save(); g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; fn(); g.restore(); }
function sq(g, x, y, size, colour) { g.fillStyle = colour; g.fillRect(x - (size >> 1), y - (size >> 1), size, size); }
function hash(i) { const s = Math.sin(i * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); }

// A 1 pixel circle (midpoint algorithm). dither draws every other pixel.
function ring(g, cx, cy, r, colour, dither = false) {
  g.fillStyle = colour;
  let x = r, y = 0, err = 1 - r;
  const plot = (px, py) => { if (!dither || ((px + py) & 1) === 0) g.fillRect(px, py, 1, 1); };
  while (x >= y) {
    for (const [a, b] of [[x, y], [y, x], [-y, x], [-x, y], [-x, -y], [-y, -x], [y, -x], [x, -y]]) plot(cx + a, cy + b);
    y++;
    if (err < 0) err += 2 * y + 1; else { x--; err += 2 * (y - x) + 1; }
  }
}
// A filled disc by scanlines. dither: 0 solid, 1 every other pixel, 2 one pixel in four, 3 one in eight.
function fill(g, cx, cy, r, colour, dither = 0) {
  g.fillStyle = colour;
  for (let dy = -r; dy <= r; dy++) {
    const half = Math.floor(Math.sqrt(r * r + r - dy * dy + 0.25));
    if (!dither) { g.fillRect(cx - half, cy + dy, half * 2 + 1, 1); continue; }
    for (let dx = -half; dx <= half; dx++) {
      const x = cx + dx, y = cy + dy;
      if (dither === 1 ? ((x + y) & 1) === 0 : dither === 2 ? ((x & 1) === 0 && (y & 1) === 0) : ((x & 3) === 0 && (y & 1) === 0)) g.fillRect(x, y, 1, 1);
    }
  }
}
function thickLine(g, x0, y0, x1, y1, w, colour) {
  if (w <= 1) { pixelLine(g, x0, y0, x1, y1, colour); return; }
  const flat = Math.abs(x1 - x0) >= Math.abs(y1 - y0);
  for (const o of w === 2 ? [0, 1] : [-1, 0, 1]) pixelLine(g, x0 + (flat ? 0 : o), y0 + (flat ? o : 0), x1 + (flat ? 0 : o), y1 + (flat ? o : 0), colour);
}

// ---------------------------------------------------------------- bitmap font
const GLYPHS = {
  A: "111101111101101", B: "110101110101110", C: "111100100100111", D: "110101101101110", E: "111100110100111",
  F: "111100110100100", G: "111100101101111", H: "101101111101101", I: "111010010010111", J: "001001001101111",
  K: "101101110101101", L: "100100100100111", M: "101111111101101", N: "110101101101101", O: "111101101101111",
  P: "111101111100100", Q: "111101101111001", R: "111101110101101", S: "111100111001111", T: "111010010010010",
  U: "101101101101111", V: "101101101101010", W: "101101111111101", X: "101101010101101", Y: "101101010010010",
  Z: "111001010100111", 0: "111101101101111", 1: "010110010010111", 2: "111001111100111", 3: "111001111001111",
  4: "101101111001001", 5: "111100111001111", 6: "111100111101111", 7: "111001001010010", 8: "111101111101111",
  9: "111101111001111", "-": "000000111000000", ".": "000000000000010", "'": "010010000000000", "?": "111001011000010",
  " ": "000000000000000", "!": "010010010000010", ":": "000010000010000", "+": "000010111010000",
  "(": "001010010010001", ")": "100010010010100", ",": "000000000010100", "/": "001001010100100", "#": "101111101111101",
};
const textWidth = s => [...s].length * 4 - 1;
// Draw text with its top left (or centre, with align "center") at pixel (x, y), in a 1 pixel ink outline.
function textPx(g, s, x, y, colour, align = "left") {
  const chars = [...String(s).toUpperCase()];
  if (align === "center") x -= Math.floor(textWidth(s) / 2);
  const cells = [];
  chars.forEach((ch, i) => {
    const bits = GLYPHS[ch] || GLYPHS["?"];
    for (let n = 0; n < 15; n++) if (bits[n] === "1") cells.push([x + i * 4 + (n % 3), y + Math.floor(n / 3)]);
  });
  g.fillStyle = col("0");
  for (const [cx, cy] of cells) { g.fillRect(cx - 1, cy, 3, 1); g.fillRect(cx, cy - 1, 1, 3); }
  g.fillStyle = colour;
  for (const [cx, cy] of cells) g.fillRect(cx, cy, 1, 1);
}
// Text at tile coordinates (the centre of the first line), for callers working in tile units.
function text(g, s, tx, ty, colour, align = "center") { raw(g, () => textPx(g, s, T(tx), T(ty) - 2, colour, align)); }

// ---------------------------------------------------------------- tower fire
function shot(g, ox, oy, x, y) {
  raw(g, () => {
    pixelLine(g, T(ox + (x - ox) * 0.35), T(oy + (y - oy) * 0.35), T(x), T(y), col("E"));
    sq(g, T(x), T(y), 2, col("9"));
  });
}
function beam(g, ox, oy, x, y, k) {
  raw(g, () => {
    const w = k < 0.35 ? 3 : k < 0.7 ? 2 : 1;
    thickLine(g, T(ox), T(oy), T(x), T(y), w, col(k < 0.7 ? "D" : "C"));
    thickLine(g, T(ox), T(oy), T(x), T(y), Math.max(1, w - 2), col("9"));
    blob(g, T(x), T(y), 1 + 3.5 * (1 - k), col("E")); blob(g, T(x), T(y), 0.5 + 1.5 * (1 - k), col("9"));
  });
}
function flame(g, ox, oy, x, y, k) {
  raw(g, () => {
    for (let i = 0; i < 12; i++) {
      const f = (i / 12 + k) % 1, j = Math.sin(i * 7.3) * 0.5 * f;
      if (hash(i) < k * 0.85) continue; // the flame dies back particle by particle
      const px = ox + (x - ox) * f - (y - oy) * j * 0.4, py = oy + (y - oy) * f + (x - ox) * j * 0.4;
      sq(g, T(px), T(py), 1 + Math.floor(f * 3.2), col(f < 0.3 ? "4" : f < 0.55 ? "3" : f < 0.8 ? "2" : "1"));
    }
  });
}
function lob(g, ox, oy, x, y, k) { // a mortar shell: its shadow runs along the ground while the shell arcs overhead
  raw(g, () => {
    const gx = T(ox + (x - ox) * k), gy = T(oy + (y - oy) * k), h = Math.sin(k * Math.PI);
    g.fillStyle = col("0"); g.fillRect(gx - 1, gy, 3, 1); g.fillRect(gx - 1, gy + 1, 2, 1);
    const sy = gy - Math.round(h * 1.4 * PX), r = 1.6 + h * 1.2;
    blob(g, gx, sy, r + 0.8, col("0")); blob(g, gx, sy, r, col("y")); g.fillStyle = col("9"); g.fillRect(gx - 1, sy - 1, 1, 1);
  });
}
function chain(g, ox, oy, targets, k) {
  raw(g, () => {
    let from = [T(ox), T(oy)];
    for (const t of targets) {
      const to = [T(t[0]), T(t[1])];
      let a = from;
      for (let i = 1; i <= 5; i++) {
        const b = i === 5 ? to : [from[0] + (to[0] - from[0]) * i / 5 + (Math.random() - 0.5) * 6, from[1] + (to[1] - from[1]) * i / 5 + (Math.random() - 0.5) * 6];
        pixelLine(g, a[0], a[1], b[0], b[1], col("z"), k > 0.6 ? 2 : 1);
        if (i % 2) pixelLine(g, a[0] + 1, a[1], b[0] + 1, b[1], col("Z"), k > 0.6 ? 2 : 1);
        a = b;
      }
      sq(g, to[0], to[1], 3, col("z")); sq(g, to[0], to[1], 1, col("9"));
      from = to;
    }
  });
}

// ---------------------------------------------------------------- explosions and rings
function boom(g, x, y, r, big, k) {
  raw(g, () => {
    const cx = T(x), cy = T(y), R = Math.max(1, Math.round(r * PX * (0.35 + 0.65 * k)));
    if (k < 0.2) { fill(g, cx, cy, R, col("4")); fill(g, cx, cy, Math.round(R * 0.5), col("9")); }
    else if (k < 0.5) { fill(g, cx, cy, R, col("3")); fill(g, cx, cy, Math.round(R * 0.6), col("4")); }
    else if (k < 0.8) { fill(g, cx, cy, R, col("2"), 1); ring(g, cx, cy, R, col("3")); }
    else { fill(g, cx, cy, R, col("1"), 2); ring(g, cx, cy, R, col("2"), true); }
    ring(g, cx, cy, Math.round(R * 1.2), col("4"), k > 0.4);
    if (big) { // an orbital strike comes down as a column of light
      const w = Math.round(9 * (1 - k));
      if (w > 0) { g.fillStyle = col("3"); g.fillRect(cx - (w >> 1) - 1, 0, w + 2, cy); g.fillStyle = col("9"); g.fillRect(cx - (w >> 1), 0, w, cy); }
    }
  });
}
function mark(g, x, y, r, k) { // the warning circle for an orbital strike: it closes in as the strike lands
  raw(g, () => {
    const cx = T(x), cy = T(y), R = T(r);
    ring(g, cx, cy, R, col("I")); ring(g, cx, cy, Math.max(1, Math.round(R * (1 - k))), col("H"), true);
    pixelLine(g, cx - R, cy, cx + R, cy, col("I"), 2); pixelLine(g, cx, cy - R, cx, cy + R, col("I"), 2);
  });
}
function die(g, x, y, kind, k) {
  raw(g, () => {
    const big = kind === "boss" ? 2.4 : kind === "husk" || kind === "brute" ? 1.4 : 1;
    const colour = kind === "skitter" ? col("Z") : kind === "choir" ? col("V") : kind === "husk" ? col("x") : col("H");
    for (let i = 0; i < 7; i++) {
      if (hash(i + 3) < k) continue;
      const d = k * 0.5 * big * PX, size = big > 2 ? 3 : 2 - (k > 0.5 ? 1 : 0);
      sq(g, T(x) + Math.round(Math.cos(i * 2.4) * d), T(y) + Math.round(Math.sin(i * 2.4) * d), size, i % 3 ? colour : col("N"));
    }
  });
}
function pulse(g, x, y, r0, r1, k, glyph) { // an expanding ring that thins out as it goes
  raw(g, () => ring(g, T(x), T(y), Math.round(T(r0) + (T(r1) - T(r0)) * k), col(glyph), k > 0.5));
}
function fall(g, x, y, k) { // a citadel falls
  raw(g, () => {
    const cx = T(x), cy = T(y), R = Math.round(PX * (0.6 + 3.2 * k));
    fill(g, cx, cy, R, col(k < 0.5 ? "3" : "2"), k < 0.3 ? 0 : k < 0.7 ? 1 : 2);
    ring(g, cx, cy, Math.round(PX * (0.4 + 2.4 * k)), col("4"), k > 0.5);
  });
}
function hit(g, x, y, dmg, k) { // a citadel is struck
  raw(g, () => {
    ring(g, T(x), T(y), Math.round(PX * (1.2 + 1.4 * k)), col("I"), k > 0.5);
    if (k < 0.9 || ((Math.floor(k * 30)) & 1)) textPx(g, `-${dmg}`, T(x), T(y - 1.5 - k) - 2, col("J"), "center");
  });
}
function flash(g, w, h, k) { // the red frame when an enemy gets through
  if (k >= 1 || Math.floor(k * 10) % 2) return;
  raw(g, () => { g.fillStyle = col("I"); g.fillRect(0, 0, w, 2); g.fillRect(0, h - 2, w, 2); g.fillRect(0, 2, 2, h - 4); g.fillRect(w - 2, 2, 2, h - 4);
    g.fillStyle = col("G"); g.fillRect(2, 2, w - 4, 1); g.fillRect(2, h - 3, w - 4, 1); g.fillRect(2, 3, 1, h - 6); g.fillRect(w - 3, 3, 1, h - 6); });
}

// ---------------------------------------------------------------- overlays
// A range or blast circle: a one pixel ring over a light dither. Cached per size and look, since
// a long range is a big picture and it is drawn every frame.
const discs = new Map();
function rangeDisc(r, good, min) {
  const key = `${r}|${good}|${min}`;
  let c = discs.get(key);
  if (c) return c;
  const size = r * 2 + 3, mid = r + 1;
  c = document.createElement("canvas"); c.width = c.height = size;
  const g = c.getContext("2d");
  fill(g, mid, mid, r, col(good ? "M" : "G"), 3);
  ring(g, mid, mid, r, col(good ? "N" : "I"));
  if (min) ring(g, mid, mid, min, col("I"), true);
  discs.set(key, c);
  return c;
}
function range(g, x, y, r, min, good) { // r and min in tiles
  const rp = Math.max(1, T(r)), c = rangeDisc(rp, !!good, min ? T(min) : 0);
  raw(g, () => g.drawImage(c, T(x) - rp - 1, T(y) - rp - 1));
}
function ringAt(g, x, y, r, glyph, dither = false) { raw(g, () => ring(g, T(x), T(y), T(r), col(glyph), dither)); }
function line(g, x0, y0, x1, y1, glyph, every = 1) { raw(g, () => pixelLine(g, T(x0), T(y0), T(x1), T(y1), col(glyph), every)); }

// The tiles that belong to one player, tinted one pixel in eight, shown while building in PvP.
const layers = new WeakMap();
function claimLayer(map, index, colour) {
  let byKey = layers.get(map);
  if (!byKey) layers.set(map, byKey = new Map());
  const key = `${index}|${colour}`;
  let c = byKey.get(key);
  if (!c) {
    c = document.createElement("canvas"); c.width = map.w * PX; c.height = map.h * PX;
    const g = c.getContext("2d"); g.fillStyle = Palette.normalise(colour);
    map.claims.forEach((row, ty) => [...row].forEach((ch, tx) => {
      if (ch !== String(index)) return;
      for (let y = 0; y < PX; y += 2) for (let x = 0; x < PX; x += 4) g.fillRect(tx * PX + x + (y & 2 ? 2 : 0), ty * PX + y, 1, 1);
    }));
    byKey.set(key, c);
  }
  return c;
}
function drawClaims(g, map, index, colour) { raw(g, () => g.drawImage(claimLayer(map, index, colour), 0, 0)); }

// A citadel's health bar and name, for the tile at (cx, cy).
function citadelLabel(g, cx, cy, frac, name, colour, alive, showName = true) { // showName false: the health bar alone
  raw(g, () => {
    const above = cy >= 3, w = 42, x0 = Math.round((cx + 0.5) * PX - w / 2), y0 = Math.round((above ? cy - 1.62 : cy + 2.2) * PX);
    g.fillStyle = col("0"); g.fillRect(x0 - 1, y0 - 1, w + 2, 5);
    g.fillStyle = col("u"); g.fillRect(x0, y0, w, 3);
    const n = Math.max(0, Math.round(w * frac));
    g.fillStyle = col(frac > 0.5 ? "V" : frac > 0.25 ? "D" : "I"); g.fillRect(x0, y0, n, 3);
    g.fillStyle = col(frac > 0.5 ? "W" : frac > 0.25 ? "E" : "J"); g.fillRect(x0, y0, n, 1);
    if (showName) textPx(g, alive ? name : `${name} (fallen)`, Math.round((cx + 0.5) * PX), above ? y0 - 8 : y0 + 6, alive ? Palette.normalise(colour) : col("x"), "center");
  });
}

window.SM.Effects = { shot, beam, flame, lob, chain, boom, mark, die, pulse, fall, hit, flash, range, ringAt, line,
  drawClaims, citadelLabel, text, textPx, textWidth, GLYPHS };
})();
