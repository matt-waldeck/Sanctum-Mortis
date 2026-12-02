# Sanctum Mortis

Co-operative multiplayer tower defense in a grimdark gothic sci-fi setting.
Players use a web browser; the server is one Python container.

![Two players defending against a wave](screenshots/03-battle.png)

More in [`screenshots/`](screenshots/).

## Run

    docker build -t sanctum-mortis .
    docker run -d --name sanctum-mortis -p 8080:8080 --restart unless-stopped sanctum-mortis

Open `http://<server-address>:8080`. Without Docker (Python 3.10+): `python -m server`.

Settings: `PORT` (default 8080), `HOST` (default 0.0.0.0).

## How to play

1. Enter a name.
2. Open a war room, or join one (up to 6 players).
3. The host picks a difficulty, a battlefield size (small, medium or large) and a mode, then begins. Each battle gets a new random map.
4. Campaign: hold the citadel through 20 waves. Endless: hold it for as long as you can.
   Waves keep coming with a boss every fifth, and the end screen shows how many you cleared.
   Lives are shared; requisition (money) is your own.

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

Keys: `1`-`7` build, `U` upgrade, `X` dismantle, `T` targeting order, `Q` orbital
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

## Adding accounts later

Identity is decided in one place, `Lobby._hello` in `server/lobby.py`.
Check a token or password there; the rest of the server only uses the resulting name.
