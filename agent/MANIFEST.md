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
├── Dockerfile
├── .dockerignore
├── .github/workflows/docker-publish.yml
├── agent/
│   ├── CONTEXT.md
│   └── MANIFEST.md
├── screenshots/        (5 PNG files)
├── server/
│   ├── __init__.py
│   ├── __main__.py
│   ├── content.py
│   ├── mapgen.py
│   ├── game.py
│   ├── lobby.py
│   └── web.py
├── static/
│   ├── index.html
│   ├── style.css
│   └── app.js
└── tests/
    ├── __init__.py
    ├── test_game.py
    ├── test_fuzz.py
    ├── test_net.py
    ├── bot.py
    └── balance.py
```

## Root

| File | Image | Purpose |
|---|---|---|
| `README.md` | no | How to run, play and deploy. |
| `CHANGELOG.md` | no | What changed in each version. |
| `LICENSE` | no | GNU GPL version 3. |
| `.github/workflows/docker-publish.yml` | no | GitHub Action that runs the tests, then builds and publishes the Docker image (on `main`, a nightly schedule and `v*.*.*` tags; pull requests run the tests and a build without publishing). |
| `Dockerfile` | n/a | `python:3.13-slim`; copies `server/` and `static/`; makes `/app` readable; runs as user `sanctum`; port 8080; health check on `/healthz`; starts `python -m server`. |
| `.dockerignore` | n/a | Excludes caches, `tests` and `.git` from the build context. |

## `agent/` (documentation only, not in the image)

| File | Image | Purpose |
|---|---|---|
| `CONTEXT.md` | no | Requirements, decisions, status, architecture, rules, protocol, recipes, known issues. |
| `MANIFEST.md` | no | This file. |

## `screenshots/` (documentation only, not in the image)

Taken during test runs. Requisition and wave numbers were set artificially.
All but the login screen were captured before the rename; none of them show the name.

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
| `mapgen.py` | yes | Random battlefields from a seed. | `generate(seed=None, options=None, players=None)` (players makes a PvP map: `_try_network`, `_finish_pvp`, `_claims`, `PVP_SPEC`), `clean_options`, `SIZES`, `OPTIONS`, `new_seed()`, tile characters, `BIOMES`, lattice walk (`_walk`, `_lanes`, `_branch`). | none |
| `game.py` | yes | Authoritative simulation. No I/O, no clock. | `Game` (actions: `build`, `upgrade` (speed or power track), `sell`, `set_mode`, `gift`, `strike`, `call_wave`, `send_troop`, `upgrade_troop`, `add_player`; `tick(dt)`; `snapshot()`; `drain_events()`), `Player`, `Tower`, `Enemy`, `Rejected`. | `content`, `mapgen` |
| `lobby.py` | yes | Names, rooms, protocol, real-time loop. | `Lobby` (`connect`, `disconnect`, `receive`, `_dispatch`, `_hello`, `housekeeping`), `Room` (`start`, `_run`, `broadcast`), `Session` (rate limit), `clean_name()`. | `content`, `game` |
| `web.py` | yes | HTTP and WebSocket on asyncio. | `Server.handle`, `WebSocket` (framing, ping, limits), `FILES` whitelist, `accept_key()`, `encode_frame()`. | `__init__` (given a `Lobby`) |

## `static/` (browser client, no build step)

| File | Image | Responsibility | Main contents |
|---|---|---|---|
| `index.html` | yes | Page structure. | Sections `login`, `lobby`, `room`, `game`; HUD, canvas, sidebar, end panel, toast, reconnect overlay; difficulty options; key help. Element ids are referenced by `app.js`. |
| `style.css` | yes | Appearance and layout. | Theme variables in `:root`; layout; narrow-screen rules below 800 px. |
| `app.js` | yes | Everything the client does. | Networking (`connect`, `retry`, `send`, `handle`); screens (`show`, `renderRooms`, `renderRoom`, `addChat`); HUD (`updateHud`, `renderSelected`, `renderAllies`, `renderEnd`); input (armoury, tabs, keys, pointer); art (`paintTerrain`, `drawCitadel`, `drawLiveCitadel`, `drawTower`, `drawTroop`, `drawEnemy`); effects (`addEffect`); render loop (`frame`). |

## `tests/` (standard library `unittest`)

| File | Image | Purpose |
|---|---|---|
| `__init__.py` | no | Marks the package. Empty. |
| `test_game.py` | no | 65 tests: map determinism and lane integrity over 500 seeds, PvP map validity; build rules; repair pricing and every curse (`CurseTests`); player colours; ownership and leaving; gifting; orbital strike; defeat; scaling and the small-game income bonus; PvP troops, falls and wins; `RegressionTests` for each bug that was found and fixed. |
| `test_fuzz.py` | no | 5 seeded tests, about 11 s: random co-op, endless and PvP games, and 8,000 hostile or random protocol messages through the lobby. They check rules rather than outcomes: no crash; no negative or non-finite requisition; no tower on the road, on a rival's ground or on another tower; a refused action changes nothing; gifts conserve money; every snapshot is strict JSON; the server only sends message types `app.js` knows. A failure names the mode, seed and step; `play_randomly(mode, seed)` replays it. One test plants damage to prove the checker can fail. |
| `test_net.py` | no | 15 tests against a real server on a local port, with a minimal WebSocket client: static files and path traversal; name rules; shared host options, private-room passwords, solo rooms and colour choice; shared battle, rejoin and new map; joining a finished battle; hostile input; ping. |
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
| Look of units and battlefield | `static/app.js` |
| Menus and layout | `static/index.html`, `static/style.css` |
| Container | `Dockerfile` |

## Not in the project

There is no `requirements.txt` (no third-party runtime packages), no database and no
asset files. The unit tests need nothing beyond Python. Browser testing during the first build used
Playwright through a throwaway script that was not kept.

