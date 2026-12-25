# Sanctum Mortis: development context

Read this first when picking the project up, whether you are a person or an AI
assistant. [MANIFEST.md](MANIFEST.md) says what each file is. [README.md](../README.md)
is for people running and playing the game.

State described here: 23 December 2026, version 2.0.0 (see `CHANGELOG.md`).

---

## 1. What this is

A co-operative multiplayer tower defense game, played in a web browser, with an
authoritative Python server packaged as one Docker container.

The game was first called "Iron Vigil"; the owner renamed it to "Sanctum Mortis".

### Requirements from the project owner

- Multiplayer tower defense in a style and theme similar to Warhammer 40k.
- No install for clients.
- Server side is a single Docker container, in Python.
- Only a username at connection for now. Accounts come later.
- A randomly generated map every time a game is started.
- Detailed CONTEXT and MANIFEST files for continued development.

### Decisions made during the first build

The owner did not specify these. They are open to change.

| Decision | Reason |
|---|---|
| Co-op, not versus. Shared citadel and lives, separate money. | Simplest reading of "multiplayer tower defense". |
| Original grimdark gothic setting. No Games Workshop names, factions or art. | Those are Games Workshop's intellectual property. Keep it that way. |
| Python standard library only, with a hand-written WebSocket server. | Package installs were unavailable when it was built. It also keeps the image small. |
| Plain HTML, CSS and canvas. No build step, no external assets or fonts. | Nothing to install or compile, and it works on an isolated LAN. |
| All battlefield art is drawn in code. Browser audio is delivered as local WAV assets through a separate Web Audio manager. | Keeps the server dependency-free and lets the audio theme change independently of gameplay and visuals. |
| 20 waves, up to 6 players, three difficulties. | Gives a game of about 23 minutes. |

---

## 2. Current status

**PvP mode and speed/power upgrades (version 1.2.0)**

- Requested by the owner: a PvP mode for up to 6 players with one random road network joining every citadel; players send
  troops at each other and still defend with normal towers; two wave generators stay so fodder always pays out;
  a Towers / Troops tab (`~`, number keys, click a rival's citadel sends one troop); troops trade speed for
  citadel damage, grimdark theming; a landed troop pays its sender; upgrades split into speed and power
  (towers: fire rate and damage; troops: march speed and health) because players need more to spend money on.
- Decisions I made, open to change: citadel health 100; build only on your own territory (ground within 3.5 tiles
  of the first `depth` road tiles out of your citadel, nearer citadel wins, trimmed so everyone gets the same tile
  count); citadels and gates are always leaves of the road tree (a route never passes through a third citadel);
  every route (gate to citadel, citadel to citadel) is a precomputed entry in `map["paths"]` and a unit is a normal `Enemy`
  on that lane; each living citadel gets its own solo-sized wave (0.8x count, 0.7x health, gentler growth) split
  across both gates; killer takes the bounty; no friendly fire; troops do not hold a wave open; an eliminated
  player's towers are removed, and every enemy or troop still heading for that citadel stands down; no gifts; no joining a running PvP battle (rejoining by name works); splash
  radius and chain length never grow; towers break down at wave start (`BREAKDOWN_CHANCE` 1%, `Game._wear`, own `rng` seeded from the map seed; broken towers do nothing; `repair` costs `content.repair_cost`: `REPAIR_FRACTION` 20% of the purchase price plus `REPAIR_UPGRADE_FRACTION` 25% of the upgrade spend, always less than the loss from replacing; a fully upgraded Tithe Shrine costs 74, a Storm Reliquary 322); tower details and upgrades live in a popup (`#tower-pop`, `renderTowerPop`), not the sidebar; towers have a third upgrade track, range (key `R`, owner's `reach` rank, then the repair price, 0 when the tower works); Obelisk has power and range, Tithe only power. Protocol 5 (now 6, see CHANGELOG).
- Checked: 68 automated tests (map validity over 600 PvP maps, rules, upgrade tracks, a PvP network test); two-browser
  Playwright run (PvP start, tabs, building on own ground only, refusal elsewhere, upgrades by key, troops by click,
  no browser errors; script not kept); a co-op browser run (tabs hidden, no errors).
- **Balance is bot-tuned only.** Co-op: the bot wins about 14 of 24 solo games on seeds 100-123 (16 of 24 before the upgrade split) and 6 of 6
  four-player games. Without a range track it won 1 of 24: range matters a lot, so mind it when tuning `RANGE_STEPS`. PvP: bots that trickle troops never decide a game; fodder attrition ends it after 30 to 60
  minutes. Saving up and sending a mass of legionaries or walkers lands about half and ends a 4-player battle in
  about 16 to 18 minutes; conscripts, outriders and zealots mostly die. Tune `TROOPS` hp and costs, `PVP_*`
  constants and `PVP_SPEC` first. Human play has not been tried.
- Root `CONTEXT.md` and `MANIFEST.md` are older copies; only `agent/` is kept current.

**Browser audio (unreleased; added 8 December 2026)**

- The owner wants v1.x to sound gothic/grimdark and v2.0.0 to move to an 8-bit retro audio palette alongside the planned visual redesign.
- Implemented `static/audio.js` as a separate Web Audio manager. It consumes semantic gameplay events from `app.js`; music and effects remain local to each browser and do not affect the WebSocket protocol or server simulation.
- Added 22 original WAV assets in `static/audio/`: two 32-second loops, victory/defeat cues and 18 UI/gameplay effects. `AUDIO.md` documents the mapping and the v2.0.0 replacement workflow.
- The browser unlocks audio after first interaction. Master, music and effects levels plus mute are stored in browser local storage. There are no new runtime dependencies.
- **v2.0.0 chiptune pass (graphics rework step 7).** All 22 WAVs were regenerated by `tools/generate_audio.py` as 8-bit chiptune in the same file names and
  semantic keys, so `audio.js` and `web.py` did not change. Music: `sanctum` is 32 s at 60 BPM, `battle` 30 s at 128 BPM, both seamless loops in D minor
  (Phrygian-dominant A major chord for the pull home); victory ends on a D major chord, defeat is a slow descent. The owner's brief was "dark, simple,
  gritty". Effect loudness is matched to the v1 set (within about 1 dB RMS) so the per-event volumes in `audio.js` still balance.
  Checked: 94 tests; all 22 files decode in headless Chromium.
- **v2.0.0 tower panel and side panel (after step 8, still 2.0.0).** The panel for the selected tower (stats, upgrades, repair, targeting,
  dismantle) is one `tower-card` that is either floating (`#tower-pop`: draggable by any non-button part, kept inside `#field`, back to its
  default spot beside the tower whenever a tower is clicked or a different one is selected: `popMoved`/`popFor` in `app.js`) or docked into
  the side panel (`#selected`). The choice is the "Dock it in the side panel" checkbox in Settings (`#dock-towers`), kept in
  `localStorage` (`sanctum.towerPanel`, with an in-memory fallback if storage is blocked); with no stored choice, screens up to 800 px wide
  start docked, where it sits right under the battlefield. Side panel layout: `#allies` is the first child of `#game-chat`, so players and
  chat are one block at the foot (`margin-top: auto`, `flex: none`); `#selected` (build description or docked panel) takes whatever room is
  left above it (`min-height: 0; overflow-y: auto`), so nothing above the player list can push it. Keep it that way: the player list moving
  when a tower is clicked was a reported annoyance.
- **v2.0.0 network efficiency pass (after step 8, still 2.0.0).** Protocol 7. `Room._compact` in `lobby.py` strips unchanged `towers` (compared without the facing),
  `players`, `curses` and `costMult` from each broadcast, and sends turret facings as `aim`; `app.js` `onState` carries the old values
  forward. `web.py` negotiates `permessage-deflate` with no context takeover and compresses each broadcast once; static files get ETags
  and gzip. Measured on a replayed 4-player PvP match to wave 60: 0.69 GB per hour before, 0.22 changed-only, 0.066 with compression.
  A spatial index for `_area` was tried and removed: identical results, about 5% faster, not worth the code (section 11).
  Checked: 101 tests; a real two-player game in headless Chromium (which negotiates compression).
- **v2.0.0 release (graphics rework step 8).** Version bumped to 2.0.0; the protocol stays at 6. The README screenshots are retaken by
  `tools/take_screenshots.py`, which runs a throw-away server with the game clock sped up (in that script's own process only).
- Checked (original audio build): all 85 unit/network tests; JavaScript syntax; a headless Chromium audio-manager smoke test (audio context running, all 22 buffers decoded, music started, three controls present); static audio whitelist completeness. Docker itself could not be built in the assistant environment because the Docker CLI was unavailable.

**Works, and was checked**

- 85 automated tests pass (25 before PvP) (Python 3.12 in the assistant's sandbox; the owner's target is 3.13).
- A one-off two-browser Playwright run covered login, room create and join,
  building, upgrading, targeting, chat, calling a wave, orbital strike, defeat
  screen, restart with a new map, and a 390 px wide layout. No browser errors.
  That script was not kept in the project.
- Later one-off headless-Chrome runs covered the battlefield size and mode
  dropdowns, large and small canvases, placing and selecting a Tithe Shrine (HUD
  income, tower panel, no targeting button), and the endless HUD and end screen.
  No browser errors. Those scripts were not kept either.
- Map generation was checked over 3000 seeds: connected lanes, no accidental
  adjacency, all maps distinct.

**Docker**

- The first real `docker run` failed with
  `PermissionError: [Errno 13] Permission denied: '/app/server/__init__.py'`.
  `COPY` kept the build host's private file modes and the container runs as the
  unprivileged user `sanctum`.
- Fixed with `RUN chmod -R a+rX /app` in the Dockerfile. The failure and the fix
  were reproduced outside Docker.
- The fixed image has **not** been built or run by the assistant (no Docker
  daemon available). Confirmation from the owner's host is still outstanding.

**Never tried**

- A real phone or touch device, a real network or reverse proxy, human players,
  Python older than 3.13 (the README says 3.10+, based on the language features
  used), browsers other than Chromium, Windows or macOS as the server host.

---

## 3. Architecture

```
browser (static/app.js)                    one Python process, one asyncio loop
┌─────────────────────┐   HTTP GET         ┌────────────────────────────────────┐
│ screens + HUD (DOM) │ ◄───────────────── │ web.py    static files, /healthz   │
│ battlefield (canvas)│                    │           WebSocket framing        │
│                     │   JSON over /ws    │ lobby.py  identity, rooms,         │
│ commands ───────────┼──────────────────► │           protocol, 20 Hz loop     │
│ state    ◄──────────┼─────────────────── │ game.py   simulation (pure)        │
└─────────────────────┘   10 per second    │ mapgen.py random maps              │
                                           │ content.py balance data            │
                                           └────────────────────────────────────┘
```

Dependency direction: `__main__ → web, lobby → game → mapgen, content`.
`web.py` is handed a `Lobby` and knows nothing about the game.

### Rules to keep

1. **The server is authoritative.** The client sends intentions and draws what it
   is told. Every command is validated server side.
2. **`game.py` has no networking and no wall clock.** Time only moves through
   `tick(dt)`. This is what makes the tests and balance bots possible.
3. **The simulation uses no randomness.** Randomness is confined to `mapgen.py`,
   so the same seed, commands and tick timing give the same result.
4. **One event loop, no threads, no locks.** `tick()` is synchronous, so commands
   never interleave with a half-finished tick. Never block the loop.
5. **User text reaches the DOM only through `textContent` or text nodes.** The
   client does not use `innerHTML`.
6. **Static files are a fixed whitelist** (`web.FILES`), read into memory at
   start. No request path touches the filesystem.
7. **Messages for the player go in `Rejected`.** Any `Rejected` raised during
   dispatch is sent back as an `error` message.

### State and persistence

Everything is in memory: sessions, rooms, battles. A restart ends all of them.
There is no database, so a single container cannot be scaled horizontally.

---

## 4. Game rules as implemented

### Battle flow

`phase` is `build`, `wave`, `won` or `lost`.

- Starts in `build` with 30 s; later build phases are 15 s (8 s on Martyr: `content.build_time()`).
- Any player may call the wave early. Every online player gets 1 requisition per
  whole second skipped.
- A wave ends when everything has spawned and died or leaked. Each online player
  then gets `content.wave_clear_bonus(wave)`, which is `35 + 5 × wave` up to wave 20 and 135 after.
- Campaign mode: clearing wave 20 wins. Lives reaching 0 loses.
- Endless mode (`mode: "endless"`): there is no win. The battle ends only when lives
  reach 0. Waves 1 to 20 are the normal table; after that see "Endless waves" below.
  The wave-clear bonus stops growing after wave 20 (`content.wave_clear_bonus`) and
  so does the help given to latecomers (`25 × min(wave, 20)`).

### Economy and ownership

- Start: 260 requisition each, 20 shared lives.
- In co-op every player who was online when the wave began (and is online now) receives the bounty of every
  kill, whoever landed it (`Game.wave_players`, set in `_start_wave`): a wave is sized for the players there
  when it starts, so someone who slips back in after it began, or joins late, earns from the next wave on.
  Bounties and the
  wave-clear bonus are multiplied by `content.income_multiplier(n)`: 1.25 for one online player, 1.12 for two,
  1.0 from three (`SMALL_GAME_INCOME`). Not applied in PvP, to the call-early bonus or to Tithe income.
- Selling returns 70 % of everything invested. Only the owner can sell.
- Only the owner can upgrade or retarget, unless the owner is offline, in which
  case anyone can (paying from their own requisition).
- A newcomer to a running battle gets `260 + 25 × waves so far`.
- Tithe Shrines (`income` instead of `damage`) pay their owner requisition every
  tick, in build phases and waves alike, but only while the owner is online. The
  income is the owner's alone, not shared like bounties.

### Scaling

With `n` online players, measured when each wave starts:

| Quantity | Formula |
|---|---|
| Enemy count multiplier `c` | `1 + 0.5 (n − 1)` |
| Player health multiplier `h` | `1 + 0.15 (n − 1)` |
| Wave health multiplier `w` | `1 + 0.13 k + 0.014 k²`, where `k = wave − 1` |
| Difficulty `d` | recruit 0.7, veteran 1.0, martyr 1.25 |
| Income `m` | 1.25 (1 player), 1.12 (2), 1.0 (3+); co-op only |
| Normal enemy | count `round(base × c)`, health `base × h × w × d`, bounty `base × m / c` |
| Boss | count unchanged, health `base × h × w × d × c^0.7`, bounty `base × m` |

Income per player is the same at every player count (bounty divides by `c`), but enemy health per player
is `c × h / n`: 1.00 solo, about 0.86 to 0.91 for 2 to 4 players. That is why small games get `m`.
Without it the bot won 13 of 24 solo games; with it 23 of 24 solo, 23 of 24 with two, 11 of 12 with four.

Spawn gaps are divided by `c` for normal enemies, and enemies alternate between
lanes when a map has two.

### Endless waves

`content.wave_spec(wave)` returns the wave table entry, and for waves past 20 builds
one from the table: it loops waves 6 to 20 (`ENDLESS_LOOP_FROM`), which puts a boss
wave every 5 waves (25, 30, 35, ...). With `x = wave − 20`:

- Normal enemy counts are multiplied by `min(1.5, 1 + 0.02 x)` (reached at wave 45)
  and their spawn gaps divided by the same, so a wave lasts about as long.
- Boss count is the template's plus `x ÷ 10` (whole number), so bosses keep multiplying.
- Health keeps following the same wave formula above (about 27× at wave 40 and 57×
  at wave 60), so difficulty comes from health, with counts capped to keep the
  simulation cheap. Speed does not change.
- Orbital strike damage still grows linearly (`220 + 35 × wave`), so it matters less and less.

Tuning knobs: `ENDLESS_LOOP_FROM`, `ENDLESS_COUNT_GROWTH`, `ENDLESS_COUNT_CAP`,
`ENDLESS_BOSS_EVERY`, `wave_hp_multiplier`.

### Combat

- Armour is subtracted per hit, never below 15 % of the hit.
- Pyre, Sunlance, burn and the orbital strike ignore armour. Sentry, Mortar and
  Storm do not.
- Targeting: `first` (least distance left to the citadel), `last` (most left),
  `strong` (most current health).
- Mortar shells land 0.8 s after firing, aimed where the target will be. It has a
  minimum range.
- Storm jumps up to 1.8 tiles per link, losing 25 % damage each time.
- Pyre hits everything around its target and sets a 2 s burn at half its damage
  per second. The burn rate resets when the burn runs out; while one burns, the fiercest flame sets the rate
  and gets the kill credit.
- Obelisk slows do not stack (strongest wins). Bosses take 40 % of the slow.
- Plague Cantors heal other wave enemies within 1.8 tiles, never a rival's troops. A Cantor's healing is
  `heal × health / base health` (`Enemy.heal`, fixed at spawn), so it scales with the wave, difficulty,
  player count and, in PvP, the gentler PvP health curve, exactly as the Cantor's own health does.
- Orbital strike: per player, 75 s cooldown, lands after 1.2 s, radius 2,
  damage `220 + 35 × wave`.
- Hallowed ground (relic tiles) multiplies range by 1.25.

### Tick order

Cooldowns → tithe income → countdown or spawning → obelisk slows → burn, movement, leaks,
healing → defeat check → towers fire → delayed impacts → remove dead → wave end.

---

## 5. Map generation

The host picks the map options before the battle (`mapgen.OPTIONS`; today just
`size`). `generate(seed, options)` validates them with `clean_options`, which
raises `ValueError` for unknown keys or values, and returns them in `map["options"]`.

| Size | Tiles | Lattice | Lane nodes | Main lane ends in column | Ruins | Relics | Min. open tiles by a lane |
|---|---|---|---|---|---|---|---|
| small | 21 × 15 | 7 × 5 | 10 to 16 | 4+ (of 7), 4+ rows | 9 to 15 | 3 to 5 | 40 |
| medium (default) | 27 × 18 | 9 × 6 | 15 to 25 | 5+ (of 9), 5+ rows | 14 to 24 | 4 to 7 | 60 |
| large | 36 × 24 | 12 × 8 | 28 to 44 | 7+ (of 12), 7+ rows | 26 to 44 | 7 to 12 | 100 |

All of these live in `mapgen.SIZES`. Medium is the original battlefield; its numbers
are frozen (see the warning below). Each map is built on a coarse lattice with one
node every 3 tiles. Lanes are self-avoiding walks on the lattice, so they cannot
touch by accident and parallel stretches always leave two buildable tiles between
them.

1. Main lane: randomised depth-first walk from the left column, with the node count,
   end column and row coverage from the table (target chosen per map). Its end is
   the citadel.
2. With 50 % probability, try a second lane: walk through unused nodes from a
   merge point (25 % to 65 % along the main lane) out to any border.
3. Mirror randomly in x and y.
4. Block the eight tiles around the citadel, scatter ruins and rock, then place
   relic tiles next to lanes. Retry if too few open tiles touch a lane.
5. Pick a biome and a world name.

Tile characters: `.` ground, `#` path, `x` blocked, `*` relic.

`generate(seed, options)` is deterministic: a seed reproduces a map together with
its size and, in PvP, its player count. The server logs them when a battle starts,
the map info shows the seed, and the host can type one into the Seed row of the
room options to replay a map. **Map seeds are versioned** (see "Map seeds and
versions" below), so a seed keeps making the same map even as the generator
changes; `tests/test_mapgen_versions.py` pins that with fingerprints of real maps.

Verified over 1000 seeds per size: generation never fails and takes under 15 ms in
the worst case. Mean main-lane length is about 43, 66 and 117 tiles for small,
medium and large.

**Map seeds and versions.** `mapgen.py` is only the entry point. The generators are
frozen files (`mapgen_v0.py` today) listed in `mapgen.GENERATORS`, and generator N owns
the seeds from N * 2^31 up, so version 0 owns 0 to 2147483647: every seed made so far.
`generate` splits the seed, hands the part inside the block to its generator, and
reports the whole seed back so it can be typed in again. **Never edit a shipped
generator**, not even for a bug: copy the newest as `mapgen_v1.py`, change the copy
and append it. New random seeds, and PvP's Random, then come from the newest
generator while older seeds are untouched. The fingerprints in
`tests/test_mapgen_versions.py` fail if a shipped generator's output changes; add a
row for each new version. Limits: a bug in a frozen generator stays in its seeds
(a version could be retired by refusing it in `generate`); the options belong to
the generator, so a new size or option added in a later version is refused with an
older seed rather than guessed; and the map is only the layout, so the same seed
can play differently after balance or wave changes, and look different after a
change to the painters in `terrain.js`.

**Add a map option:** this changes how maps are made, so it goes in a **new generator
version** (see above). In that copy add an entry to `OPTIONS` (default and allowed
values), read it in `generate` / `_try_generate`, add a row next to
`#map-size` in the room options in `index.html` (a dropdown plus its `.opt-value` text for non-hosts), read it in
`renderRoom` and include it in the `map` object that `pushSettings` in `app.js` sends with `settings`. Validation, the protocol and the log line pick it up automatically.

---

## 6. Protocol

JSON text frames over one WebSocket at `/ws`. Every message has a type in `t`.
Client and server ship together. The only version check is `content.PROTOCOL`, sent in `welcome` as `protocol`;
`app.js` has a matching `const PROTOCOL` and shows a red banner (`#stale`) if they differ. **Bump both when a
message changes in a way an old `app.js` cannot cope with.** `tests/test_net.py` checks they agree. The protocol is 8: 7 came with the v2.0.0 efficiency pass
(changed-only `state`, below), 8 with the `citadel` message and the `citadels` and `designs` fields (citadel designs, below). Connections negotiate `permessage-deflate` when the browser offers it; that is transparent to the messages.

### Client to server

| `t` | Fields | Notes |
|---|---|---|
| `hello` | `name` | Must be first. 2 to 16 characters: letters, digits, space, `-`, `_`, `'`. |
| `create` | | Creates a room and joins it. |
| `join` | `room` (int), `password` (string, optional) | Refused with "Wrong password." for a private room; a solo room refuses everyone except a player already seated in its running battle. |
| `colour` | `colour` (int, an index into the palette) | Any member, not while a battle is running. Refused if another member has it. |
| `citadel` | `design`: `null` (automatic), `"classic"` (the original) or a citadel seed (int or digit string, 0 to `content.MAX_CITADEL_SEED`) | Any member, not while a battle is running. Kept on the session (`Session.citadel`), copied into the battle at `start`; see Citadel designs. |
| `settings` | any of `difficulty`, `mode`, `map` (object), `curses` (list of ids from `content.CURSES`, duplicates allowed, stored in curse order), `privacy` (`public`, `private`, `solo`), `password`, `seed` (a whole number 0 to `mapgen.MAX_SEED`, or empty or null for a new random map each battle) | Host only, not while a battle is running. Validated as a whole: a refused message changes nothing. `private` needs a password (1 to 32 characters) in this message or already set. Leaving `private` forgets the password. |
| `leave` | | |
| `chat` | `text` | Whitespace collapsed, cut at 200 characters. |
| `start` | `difficulty`, `mode` (`campaign`, `endless` or `pvp`), `map` (object, e.g. `{"size": "large"}`), `curses` (list), `seed`, all optional | Host only. Also restarts after a finished battle. Missing fields take the room's `settings` (veteran, campaign, medium until the host changes them); fields present override them for this battle only. Unknown values or keys are rejected with an `error`. The browser sends none and relies on the room's settings. |
| `build` | `kind`, `x`, `y` (ints) | |
| `repair` | `id` (int) | pays to fix a broken tower |
| `upgrade` | `id` (int), `track` (`speed` or `power`) | |
| `sell` | `id` (int) | |
| `send` | `kind` (troop), `to` (rival's name) | PvP only: pays and sends one troop |
| `upgrade_troop` | `kind`, `track` | PvP only: applies to troops sent afterwards |
| `mode` | `id`, `mode` | `first`, `last`, `strong` |
| `strike` | `x`, `y` (numbers, tile units) | |
| `call` | | Start the next wave now. |
| `gift` | `to`, `amount` (int) | The UI always sends 50. |

### Server to client

| `t` | Fields |
|---|---|
| `welcome` | `name`, `protocol`, `content` (towers, enemies, maxWaves, maxPlayers, sellRefund, relicBonus, strikeCooldown, strikeRadius, maxMapSeed) |
| `rooms` | `rooms`: `[{id, title, players, status, wave, locked}]`, sent to clients not in a room. Solo rooms are left out. `locked` means private. |
| `room` | `id`, `title`, `host`, `status` (`waiting`, `playing`, `over`), `players`, `colours` (palette index for each of `players`, same order), `citadels` (each player's pick, same order: `null`, `"classic"` or a seed), `settings` (`difficulty`, `mode`, `map`, `privacy`, `curses`, `seed`), `locked`; `you` on the joiner's first copy. The password is never sent. |
| `left` | |
| `start` | `map`: `{w, h, tiles[], paths[][[x,y]], citadel[x,y], seed, biome, name, designs}` |
| `state` | see below |
| `chat` | `from` (`null` for system lines), `text` |
| `error` | `msg` |

### `state`

`time`, `phase`, `mode`, `difficulty`, `wave`, `countdown`, `lives`, `incoming`,
`players` (`{name, req, online, cd, kills, colour}`), `curses` (ids of the active curses, only present when there are any), and three positional lists.
**The client reads these by index, so change both sides together.**

**Changed-only (protocol 7).** The server remembers what it last broadcast in the room (`Room._sent`, `Room._aim`) and leaves out
`towers`, `players`, `curses` and `costMult` while they are unchanged; `towers` is compared without the `angle` entry. When only
facings changed, the message has `aim`: `[[towerId, octant], ...]`, where the angle is `octant * PI / 4` (the sprites snap to eight
directions, so this loses nothing). `onState` in `app.js` copies any missing key from the previous state and applies `aim` to the
tower list. The first state after `start`, and the state sent to someone joining or reconnecting, always carry everything. Anything
that reads raw `state` messages (tests, tools) must merge them the same way; see `Client.merge` in `tests/test_net.py`. A new key
that rarely changes can be added to the tuple in `Room._compact` and to `onState`.

| List | Entry |
|---|---|
| `enemies` | `[id, kind, lane, distance, healthFraction, flags]`; flags: 1 slowed, 2 burning |
| `towers` | `[id, kind, x, y, speed, power, owner, mode, angle, invested, reach, repairCost]`; `repairCost` is 0 unless the tower is broken, so the client never computes prices itself |
| `events` | `[type, ...]`, effects since the previous `state` |

| Event | Arguments |
|---|---|
| `shot`, `beam`, `flame` | towerId, x, y |
| `chain` | towerId, `[[x,y], ...]` |
| `lob` | towerId, x, y, flightSeconds |
| `boom` | x, y, radius, `shell` or `strike` |
| `mark` | x, y, radius, delaySeconds |
| `die` | x, y, enemyKind |
| `leak` | livesLost |
| `hit` | seat of the citadel hit, damage, sender seat (-1 for wave enemies) (PvP) |
| `fall` | seat (PvP) |

Enemies are sent as lane plus distance, not coordinates. `Game._place` (server)
and `enemyPosition` (client) must compute position the same way.

### Limits and failure behaviour

| Limit | Value | Where |
|---|---|---|
| Incoming message | 4096 bytes, 64 fragments | `web.py`; connection dropped |
| Message rate | 20/s, burst 40 | `lobby.Session.allow`; excess silently ignored |
| WebSocket connections | 300 | `web.py`; 503 |
| Rooms | 50 | `lobby.py` |
| HTTP header read | 10 s, 16 KB | `web.py`, `__main__.py` |
| Server ping / idle timeout | 15 s / 45 s | `web.py` |
| Outgoing backlog | 1 MB | `web.py`; slow client is disconnected |

Non-JSON or non-object messages are ignored. Unmasked, binary or malformed
frames drop the connection. The server pings, so throttled background tabs stay
connected.

---

## 7. Rooms, seats and reconnecting

- The host is the longest-present member.
- Room options (`Room.settings`) live on the server so everyone sees them; only the host changes them (`settings`),
  and `start` uses them. A new host inherits them, password included. Privacy: **public** is the old behaviour;
  **private** is listed with a lock and `join` must carry the password (`hmac.compare_digest`, kept in memory in
  `Room.password`); **solo** is not listed and `join` answers "That war room has closed." unless the joiner already has a
  seat in the running battle (so a dropped host can reconnect). Choosing solo does not remove people already in the room (in case it was a mistake); starting a battle in a solo room sends
  everyone but the host back to the list (they get an `error` toast, `left` and the room list), and PvP is refused there.
  The browser keeps the password it used in memory (`roomPassword`) to rejoin after a dropped connection.
- A battle's seats are keyed by name, matched without regard to case. Leaving
  marks the seat offline; its money and towers remain.
- A battle has at most 6 seats over its lifetime, including offline ones.
- A running battle with no members is paused and removed after 120 s (checked
  every 10 s). A waiting or finished room closes as soon as it empties.
- Someone joining a finished battle waits in the room screen for the next one.
- The client retries a lost connection every 2.5 s, up to 20 times, then rejoins
  its previous room id. A retry can be refused for a while with "name in use"
  until the server drops the old connection.

---

## 8. Client notes (`static/app.js` and `static/audio.js`)

- **Pixel rendering (v2.0.0 in progress).** `frame` draws the world into `buf`, a canvas of `map.w * 16` by `map.h * 16` pixels, and
  `blit` (pixel.js) copies it onto the visible `#canvas`. World coordinates stay in tile units: drawing code uses
  `g.setTransform(PX, ...)`, and only `resize`, `paintTerrain` and `blit` know the screen scale. `tile` is still CSS pixels per tile
  (popups use it); `scale` is device pixels per buffer pixel. `window.SM.view` reports the sizes for tests. Sprites are text grids
  in `sprites.js` using the glyphs in `palette.js`; draw them with `SM.Sprites.draw(g, name, cx, cy, {biome, owner, angle, time})`
  where cx and cy are buffer pixels. Biome art comes from palette slots, so a new biome is one entry in `BIOME_RAMPS`.
- **Terrain.** `paintTerrain` calls `SM.Terrain.render(map, {seatColour})` once per battle; `frame` draws `base`, then one of the
  `water` frames (`floor(time * 2.5) % 3`), then `deck`, then everything live. Live citadels use `SM.Terrain.drawCitadel`. To change
  how a biome looks, edit its ramps in `palette.js`; to give it different obstacles or a different bridge, add a row to `OBSTACLES` or
  `DECKS` in `terrain.js`. The painter needs only `w`, `h`, `tiles`, `seed`, `biome` and the lane or citadel fields, so test maps can
  be written by hand (see `test_terrain_painter`).
- **Towers.** `drawTower` in app.js is a one-line call to `SM.Towers.draw`; the art lives in `towers.js` (one painter per kind in
  `HEADS`, studs in `studs`). To change a tower, edit its painter and look at it with a sheet of all facings and frames.
- **Units.** `drawEnemy` and `drawTroop` in app.js call `SM.Units.draw`; painters are in `units.js` (`PAINT`), health bars and the
  slowed/burning marks are `SM.Units.bar` and `SM.Units.status`. A new enemy or troop kind needs a painter there (an unknown kind
  falls back to the cultist), and a size in `BIG` if it is larger than one tile.
- **Effects.** `addEffect` in app.js only decides which effect to start and how long it lasts; the drawing is `SM.Effects.*` (solid
  pixels, `k` from 0 to 1, fading by dither). Overlays (range circles, the PvP claim tint, citadel labels) are in the same file. Text
  over the battlefield uses the 3 x 5 bitmap font (`FX.text`, capitals only); the page UI uses Press Start 2P from `static/fonts/`.
- **UI style.** `style.css` uses tokens in `:root` taken from `palette.js`. Keep text at 8px, 16px or 24px (the font's pixel grid), keep
  corners square, and avoid blur, gradients and alpha in new UI. Characters outside the font's Latin subsets fall back to the system
  monospace font (the arrow in upgrade buttons is `\u00bb` for that reason).

- `app.js` remains one IIFE with no framework. `audio.js` is a separate IIFE exposed as `window.SanctumAudio`; the gameplay client sends semantic events to it and does not own playback details. Screens are `<section class="screen">` toggled by `show()`.
- Settings: `#settings-dialog` is a centred modal window opened by the battle sidebar's Settings button (next to Leave Game) or, on every
  other screen, by the floating `.settings-float` button (hidden in battle through `body[data-screen]`, which `show()` sets). It holds the audio
  controls now (`#audio-settings` section, bound by `audio.js` through the same ids as before); another group of settings is another
  `<section class="settings-section">` inside it.
- `handle()` is the single entry point for server messages.
- State arrives 10 times a second. HUD panels rebuild only when their signature
  changes (`changed()`); rebuilding every message would swallow clicks.
- Enemy movement is interpolated between the last two snapshots.
- Terrain is painted once per map or resize into an offscreen canvas, using a
  PRNG seeded by the map seed so every player sees the same scenery.
- Drawing happens in tile units; the canvas transform handles size and pixel ratio.
- The one chat element is moved between the room screen and the battle sidebar.
- The room screen has three parts: the title and blurb on top; the options list on the left with Begin and Leave at its
  foot (a non-host gets a lone Leave in the same place); the defenders list with the chat beneath it on the right.
  Every option is a `<select class="host-only">` plus an `.opt-value` text beside it; `renderRoom` shows the select to the
  host and the text to everyone else, from `room.settings`. `pushSettings` sends the host's choices. Picking Private
  shows a password row and sends nothing until a password has been typed, so the server never holds a private room
  without one (the select keeps showing Private meanwhile; `pending` in `renderRoom`). Joining a locked room opens
  `#pw-dialog`; a wrong password is shown inside it.
  Popovers (your colour palette, the "i" listing the active curses, each curse's description) share one mechanism: a button with
  `data-pop="<id of the popover>"`, `openPop` holds the open one, `applyPops()` shows it; a click elsewhere or Escape closes it.
  The host ticks curses in `#curses-dialog`; the row in the options shows the count for everyone.
- The end screen text depends on `snap.mode`. In endless mode it shows waves cleared
  (`wave − 1`) and a best-so-far per field size and difficulty, kept in a JS object
  (`bestCleared`) for the page session only. Nothing is saved on the server or in
  the browser, and a reload or a late joiner starts from zero.
- The top bar shows only the world name (`#world`, a button). Clicking it toggles a
  popover (`#world-info`) with world type, size and seed (`worldInfo()`); it closes on a
  click anywhere outside it, on Escape, and when a new battle starts. Hidden on narrow
  screens along with the old header text.
- `web.py` rewrites `index.html` at startup so the scripts and stylesheet are requested as
  `app.js?v=<hash of all served static files>`, `audio.js?v=...`, `pixel.js?v=...`, `palette.js?v=...`, `sprites.js?v=...` and `style.css?v=...`. The
  explicit `FILES` whitelist includes the audio asset paths in `AUDIO_ASSETS`. Files are
  sent with `no-cache`, and the server ignores the query string. Static files are read
  once at startup, so restart the server after replacing any of them.
- Browser audio and theme-swap details are documented in `AUDIO.md`. The audio manager
  unlocks on the user's first interaction, stores master/music/effects levels per browser,
  changes music between preparation and active waves, and consumes existing game events.
  The v2.0.0 chiptune set kept every semantic key and file name; to restyle again, regenerate or replace the WAV files
  (or their names in the manager's `ASSETS` map); no gameplay code should need to know the sound palette.
- Colours: CSS variables at the top of `style.css`; player and biome colours at
  the top of `app.js`. A player's colour is chosen in the room from `content.PALETTE` (12 colours, sent in the
  welcome; the first six are the defaults, handed out in order). The server keeps it on the session (`Session.colour`)
  and copies it to the seat at `start` (`Player.colour`), so the battle never recolours; the client draws everything
  through `seatColour(i)` from `snap.players[i].colour`. Add a colour by appending to `PALETTE`.
- Citadel designs: a citadel is `"classic"` (the original, painted in `terrain.js`) or a whole-number seed that `static/citadels.js`
  turns into a picture (floor, corner towers, keep, emblem, door, materials). The server only handles seeds, never the art. Each
  player picks in the room (`citadel` message; `null` is automatic) and `game.citadel_designs` resolves the picks when the battle
  starts into `map.designs`, one entry per citadel: in PvP automatic gives each seat a random seed derived from the map seed (so a
  replayed map brings the same citadels), elsewhere there is one shared citadel that follows the host (the first name) and automatic
  means the original. **Seeds are versioned.** The generator is a list of frozen versions (`GENERATORS` in `citadels.js`); version N
  owns the seeds from N * 2^31 up, so a saved seed keeps making the same citadel. Never edit a shipped version: copy it as the next
  entry, raise `content.CITADEL_VERSIONS` to match, and Random and automatic will use the new one. `tests/test_browser.py` holds
  fingerprints of a few seeds that fail if a shipped version changes, and checks the client and server agree on the version count.
  Map seeds are versioned the same way (`mapgen.py`, `tests/test_mapgen_versions.py`), so PvP's seat citadels, which are derived
  from the map seed, also stay the same on a replayed map.

---

## 9. Development

No dependencies to run or to unit test.

```sh
python -m server                               # http://localhost:8080
python -m unittest discover -s tests -t .      # 85 tests, about 30 seconds
python -m tests.balance                        # bot win rates, several minutes
docker build -t sanctum-mortis . && docker run --rm -p 8080:8080 sanctum-mortis
```

Run commands from the project root. The server reads static files once at start,
so restart it after editing anything.

Logging goes to stderr: start-up, battle start (with seed), battle end, and
errors. To reproduce a map, call `mapgen.generate(seed)` with the logged seed.

### Recipes

**Add a curse**
1. `content.CURSES`: an id, a `name` and a `desc` (the text behind the "i"). The room screen builds its checkboxes
   from this, in this order, so nothing in `index.html` or `app.js` needs to change for the list itself.
2. `game.py`: test `id in self.curses` where the rule applies (`Game.curses` is a frozenset). Where the rule lives: `unmending` in `Game.repair`; `restless_dead` where wave
   enemies are created from `spawns`; `thick_blood` in `_curse_health`, used by both wave starts; `rotting_iron` in `_wear`;
   `tarnished_spoils` in `_damage` through `Game.payout`; `abomination_march` in `_wave_spec`; `ruinous_toll` through `Game.cost_mult`
   (upgrades, troop upgrades, `repair_price`). Strengths are `CURSE_*` in `content.py`, and the descriptions are built from them.
   A client rule that needs the numbers gets them from the snapshot (`costMult`), never a copy of its own. Show it to the player where it matters in `app.js` through `snap.curses` (the tower popup does for `unmending`).
3. A test in `tests/test_game.py`. The lobby already validates the ids and the fuzzers already send hostile `curses`.

**Add a tower**
1. `content.TOWERS`: name, desc, three levels with `cost` and `range` (plus
   `damage` and `rate` if it attacks). A tower with no `rate` never fires
   (obelisk, tithe); one with no `range` has range 0 and no range circle.
2. `game.py`: add a branch in `_fire_towers`. Without one it does nothing.
   `obelisk` is special-cased by name here and in `_update_slows`; income is
   handled by `_collect_income`.
3. `app.js`: `drawTower`; `addEffect` for any new event; `statLine` for new stats.
   The targeting button and range circles key off `rate` and `range` existing.
4. Hotkeys cover 1 to 9 (`/^Digit([1-9])$/` in `app.js`); the key help in
   `index.html` and the README say 1-7 and need updating past that.
5. Add it to `BUILD_ORDER` in `tests/bot.py`, then rerun balance.

**Add an enemy**
1. `content.ENEMIES`: name, hp, speed, armor, bounty, leak (optional `heal` with
   `heal_radius`, or `boss`). Then use it in `content.WAVES`.
2. `app.js`: `drawEnemy` (an unknown kind is drawn as the boss) and the `die`
   colour in `addEffect`.

**Change the number of waves:** edit `content.WAVES` **and** `content.MAX_WAVES`.
They are separate; `MAX_WAVES` larger than the list will crash the battle.

**Add a biome:** `mapgen.BIOMES` and the `BIOMES` table in `app.js`. A missing
client entry breaks terrain drawing.

**Add a difficulty:** `content.DIFFICULTIES` and an `<option>` in `index.html`.

**Add a command:** validate and dispatch in `Lobby._dispatch` (use `_int`, `_num`,
`_str`), implement in `Game`, send from `app.js`, document it above, test it.

**Add a client file:** put it in `static/` and add it to `web.FILES`.

**Add an audio asset:** put it in `static/audio/`, add its key and filename to `ASSETS` in
`static/audio.js`, and add its exact filename to `AUDIO_ASSETS` in `server/web.py`. Keep
semantic keys stable across theme redesigns; see `AUDIO.md`.

**Add a server dependency:** there is no `requirements.txt` yet. Create one and
add `COPY` and `pip install` steps to the Dockerfile before `USER sanctum`.

---

## 10. Balance

Tuned only against the bot in `tests/bot.py`: it places towers where they cover
the most path, alternates building and upgrading, and fires strikes at the lead
enemy. It never sends gifts or changes targeting.

Veteran, seeds 0 to 11:

| Players | Wins | Average length |
|---|---|---|
| 1 | 6 / 12 | 24.7 min |
| 2 | 9 / 12 | 23.9 min |
| 4 | 10 / 12 | 23.2 min |
| 6 | 9 / 12 | 23.2 min |

Solo on seeds 100 to 111: recruit 11 / 12, veteran 8 / 12, martyr 1 / 12. Group
results for recruit and martyr have not been measured with the current values.

Map size (veteran, bot, seeds 100 to 111 solo and 100 to 105 with 4 players). "Tithe"
is a bot build order with two Tithe Shrines among its first five towers; "base" is
the original order.

| Size | 1 player, base | 1 player, tithe | 4 players, base | 4 players, tithe |
|---|---|---|---|---|
| small | 3 / 12 (2.5 lives left) | 5 / 12 (4.7) | 4 / 6 (10.0) | 5 / 6 (13.3) |
| medium | 8 / 12 (10.8) | 9 / 12 (14.2) | 6 / 6 (18.3) | 6 / 6 (20.0) |
| large | 11 / 12 (14.2) | 11 / 12 (16.2) | 6 / 6 (20.0) | 6 / 6 (20.0) |

Waves are the same on every size, so a small map (shorter lanes, less ground) is
harder and a large one easier. Nothing has been retuned for this: if the sizes
should be equally hard, scale `leak`/`speed` or wave counts per size.
Tithe Shrines gave the bot a modest edge (about 2 to 4 lives and one or two more
wins) without breaking anything. 6 to 12 games per cell is rough.

Endless mode (veteran, bot, seeds 100 to 102): the wave reached when the citadel fell.

| Field and players | Waves reached | Longest run |
|---|---|---|
| medium, 1 | 35, 35, 19 | 54 min |
| large, 1 | 50, 20, 30 | 103 min |
| large, 6 | 45, 33, 33 | 82 min |

Six of these nine deaths were on a boss wave (20, 30, 35, 35, 45, 50), so bosses
are the wall; bosses get more numerous every 10 waves. Nothing has been tuned
for endless beyond choosing the defaults. A larger field lets the bot place more
towers and last longer, and Tithe Shrines were not part of these runs.

Solo and group results differ, and two sets of seeds gave different solo veteran
rates, so treat 12-game samples as rough. Real player data should override all
of this.

---

## 11. Performance

Measured on the development machine:

- Tick: 0.16 ms average and 7 ms worst in a 4-player PvP bot match to wave 60 (111 towers, about 18 enemies at a time), and 0.9 ms average
  in a stress run with 184 towers and hundreds of troops sent, against a 50 ms budget. About 80% of the tick is `_area` and target
  picking. A spatial index was tried during the v2.0.0 efficiency pass: identical results, about 5% faster, so it was removed. If it ever matters, the cheaper
  idea is to make a tower with no target re-check every few ticks, which would change timing slightly and so the balance numbers.
- Bandwidth, 4-player PvP to wave 60 (46 minutes, 4 clients): the full-state protocol used 529 MB (0.69 GB an hour); changed-only
  state used 0.22 GB an hour; with permessage-deflate 0.066 GB an hour. Average state message 4.8 KB before, 1.5 KB after, before
  compression. Encoding plus compression cost about 0.4% of a core.
- The server log has the real numbers on your host: each battle ends with a line giving average and worst work per tick and kilobytes of
  state sent; each connection logs what it was sent when it closes; and a tick over 30 ms is logged as a warning.

Many concurrent rooms were not load-tested. Everything shares one CPU core. A room costs a few percent of that core at the busiest
moments and a few KB per second of bandwidth per player after compression.

---

## 12. Known issues and limitations

**Bugs**

- Room ids restart at 1 when the server restarts, so a reconnecting client could
  rejoin an unrelated new room that reuses its old id.

**Security, to address before public exposure**

- Room passwords are held and compared in plain memory and travel without TLS. A wrong guess is not rate limited beyond
  the 20 messages a second per connection. A solo room's only protection from a stranger who guesses its small
  sequential id and the host's exact name is the same no-authentication gap as seats (below).
- No authentication. Any free name can be taken, including an offline player's
  seat and its towers and money.
- No TLS, no `Origin` check, no per-address connection or rate limits. One host
  could use up all connections or rooms. Use a reverse proxy, forwarding upgrades
  on `/ws`.

**Gameplay and UI**

- No sound, pause, kick, spectators or saved results.
- Chat history is not replayed to people who join later.
- A room keeps its creator's name in its title after they leave.
- Touch has no placement preview: a tap builds immediately.
- Difficulty is not shown during a battle.

**Tidy-ups**

- `shiftDown` in `app.js` is written and never read.
- `state` carries `time`, `difficulty` and `incoming`, which the client ignores.
- The browser has no automated tests.

---

## 13. Likely next steps

Suggestions, not agreed scope.

1. Confirm the fixed Docker image runs on the owner's host.
2. Play with real people and retune.
3. Fix the two bugs above.
4. Put the project under version control.
5. Accounts (below).
6. Sound, a touch-friendly placement flow.
7. More content: flying enemies, further towers, map modifiers.

### Accounts

The owner has said accounts will come later; no design has been agreed.

- Identity is decided in one place, `Lobby._hello`. Check a password or token
  there and keep using the resulting display name.
- Seats, tower ownership and gifts are keyed by **name**. If names can change,
  key them by account id instead (`Game.players`, `Tower.owner`, `lobby._join`).
- The client's automatic reconnect resends only the name; it will need a session
  token.
- This adds the first persistent data: a database and a Docker volume.
- Do not collect passwords without TLS in front.

---

## 14. Releasing

The version lives in one place, `__version__` in `server/__init__.py`. The server logs it
at startup, and `web.py` puts it on the login screen by replacing the `__VERSION__` token in
`index.html`. To release: change that string, add an entry to `CHANGELOG.md`, update the
"State described here" line at the top of this file, and (if you use the GitHub Docker
workflow, which publishes on `v*.*.*` tags) tag the commit `v<version>`. Bump
`content.PROTOCOL` and `app.js` too if the messages changed in an incompatible way.

---

## 15. Keeping these files current

Update this file when behaviour, protocol, limits, balance or status changes, and
`MANIFEST.md` when files are added, removed or change responsibility. Where they
disagree with the code, the code is right and the document needs fixing.

