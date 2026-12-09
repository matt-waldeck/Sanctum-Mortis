# Sanctum Mortis v2.0.0: graphics foundation spec

Step 1 of the graphical rework. Stack stays Python (server) and JavaScript (client). Art direction is a looser "8-bit inspired" pixel style: about 8 colours per sprite, shading and some dither, not strict NES.

## Render buffer

- Internal resolution is 16 px per tile, so the buffer is `map.w * 16` by `map.h * 16`.
- The buffer is drawn with smoothing off. The visible canvas shows it scaled up with `image-rendering: pixelated`.
- The scale is the largest whole number that fits the field. Any leftover space is letterboxed in the panel colour, so pixels stay square.
- All world coordinates stay in tile units, as now. The renderer rounds to whole pixels only at draw time, so the server and protocol never see pixels.
- Mouse picking converts through the same scale and is checked against the existing build, select and strike logic.

## Palette

- One master palette of about 48 colours, grouped into ramps: ground and stone, brass and gold, steel, blood red, bone, cyan (speed studs, obelisk and lance glow), green (range studs, health), and violet (storm).
- Each biome swaps a small set of ground, road and rock slots. Ash, ice, rust and blight stay as they are, and a fifth biome later means adding one row.
- Player colours are a palette-remap slot, so the existing 12-swatch picker maps onto it directly.

## Sprite format

- Each sprite is an array of 16 strings, one character per colour. Sprites live in a new `static/sprites.js`.
- Facings are snapped to 8 directions for turrets and units. To keep the file small, a sprite stores one or two facings and the loader generates the others by mirroring and rotating in 90° steps, with hand-drawn diagonals only where needed.
- Animation is 2 to 4 frames per sprite, picked from `time`. That covers walk cycles, the pyre flame, the obelisk pulse and the tithe coins.
- Sprites are baked once into offscreen canvases per palette variant, so drawing in the frame loop is just `drawImage`.

## Drawing helpers

- `poly`, `disc` and `line` are replaced by pixel-aware helpers (`px`, `rect`, `pixelLine`) for the effects work in step 5.
- The terrain bake keeps its offscreen canvas and seeded RNG, so scenery still looks identical for every player.

## Files touched

- `static/app.js` changes in `resize`, `paintTerrain` and the `draw*` functions. Everything related to state, input and HUD stays as it is.
- New `static/sprites.js` and `static/palette.js`, added to the `FILES` whitelist in `web.py`. The Dockerfile already copies all of `static`.
- No change to the server rules, the protocol, or the audio.

## Test

- A headless Chromium smoke test that loads a game, checks the buffer size and scale, and fails on any console error. It goes into `tests/` and stays in the repo.

## Open decisions

1. **Pixel font.** For the UI step, embed an open-licence pixel font (such as Press Start 2P or a similar OFL one) as a local file. The "no external assets" rule would become "no external requests", which is what matters on an isolated LAN. The alternative is a system monospace font with chunky styling: lighter, but less authentic.
2. **Scale on small screens.** On phones the whole-number scale can drop to 1x or 2x, which makes the map small. Allow a fractional scale below a threshold rather than letterbox a lot: a slight loss of pixel purity in exchange for a playable map.

Default if not overruled: embedded font and the fractional fallback.

## Build order

1. Foundation: low-res buffer, palette, sprite format and loader, scaling and resize logic.
2. Terrain: ground tiles, roads, ruins, relic tiles, gates and citadels, per biome.
3. Towers: all 7 types, upgrade pips as pixel studs, broken state with pixel smoke.
4. Enemies and troops: every type, walk frames, health bars.
5. Effects: shots, beams, flames, explosions and the orbital strike as pixel particles.
6. UI and CSS: HUD, panels, popups, lobby, curses window, Settings, end screens.
7. Audio: 8-bit chiptune WAVs, following the workflow in `AUDIO.md`.
8. Release: new screenshots, README and CHANGELOG, version bump to 2.0.0.
