"""Random play and hostile messages. Nothing here knows what the right outcome is; it only checks that
the rules never break: no crash, no impossible state, nothing the browser could not parse.

Everything is seeded, so a failure repeats. The message names the game (mode and seed) and the step.
To dig into one, call `play_randomly(mode, seed)` from a shell and inspect the game it returns.
"""
import asyncio
import json
import math
import random
import unittest

from server import content as C
from server import mapgen
from server.game import Game, Rejected
from server.lobby import Lobby

# ---------------------------------------------------------------- random play against the rules


def problems(g):
    """Everything that must hold after any tick, whatever the players did. Returns a list of complaints."""
    out = []
    taken = set()
    for t in g.towers.values():
        if (t.x, t.y) in taken:
            out.append("two towers on one tile")
        taken.add((t.x, t.y))
        if g.map["tiles"][t.y][t.x] not in (mapgen.GROUND, mapgen.RELIC):
            out.append("a tower on ground that cannot be built on")
        owner = g.players.get(t.owner)
        if owner is None:
            out.append("a tower with no owner")
        elif g.pvp and not owner.alive:
            out.append("a fallen player's tower survived")
        elif g.pvp and g.map["claims"][t.y][t.x] != str(owner.index):
            out.append("a tower on a rival's ground")
    for p in g.players.values():
        if not math.isfinite(p.req) or p.req < -1e-6:
            out.append(f"{p.name} has {p.req} requisition")
        if g.pvp and p.alive and p.lives <= 0 and not g.over:
            out.append(f"{p.name}'s citadel is at {p.lives} but still stands")
    if not g.pvp and g.lives < 0:
        out.append("negative lives")
    for e in g.enemies:
        if not math.isfinite(e.hp):
            out.append("an enemy with non-finite health")
        if not 0 <= e.lane < len(g.map["paths"]) or e.d < 0:
            out.append("an enemy off its lane")
        if g.pvp and e.target is not None and not e.target.alive and not e.dead:
            out.append("an enemy still aimed at a fallen citadel")
    if not g.pvp and any(a[0] > b[0] for a, b in zip(g.spawns, g.spawns[1:])):
        out.append("co-op spawns out of order")
    if g.over and g.pvp and g.winner not in g.players:
        out.append("a finished PvP battle with no winner")
    try:  # what the browser receives must be strict JSON: no NaN, no infinity
        json.dumps(g.snapshot(), allow_nan=False)
        json.dumps(g.drain_events(), allow_nan=False)
    except Exception as err:  # any failure to describe the game to a browser is a bug
        out.append(f"the snapshot cannot be sent: {type(err).__name__}: {err}")
    return out


def fingerprint(g):
    """Everything an action could change, to prove that a refused action changed nothing."""
    return (
        [(p.name, round(p.req, 6), p.strike_cd, p.online, p.lives, p.alive, p.sent, [list(r) for r in p.ranks.values()])
         for p in g.players.values()],
        [(t.id, t.kind, t.x, t.y, t.owner, t.speed, t.power, t.reach, t.mode, t.broken, t.invested)
         for t in g.towers.values()],
        len(g.enemies), len(g.spawns), len(g.pending), g.phase, g.wave, g.lives,
    )


def act(g, rnd, names):
    """One random player action. Illegal ones are expected and refused; anything else is a bug."""
    name, roll = rnd.choice(names), rnd.random()
    w, h = g.map["w"], g.map["h"]
    towers = list(g.towers)
    if roll < 0.08:
        g.build(name, rnd.choice(list(C.TOWERS)), rnd.randrange(w), rnd.randrange(h))
    elif roll < 0.10 and towers:
        g.upgrade(name, rnd.choice(towers), rnd.choice(["speed", "power", "range"]))
    elif roll < 0.11 and towers:
        g.sell(name, rnd.choice(towers))
    elif roll < 0.12 and towers:
        g.repair(name, rnd.choice(towers))
    elif roll < 0.125 and towers:
        g.set_mode(name, rnd.choice(towers), rnd.choice(["first", "last", "strong"]))
    elif roll < 0.13:
        g.strike(name, rnd.uniform(0, w), rnd.uniform(0, h))
    elif roll < 0.135:
        g.call_wave(name)
    elif roll < 0.155 and g.pvp:
        g.send_troop(name, rnd.choice(list(C.TROOPS)), rnd.choice(names))
    elif roll < 0.16 and g.pvp:
        g.upgrade_troop(name, rnd.choice(list(C.TROOPS)), rnd.choice(["speed", "power"]))
    elif roll < 0.165 and not g.pvp:
        total = sum(p.req for p in g.players.values())
        g.gift(name, rnd.choice(names), rnd.randint(-5, 200))
        assert math.isclose(sum(p.req for p in g.players.values()), total), "a gift created or destroyed requisition"
    elif roll < 0.17:
        player = g.players[name]  # drop out, or slip back in
        player.online = not player.online
    elif roll < 0.172 and not g.pvp and len(g.players) < C.MAX_PLAYERS:
        late = f"late{len(g.players)}"
        g.add_player(late)
        names.append(late)


def play_randomly(mode, seed, steps=3000):
    """Play one game at random for up to `steps` rounds of one action and a fifth of a second. Returns the game."""
    rnd = random.Random(seed)
    players = rnd.randint(2, C.MAX_PLAYERS) if mode == "pvp" else rnd.randint(1, 4)
    names = [f"p{i}" for i in range(players)]
    g = Game(names, seed=seed, mode=mode, difficulty=rnd.choice(list(C.DIFFICULTIES)),
             map_options={"size": rnd.choice(list(mapgen.SIZES))},
             curses=rnd.sample(list(C.CURSES), rnd.randint(0, len(C.CURSES))))
    for step in range(steps):
        label = f"{mode} seed {seed} step {step}"
        before = fingerprint(g)
        try:
            act(g, rnd, names)
        except Rejected:
            if fingerprint(g) != before:
                raise AssertionError(f"{label}: a refused action still changed the game")
        except Exception as err:
            raise AssertionError(f"{label}: an action raised {type(err).__name__}: {err}") from err
        try:
            for _ in range(4):
                g.tick(0.05)
        except Exception as err:
            raise AssertionError(f"{label}: a tick raised {type(err).__name__}: {err}") from err
        found = problems(g)
        if found:
            raise AssertionError(f"{label}: {'; '.join(sorted(set(found)))}")
        if g.over:
            break
    return g


class RandomPlayTests(unittest.TestCase):
    GAMES = 8  # per mode

    def test_random_co_op_games_never_break_the_rules(self):
        for seed in range(self.GAMES):
            play_randomly("campaign", seed)

    def test_random_endless_games_never_break_the_rules(self):
        for seed in range(self.GAMES):
            play_randomly("endless", seed)

    def test_random_pvp_games_never_break_the_rules(self):
        for seed in range(self.GAMES):
            play_randomly("pvp", seed)

    def test_the_checker_notices_broken_games(self):
        """A fuzzer that cannot fail proves nothing: plant each kind of damage and expect a complaint."""
        g = Game(["a", "b"], seed=3)
        self.assertEqual(problems(g), [])
        g.players["a"].req = -50
        self.assertIn("a has -50 requisition", problems(g))
        g.players["a"].req = float("nan")
        self.assertTrue(any("requisition" in p for p in problems(g)))
        g.players["a"].req = 100
        g.lives = -1
        self.assertIn("negative lives", problems(g))
        g.lives = 20
        g.build("a", "sentry", *self.free_tile(g))
        tower = next(iter(g.towers.values()))
        tower.x, tower.y = g.map["paths"][0][4]  # a tower in the middle of the road
        self.assertIn("a tower on ground that cannot be built on", problems(g))
        g.players["a"].req = float("inf")
        self.assertTrue(any("requisition" in p for p in problems(g)))

    @staticmethod
    def free_tile(g):
        for y, row in enumerate(g.map["tiles"]):
            for x, tile in enumerate(row):
                if tile == mapgen.GROUND:
                    return x, y


# ---------------------------------------------------------------- hostile messages against the lobby

# What the browser may be sent: anything else would be a protocol change that app.js does not know.
SERVER_MESSAGES = {"welcome", "rooms", "room", "left", "start", "state", "chat", "error"}
FIELDS = ("name", "room", "text", "difficulty", "map", "mode", "kind", "x", "y", "id", "track", "to", "amount", "privacy", "password", "curses", "colour")
ODD = [None, True, False, 0, 1, -1, 2, 7, 10 ** 30, -10 ** 30, 1.5, float("nan"), float("inf"), "", "a", "sentry",
       "first", "power", "range", [], {}, [1], {"a": 1}, 5, 400, 1e7]
KINDS = ["hello", "create", "join", "leave", "chat", "start", "settings", "colour", "build", "upgrade", "repair", "sell", "mode", "strike",
         "call", "send", "upgrade_troop", "gift", "bogus", None, 5]


class Conn:
    """Stands in for a WebSocket: keeps everything the server sends."""

    def __init__(self):
        self.out = []

    def send_text(self, text):
        self.out.append(json.loads(text))


class LobbyFuzzTests(unittest.TestCase):
    STEPS = 8000

    @staticmethod
    def own_tile(rnd, game, name):
        """A tile this player may build on (their own ground in PvP), found by random probing."""
        player = game.players.get(name)
        for _ in range(200):
            x, y = rnd.randrange(game.map["w"]), rnd.randrange(game.map["h"])
            if game.map["tiles"][y][x] in (mapgen.GROUND, mapgen.RELIC) and (
                    not game.pvp or (player and game.map["claims"][y][x] == str(player.index))):
                return x, y
        return 0, 0

    def message(self, rnd, names, game, sender):
        # Mostly noise, but some well-formed commands, or the rules behind the parsing are never reached.
        if game and rnd.random() < 0.15:
            x, y = self.own_tile(rnd, game, sender)
            return json.dumps({"t": "build", "kind": rnd.choice(list(C.TOWERS)), "x": x, "y": y})
        if game and game.pvp and rnd.random() < 0.05:
            return json.dumps({"t": "send", "kind": rnd.choice(list(C.TROOPS)), "to": rnd.choice(names)})
        if game and rnd.random() < 0.08:  # strikes, with one coordinate often hostile: NaN, infinite, off the map
            w, h = game.map["w"], game.map["h"]
            bad = [float("nan"), float("inf"), float("-inf"), -1, w + 1, h + 1, 1e9, 1e300]
            x, y = rnd.uniform(0, w), rnd.uniform(0, h)
            if rnd.random() < 0.6:
                if rnd.random() < 0.5:
                    x = rnd.choice(bad)
                else:
                    y = rnd.choice(bad)
            return json.dumps({"t": "strike", "x": x, "y": y})
        msg = {"t": rnd.choice(KINDS)}
        for key in FIELDS:
            if rnd.random() > 0.6:
                continue
            value = rnd.choice(ODD)
            if key == "kind" and rnd.random() < 0.5:
                value = rnd.choice(list(C.TOWERS) + list(C.TROOPS))
            elif key == "id" and game and game.towers and rnd.random() < 0.7:
                value = rnd.choice(list(game.towers))
            elif key == "to" and rnd.random() < 0.5:
                value = rnd.choice(names)
            elif key == "mode" and rnd.random() < 0.5:
                value = rnd.choice(["campaign", "endless", "pvp", "first", "last", "strong"])
            elif key in ("x", "y") and rnd.random() < 0.6:
                value = rnd.randrange(27 if key == "x" else 18)
            elif key == "colour" and rnd.random() < 0.7:
                value = rnd.choice([0, 3, 11, 12, -1, 1.5, True, "1", None])
            elif key == "curses" and rnd.random() < 0.7:
                value = rnd.choice([[], list(C.CURSES), rnd.sample(list(C.CURSES), 2), ["unmending", "unmending"], ["x"], "unmending", [None]])
            elif key == "privacy" and rnd.random() < 0.6:
                value = rnd.choice(["public", "private", "solo", "friends"])
            elif key == "password" and rnd.random() < 0.6:
                value = rnd.choice(["pw", "x" * 33, "secret"])
            elif key == "map" and rnd.random() < 0.5:
                value = rnd.choice([{"size": "small"}, {"size": "large"}, {"size": "huge"}, {"x": 1}, None, "s"])
            msg[key] = value
        return json.dumps(msg)  # NaN and Infinity are written as the bare words a hostile client could send

    def test_hostile_messages_are_refused_without_breaking_anything(self):
        asyncio.run(self.hostile_messages())  # a running loop, because starting a battle schedules its game loop

    async def hostile_messages(self):
        rnd = random.Random(7)
        lobby, names, sessions = Lobby(), ["alpha", "bravo", "charlie", "delta"], []
        for name in names:
            conn = Conn()
            session = lobby.connect(conn)
            lobby.receive(session, json.dumps({"t": "hello", "name": name}))
            sessions.append((session, conn))
        first = sessions[0][0]
        lobby.receive(first, json.dumps({"t": "create"}))
        for session, _ in sessions[1:]:
            lobby.receive(session, json.dumps({"t": "join", "room": 1}))
        lobby.receive(first, json.dumps({"t": "start", "mode": "pvp"}))
        room = lobby.rooms[1]
        self.assertIsNotNone(room.game)

        built = ticks = 0
        for step in range(self.STEPS):
            session, _ = rnd.choice(sessions)
            session.tokens = 40.0  # the rate limit has its own test; here every message must reach the rules
            game = room.game
            try:
                lobby.receive(session, self.message(rnd, names, game, session.name))  # only a clean refusal may come back
            except Exception as err:
                self.fail(f"step {step}: a message escaped as {type(err).__name__}: {err}")
            game = room.game
            if game:
                built = max(built, len(game.towers))
                for _ in range(3):
                    game.tick(0.05)
                    ticks += 1
                found = problems(game)
                self.assertEqual(found, [], f"step {step}")
                if game.over and room.members:
                    lobby.receive(room.members[0], json.dumps({"t": "start", "mode": rnd.choice(["campaign", "pvp"])}))
        self.assertGreater(ticks, 0)
        self.assertGreater(built, 0, "the fuzzer never got a tower built, so it tested too little")
        for _, conn in sessions:
            for msg in conn.out:
                self.assertIn(msg.get("t"), SERVER_MESSAGES, msg)
        for room in lobby.rooms.values():
            room.stop()


if __name__ == "__main__":
    unittest.main()
