# Sanctum Mortis: file manifest

Every file in the project and what it is responsible for. See
[CONTEXT.md](CONTEXT.md) for how they fit together.

"Image" means the file is copied into the Docker image.

## Tree

```
sanctum-mortis/
├── README.md
├── CHANGELOG.md
├── LICENSE
├── tools/
│   ├── generate_audio.py     (optional authoring utility)
│   └── take_screenshots.py   (optional authoring utility)
├── Dockerfile
├── .dockerignore
├── .github/workflows/docker-publish.yml
├── agent/
│   ├── AUDIO.md
│   ├── CONTEXT.md
│   └── MANIFEST.md
├── screenshots/        (5 PNG files)
├── server/
│   ├── __init__.py
│   ├── __main__.py
│   ├── content.py
│   ├── mapgen.py
│   ├── mapgen_v0.py
│   ├── game.py
│   ├── lobby.py
│   └── web.py
├── static/
│   ├── index.html
│   ├── style.css
│   ├── app.js
│   ├── audio.js
│   ├── pixel.js
│   ├── palette.js
│   ├── sprites.js
│   ├── citadels.js
│   ├── terrain.js
│   ├── towers.js
│   ├── units.js
│   ├── effects.js
│   ├── fonts/ (press-start-2p-latin.woff2, press-start-2p-latin-ext.woff2, OFL.txt)
│   └── audio/             (22 original WAV assets)
└── tests/
    ├── __init__.py
    ├── test_game.py
    ├── test_fuzz.py
    ├── test_net.py
    ├── test_browser.py
    ├── bot.py
    └── balance.py
```

## Root

| File | Image | Purpose |
|---|---|---|
| `README.md` | no | How to run, play and deploy. |
| `CHANGELOG.md` | no | What changed in each version. |
| `tools/take_screenshots.py` | no | Optional Playwright script that retakes the five README screenshots against a throw-away server with a sped-up clock. | Two-player campaign driver, tower placer, one function per shot. | none |
| `tools/generate_audio.py` | no | Optional NumPy-based chiptune generator (pulse, triangle and noise channels) for the whole WAV set; not used at runtime or in the Docker image. |
| `LICENSE` | no | GNU GPL version 3. |
| `.github/workflows/docker-publish.yml` | no | GitHub Action that runs the tests, then builds and publishes the Docker image (on `main`, a nightly schedule and `v*.*.*` tags; pull requests run the tests and a build without publishing). |
| `Dockerfile` | n/a | `python:3.13-slim`; copies `server/` and `static/`; makes `/app` readable; runs as user `sanctum`; port 8080; health check on `/healthz`; starts `python -m server`. |
| `.dockerignore` | n/a | Excludes caches, `tests` and `.git` from the build context. |

## `agent/` (documentation only, not in the image)

| File | Image | Purpose |
|---|---|---|
| `AUDIO.md` | no | Audio architecture, asset/event map, future theme-swap guidance and browser test checklist. |
| `CONTEXT.md` | no | Requirements, decisions, status, architecture, rules, protocol, recipes, known issues. |
| `MANIFEST.md` | no | This file. |

## `screenshots/` (documentation only, not in the image)

Taken by `tools/take_screenshots.py` for v2.0.0, from real play at a sped-up game clock, so wave and requisition numbers are
whatever the session reached. They show the pixel renderer and interface.

| File | Shows |
|---|---|
| `01-login.png` | Name entry screen. |
| `02-war-room.png` | Room before the battle starts. |
| `03-battle.png` | Two players defending against a wave. |
| `04-defeat.png` | End-of-battle panel. |
| `05-phone-layout.png` | 390 px wide layout. |

## `server/` (Python, standard library only)

| File | Image | Responsibility | Main contents | Imports from project |
|---|---|---|---|---|
| `__init__.py` | yes | Marks the package and holds the version. | `__version__` | |
| `__main__.py` | yes | Entry point. | `main()`: reads `HOST` and `PORT`, starts the server and housekeeping, logs the version, shuts down on SIGINT or SIGTERM. | `__init__`, `lobby`, `web` |
| `content.py` | yes | All balance data. Edit here to tune. | Constants (players, lives, money, timers, strike, difficulties); `TOWERS` (base stats plus speed and power tracks), `TROOPS`, `ENEMIES`, `WAVES`, `PVP_*`; `tower_stats()`, `troop_stats()`, `upgrade_cost()`, `wave_hp_multiplier()`, `pvp_wave_hp_multiplier()`, `player_scaling()`, `income_multiplier()` (`SMALL_GAME_INCOME`). | none |
| `mapgen.py` | yes | Entry point for battlefields; picks the generator version a seed belongs to. | `generate(seed=None, options=None, players=None)`, `new_seed()`, `GENERATORS`, `SPAN`, `MAX_SEED`; `clean_options`, `SIZES`, `OPTIONS`, `BIOMES` and the tile characters come from the newest generator. Seeds carry the version: generator N owns seeds from N * 2^31. | `mapgen_v0` |
| `mapgen_v0.py` | yes | **Frozen.** Version 0 of the map generator: the maps every seed made so far. Never edit; copy it as the next version. | `generate`, `clean_options`, `SIZES`, `OPTIONS`, `new_seed()`, tile characters, `BIOMES`, lattice walk (`_walk`, `_lanes`, `_branch`), PvP (`_try_network`, `_finish_pvp`, `_claims`, `PVP_SPEC`). | none |
| `game.py` | yes | Authoritative simulation. No I/O, no clock. | `Game` (actions: `build`, `upgrade` (speed or power track), `sell`, `set_mode`, `gift`, `strike`, `call_wave`, `send_troop`, `upgrade_troop`, `add_player`; `tick(dt)`; `snapshot()`; `drain_events()`), `Player`, `Tower`, `Enemy`, `Rejected`. | `content`, `mapgen` |
| `lobby.py` | yes | Names, rooms, protocol, real-time loop. | `Lobby` (`connect`, `disconnect`, `receive`, `_dispatch`, `_hello`, `housekeeping`), `Room` (`start`, `_run`, `broadcast`, `_compact` (changed-only state), `_note_work`), `Session` (rate limit), `clean_name()`. | `content`, `game` |
| `web.py` | yes | HTTP and WebSocket on asyncio. | `Server.handle`, `WebSocket` (framing, ping, limits, permessage-deflate), `FILES` and `AUDIO_ASSETS` static whitelists (served with ETag and gzip), `accept_key()`, `encode_frame()`, `negotiate_deflate()`, `unmask()`. | `__init__` (given a `Lobby`) |

## `static/` (browser client, no build step)

| File | Image | Responsibility | Main contents |
|---|---|---|---|
| `index.html` | yes | Page structure. | Sections `login`, `lobby`, `room`, `game`; HUD, canvas, sidebar, end panel, toast, reconnect overlay; audio settings; difficulty options; key help. Element ids are referenced by `app.js` and `audio.js`. |
| `style.css` | yes | Appearance and layout. | Theme variables in `:root`; layout; audio controls; narrow-screen rules below 800 px. |
| `app.js` | yes | Game client. | Networking (`connect`, `retry`, `send`, `handle`); screens (`show`, `renderRooms`, `renderRoom`, `addChat`); HUD (`updateHud`, `renderSelected`, `renderAllies`, `renderEnd`); input (armoury, tabs, keys, pointer); art (`paintTerrain`, `drawCitadel`, `drawLiveCitadel`, `drawTower`, `drawTroop`, `drawEnemy`); effects (`addEffect`); semantic audio events; render loop (`frame`). |
| `audio.js` | yes | Browser audio manager. | Web Audio unlock/loading; music crossfades and cues; SFX throttling/voice limits and stereo panning; master/music/effects buses; saved per-browser settings. See `AUDIO.md`. |
| `pixel.js` | yes | Pixel rendering foundation. | `PX` (16 buffer pixels per tile), `fitScale` (whole-number scale when it fills 80% of the fit, else the exact fit), `blit` (nearest-neighbour copy; fractional scales go through a whole-number stage then a smooth shrink), drawing helpers `px`, `rect`, `frameRect`, `pixelLine`, `pixelDisc`. Exposed as `window.SM.Pixel`. |
| `palette.js` | yes | Master palette. | Glyph legend (fixed ramps, four biome slots `ground` `road` `rock` `liquid`, four owner glyphs `5678`), `BIOME_RAMPS` for ash, ice, rust, blight, desert and factory, `variant(biome, ownerColour)`, a load-time check that no glyph is used twice. Exposed as `window.SM.Palette`. |
| `sprites.js` | yes | Sprite format and loader. | `define` (rows or frames, optional south-east `diag`, `rotates`, `fps`), `get`, `draw`, `frameAt`, `preview`; bakes each sprite once per biome, player colour, frame and facing. Reference sprites `sentry` and `cultist`. Exposed as `window.SM.Sprites`. |
| `citadels.js` | yes | Seeded citadel generator. | `SM.Citadels.canvas(biome, owner, seed)` returns a 46 px picture, the same size and middle as the original citadel; `design(seed)` returns the parts the seed picked. The same seed gives the same citadel everywhere. Add a part style rarely: it changes what old seeds make. |
| `terrain.js` | yes | Terrain painter. | `SM.Terrain.render(map, {seatColour, citadelColour})` returns `{base, water, deck}` pictures at 16 px per tile (water is 3 frames or null, deck is null when there are no bridges); `drawCitadel(g, tx, ty, colour, biome, design)` (design is `"classic"` or a seed), `citadelPicture(biome, colour, design)` and `drawGate`. Tile characters `.` `#` `x` `*` `~` `=`. Per-biome props in `OBSTACLES`, bridge styles in `DECKS`. Pure functions of the map and its seed. |
| `towers.js` | yes | Tower art. | `SM.Towers.draw(g, kind, x, y, ranks, angle, owner, time, broken, biome)` (x, y in tile units, ranks `[speed, power, range]`), `canvas(kind, opts)`, `kinds`. One painter per kind in `HEADS`; `ANIM` gives frames and speed; aiming kinds are in `AIMS`. Baked and cached per kind, owner, facing, barrels, frame, ranks and biome. |
| `units.js` | yes | Enemy and troop art. | `SM.Units.draw(g, kind, x, y, angle, time, id, owner, fit)`, `bar(g, x, y, hp, big)`, `status(g, x, y, flags, time, id)`, `canvas`, lists `enemies` and `troops`. One painter per kind in `PAINT`; `BIG` kinds are 32 px, the rest 16. Baked per kind, owner, facing and walk frame. |
| `effects.js` | yes | Effects, overlays and the in-world bitmap font. | One function per effect, all in tile units and all in solid palette pixels: `shot`, `beam`, `flame`, `lob`, `chain`, `boom`, `mark`, `die`, `pulse`, `fall`, `hit`, `flash`; overlays `range`, `ringAt`, `line`, `drawClaims`, `citadelLabel`; text `text`, `textPx`, `textWidth`, `GLYPHS` (3 x 5, capitals). Effects take `k` from 0 to 1 and fade by dithering. |
| `audio/*.wav` | yes | Original local chiptune assets. | Two looping music beds (D minor, dark and sparse), victory/defeat cues and 18 UI/gameplay effects; mono effects, stereo music. Filenames are served via `AUDIO_ASSETS` in `server/web.py`. |

## `tests/` (standard library `unittest`)

| File | Image | Purpose |
|---|---|---|
| `__init__.py` | no | Marks the package. Empty. |
| `test_game.py` | no | 65 tests: map determinism and lane integrity over 500 seeds, PvP map validity; build rules; repair pricing and every curse (`CurseTests`); player colours; ownership and leaving; gifting; orbital strike; defeat; scaling and the small-game income bonus; PvP troops, falls and wins; `RegressionTests` for each bug that was found and fixed. |
| `test_fuzz.py` | no | 5 seeded tests, about 11 s: random co-op, endless and PvP games, and 8,000 hostile or random protocol messages through the lobby. They check rules rather than outcomes: no crash; no negative or non-finite requisition; no tower on the road, on a rival's ground or on another tower; a refused action changes nothing; gifts conserve money; every snapshot is strict JSON; the server only sends message types `app.js` knows. A failure names the mode, seed and step; `play_randomly(mode, seed)` replays it. One test plants damage to prove the checker can fail. |
| `test_net.py` | no | 22 tests against a real server on a local port, with a minimal WebSocket client: static files and path traversal; name rules; shared host options, private-room passwords, solo rooms and colour choice; shared battle, rejoin and new map; changed-only state and late joiners; WebSocket compression both ways and oversized compressed input; ETag, 304 and gzip; extension negotiation and unmasking; joining a finished battle; hostile input; ping. |
| `test_browser.py` | no | 14 tests in headless Chromium against a real server: buffer and canvas sizes, scale following the window, whole-number scale on a sharp screen, sprite loader (player colour, 8 facings, animation frames, biome palettes), terrain painter (water frames, bridges, determinism, unknown tiles), tower sprites (facings, animation, ranks, owner colour, broken state), unit sprites (sizes, walk frames, facings, owner colour, bars, status marks), effects (every effect draws, only solid pixels, the bitmap font), pixel UI (font loads, square corners, no sideways overflow at desktop and phone widths, font files served), the tower panel (drag, reset on a new click, kept inside the field, dock and float from Settings, remembered choice, docked by default on small screens and right under the battlefield), and the side panel (player list directly above the chat and stationary when things open above it). Skipped when Playwright or a browser is missing; `SANCTUM_SHOTS=<dir>` saves screenshots. |
| `bot.py` | no | Computer player used by tests and balancing: `play(seed, players, strikes, build, dt)`, `best_tile()`, `BUILD_ORDER`. |
| `balance.py` | no | `python -m tests.balance`: veteran win rates for 1, 2, 4 and 6 players. |

## Where to change things

| To change | Edit |
|---|---|
| Numbers: costs, damage, health, waves | `server/content.py` |
| Rules and combat behaviour | `server/game.py` |
| Map shapes | `server/mapgen.py` |
| Messages, rooms, identity, accounts | `server/lobby.py` (and `static/app.js`) |
| Served files, connection limits | `server/web.py` |
| Music, effects and audio behavior | `static/audio.js`, `static/audio/`, `agent/AUDIO.md` |
| Look of units and battlefield | `static/app.js` |
| Menus and layout | `static/index.html`, `static/style.css` |
| Container | `Dockerfile` |

## Not in the project

There is no `requirements.txt` (no third-party runtime packages) and no database. The project now includes original WAV assets under `static/audio/`; they are served locally and need no external service. The unit tests need nothing beyond Python. Browser testing during the first build used
Playwright through a throwaway script that was not kept.

