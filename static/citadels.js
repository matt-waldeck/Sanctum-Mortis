"use strict";
// Generated citadels. Needs pixel.js and palette.js.
//
// SM.Citadels.canvas(biome, owner, seed) is a citadel picture, 46 by 46 pixels like the original (terrain.js draws that one), made
// from a whole-number seed: the same seed always makes the same citadel, on every machine, so a seed can be shared or saved and
// reused later. The seed picks a floor, the corner towers, the keep in the middle, an emblem and a door, plus the materials and the
// roof colour.
//
// VERSIONS. A seed someone has saved must make the same citadel for ever, but adding a tower or keep style (or changing how one is
// painted) changes what a seed means. So the generator is versioned and the version lives in the seed: generator N owns the seeds
// from N * SEED_SPAN up to (N + 1) * SEED_SPAN - 1, and today's is generator 0, which owns 0 to 2147483647. To change the look, never
// edit a shipped generator: copy it as the next entry in GENERATORS and change the copy. Seeds from Random and from Automatic in PvP
// are drawn from the newest one; every older seed keeps working exactly as it did. The server must know how many generators there are
// (CITADEL_VERSIONS in content.py, which a test keeps in step with this file) so it accepts the whole range. tests/test_browser.py
// holds a fingerprint of citadels from a few seeds, so an accidental edit to a shipped generator fails a test.
//
// Every design keeps the same footprint as the original and the same two-pixel border in the owner's colour, and flies owner-coloured
// pennants, so whose citadel it is stays easy to read whatever the design.
window.SM = window.SM || {};
(() => {
const { pixelLine, pixelDisc, pixelPoly } = window.SM.Pixel;
const Palette = window.SM.Palette;
const SIZE = 46, M = 22; // the picture size, and its middle

function rng(seed) { // mulberry32, the same generator terrain.js uses; two throwaway draws so neighbouring seeds look unrelated
  seed = (seed | 0) ^ 0x5bd1e995;
  const next = () => {
    seed = (seed + 0x6D2B79F5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  next(); next();
  return next;
}
const pick = (r, list) => list[Math.floor(r() * list.length)];

// Stone ramps as [dark, mid, lit] palette glyphs.
const STONES = { steel: ["u", "v", "w"], bone: ["L", "M", "N"], violet: ["X", "Y", "Z"], blood: ["G", "H", "I"], brass: ["B", "C", "D"] };
// Roof and cap colours as [dark, mid, lit]; "owner" follows the player's colour.
const CAPS = { blood: ["G", "H", "I"], brass: ["B", "C", "D"], owner: ["5", "6", "7"], cyan: ["P", "Q", "R"], ember: ["2", "3", "4"] };

function designV0(seed) {
  const r = rng(seed);
  return {
    floor: pick(r, ["flag", "flag", "slab", "check", "rubble"]), floorStone: pick(r, ["steel", "steel", "bone", "violet"]),
    tower: pick(r, ["spire", "crenel", "dome", "needle", "drum"]), towerR: pick(r, [5, 6, 6]), towerStone: pick(r, ["steel", "bone", "violet", "brass", "blood"]),
    cap: pick(r, ["blood", "brass", "owner", "cyan", "ember"]), turrets: r() < 0.35,
    keep: pick(r, ["gable", "rotunda", "ziggurat", "chapel", "octagon", "hall"]), keepStone: pick(r, ["steel", "bone", "violet", "brass", "blood"]),
    roof: pick(r, ["blood", "brass", "owner", "cyan", "ember"]),
    emblem: pick(r, ["sun", "cross", "eye", "skull", "star", "ring"]), emblemColour: pick(r, ["brass", "owner", "bone"]),
    door: pick(r, ["arch", "square", "gothic"]), pennants: r() < 0.75,
  };
}

function paintV0(g, C, d) {
  const st = name => STONES[name].map(k => C[k]), cap = name => CAPS[name].map(k => C[k]);
  const rect = (x, y, w, h, colour) => { g.fillStyle = colour; g.fillRect(x, y, w, h); };
  const outline = (x, y, w, h) => { rect(x, y, w, 1, C[0]); rect(x, y + h - 1, w, 1, C[0]); rect(x, y, 1, h, C[0]); rect(x + w - 1, y, 1, h, C[0]); };
  const poly = (pts, colour) => { pixelPoly(g, pts, colour); pts.forEach((p, i) => { const q = pts[(i + 1) % pts.length]; pixelLine(g, p[0], p[1], q[0], q[1], C[0]); }); };
  const stamp = (ox, oy, rows, colour) => rows.forEach((row, y) => [...row].forEach((ch, x) => { if (ch === "#") rect(ox + x, oy + y, 1, 1, colour); }));
  const pennant = (x, y) => { rect(x, y, 1, 6, C[0]); rect(x + 1, y, 3, 1, C[7]); rect(x + 1, y + 1, 2, 1, C[6]); rect(x + 1, y + 2, 1, 1, C[6]); };
  const [fd, fm, fl] = st(d.floorStone), [kd, km, kl] = st(d.keepStone), [td, tm, tl] = st(d.towerStone), [, rm, rl] = cap(d.roof), [cd, cm, cl] = cap(d.cap);

  g.fillStyle = C[0]; // shadow, dithered
  for (let y = 4; y < SIZE; y++) for (let x = 4; x < SIZE; x++) if (!((x + y) & 1)) g.fillRect(x, y, 1, 1);

  // ---- floor
  rect(1, 1, 42, 42, fm);
  const speck = (x, y, k) => { const h = Math.imul((x * 73856093) ^ (y * 19349663) ^ k, 2654435761) >>> 0; return h / 4294967296; };
  for (let y = 1; y < 43; y++) for (let x = 1; x < 43; x++) {
    if (d.floor === "flag") { if ((x - 1) % 7 === 0 || (y - 1) % 7 === 0) rect(x, y, 1, 1, fd); else if (speck(x, y, 77) < 0.1) rect(x, y, 1, 1, fl); }
    else if (d.floor === "slab") { const row = Math.floor((y - 1) / 8), off = row % 2 ? 7 : 0; if ((y - 1) % 8 === 0 || (x - 1 + off) % 14 === 0) rect(x, y, 1, 1, fd); else if (speck(x, y, 5) < 0.07) rect(x, y, 1, 1, fl); }
    else if (d.floor === "check") { if ((Math.floor((x - 1) / 6) + Math.floor((y - 1) / 6)) % 2) rect(x, y, 1, 1, fd); else if (speck(x, y, 9) < 0.05) rect(x, y, 1, 1, fl); }
    else { const s = speck(x, y, 21); if (s < 0.16) rect(x, y, 1, 1, fd); else if (s > 0.9) rect(x, y, 1, 1, fl); }
  }

  // ---- border: ink, then two pixels of the owner's colour, lit top-left and shaded bottom-right
  for (let i = 0; i < 42; i++) {
    for (const [x, y, k] of [[1 + i, 1, 0], [1 + i, 42, 0], [1, 1 + i, 0], [42, 1 + i, 0], [1 + i, 2, 1], [1 + i, 41, 2], [2, 1 + i, 1], [41, 1 + i, 2]]) rect(x, y, 1, 1, k === 0 ? C[0] : k === 1 ? C[7] : C[6]);
    rect(1 + i, 40, 1, 1, C[5]); rect(40, 1 + i, 1, 1, C[5]);
  }

  // ---- mid-wall turrets (some designs)
  if (d.turrets) for (const [x, y] of [[M, 4], [M, 39], [4, M], [39, M]]) {
    pixelDisc(g, x, y, 3, tm); pixelDisc(g, x, y, 3, C[0], true); rect(x - 1, y - 1, 2, 2, tl);
  }

  // ---- corner towers
  const R = d.towerR;
  for (const sx of [-1, 1]) for (const sy of [-1, 1]) {
    const x = M + sx * 17, y = M + sy * 17;
    if (d.tower === "spire") {
      pixelDisc(g, x, y, R, tm); pixelDisc(g, x, y, R, C[0], true); rect(x - 3, y - 3, 2, 2, tl);
      poly([[x - 3, y + 2], [x, y - 8], [x + 3, y + 2]], cm); rect(x - 1, y - 4, 1, 4, cl);
    } else if (d.tower === "crenel") {
      const h = R; rect(x - h, y - h, 2 * h + 1, 2 * h + 1, tm); rect(x - h, y - h, h + 1, 2 * h + 1, tl); outline(x - h, y - h, 2 * h + 1, 2 * h + 1);
      for (let i = 0; i <= 2 * h; i += 2) rect(x - h + i, y - h - 1, 1, 2, i < h ? tl : tm); // merlons along the top
      rect(x - h + 2, y - h + 2, 2 * h - 3, 2 * h - 3, td); rect(x - 1, y - 1, 3, 3, cm); rect(x, y - 1, 1, 1, cl);
    } else if (d.tower === "dome") {
      pixelDisc(g, x, y, R, tm); pixelDisc(g, x, y, R, C[0], true);
      pixelDisc(g, x, y, R - 2, cm); for (let j = -R; j <= 0; j++) for (let i = -R; i <= 0; i++) if (i * i + j * j <= (R - 2) * (R - 2) && i + j < -2) rect(x + i, y + j, 1, 1, cl);
      rect(x, y - R - 1, 1, 2, C[0]);
    } else if (d.tower === "needle") {
      pixelDisc(g, x, y, R - 1, tm); pixelDisc(g, x, y, R - 1, C[0], true); rect(x - 3, y - 3, 2, 2, tl);
      poly([[x - 2, y + 1], [x, y - 12], [x + 2, y + 1]], cm); rect(x, y - 8, 1, 6, cl);
    } else { // drum: a ring of stone seen from above
      pixelDisc(g, x, y, R, tm); pixelDisc(g, x, y, R, C[0], true); pixelDisc(g, x, y, R - 2, cm); pixelDisc(g, x, y, R - 2, cd, true);
      rect(x - 1, y - 1, 2, 2, cl); rect(x - 3, y - 3, 2, 1, tl);
    }
    if (d.pennants && d.tower !== "spire") pennant(x, y - R - (d.tower === "needle" ? 12 : 5));
  }

  // ---- the keep, centred on (M, M)
  const c = M;
  const door = (bottom) => {
    if (d.door === "arch") { rect(c - 4, bottom - 5, 9, 6, C[0]); pixelDisc(g, c, bottom - 5, 4, C[0]); }
    else if (d.door === "square") { rect(c - 3, bottom - 7, 7, 8, C[0]); rect(c - 2, bottom - 6, 5, 7, kd); rect(c, bottom - 6, 1, 7, C[0]); }
    else { poly([[c - 4, bottom + 1], [c - 4, bottom - 4], [c, bottom - 10], [c + 4, bottom - 4], [c + 4, bottom + 1]], C[0]); }
  };
  let doorAt = c + 14, emblemY = c - 2;
  if (d.keep === "gable") {
    const gable = [[c - 11, c + 14], [c - 11, c - 5], [c, c - 19], [c + 11, c - 5], [c + 11, c + 14]];
    pixelPoly(g, gable, km); pixelPoly(g, [[c - 11, c + 14], [c - 11, c - 5], [c, c - 19], [c, c + 14]], kl);
    gable.forEach((p, i) => { const q = gable[(i + 1) % gable.length]; pixelLine(g, p[0], p[1], q[0], q[1], C[0]); });
    pixelLine(g, c - 10, c - 5, c, c - 18, C[7]); pixelLine(g, c + 10, c - 5, c, c - 18, C[6]);
  } else if (d.keep === "rotunda") {
    pixelDisc(g, c, c, 14, km); for (let y = -14; y <= 14; y++) for (let x = -14; x < 0; x++) if (x * x + y * y <= 14 * 14 + 14) rect(c + x, c + y, 1, 1, kl);
    pixelDisc(g, c, c, 14, C[0], true); pixelDisc(g, c, c, 12, C[7], true);
    pixelDisc(g, c, c - 2, 9, rm); for (let y = -9; y <= 0; y++) for (let x = -9; x < 0; x++) if (x * x + y * y <= 81 && x + y < -3) rect(c + x, c - 2 + y, 1, 1, rl);
    pixelDisc(g, c, c - 2, 9, C[0], true); doorAt = c + 14; emblemY = c - 2;
  } else if (d.keep === "ziggurat") {
    const tiers = [[c - 13, c + 4, 27, 11], [c - 10, c - 4, 21, 9], [c - 7, c - 11, 15, 8]];
    for (const [x, y, w, h] of tiers) { rect(x, y, w, h, km); rect(x, y, Math.ceil(w / 2), h, kl); outline(x, y, w, h); rect(x + 1, y + 1, w - 2, 1, C[7]); }
    poly([[c - 6, c - 11], [c, c - 19], [c + 6, c - 11]], rm); rect(c, c - 18, 1, 6, rl); doorAt = c + 14; emblemY = c - 6;
  } else if (d.keep === "chapel") {
    rect(c - 14, c - 3, 29, 11, km); rect(c - 14, c - 3, 15, 11, kl); outline(c - 14, c - 3, 29, 11);
    rect(c - 7, c - 11, 15, 26, km); rect(c - 7, c - 11, 8, 26, kl); outline(c - 7, c - 11, 15, 26);
    poly([[c - 8, c - 11], [c, c - 20], [c + 8, c - 11]], rm); rect(c, c - 19, 1, 8, rl); pixelLine(g, c - 7, c - 11, c, c - 19, C[7]);
    emblemY = c - 4;
  } else if (d.keep === "octagon") {
    const o = [[c - 6, c - 15], [c + 6, c - 15], [c + 15, c - 6], [c + 15, c + 6], [c + 6, c + 15], [c - 6, c + 15], [c - 15, c + 6], [c - 15, c - 6]];
    poly(o, km); poly([[c - 6, c - 15], [c, c - 15], [c, c + 15], [c - 6, c + 15], [c - 15, c + 6], [c - 15, c - 6]], kl);
    const i = [[c - 4, c - 11], [c + 4, c - 11], [c + 11, c - 4], [c + 11, c + 4], [c + 4, c + 11], [c - 4, c + 11], [c - 11, c + 4], [c - 11, c - 4]];
    pixelPoly(g, i, rm); pixelLine(g, c - 4, c - 11, c + 4, c - 11, rl); pixelLine(g, c - 11, c - 4, c - 4, c - 11, rl);
    i.forEach((p, k) => { const q = i[(k + 1) % i.length]; pixelLine(g, p[0], p[1], q[0], q[1], C[7]); });
    doorAt = c + 15; emblemY = c - 1;
  } else { // hall: a long hall with a gable roof and a spire at each end
    rect(c - 14, c - 6, 29, 21, km); rect(c - 14, c - 6, 15, 21, kl); outline(c - 14, c - 6, 29, 21);
    poly([[c - 15, c - 6], [c, c - 16], [c + 15, c - 6]], rm); poly([[c - 15, c - 6], [c, c - 16], [c, c - 6]], rl);
    for (const sx of [-1, 1]) { poly([[c + sx * 12 - 2, c - 6], [c + sx * 12, c - 17], [c + sx * 12 + 2, c - 6]], cm); }
    doorAt = c + 14; emblemY = c - 1;
  }

  // ---- emblem on the keep
  const ec = { brass: [C.D, C.E], owner: [C[7], C[8]], bone: [C.N, C.O] }[d.emblemColour];
  const ex = c, ey = emblemY;
  if (d.emblem === "sun") {
    pixelDisc(g, ex, ey, 5, C.D); pixelDisc(g, ex, ey, 5, C[0], true);
    for (let i = 0; i < 4; i++) { const a = i * Math.PI / 4; pixelLine(g, ex - Math.cos(a) * 5, ey - Math.sin(a) * 5, ex + Math.cos(a) * 5, ey + Math.sin(a) * 5, C[0]); }
    rect(ex - 2, ey - 2, 2, 1, C.E);
  } else {
    pixelDisc(g, ex, ey, 5, C[0]);
    if (d.emblem === "cross") { stamp(ex - 3, ey - 3, ["...#...", "...#...", "...#...", "#######", "...#...", "...#...", "...#..."], ec[0]); rect(ex, ey, 1, 1, ec[1]); }
    else if (d.emblem === "skull") stamp(ex - 3, ey - 3, [".#####.", "#######", "#.###.#", "#.###.#", "###.###", ".#####.", ".#.#.#."], C.N);
    else if (d.emblem === "star") { stamp(ex - 3, ey - 3, ["...#...", "...#...", "..###..", "#######", "..###..", "...#...", "...#..."], ec[0]); rect(ex, ey, 1, 1, ec[1]); }
    else if (d.emblem === "eye") { stamp(ex - 3, ey - 2, ["..###..", ".#...#.", "#..#..#", ".#...#.", "..###.."], C.N); rect(ex, ey, 1, 1, C[7]); rect(ex, ey - 1, 1, 1, C[8]); }
    else { pixelDisc(g, ex, ey, 4, ec[0], true); pixelDisc(g, ex, ey, 2, ec[1]); }
  }
  door(doorAt);
}

const SEED_SPAN = 2 ** 31; // how many seeds each generator version owns
const GENERATORS = [{ design: designV0, paint: paintV0 }]; // append only: see VERSIONS above
const MAX_SEED = GENERATORS.length * SEED_SPAN - 1;
// The generator and the seed within it for a seed. A seed beyond the newest generator (from a newer build) is drawn by the newest one.
function split(seed) {
  seed = Math.min(Math.max(0, Math.trunc(+seed) || 0), MAX_SEED);
  const version = Math.floor(seed / SEED_SPAN);
  return { version, inner: seed - version * SEED_SPAN };
}
function design(seed) { const { version, inner } = split(seed); return GENERATORS[version].design(inner); }
// A random seed from the newest generator.
function randomSeed() { return (GENERATORS.length - 1) * SEED_SPAN + Math.floor(Math.random() * SEED_SPAN); }

const cache = new Map();
// A citadel picture for a whole-number seed. biome and owner (a CSS colour) pick the palette.
function canvas(biome, owner, seed) {
  const { version, inner } = split(seed);
  const key = `${biome}|${owner}|${version}|${inner}`;
  let c = cache.get(key);
  if (c) return c;
  if (cache.size > 300) cache.clear(); // a player flicking through seeds should not grow this for ever
  c = document.createElement("canvas"); c.width = c.height = SIZE;
  const pal = Palette.variant(biome, owner), C = {};
  for (const [glyph, css] of pal.css) C[glyph] = css;
  GENERATORS[version].paint(c.getContext("2d"), C, GENERATORS[version].design(inner));
  cache.set(key, c);
  return c;
}

window.SM.Citadels = { canvas, design, randomSeed, SEED_SPAN, MAX_SEED, VERSIONS: GENERATORS.length, SIZE, MIDDLE: M };
})();
