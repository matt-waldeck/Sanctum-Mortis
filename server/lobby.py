"""Rooms, the client protocol and the real-time game loop."""
import asyncio
import json
import logging
import time

from . import content as C
from . import mapgen
from .game import Game, Rejected

log = logging.getLogger("sanctum-mortis")

TICK = 1 / 20
BROADCAST_EVERY = 2  # ticks, so 10 snapshots per second
MAX_ROOMS = 50
EMPTY_ROOM_TTL = 120.0
RESERVED = {"system"}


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


class Room:
    def __init__(self, rid, title):
        self.id = rid
        self.title = title
        self.members = []  # sessions, oldest first; the first one is host
        self.game = None
        self.task = None
        self.empty_since = None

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
        for s in self.members:
            s.conn.send_text(data)

    def info(self):
        return {"t": "room", "id": self.id, "title": self.title, "host": self.host,
                "status": self.status, "players": [s.name for s in self.members]}

    def system(self, text):
        self.broadcast({"t": "chat", "from": None, "text": text})

    def start(self, difficulty="veteran", map_options=None, mode="campaign"):
        self.stop()
        self.game = Game([s.name for s in self.members], difficulty=difficulty, map_options=map_options, mode=mode)
        log.info("room %s: battle started, seed %s, mode=%s, %s", self.id, self.game.map["seed"], mode,
                 " ".join(f"{k}={v}" for k, v in self.game.map["options"].items()))
        self.broadcast(self.info())
        self.broadcast({"t": "start", "map": self.game.map})
        self.broadcast(self.game.snapshot() | {"events": []})
        self.task = asyncio.create_task(self._run(self.game))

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
                game.tick(TICK)
                n += 1
                if n % BROADCAST_EVERY == 0 or game.over:
                    self.broadcast(game.snapshot() | {"events": game.drain_events()})
                if game.over:
                    log.info("room %s: %s at wave %s", self.id, game.phase, game.wave)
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
            return self._join(s, _int(msg, "room"))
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
        if kind == "start":
            if s.name != room.host:
                raise Rejected("Only the host can start the battle.")
            if room.status == "playing":
                raise Rejected("A battle is already under way.")
            difficulty = msg.get("difficulty", "veteran")
            if difficulty not in list(C.DIFFICULTIES):
                raise Rejected("Unknown difficulty.")
            try:
                map_options = mapgen.clean_options(msg.get("map"))
            except ValueError as err:
                raise Rejected(str(err))
            mode = msg.get("mode", "campaign")
            if not isinstance(mode, str) or mode not in C.MODES:
                raise Rejected("Unknown game mode.")
            if mode == "pvp" and len(room.members) < C.PVP_MIN_PLAYERS:
                raise Rejected(f"A PvP battle needs at least {C.PVP_MIN_PLAYERS} players.")
            room.start(difficulty, map_options, mode)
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
            "maxPlayers": C.MAX_PLAYERS, "sellRefund": C.SELL_REFUND,
            "relicBonus": C.RELIC_RANGE_BONUS, "strikeCooldown": C.STRIKE_COOLDOWN,
            "strikeRadius": C.STRIKE_RADIUS}})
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

    def _join(self, s, rid):
        if s.room:
            raise Rejected("Leave your current war room first.")
        room = self.rooms.get(rid)
        if room is None:
            raise Rejected("That war room has closed.")
        if len(room.members) >= C.MAX_PLAYERS:
            raise Rejected("That war room is full.")
        # Seats are matched case-insensitively so a returning player gets theirs back.
        if room.game and not room.game.over:
            for seat in room.game.players:
                if seat.casefold() == s.name.casefold():
                    s.name = seat
            room.game.add_player(s.name)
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
             "wave": r.game.wave if r.game else 0} for r in self.rooms.values()]}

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
