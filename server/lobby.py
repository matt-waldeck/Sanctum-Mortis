"""Rooms, the client protocol and the real-time game loop."""
import asyncio
import hmac
import json
import logging
import math
import time

from . import content as C
from . import mapgen
from .game import Game, Rejected

log = logging.getLogger("sanctum-mortis")

SLOW_TICK = 0.03  # seconds of work in one 50 ms tick that are worth a log line
TICK = 1 / 20
BROADCAST_EVERY = 2  # ticks, so 10 snapshots per second
MAX_ROOMS = 50
EMPTY_ROOM_TTL = 120.0
RESERVED = {"system"}
PRIVACY = ("public", "private", "solo")  # solo: not listed and nobody else can join
MAX_PASSWORD = 32


def clean_name(raw):
    if not isinstance(raw, str):
        raise Rejected("Choose a name.")
    name = " ".join(raw.split())
    if not 2 <= len(name) <= 16 or not all(ch.isalnum() or ch in " _-'" for ch in name):
        raise Rejected("Names are 2-16 letters, numbers, spaces, - _ or '.")
    if name.casefold() in RESERVED:
        raise Rejected("That name is reserved.")
    return name


def _int(msg, key):
    value = msg.get(key)
    if type(value) is not int:
        raise Rejected("Malformed command.")
    return value


def _num(msg, key):
    value = msg.get(key)
    if type(value) not in (int, float) or not -1e6 <= value <= 1e6:  # also rejects NaN
        raise Rejected("Malformed command.")
    return float(value)


def _str(msg, key):
    value = msg.get(key)
    if not isinstance(value, str):
        raise Rejected("Malformed command.")
    return value


class Session:
    """One connected client. `conn` needs send_text(str)."""

    def __init__(self, conn):
        self.conn = conn
        self.name = None
        self.room = None
        self.colour = None  # index into C.PALETTE while in a room
        self.citadel = None  # None: automatic; "classic": the original citadel; a number: the citadel made from that seed
        self.tokens = 40.0
        self.last_msg = time.monotonic()

    def send(self, obj):
        self.conn.send_text(json.dumps(obj, separators=(",", ":")))

    def allow(self):
        """Token bucket: 20 messages per second, bursts of 40."""
        now = time.monotonic()
        self.tokens = min(40.0, self.tokens + (now - self.last_msg) * 20)
        self.last_msg = now
        if self.tokens < 1:
            return False
        self.tokens -= 1
        return True


def _clean_curses(value):
    """A list of curse ids from the client, checked and put in the order of C.CURSES. Anything odd is refused."""
    if not isinstance(value, list) or not all(isinstance(c, str) and c in C.CURSES for c in value):
        raise Rejected("Unknown curse.")
    return [k for k in C.CURSES if k in value]


MAX_SEED = mapgen.MAX_SEED  # map seeds carry the version of the map generator, see mapgen.py


def _clean_seed(value, limit=MAX_SEED, what="map"):
    """The seed a player asks for: None for a fresh random one (a new map each battle), else a whole number from 0 to `limit`.

    Digits typed into a text box arrive as a string, so a string of digits is accepted too; empty means random.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, str) and value.strip().isascii() and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= limit:
        raise Rejected(f"A seed is a whole number from 0 to {limit}, or empty for a random {what}.")
    return value


def _clean_citadel(value):
    """A player's citadel choice: None for the automatic one (random in PvP, the original otherwise), "classic" for the original,
    or a seed for a generated one."""
    if isinstance(value, str) and value.strip().casefold() == "classic":
        return "classic"
    return _clean_seed(value, C.MAX_CITADEL_SEED, "citadel")


class Room:
    def __init__(self, rid, title):
        self.id = rid
        self.title = title
        self.members = []  # sessions, oldest first; the first one is host
        self.game = None
        self.task = None
        self.empty_since = None
        # What the host has chosen for the next battle. Everyone in the room sees it; only the host changes it.
        self.settings = {"difficulty": "veteran", "mode": "campaign", "map": mapgen.clean_options(None),
                         "privacy": "public", "curses": [], "seed": None}
        self.password = None  # set exactly when privacy is "private"; never sent to clients
        self._sent, self._aim = {}, {}  # what every client already holds of the battle state (see _compact)
        self.perf = {"n": 0, "work": 0.0, "worst": 0.0, "bytes": 0, "warned": 0.0}

    @property
    def host(self):
        return self.members[0].name if self.members else None

    @property
    def status(self):
        if self.game is None:
            return "waiting"
        return "over" if self.game.over else "playing"

    def broadcast(self, obj):
        data = json.dumps(obj, separators=(",", ":"))
        self.perf["bytes"] += len(data) * len(self.members)
        for s in self.members:
            s.conn.send_text(data)

    def _compact(self, snap):
        """Leave out what every client already has, so a snapshot carries what changed.

        The tower list is most of a snapshot and rarely changes, so it is sent whole when something
        other than a turret's facing changes and otherwise left out; facings travel as `aim`, a list
        of [tower id, octant] for the turrets that turned (the sprites only have eight directions).
        The player list and the fixed battle settings are left out while unchanged. The client keeps
        the last value of each. Anyone who joins mid-battle is sent the whole state instead.
        """
        sent, aim = self._sent, self._aim
        towers = snap["towers"]
        octants = {t[0]: round(t[8] / (math.pi / 4)) % 8 for t in towers}
        shape = [t[:8] + t[9:] for t in towers]  # everything but the facing
        if sent.get("towers") != shape:
            sent["towers"] = shape
            aim.clear()
            aim.update(octants)
        else:
            del snap["towers"]
            turned = [[tid, o] for tid, o in octants.items() if aim.get(tid) != o]
            if turned:
                aim.update(octants)
                snap["aim"] = turned
        for key in ("players", "curses", "costMult"):
            if key in snap:
                if sent.get(key) == snap[key]:
                    del snap[key]
                else:
                    sent[key] = snap[key]
        return snap

    def info(self):
        return {"t": "room", "id": self.id, "title": self.title, "host": self.host,
                "status": self.status, "players": [s.name for s in self.members],
                "colours": [s.colour for s in self.members],
                "citadels": [s.citadel for s in self.members],
                "settings": self.settings, "locked": self.settings["privacy"] == "private"}

    def system(self, text):
        self.broadcast({"t": "chat", "from": None, "text": text})

    def taken_colours(self):
        """Colours in use here: the members', and in a running battle every seat's, absent players included."""
        taken = {s.colour for s in self.members}
        if self.game and not self.game.over:
            taken |= {p.colour for p in self.game.players.values()}
        return taken

    def free_colour(self):
        taken = self.taken_colours()
        return next(c for c in range(len(C.PALETTE)) if c not in taken)

    def start(self, difficulty="veteran", map_options=None, mode="campaign", curses=(), seed=None):
        self.stop()
        self.game = Game([s.name for s in self.members], seed=seed, difficulty=difficulty, map_options=map_options, mode=mode,
                         curses=curses, colours={s.name: s.colour for s in self.members},
                         citadels={s.name: s.citadel for s in self.members})
        log.info("room %s: battle started, seed %s, mode=%s, %s curses=%s", self.id, self.game.map["seed"], mode,
                 " ".join(f"{k}={v}" for k, v in self.game.map["options"].items()), ",".join(curses) or "none")
        self.broadcast(self.info())
        self.broadcast({"t": "start", "map": self.game.map})
        self._sent, self._aim = {}, {}
        self.perf = {"n": 0, "work": 0.0, "worst": 0.0, "bytes": 0, "warned": 0.0}
        self.broadcast(self._compact(self.game.snapshot() | {"events": []}))
        self.task = asyncio.create_task(self._run(self.game))

    def _note_work(self, game, took):
        """Keep simple timings for the end-of-battle log line, and flag a tick that eats much of its 50 ms."""
        p = self.perf
        p["n"] += 1
        p["work"] += took
        p["worst"] = max(p["worst"], took)
        if took > SLOW_TICK and time.monotonic() - p["warned"] > 10:
            p["warned"] = time.monotonic()
            log.warning("room %s: a tick took %.0f ms (wave %s, %s enemies, %s towers, %s players)",
                        self.id, took * 1000, game.wave, len(game.enemies), len(game.towers), len(self.members))

    def stop(self):
        if self.task:
            self.task.cancel()
            self.task = None

    async def _run(self, game):
        loop = asyncio.get_running_loop()
        next_tick, n = loop.time(), 0
        try:
            while True:
                next_tick += TICK
                await asyncio.sleep(max(0.0, next_tick - loop.time()))
                if loop.time() - next_tick > 1.0:
                    next_tick = loop.time()  # the host stalled; do not fast-forward
                if not self.members:
                    continue  # paused while nobody is watching
                began = time.perf_counter()
                game.tick(TICK)
                n += 1
                if n % BROADCAST_EVERY == 0 or game.over:
                    self.broadcast(self._compact(game.snapshot() | {"events": game.drain_events()}))
                self._note_work(game, time.perf_counter() - began)
                if game.over:
                    p = self.perf
                    log.info("room %s: %s at wave %s (%s ticks, %.1f ms average work, %.0f ms worst, %.0f KB of state sent)",
                             self.id, game.phase, game.wave, p["n"], p["work"] / max(1, p["n"]) * 1000, p["worst"] * 1000,
                             p["bytes"] / 1024)
                    self.broadcast(self.info())
                    return
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("room %s: game loop crashed", self.id)
            self.game = None
            self.system("The battle failed because of a server error.")
            self.broadcast(self.info())


class Lobby:
    def __init__(self):
        self.sessions = set()
        self.rooms = {}
        self._next_room = 1

    # ---- connection lifecycle --------------------------------------------
    def connect(self, conn):
        s = Session(conn)
        self.sessions.add(s)
        return s

    def disconnect(self, s):
        self.sessions.discard(s)
        if s.room:
            self._leave(s)

    def receive(self, s, text):
        if not s.allow():
            return
        try:
            msg = json.loads(text)
            if not isinstance(msg, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return
        try:
            self._dispatch(s, msg)
        except Rejected as err:
            s.send({"t": "error", "msg": str(err)})

    # ---- protocol ---------------------------------------------------------
    def _dispatch(self, s, msg):
        kind = msg.get("t")
        if kind == "hello":
            return self._hello(s, msg)
        if s.name is None:
            raise Rejected("Identify yourself first.")
        if kind == "create":
            return self._create(s)
        if kind == "join":
            password = msg.get("password")
            if password is not None and not isinstance(password, str):
                raise Rejected("Malformed command.")
            return self._join(s, _int(msg, "room"), password)
        room = s.room
        if room is None:
            raise Rejected("You are not in a war room.")
        if kind == "leave":
            self._leave(s)
            s.send({"t": "left"})
            s.send(self._room_list())
            return
        if kind == "chat":
            text = " ".join(_str(msg, "text").split())[:200]
            if text:
                room.broadcast({"t": "chat", "from": s.name, "text": text})
            return
        if kind == "colour":
            colour = _int(msg, "colour")
            if room.status == "playing":
                raise Rejected("Colours are chosen before the battle begins.")
            if colour not in range(len(C.PALETTE)):
                raise Rejected("Unknown colour.")
            if any(m is not s and m.colour == colour for m in room.members):
                raise Rejected("Another defender has that colour.")
            s.colour = colour
            return room.broadcast(room.info())
        if kind == "citadel":
            if room.status == "playing":
                raise Rejected("Citadels are chosen before the battle begins.")
            s.citadel = _clean_citadel(msg.get("design"))
            return room.broadcast(room.info())
        if kind == "settings":
            if s.name != room.host:
                raise Rejected("Only the host can change the options.")
            if room.status == "playing":
                raise Rejected("A battle is already under way.")
            self._apply_settings(room, msg)
            room.broadcast(room.info())
            return self._publish_rooms()
        if kind == "start":
            if s.name != room.host:
                raise Rejected("Only the host can start the battle.")
            if room.status == "playing":
                raise Rejected("A battle is already under way.")
            # Fields in the message override the room's settings for this battle only.
            difficulty = msg.get("difficulty", room.settings["difficulty"])
            if not isinstance(difficulty, str) or difficulty not in C.DIFFICULTIES:
                raise Rejected("Unknown difficulty.")
            try:
                map_options = mapgen.clean_options(msg["map"] if "map" in msg else room.settings["map"])
            except ValueError as err:
                raise Rejected(str(err))
            mode = msg.get("mode", room.settings["mode"])
            if not isinstance(mode, str) or mode not in C.MODES:
                raise Rejected("Unknown game mode.")
            curses = _clean_curses(msg["curses"] if "curses" in msg else room.settings["curses"])
            seed = _clean_seed(msg["seed"]) if "seed" in msg else room.settings["seed"]
            solo = room.settings["privacy"] == "solo"
            if mode == "pvp" and (solo or len(room.members) < C.PVP_MIN_PLAYERS):
                raise Rejected("A solo war room cannot hold a PvP battle." if solo else
                               f"A PvP battle needs at least {C.PVP_MIN_PLAYERS} players.")
            if solo:  # a solo battle is the host's alone: anyone else still in the room is sent back to the list
                for other in [m for m in room.members if m is not s]:
                    room.members.remove(other)
                    other.room = None
                    other.send({"t": "error", "msg": "The host began a solo battle."})
                    other.send({"t": "left"})
                    other.send(self._room_list())
            room.start(difficulty, map_options, mode, curses, seed)
            return self._publish_rooms()
        game = room.game
        if game is None:
            raise Rejected("The battle has not started.")
        if kind == "build":
            game.build(s.name, _str(msg, "kind"), _int(msg, "x"), _int(msg, "y"))
        elif kind == "upgrade":
            game.upgrade(s.name, _int(msg, "id"), _str(msg, "track"))
        elif kind == "repair":
            game.repair(s.name, _int(msg, "id"))
        elif kind == "sell":
            game.sell(s.name, _int(msg, "id"))
        elif kind == "mode":
            game.set_mode(s.name, _int(msg, "id"), _str(msg, "mode"))
        elif kind == "strike":
            game.strike(s.name, _num(msg, "x"), _num(msg, "y"))
        elif kind == "call":
            game.call_wave(s.name)
        elif kind == "send":
            game.send_troop(s.name, _str(msg, "kind"), _str(msg, "to"))
        elif kind == "upgrade_troop":
            game.upgrade_troop(s.name, _str(msg, "kind"), _str(msg, "track"))
        elif kind == "gift":
            to, amount = _str(msg, "to"), _int(msg, "amount")
            game.gift(s.name, to, amount)
            room.system(f"{s.name} sent {amount} requisition credits to {to}.")
        else:
            raise Rejected("Unknown command.")

    def _hello(self, s, msg):
        # The single place identity is decided. Accounts would be checked here.
        if s.name is not None:
            raise Rejected("Already identified.")
        name = clean_name(msg.get("name"))
        if any(o.name and o.name.casefold() == name.casefold() for o in self.sessions):
            raise Rejected("Someone is already using that name.")
        s.name = name
        s.send({"t": "welcome", "name": name, "protocol": C.PROTOCOL, "content": {
            "towers": C.TOWERS, "troops": C.TROOPS, "enemies": C.ENEMIES, "maxWaves": C.MAX_WAVES,
            "maxRank": C.MAX_RANK, "pvpHealth": C.PVP_CITADEL_HEALTH,
            "maxPlayers": C.MAX_PLAYERS, "palette": C.PALETTE, "sellRefund": C.SELL_REFUND, "curses": C.CURSES,
            "relicBonus": C.RELIC_RANGE_BONUS, "strikeCooldown": C.STRIKE_COOLDOWN,
            "strikeRadius": C.STRIKE_RADIUS, "maxMapSeed": mapgen.MAX_SEED}})
        s.send(self._room_list())

    def _create(self, s):
        if s.room:
            raise Rejected("Leave your current war room first.")
        self._prune()
        if len(self.rooms) >= MAX_ROOMS:
            raise Rejected("Too many war rooms are open. Join one instead.")
        rid = self._next_room
        self._next_room += 1
        self.rooms[rid] = Room(rid, f"{s.name}'s war room")
        self._join(s, rid)

    def _join(self, s, rid, password=None):
        if s.room:
            raise Rejected("Leave your current war room first.")
        room = self.rooms.get(rid)
        if room is None:
            raise Rejected("That war room has closed.")
        privacy = room.settings["privacy"]
        if privacy == "solo" and not (room.game and any(
                seat.casefold() == s.name.casefold() for seat in room.game.players)):
            # Only a player already seated in the running battle may come back. Same words as a closed room.
            raise Rejected("That war room has closed.")
        if privacy == "private" and not (
                password is not None and hmac.compare_digest(password.encode(), room.password.encode())):
            raise Rejected("Wrong password." if password else "That war room needs a password.")
        if len(room.members) >= C.MAX_PLAYERS:
            raise Rejected("That war room is full.")
        # Seats are matched case-insensitively so a returning player gets theirs back.
        if room.game and not room.game.over:
            for seat in room.game.players:
                if seat.casefold() == s.name.casefold():
                    s.name = seat
            seat_colour = room.game.players[s.name].colour if s.name in room.game.players else None
            s.colour = seat_colour if seat_colour is not None else room.free_colour()
            room.game.add_player(s.name, s.colour)
        else:
            s.colour = room.free_colour()
        s.room = room
        room.members.append(s)
        room.empty_since = None
        s.send(room.info() | {"you": s.name})
        room.broadcast(room.info())
        if room.game and not room.game.over:  # a finished battle: wait for the next one
            s.send({"t": "start", "map": room.game.map})
            s.send(room.game.snapshot() | {"events": []})
        room.system(f"{s.name} has joined.")
        self._publish_rooms()

    def _apply_settings(self, room, msg):
        """Validate everything first, then change everything, so a refused message changes nothing."""
        settings = dict(room.settings)
        if "difficulty" in msg:
            if not isinstance(msg["difficulty"], str) or msg["difficulty"] not in C.DIFFICULTIES:
                raise Rejected("Unknown difficulty.")
            settings["difficulty"] = msg["difficulty"]
        if "mode" in msg:
            if not isinstance(msg["mode"], str) or msg["mode"] not in C.MODES:
                raise Rejected("Unknown game mode.")
            settings["mode"] = msg["mode"]
        if "map" in msg:
            try:
                settings["map"] = mapgen.clean_options(msg["map"])
            except ValueError as err:
                raise Rejected(str(err))
        if "curses" in msg:
            settings["curses"] = _clean_curses(msg["curses"])
        if "seed" in msg:
            settings["seed"] = _clean_seed(msg["seed"])
        password = room.password
        if "privacy" in msg:
            if not isinstance(msg["privacy"], str) or msg["privacy"] not in PRIVACY:
                raise Rejected("Unknown privacy setting.")
            settings["privacy"] = msg["privacy"]
        if settings["privacy"] == "private":
            if "password" in msg:
                if not isinstance(msg["password"], str) or not 1 <= len(msg["password"]) <= MAX_PASSWORD:
                    raise Rejected(f"A password is 1 to {MAX_PASSWORD} characters.")
                password = msg["password"]
            if not password:
                raise Rejected("Set a password for a private war room.")
        else:
            password = None
        room.settings, room.password = settings, password

    def _leave(self, s):
        room, s.room = s.room, None
        room.members.remove(s)
        if room.game and s.name in room.game.players:
            room.game.players[s.name].online = False
        if room.members:
            room.system(f"{s.name} has left.")
            room.broadcast(room.info())
        elif room.status == "playing":
            room.empty_since = time.monotonic()  # keep it so people can rejoin
        else:
            self._close(room)
        self._publish_rooms()

    def _close(self, room):
        room.stop()
        self.rooms.pop(room.id, None)

    def _prune(self):
        now = time.monotonic()
        expired = [r for r in self.rooms.values()
                   if r.empty_since is not None and now - r.empty_since > EMPTY_ROOM_TTL]
        for room in expired:
            self._close(room)
        return bool(expired)

    def _room_list(self):
        return {"t": "rooms", "rooms": [
            {"id": r.id, "title": r.title, "players": len(r.members), "status": r.status,
             "wave": r.game.wave if r.game else 0, "locked": r.settings["privacy"] == "private"}
            for r in self.rooms.values() if r.settings["privacy"] != "solo"]}

    def _publish_rooms(self):
        listing = self._room_list()
        for s in self.sessions:
            if s.name and not s.room:
                s.send(listing)

    async def housekeeping(self):
        while True:
            await asyncio.sleep(10)
            self._prune()
            self._publish_rooms()
