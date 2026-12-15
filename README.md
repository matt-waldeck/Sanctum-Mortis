# Sanctum Mortis

Co-operative multiplayer tower defense in a grimdark gothic sci-fi setting, in pixel art with a chiptune soundtrack.
Players use a web browser; the server is one Python container.

![Two players defending against a wave](screenshots/03-battle.png)

More in [`screenshots/`](screenshots/). To retake them: `python tools/take_screenshots.py` (needs Playwright).

## Run

    docker build -t sanctum-mortis .
    docker run -d --name sanctum-mortis -p 8080:8080 --restart unless-stopped sanctum-mortis

Open `http://<server-address>:8080`. Without Docker (Python 3.10+): `python -m server`.

Settings: `PORT` (default 8080), `HOST` (default 0.0.0.0).

## Audio

The browser client includes an original 8-bit chiptune audio set (dark, simple and gritty, to match the pixel art) and a small Web Audio manager. Music and effects run locally in each player's browser; they do not add server-side audio processing, third-party services, or runtime Python dependencies. Browsers unlock playback after the player's first interaction. Use the **Audio** control in the lower-right corner to adjust master, music and effects levels or mute playback; settings are saved in that browser.

The soundtrack changes between the war-room/preparation state and active waves, then plays a distinct victory or defeat cue. Gameplay events drive weapon, explosion, enemy, repair and citadel effects. See [`AUDIO.md`](agent\AUDIO.md) for the asset map and how the sounds are made (`tools/generate_audio.py`, which needs NumPy only to regenerate them).

## How to play

1. Enter a name.
2. Open a war room, or join one (up to 6 players).
3. The host picks a difficulty, a battlefield size (small, medium or large) and a mode (Campaign, Endless or PvP), then begins. Each battle gets a new random map.
4. Campaign: hold the citadel through 20 waves. Endless: hold it for as long as you can.
   Waves keep coming with a boss every fifth, and the end screen shows how many you cleared.
   Lives are shared; requisition (money) is your own.
5. PvP (2 to 6 players): every player has their own citadel, joined to the others by one road
   network. Defend yours with towers on your own tinted ground, and send troops at rivals. The
   two gates keep sending enemies at everyone, so there is always something to kill for money.
   The last citadel standing wins.

| Emplacement     | Role                                      |
|-----------------|-------------------------------------------|
| Gatling Sentry  | Cheap rapid fire, weak against armour     |
| Pyre Censer     | Area burn, ignores armour, short range    |
| Siege Mortar    | Long-range blast, cannot fire up close    |
| Sunlance        | Heavy single hits, pierces armour         |
| Null Obelisk    | Slows enemies                             |
| Storm Reliquary | Chain lightning                           |
| Tithe Shrine    | Deals no damage; pays its owner requisition |

- Gold-marked "hallowed ground" gives +25% range.
- Each player has an orbital strike on a cooldown.
- Calling a wave early pays 1 requisition per second skipped.
- You can send allies requisition, 50 at a time.
- If you drop out, rejoin the same room with the same name to get your seat back.
  A battle with nobody in it pauses, and is removed after about 2 minutes.

Every tower has a speed upgrade (fire rate), a power upgrade (damage) and a range upgrade, three ranks each.
Towers occasionally break down at the start of a wave (1 in 100 each); click a tower to see its stats,
upgrade it, or repair it: 20% of its price plus 25% of whatever you spent upgrading it, so a well-upgraded tower costs real money to fix.
The host can switch on **curses** in the room for extra challenges; the first, Unmending, forbids repairs altogether.
Click `?` at the top right of the battle screen for all the keyboard shortcuts.

PvP troops (cost, then what they trade): `~` opens the Troops tab, `1`-`5` picks one, and each click on a
rival's citadel sends one. A troop that lands takes citadel health and pays you a bonus.

| Troop           | Speed     | Health | Citadel damage |
|-----------------|-----------|--------|----------------|
| Penal Conscript | medium    | low    | 1              |
| Dust Outrider   | fastest   | low    | 1              |
| Ash Zealot      | fast      | medium | 3              |
| Iron Legionary  | slow      | high   | 8              |
| Bastion Walker  | slowest   | huge   | 22             |

Troops have the same two upgrades (march speed and health), per troop type, and they apply to
troops sent afterwards.

Keys: `1`-`7` build, `S` speed, `P` power and `R` range upgrade, `~` towers/troops tab (PvP), `F` repair, `X` dismantle, `T` targeting order, `Q` orbital
strike, `Space` call wave, `Esc` or right-click cancel, `Shift`-click place several.

## Developing

Start with [agent/CONTEXT.md](agent/CONTEXT.md) (design, protocol, recipes, known issues) and
[agent/MANIFEST.md](agent/MANIFEST.md) (what each file does).

## Layout

    server/content.py   towers, enemies, waves, difficulty (tune balance here)
    server/mapgen.py    random map generation from a seed
    server/game.py      authoritative simulation (20 ticks per second)
    server/lobby.py     rooms, protocol, game loop
    server/web.py       static files and WebSocket, standard library only
    static/             browser client (plain HTML, CSS, canvas)
    tests/              unit and network tests, balance bots

    python -m unittest discover -s tests -t .
    python -m tests.balance        # several minutes

## Before putting it on the public internet

- There are no accounts: anyone who reaches the server can play, and a free name
  can be taken by anyone, including the seat of a player who disconnected.
- It speaks plain HTTP. Put it behind a reverse proxy that adds TLS and forwards
  WebSocket upgrades on `/ws`. The client switches to `wss://` by itself.
- There is no per-address rate limit; add one at the proxy.
- Rooms live in memory, so restarting the container ends all battles.
- Bandwidth is about 0.07 GB an hour for a 4-player battle (state is sent only when it changes, and compressed). The proxy should pass
  `Sec-WebSocket-Extensions` through, which most do; without it the game works at about three times that.

## Adding accounts later

Identity is decided in one place, `Lobby._hello` in `server/lobby.py`.
Check a token or password there; the rest of the server only uses the resulting name.

## Third-party material

The interface font is Press Start 2P by CodeMan38, under the SIL Open Font License 1.1. The font files and the
licence text are in `static/fonts/` and are served by the game itself, so nothing is loaded from another site.
