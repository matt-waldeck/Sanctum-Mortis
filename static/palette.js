"use strict";
// Master palette for the pixel art (v2.0.0).
//
// Sprites are text grids, one character per pixel, so every colour has a single-character
// glyph. Glyphs belong to ramps (a short run of shades, darkest first), and a ramp is either
//   - fixed:  the same colours in every biome (steel, brass, blood, bone, glows, fire),
//   - biome:  swapped per biome (ground, road, rock, liquid), so one tile set serves them all,
//   - owner:  filled in from the player's chosen colour (glyphs 5 6 7 8).
// "." is always transparent. Adding a biome is one new entry in BIOME_RAMPS; adding a colour
// family is one new entry in FIXED_RAMPS with glyphs no other ramp uses.
window.SM = window.SM || {};
(() => {
const FIXED_RAMPS = {
  ink:    { glyphs: "0",     colours: ["#14121a"] },
  white:  { glyphs: "9",     colours: ["#fff6e0"] },
  steel:  { glyphs: "uvwxy", colours: ["#2a2b33", "#46474f", "#6b6b74", "#9a9aa4", "#d4d2cc"] },
  brass:  { glyphs: "ABCDE", colours: ["#3a2a10", "#6e4f17", "#a37a24", "#d1a63a", "#f0d070"] },
  blood:  { glyphs: "FGHIJ", colours: ["#3a0f0c", "#5a1410", "#a3271f", "#c9473a", "#e8735c"] },
  bone:   { glyphs: "KLMNO", colours: ["#4f4839", "#7a705a", "#a89c82", "#e4dac4", "#f7f1de"] },
  cyan:   { glyphs: "PQRS",  colours: ["#1d4a52", "#2f8794", "#6fd6e0", "#c4f4f8"] },
  green:  { glyphs: "TUVW",  colours: ["#26421c", "#4a7a30", "#9ac25a", "#d4f090"] },
  violet: { glyphs: "XYZz",  colours: ["#2e1f4a", "#5a3d8a", "#9a77c4", "#d4bff0"] },
  ember:  { glyphs: "1234",  colours: ["#5a1f0a", "#c2501a", "#ff9a2e", "#ffe08a"] },
};
const OWNER_GLYPHS = "5678"; // deep shadow, base, highlight, bright: derived from the player's colour
const BIOME_SLOTS = { ground: "abcde", road: "fghij", rock: "klmno", liquid: "pqrst" };

// Five shades per slot, darkest first. ash, ice, rust and blight match the v1 look; desert and
// factory are new and are not produced by the server yet.
const BIOME_RAMPS = {
  ash: {
    ground: ["#1f1b18", "#2b2723", "#36312c", "#433c35", "#52493f"],
    road:   ["#221d19", "#54483a", "#6a5b49", "#7d6c57", "#94826a"],
    rock:   ["#3a342d", "#5a5147", "#7a6f62", "#a29a8c", "#c8c0b0"],
    liquid: ["#0c0b0e", "#17151b", "#221f29", "#34303d", "#4d4859"],
  },
  ice: {
    ground: ["#2a3136", "#374047", "#46525a", "#55636c", "#63737d"],
    road:   ["#2a3136", "#6d716f", "#8b8f8c", "#a3a7a3", "#bfc3bd"],
    rock:   ["#3f5663", "#5f7a89", "#8aa3b0", "#b3c7d1", "#d6e4ea"],
    liquid: ["#14232d", "#1d3342", "#29485c", "#3a6580", "#6fa6c4"],
  },
  rust: {
    ground: ["#2b160f", "#381e14", "#47281c", "#5e3826", "#754632"],
    road:   ["#2b160f", "#6b4d30", "#8a6440", "#a37a4e", "#be9562"],
    rock:   ["#3e2418", "#62402b", "#8e5a3c", "#b07a55", "#d19c76"],
    liquid: ["#2a0f0c", "#4a1a14", "#6e2a1c", "#964030", "#c0603f"],
  },
  blight: {
    ground: ["#171e13", "#1f2819", "#2b3524", "#3d4a2f", "#4f6040"],
    road:   ["#171e13", "#494630", "#5f5a3c", "#766f4a", "#8f8760"],
    rock:   ["#2d3722", "#4a5733", "#6c7a4a", "#8c9c63", "#aebf84"],
    liquid: ["#0f2410", "#17381a", "#265a26", "#3f8a35", "#8fd24a"],
  },
  desert: {
    ground: ["#6e5233", "#8a6a42", "#a8845a", "#c4a272", "#dcc08e"],
    road:   ["#54402a", "#7a5f3e", "#94764d", "#ad8e61", "#c6a878"],
    rock:   ["#4a3a2e", "#6e5645", "#94785f", "#b89a7e", "#d8bea2"],
    liquid: ["#17454a", "#1f6a70", "#2b8d92", "#5ab5b4", "#a6e0d8"],
  },
  factory: {
    ground: ["#1a1d21", "#23272c", "#2e3338", "#3b4147", "#4a5158"],
    road:   ["#1f1d18", "#3e3a2c", "#5b5238", "#7c6e44", "#a8914f"],
    rock:   ["#2a2220", "#4a3a34", "#70544a", "#96705f", "#be9a82"],
    liquid: ["#0b1a1a", "#11302f", "#1a4a47", "#2f8a6e", "#6af0b0"],
  },
};

// ---- helpers ----
const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
const hex = c => "#" + c.map(v => Math.round(v).toString(16).padStart(2, "0")).join("");
const mix = (a, b, t) => { const x = rgb(a), y = rgb(b); return hex(x.map((v, i) => v + (y[i] - v) * t)); };

// The four owner shades from one player colour.
function ownerRamp(base) {
  const ink = FIXED_RAMPS.ink.colours[0], white = FIXED_RAMPS.white.colours[0];
  return [mix(base, ink, 0.45), base, mix(base, white, 0.35), mix(base, white, 0.65)];
}

// Every glyph must belong to exactly one ramp; checked once at load so a typo fails loudly.
function checkLegend() {
  const seen = new Map(), add = (g, owner) => {
    if (g === "." ) throw new Error("palette: '.' is reserved for transparency");
    if (seen.has(g)) throw new Error(`palette: glyph '${g}' used by both ${seen.get(g)} and ${owner}`);
    seen.set(g, owner);
  };
  for (const [name, r] of Object.entries(FIXED_RAMPS)) {
    if (r.glyphs.length !== r.colours.length) throw new Error(`palette: ramp ${name} glyph/colour mismatch`);
    for (const g of r.glyphs) add(g, name);
  }
  for (const g of OWNER_GLYPHS) add(g, "owner");
  for (const [slot, glyphs] of Object.entries(BIOME_SLOTS)) for (const g of glyphs) add(g, slot);
  for (const [biome, slots] of Object.entries(BIOME_RAMPS)) for (const slot of Object.keys(BIOME_SLOTS))
    if (!slots[slot] || slots[slot].length !== BIOME_SLOTS[slot].length) throw new Error(`palette: biome ${biome} slot ${slot} is wrong`);
  return seen;
}
const LEGEND = checkLegend();

// A resolved palette: glyph -> [r, g, b, 255], for one biome and one player colour.
const variants = new Map();
const DEFAULT_OWNER = "#d8a93c";
function normalise(c) { // "#abc" -> "#aabbcc"; anything that is not a hex colour falls back to the default
  if (typeof c !== "string") return DEFAULT_OWNER;
  if (/^#[0-9a-f]{3}$/i.test(c)) return "#" + [...c.slice(1)].map(h => h + h).join("");
  return /^#[0-9a-f]{6}$/i.test(c) ? c : DEFAULT_OWNER;
}
function variant(biome, ownerColour = DEFAULT_OWNER) {
  ownerColour = normalise(ownerColour);
  const b = BIOME_RAMPS[biome] ? biome : "ash", key = `${b}|${ownerColour.toLowerCase()}`;
  let v = variants.get(key);
  if (v) return v;
  const colours = new Map(), css = new Map(), put = (g, c) => { css.set(g, c); colours.set(g, [...rgb(c), 255]); };
  for (const r of Object.values(FIXED_RAMPS)) [...r.glyphs].forEach((g, i) => put(g, r.colours[i]));
  const own = ownerRamp(ownerColour);
  [...OWNER_GLYPHS].forEach((g, i) => put(g, own[i]));
  for (const [slot, glyphs] of Object.entries(BIOME_SLOTS)) [...glyphs].forEach((g, i) => put(g, BIOME_RAMPS[b][slot][i]));
  v = { key, biome: b, colours, css };
  variants.set(key, v);
  return v;
}

window.SM.Palette = {
  FIXED_RAMPS, BIOME_SLOTS, BIOME_RAMPS, OWNER_GLYPHS, LEGEND, variant, normalise,
  biomes: () => Object.keys(BIOME_RAMPS),
  has: glyph => LEGEND.has(glyph),
};
})();
