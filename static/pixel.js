"use strict";
// Pixel rendering foundation (v2.0.0).
//
// The battlefield is drawn into a fixed low-resolution buffer, PX pixels per tile, and the
// buffer is then scaled up to the screen with nearest-neighbour sampling. World coordinates
// everywhere else stay in tile units; only this file and the drawing code know about pixels.
window.SM = window.SM || {};
(() => {
const PX = 16;              // buffer pixels per tile
const MIN_TILE = 8;         // never shrink a tile below this many CSS pixels
const INTEGER_FILL = 0.8;   // use a whole-number scale only if it fills at least this much of the fit

// Device pixels per buffer pixel. A whole number keeps every pixel square, so it is used when
// it fills at least INTEGER_FILL of the space the map could take; otherwise (small screens, or
// a whole number that would leave a wide border) the exact fractional fit is used instead.
function fitScale(boxW, boxH, dpr, mapW, mapH) {
  const fit = Math.min(boxW * dpr / (mapW * PX), boxH * dpr / (mapH * PX));
  const whole = Math.floor(fit);
  const k = whole >= 1 && whole / fit >= INTEGER_FILL ? whole : fit;
  return Math.max(k, MIN_TILE * dpr / PX);
}

// Copy the buffer onto the visible canvas. A whole-number scale is a plain nearest-neighbour
// copy. A fractional one first blows the buffer up to the next whole number (nearest) and then
// shrinks that smoothly, which keeps edges crisp instead of leaving uneven pixel widths.
let stage = null;
function blit(view, buf, scale) {
  const g = view.getContext("2d");
  g.imageSmoothingEnabled = false;
  if (Number.isInteger(scale)) { g.drawImage(buf, 0, 0, view.width, view.height); return; }
  const up = Math.ceil(scale);
  stage = stage || document.createElement("canvas");
  if (stage.width !== buf.width * up || stage.height !== buf.height * up) {
    stage.width = buf.width * up; stage.height = buf.height * up;
  }
  const s = stage.getContext("2d");
  s.imageSmoothingEnabled = false;
  s.drawImage(buf, 0, 0, stage.width, stage.height);
  g.imageSmoothingEnabled = true;
  g.imageSmoothingQuality = "high";
  g.drawImage(stage, 0, 0, view.width, view.height);
}

// ---- pixel drawing helpers (buffer pixels; callers pass whole numbers) ----
function px(g, x, y, colour, w = 1, h = 1) { g.fillStyle = colour; g.fillRect(x, y, w, h); }
function rect(g, x, y, w, h, colour) { g.fillStyle = colour; g.fillRect(x, y, w, h); }
function frameRect(g, x, y, w, h, colour) {
  g.fillStyle = colour;
  g.fillRect(x, y, w, 1); g.fillRect(x, y + h - 1, w, 1);
  g.fillRect(x, y + 1, 1, h - 2); g.fillRect(x + w - 1, y + 1, 1, h - 2);
}
// Bresenham line; every step is a whole pixel. `every` > 1 leaves gaps for dotted lines.
function pixelLine(g, x0, y0, x1, y1, colour, every = 1) {
  x0 = Math.round(x0); y0 = Math.round(y0); x1 = Math.round(x1); y1 = Math.round(y1);
  const dx = Math.abs(x1 - x0), dy = -Math.abs(y1 - y0), sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1;
  let err = dx + dy, n = 0;
  g.fillStyle = colour;
  for (;;) {
    if (n++ % every === 0) g.fillRect(x0, y0, 1, 1);
    if (x0 === x1 && y0 === y1) break;
    const e2 = 2 * err;
    if (e2 >= dy) { err += dy; x0 += sx; }
    if (e2 <= dx) { err += dx; y0 += sy; }
  }
}
// Pixel disc by distance test (no antialiasing); `hollow` draws just the one-pixel ring.
function pixelDisc(g, cx, cy, r, colour, hollow = false) {
  cx = Math.round(cx); cy = Math.round(cy); r = Math.round(r);
  g.fillStyle = colour;
  for (let y = -r; y <= r; y++) for (let x = -r; x <= r; x++) {
    const d = x * x + y * y;
    if (hollow ? d <= r * r + r && d > (r - 1) * (r - 1) + (r - 1) : d <= r * r + r) g.fillRect(cx + x, cy + y, 1, 1);
  }
}

// Filled polygon by scanline at pixel centres (even-odd), points in buffer pixels.
function pixelPoly(g, pts, colour) {
  g.fillStyle = colour;
  const ys = pts.map(p => p[1]), y0 = Math.floor(Math.min(...ys)), y1 = Math.ceil(Math.max(...ys));
  for (let y = y0; y < y1; y++) {
    const cy = y + 0.5, xs = [];
    for (let i = 0; i < pts.length; i++) {
      const [ax, ay] = pts[i], [bx, by] = pts[(i + 1) % pts.length];
      if ((ay <= cy && by > cy) || (by <= cy && ay > cy)) xs.push(ax + (cy - ay) / (by - ay) * (bx - ax));
    }
    xs.sort((a, b) => a - b);
    for (let i = 0; i + 1 < xs.length; i += 2) {
      const xa = Math.round(xs[i]), xb = Math.round(xs[i + 1]);
      if (xb > xa) g.fillRect(xa, y, xb - xa, 1);
    }
  }
}

// A disc by pixel centres: every pixel whose centre is within r of (cx, cy), which may be a pixel
// corner so that even-width discs are symmetrical. ring leaves just a one pixel band.
function blob(g, cx, cy, r, colour, ring = false) {
  g.fillStyle = colour;
  for (let y = Math.floor(cy - r); y < Math.ceil(cy + r); y++) for (let x = Math.floor(cx - r); x < Math.ceil(cx + r); x++) {
    const d = Math.hypot(x + 0.5 - cx, y + 0.5 - cy);
    if (ring ? d <= r && d > r - 1 : d <= r) g.fillRect(x, y, 1, 1);
  }
}

// Drawing in a thing's own frame: u runs the way it faces, v runs across it, both from the point
// (cx, cy) of the canvas. The facing snaps to the nearest of 8 directions so lines stay clean.
function localFrame(angle, cx, cy) {
  const a = Math.round(angle / (Math.PI / 4)) * (Math.PI / 4), c = Math.cos(a), s = Math.sin(a);
  const P = (u, v) => [cx + c * u - s * v, cy + s * u + c * v];
  return {
    P,
    bar(g, u0, u1, v, w, colour) { pixelPoly(g, [P(u0, v - w / 2), P(u1, v - w / 2), P(u1, v + w / 2), P(u0, v + w / 2)], colour); },
    poly(g, pts, colour) { pixelPoly(g, pts.map(p => P(p[0], p[1])), colour); },
    line(g, u0, v0, u1, v1, colour) { const [x0, y0] = P(u0, v0), [x1, y1] = P(u1, v1); pixelLine(g, x0, y0, x1, y1, colour); },
    blob(g, u, v, r, colour, ring) { const [x, y] = P(u, v); blob(g, x, y, r, colour, ring); },
  };
}

window.SM.Pixel = { PX, fitScale, blit, px, rect, frameRect, pixelLine, pixelDisc, pixelPoly, blob, localFrame };
})();
