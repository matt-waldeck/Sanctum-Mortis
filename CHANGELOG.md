# Changelog

## 2.0.0 (2026-12-23)

The pixel-art release. Everything you see and hear is new: the battlefield, towers, enemies, effects, interface and sound are drawn
and synthesised in code, in one dark pixel style, with no image or audio files made outside the project. Game rules and
balance are unchanged, so 1.3 and 2.0 play the same. The network protocol moves from 6 to 8 (see the efficiency and citadel items below), and
the server sends far less data.

- **Interface polish.** The login panel's stepped arch now carries the same triple border as every other panel (it is built from four
  layered arches, because a clip-path cuts a normal border off). The map info dropdown keeps World type, Size, Difficulty, Host and Seed
  in fixed places and lists active curses last, as name and description, like the shortcuts list. The room's dropdowns (difficulty,
  battlefield, mode, privacy) are drawn by the game instead of the operating system; the real `<select>` stays underneath, invisible, so
  nothing that listens to it changed, and arrow keys, Enter and Escape work. In the tower panel every button is one column with an even
  gap, and each shortcut sits at the right-hand end of its button. In PvP, names over citadels are hidden by default (the health bar
  stays); Settings has "Show names over citadels", saved in this browser.
- **Upgrade ranks are easier to read.** A tower with any upgrade now shows a dark gauge along its bottom edge: three rows of separate bars,
  one bar per rank, damage in red, speed in cyan and range in green, with unbought ranks dim. The colours are fixed, so they read the
  same on every owner colour and biome. In the upgrade panel each button shows rank pips in the same colours: filled for ranks bought,
  an outline for the rank the button buys next.
- **Buttons keep their size when pressed.** The pressed look used to change a button's padding, which only kept the size for buttons with
  the default padding; primary buttons, the upgrade buttons and others grew or shrank when clicked. A pressed button now flips its bevel
  and shades its top without touching its box.
- **Seed option.** The war room has a Seed row (host types, everyone else reads it). Empty means a new random map each battle, as before.
  A seed is a whole number up to the server's limit (2147483647 today; it is sent in the welcome as `maxMapSeed`), so any seed shown
  under the map info can be typed back in. The same seed, battlefield size and mode always make the same map (in PvP, with the same number of players). The server
  refuses anything else, and `start` can carry a seed for one battle like its other options.
- **The gauge only shows tracks a tower has.** A Tithe Shrine shows one row, a Null Obelisk two, instead of dim slots for upgrades they
  can never buy. (The upgrade panel already left those buttons out.)
- **Map seeds are versioned.** A seed someone saves makes the same map for ever, however the game changes. The map generator is now a
  list of frozen versions: `server/mapgen_v0.py` is the generator exactly as it was (every existing seed still makes the same map,
  checked against 144 maps before and after), `server/mapgen.py` routes a seed to the version that owns it, and a new version is a
  copy of the newest. The version is part of the seed number, so reusing a seed is all it takes. Fingerprints of real maps in
  `tests/test_mapgen_versions.py` fail if a shipped version is ever edited.
- **Generated citadels.** Every defender can have a citadel made from a seed (`static/citadels.js`): the seed picks the floor, the four
  corner towers, the keep, an emblem, a door, the materials and the roof colour, so the same seed gives the same citadel on every
  machine. Each keeps the original's footprint, its owner-coloured border and owner-coloured pennants, so whose citadel it is still
  reads at a glance. "Your citadel..." in the war room opens a window with a large preview, a seed box, and Random, Original and
  Automatic buttons. Automatic means a different random citadel for every seat in PvP, made from the map seed so a replayed map brings
  the same ones back, and the original citadel in every other mode. Outside PvP there is one shared citadel and it follows the host's
  choice. The choice is kept in the browser and sent again on joining a room; the map info shows the seed of your citadel in the
  battle, so a random one you like can be reused. New `citadel` message and `citadels` field in `room`; `map.designs` lists what each
  citadel looks like; the protocol is now 8. **Seeds carry the generator's version**, so they keep making the same citadel when new
  tower or keep styles are added later: the generator is a list of frozen versions and a test fails if a shipped one is edited.
- **Pixel renderer foundation (step 1 of the graphics rework).** The battlefield is now drawn into a fixed low-resolution buffer,
  16 pixels per tile, and scaled up to the screen without smoothing. The scale is the largest whole number that fills at least
  80% of the space the map could take; otherwise (small windows, or a whole number that would leave a wide border) it uses the exact
  fit, shown crisply by blowing the buffer up to the next whole number first. The terrain is painted once per map instead of on every
  resize. Pointer picking, popups and the server are unchanged. Existing entity art is still the v1 vector drawing, now drawn at 16 px
  per tile, until the terrain, tower and enemy steps replace it with sprites.
- **New client files.** `pixel.js` (buffer size, scale fitting, blit, pixel drawing helpers), `palette.js` (master palette: 62 glyphs
  in fixed, biome and player-colour ramps; six biome ramp sets, including desert and factory, which the server does not generate yet) and
  `sprites.js` (text-grid sprite format, 8 facings from east and south-east art, frames, per-palette baking cache, two reference sprites).
  All three are on the static whitelist and are versioned by `?v=` like the others.
- **Terrain in pixels (step 2).** New `terrain.js` paints the whole battlefield tile by tile: mottled ground and craters, roads
  with lit and shaded edges and rounded corners (drawn from the map's `#` tiles), ruins, relics, gates, and the citadel. Water (`~`)
  has a wobbling shoreline that flows across tile borders and a 3-frame shimmer; bridges (`=`) draw over it as planks, or riveted
  plating in the factory biome. The server does not send water or bridges yet, but the painter renders them from any map, which is how
  they are tested. Props come from per-biome lists (`OBSTACLES`), so desert (dunes, spires) and factory (machine stacks, pipes) already
  have their own. Claims are tinted with a dither instead of alpha. Painting a large map takes about 80 ms, once per battle.
- **Towers in pixels (step 3).** New `towers.js`: each of the seven towers is one 16 x 16 picture, an octagonal plate with an
  owner-colour rim, the tower's head, and upgrade studs (gold power, cyan speed, green range, up to three each). Sentry, pyre, mortar
  and lance have eight facings drawn in code, so barrels stay clean pixel lines at every angle (the sentry grows a third barrel at
  speed + power 3, as before). The pyre flame, obelisk pulse, storm arms and tithe coins animate. Broken towers are dimmed, crossed out
  in red and smoking. Pictures are baked once per kind, owner, facing, frame and ranks. The armoury icons use the same art.
- **Enemies and troops in pixels (step 4).** New `units.js`: all six enemies (cultist, skitter, brute, husk, choir, boss) and five
  troops (conscript, outrider, zealot, legionary, walker) are drawn in code with four walk frames and eight facings, a dithered
  shadow, and the owner's colour on troops. The boss and walker are 32 x 32, the rest one tile. Units are drawn at whole pixel
  positions, so movement is crisp. Health bars are pixel boxes with a lit top row, and slowed (dithered cyan ring) and burning (flame)
  marks are pixel art too. The troop icons in the armoury use the same art, shrunk to fit.
- **Effects in pixels (step 5).** New `effects.js`: tracer shots, the lance beam, pyre flames, mortar shells (with a shadow that runs along
  the ground), storm lightning, explosions that burn from white to ember to ash, the orbital strike column and its closing warning circle,
  death sparks, breakdown and repair rings, citadel hits and falls, and the red frame when an enemy gets through. Nothing is alpha-blended
  any more: effects fade by dithering and shrinking, and every pixel is solid. Range and blast circles are a one pixel ring over a light
  dither, cached per size. The ground you can build on in PvP is tinted with a dither layer.
- **Bitmap font for in-world labels.** `effects.js` carries a 3 x 5 pixel font (capitals, digits and a little punctuation) with an ink
  outline. Citadel names, "(fallen)" and the floating damage numbers use it, so they are crisp at every scale and need no font file.
  Citadel health bars are pixel boxes like the unit ones. The old vector helpers `disc`, `line`, `poly` and `seeded` are gone from `app.js`.
- **Pixel UI (step 6).** `style.css` is rewritten: Press Start 2P everywhere (embedded from `static/fonts/`, SIL Open Font License, licence
  text beside it; no external requests), text sized on the font's 8 pixel grid (8px, 16px, 24px), square corners, bevelled buttons that
  press down, notched panels with a double border, hard-edged shadows, pixel checkboxes and sliders, and a stepped arch on the login
  screen. Colours come from the game palette. Armoury icons are drawn at 32 x 32 (a whole-number zoom of the 16 pixel art) and shown
  unsmoothed. The sidebar is wider (328 px) to fit the font. Phones work: the battle screen stacks, and the map uses a fractional scale.
  The upgrade arrow in tower popups is now a character the font has.
- **Shared drawing kit.** `pixel.js` gains `blob` (a pixel disc) and `localFrame` (draw in a unit's own forward/sideways axes),
  now also used by `towers.js`.
- **Browser smoke test.** `tests/test_browser.py` starts the real server, enters a battle in headless Chromium and checks the buffer, the
  scale rules and the sprite loader. It skips itself when Playwright or a browser is not installed.
- **Chiptune audio (step 7).** All 22 sounds are rebuilt as 8-bit chiptune by `tools/generate_audio.py` (pulse, triangle and noise channels,
  16 volume levels, 60 Hz stepped envelopes and pitch slides), dark, simple and gritty to fit the pixel art. The war-room loop is 32 s of
  slow triangle bass, a thin pulse dirge and a dotted-echo arpeggio at 60 BPM in D minor; the battle loop is 30 s at 128 BPM with driving
  triangle eighths, kick, snare and hats, and a lead riff that comes in after four bars. Victory resolves to a D major chord, and defeat is a slow
  descent. Effects keep their names and are matched to the old set's loudness, so the mix and sliders behave as before. Effects are now mono
  and music stereo, and the set is about a fifth smaller (about 6.7 MB, was 8.5 MB). `audio.js` and the server whitelist are unchanged.
- **New screenshots (step 8).** All five README pictures are retaken with the pixel renderer, interface and chiptune-era HUD, by the new
  `tools/take_screenshots.py` (headless Chromium, a two-player campaign with a simple tower placer, and a sped-up game clock that
  applies to that script only). The version is now 2.0.0.
- **Tower panel and side panel.** The panel that opens when you click a tower (stats, upgrades, repair, targeting, dismantle) is no longer
  stuck over the battlefield. Drag it anywhere by its title or any empty part of it; it stays inside the battlefield, and goes back to
  its default spot beside the tower each time you click a tower. Settings has a new "Tower panel" section with a "Dock it in the side
  panel" toggle that moves the same panel into the empty space in the side panel instead. The choice is saved per browser; with no choice
  made, screens up to 800 px wide start docked, directly under the battlefield. The player list now sits directly above the chat as one
  block anchored at the foot of the side panel, so it no longer jumps when a build description or a tower panel opens or closes above it
  (that box now uses the free space and scrolls if the window is very short). The chat log is a little shorter (120 px) to leave room.
  Five new browser tests cover dragging, resetting, docking, the player list staying put, and the small-screen layout (106 tests in all).
- **Network efficiency.** A 4-player PvP battle to wave 60 used about 0.69 GB an hour across the four players; it now uses about 0.07 GB
  (measured by replaying the same bot match through the real WebSocket code). **The protocol is now 7** (it was 6 in 1.3.0), so a browser
  tab left open on an older build shows the red "reload" banner until refreshed. The pieces:
  - **Changed-only state.** The server used to send every player the whole battle state 10 times a second, and about 70% of it was the
    tower list, which almost never changes. Now `towers` is sent only when a tower is built, upgraded, sold, broken, repaired or has its
    targeting changed, and `players`, `curses` and `costMult` only when they change. Turret facings travel as a small `aim` list of
    `[tower id, octant]` for the turrets that turned (the sprites only have eight directions, so nothing visible is lost). The client
    keeps the last value of whatever was left out. Anyone joining or reconnecting still gets the whole state first. Average state
    message: 4.8 KB down to 1.5 KB.
  - **WebSocket compression.** The server now negotiates `permessage-deflate` (RFC 7692) with no context takeover, so a broadcast is
    compressed once and the same bytes go to every player in the room. It also accepts compressed messages from clients, with the same
    size limit applied after inflating. Clients that do not ask for it get plain frames. With both changes, state traffic is about 10%
    of what it was. If a reverse proxy strips `Sec-WebSocket-Extensions` the game still works, at about 0.22 GB an hour.
  - **Cheaper page loads.** Static files now carry an `ETag`, so a reload revalidates with a 304 instead of downloading the scripts, fonts
    and 6.7 MB of audio again, and text files are served gzipped to browsers that accept it.
  - **Server log.** Each battle now ends with a line giving the number of ticks, average and worst work per tick, and the kilobytes of
    state sent; each connection logs how much it was sent when it closes; a tick that takes more than 30 ms of its 50 ms budget is logged
    (at most once every ten seconds per room), with the wave, enemy count and tower count, so a real CPU spike can be traced.
  - **Faster unmasking** of incoming WebSocket messages (whole message at a time instead of byte by byte).
  - **Looked at and left alone: combat code.** A spatial index for tower and splash range checks gave identical results but only
    about 5% less tick time even in a stress run with hundreds of troops (a tick costs 0.2 to 0.9 ms against a 50 ms budget), so it
    was not kept.
  - Tests: 101 (was 94). New tests cover changed-only state, joining mid-battle, compression in both directions, oversized compressed
    input, ETag and gzip, extension negotiation and unmasking. The test client now merges state the way `app.js` does.
  - `tools/take_screenshots.py` merges changed-only state too, and the screenshots were retaken after this work.

## 1.3.0

- **Browser audio.** Added a standalone Web Audio manager with local master/music/effects controls, persistent per-browser settings, phase-aware looping music, and victory/defeat cues. Added original gothic-industrial music and gameplay/UI effects, driven by existing server gameplay events. Audio assets are served from the existing static web server and are included in the Docker image; no new runtime dependencies or external audio services are required.

- **Settings window.** The audio panel is now a proper Settings window in the middle of the screen. In battle the bottom of the sidebar has
  two buttons, **Leave Game** and **Settings**; on the login, lobby and room screens a floating Settings button opens the same window.
  It holds only audio for now and has room for more. (Also fixed the audio sliders' malformed `<output>` tags.)
- **Room screen.** The pre-battle screen now has three parts: the title on top, the game options on the left (a list of
  dropdowns) and the defenders with the chat beneath them on the right. Begin and Leave sit at the foot of the
  options; players see the same list as plain text with a single Leave button in the same place. The options now live on
  the server, so everyone sees what the host picks as they pick it, and Begin uses them.
- **Privacy.** A new option: Public (as before), Private (the host sets a password; the lobby list shows a lock and
  asks for it before joining) or Solo (not listed, nobody else can join). A player who was already seated in a
  running battle can still reconnect to a solo room. Choosing Solo leaves the people already in the room alone, but
  beginning a battle in a solo room sends everyone except the host back to the list (PvP is refused there).
- **Protocol 6.** New `settings` command; `join` takes an optional `password`; `room` carries `settings` and `locked`;
  `rooms` entries carry `locked` and leave out solo rooms. The PvP option now reads "PvP (2 to 6 players)".
- **Repairs cost more.** A repair is now 20% of the tower's price (was 15%) plus 25% of everything spent on upgrades,
  so it grows with the tower: a fully upgraded Tithe Shrine costs 74 to repair (was 14) and a Storm Reliquary 322 (was 30). A repair is still always
  cheaper than selling and rebuilding. The price travels in `state` (the last entry of each tower, 0 unless it is broken).
- **Curses.** A "Curses" row in the room options shows how many are active, with an "i" that lists the active ones and what they do
  (for everyone). The host's "Choose..." button opens a window with one checkbox per curse, each with its own "i". The first is **Unmending**: broken towers cannot be repaired, only
  dismantled and rebuilt. Active curses show in the battle's world info and in a broken tower's popup. New `curses` field
  on `settings`, `start`, `room` and `state`.
- **Six more curses**, strengths named in `content.py` (`CURSE_*`): **Restless Dead** (wave enemies walk 30% faster),
  **Thick Blood** (2x enemy health, bosses too), **Rotting Iron** (5% chance per tower per wave to break down, instead of 1%),
  **Tarnished Spoils** (kills pay 75%; wave-clear bonuses are unchanged), **Abomination's March** (every wave gets a boss,
  waves that already have one are unchanged) and **Ruinous Toll** (upgrades and repairs cost 2x, troop upgrades too).
  Prices under the Toll travel as `costMult` in `state`. A tower now also keeps its list-price value (`listed`), so a repair
  is exactly 2x the normal price under the Toll, while dismantling still refunds a share of what was actually paid.
- **Player colours.** Each player picks their colour in the room from a fixed palette of 12 (click your own dot for a
  popout of swatches; colours another player holds are greyed out). New players get the first free one, as before, and the choice
  holds for the whole battle, including for someone who drops out and comes back. New `colour` command; `room` carries
  `colours`, each player in `state` carries `colour`, and the welcome carries the `palette`.
- Tests: 85 (was 68), including privacy and options over a real socket and the fuzzers sending hostile `settings`.

## 1.2.1

- **Breakdowns.** When a wave begins, each tower has a 1 in 100 chance to break down (obelisks and
  shrines too). A broken tower does not fire, slow or earn until repaired, and cannot be upgraded.
  Repair costs 15% of the tower's purchase price and keeps its upgrades; replacing it would lose at least
  30% of its price plus every upgrade. Others may repair an absent co-op player's tower, never a rival's.
- **Tower popup.** Clicking a tower opens a popup beside it with its current stats, a Repair button (only
  while broken), the speed, power and range upgrades, targeting and dismantle. The sidebar no longer shows
  tower details (build and troop details stay there). `F` repairs the selected tower.
- **Small changes.** The top-left labels now read "Citadel Integrity" and "Requisition Credits". The "+50" beside
  an ally's name is a "Send..." button that opens a dialog to type how many credits to send. Enter jumps
  straight to the chat box, even right after clicking a button, and Esc leaves it. On Martyr the pause
  between waves is 8 seconds instead of 15.
- **UI.** The map info dropdown now also shows the difficulty and the host, and a `?` beside it opens a
  list of every keyboard shortcut (PvP ones only in PvP). The Leave button and chat sit at the
  bottom of the side panel, and the chat window is taller.
- **Small-game income.** Co-op bounties and wave-clear bonuses are multiplied by 1.25 for a lone player and
  1.12 for two (`content.SMALL_GAME_INCOME`; PvP and 3+ players unchanged). Income per player was already
  equal at every player count, but a lone defender faces more enemy health per player and has no allies'
  towers to lean on. Bots, seeds 100-123: solo 13 of 24 wins before, 23 of 24 after; two players 23 of 24.
- **Fixes.** An expired burn no longer leaves its damage rate on the enemy, so a weak Pyre cannot re-ignite
  it at an old, stronger rate, and the fiercest flame keeps the kill credit. Plague Cantor healing now scales
  with the Cantor's own health (difficulty, player count and the PvP curve; before, PvP Cantors out-healed
  their gentler health), and a Cantor no longer heals a rival's troops. In co-op, a wave's bounties go only to
  players who were online when it began, so dropping out and slipping back in no longer pays solo-sized
  waves at full rates. In PvP, enemies and troops heading for a citadel that has fallen stand down instead of
  holding the wave open. The requisition readout no longer counts broken Tithe Shrines. The Docker workflow
  now runs the tests first. Bots, same seeds: win rates unchanged (solo 23 of 24, two players 23 of 24,
  four players 11 of 12).
- **Fuzz tests** (`tests/test_fuzz.py`). Random play in all three modes and 8,000 hostile protocol messages,
  checked against the rules rather than outcomes. Verified by planting thirteen bugs in the server
  (overspending, building on the road or on rival ground, stacked towers, surviving towers of a fallen
  player, NaN strikes, negative lives, money created or stolen by a gift, a refused build that still
  charges, and one of the fixes above undone). One turned out to be harmless (a finite strike off the map);
  the other twelve are all caught by the suite, nine of them by the fuzzers. Planting them found a blind spot
  (NaN strikes were almost never sent), which is now covered.

## 1.2.0

- **PvP mode.** The host can choose PvP (2 to 6 players, last citadel standing). Every player has a
  citadel of their own (100 health), all joined by one random road network. Two gates act as
  wave generators and keep sending ordinary enemies at every living citadel, so there is always
  fodder to kill for requisition. Kills pay only the player whose tower or strike made them.
  Players build only on their own tinted territory (equal ground for everyone). A fallen citadel
  takes its towers with it; the last standing wins. No gifts, no joining a running battle.
- **Troops.** In PvP a Towers / Troops tab appears above the armoury (`~` switches). Pick a troop
  with `1`-`5`, then click a rival's citadel: each click sends one troop down the road.
  Faster troops hit softer: Penal Conscript, Dust Outrider, Ash Zealot, Iron Legionary, Bastion
  Walker. A troop that lands takes citadel health and pays its sender a requisition bonus; a
  defender who kills one earns a bounty. Your towers never shoot your own troops.
- **Upgrade tracks.** Every tower upgrade is now a separate track, three ranks each: speed (fire
  rate), power (damage) and range (towers with a range). Troops have speed (march speed) and power
  (health). Keys `S`, `P` and `R` replace `U`. Obelisks (slow, range) and Tithe Shrines (income only)
  have fewer tracks; splash radius and chain length no longer grow. Troop upgrades are per troop type
  and apply to troops sent afterwards. Co-op was re-checked against the bots (solo 14 of 24 wins
  against 16 before, four players 6 of 6); the top end is higher, so there is more to spend money on.
- **Protocol 5.** Tower entries in `state` are `[id, kind, x, y, speed, power, owner, mode, angle, invested, range rank, broken]`;
  enemy entries gain a sender seat (-1 for wave enemies); `upgrade` takes a `track`; new `send` and
  `upgrade_troop`; new `repair` command; new `hit`, `fall`, `broke` and `fixed` events.

## 1.1.0

- **Battlefield size.** The host chooses a small (21 x 15), medium (27 x 18) or large
  (36 x 24) battlefield before the battle. Lane length, scenery and hallowed ground scale
  with it. Medium is the original map, and existing seeds still produce the same maps.
- **Endless mode.** The host can choose Endless instead of the 20-wave campaign. Waves keep
  coming with a boss every fifth wave until the citadel falls; the end screen shows waves
  cleared and the best this session.
- **Tithe Shrine**, a seventh emplacement (key `7`). It deals no damage and pays its owner
  requisition every second while they are online.
- **World details.** The top bar shows only the world name; click it for the world type,
  size and seed.
- **Protocol and caching.** `start` accepts `mode` and `map` options. The page requests
  versioned script and style URLs, and the client warns if its `app.js` does not match the
  server.

## 1.0.0

First release: co-operative tower defense for up to 6 players, 6 emplacements, 20 waves,
random maps, rooms with reconnecting seats.
