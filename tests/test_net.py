"""Runs the real server on a local port and talks to it over real WebSockets."""
import asyncio
import base64
import json
import os
import gzip
import struct
import unittest
import zlib
from pathlib import Path

from server import __version__, mapgen
from server import content as C
from server.lobby import Lobby
from server.web import Server, accept_key, negotiate_deflate, unmask


class Client:
    @classmethod
    async def open(cls, port, name=None, deflate=False):
        self = cls()
        self.deflate, self.packed_frames, self.state = deflate, 0, None
        self.reader, self.writer = await asyncio.open_connection("127.0.0.1", port)
        key = base64.b64encode(os.urandom(16)).decode()
        offer = "Sec-WebSocket-Extensions: permessage-deflate; client_max_window_bits\r\n" if deflate else ""
        self.writer.write((f"GET /ws HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n{offer}\r\n").encode())
        head = await self.reader.readuntil(b"\r\n\r\n")
        assert b"101" in head and accept_key(key).encode() in head
        self.negotiated = b"permessage-deflate" in head
        if deflate:
            assert b"server_no_context_takeover" in head and b"client_no_context_takeover" in head
        else:
            assert not self.negotiated
        if name:
            self.send(t="hello", name=name)
        return self

    def send_raw(self, payload, opcode=1, pack=False):
        flag = 0x40 if pack else 0
        if pack:
            packer = zlib.compressobj(6, zlib.DEFLATED, -15)
            payload = (packer.compress(payload) + packer.flush(zlib.Z_SYNC_FLUSH))[:-4]
        mask, n = os.urandom(4), len(payload)
        head = bytes([0x80 | flag | opcode, 0x80 | n]) if n < 126 else bytes([0x80 | flag | opcode, 0xFE]) + struct.pack("!H", n)
        self.writer.write(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def send(self, **msg):
        self.send_raw(json.dumps(msg).encode(), pack=self.deflate)

    def merge(self, msg):
        """Fill in what the server left out of a state, as app.js does; msg["sent"] lists what actually arrived."""
        msg["sent"] = sorted(msg)
        if self.state:
            for key in ("towers", "players", "curses", "costMult"):
                if key not in msg and key in self.state:
                    msg[key] = self.state[key]
        for tid, octant in msg.get("aim", []):
            for t in msg["towers"]:
                if t[0] == tid:
                    t[8] = octant * 3.141592653589793 / 4
        self.state = msg

    async def frame(self):
        b1, b2 = await self.reader.readexactly(2)
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack("!H", await self.reader.readexactly(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", await self.reader.readexactly(8))[0]
        data = await self.reader.readexactly(n)
        if b1 & 0x40:  # RSV1: a deflated message
            self.packed_frames += 1
            data = zlib.decompressobj(-15).decompress(data + b"\x00\x00\xff\xff")
        return b1 & 0x0F, data

    async def expect(self, kind, where=lambda m: True):
        async def find():
            while True:
                opcode, data = await self.frame()
                if opcode == 1:
                    msg = json.loads(data)
                    if msg["t"] == "state":
                        self.merge(msg)
                    if msg["t"] == kind and where(msg):
                        return msg
        return await asyncio.wait_for(find(), 5)

    def close(self):
        self.writer.close()


class NetTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.lobby = Lobby()
        self.server = await asyncio.start_server(Server(self.lobby).handle, "127.0.0.1", 0, limit=16384)
        self.port = self.server.sockets[0].getsockname()[1]
        self.clients = []

    async def asyncTearDown(self):
        for c in self.clients:
            c.close()
        await asyncio.sleep(0.05)
        for room in list(self.lobby.rooms.values()):
            room.stop()
        self.server.close()

    async def client(self, name=None, deflate=False):
        c = await Client.open(self.port, name, deflate)
        self.clients.append(c)
        if name:
            await c.expect("welcome")
        return c

    async def http(self, path, headers=""):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        writer.write(f"GET {path} HTTP/1.1\r\nHost: x\r\n{headers}\r\n".encode())
        data = await reader.read()
        writer.close()
        return data

    async def test_static_files_and_no_traversal(self):
        for path in ("/", "/app.js", "/audio.js", "/style.css", "/audio/music_sanctum.wav", "/audio/sfx_tower_shot.wav", "/healthz"):
            self.assertTrue((await self.http(path)).startswith(b"HTTP/1.1 200"), path)
        page = await self.http("/")
        self.assertIn(f"Version {__version__}".encode(), page)
        self.assertNotIn(b"__VERSION__", page)
        self.assertRegex(page, rb'src="app\.js\?v=[0-9a-f]{10}"')
        self.assertRegex(page, rb'src="audio\.js\?v=[0-9a-f]{10}"')
        self.assertRegex(page, rb'href="style\.css\?v=[0-9a-f]{10}"')
        self.assertIn(b"Content-Type: audio/wav", await self.http("/audio/music_sanctum.wav"))
        self.assertTrue((await self.http("/app.js?v=abc")).startswith(b"HTTP/1.1 200"))  # the query is ignored
        for path in ("/../server/lobby.py", "/%2e%2e/Dockerfile", "/server/web.py"):
            self.assertTrue((await self.http(path)).startswith(b"HTTP/1.1 404"), path)

    async def test_welcome_carries_the_protocol_number(self):
        c = await self.client()
        c.send(t="hello", name="Ann")
        welcome = await c.expect("welcome")
        self.assertEqual(welcome["protocol"], C.PROTOCOL)
        # The number in app.js must match, or the client will warn that it is out of date.
        js = (Path(__file__).resolve().parent.parent / "static" / "app.js").read_text()
        self.assertIn(f"const PROTOCOL = {C.PROTOCOL};", js)

    async def test_pvp_battle_needs_two_players_gives_each_a_citadel_and_takes_troops(self):
        ann, bob = await self.client("Ann"), await self.client("Bob")
        ann.send(t="create")
        room = (await ann.expect("room"))["id"]
        ann.send(t="start", mode="pvp")
        self.assertIn("at least 2", (await ann.expect("error"))["msg"])
        bob.send(t="join", room=room)
        await bob.expect("room")
        ann.send(t="start", mode="pvp", map={"size": "small"})
        m = (await ann.expect("start"))["map"]
        self.assertEqual(await bob.expect("start"), {"t": "start", "map": m})
        self.assertEqual((len(m["citadels"]), len(m["gates"]), m["players"]), (2, 2, 2))
        state = await bob.expect("state")
        self.assertEqual((state["mode"], [p["hp"] for p in state["players"]]), ("pvp", [C.PVP_CITADEL_HEALTH] * 2))

        ann.send(t="send", kind="conscript", to="Bob")
        state = await bob.expect("state", lambda s: s["enemies"])
        self.assertEqual(state["enemies"][0][6], 0)  # sent from seat 0
        ann.send(t="send", kind="conscript", to="Ann")  # not at yourself
        self.assertIn("rival", (await ann.expect("error"))["msg"])
        ann.send(t="upgrade_troop", kind="conscript", track="speed")
        state = await ann.expect("state", lambda s: s["players"][0]["ranks"][0] == [1, 0])
        ann.send(t="gift", to="Bob", amount=50)
        self.assertIn("charity", (await ann.expect("error"))["msg"])

        ann.close()  # a stranger cannot take a seat in a running PvP battle, but Ann can come back
        await bob.expect("state", lambda s: not s["players"][0]["online"])
        carl = await self.client("Carl")
        carl.send(t="join", room=room)
        self.assertIn("no free seat", (await carl.expect("error"))["msg"])

    async def test_names_are_validated_and_unique(self):
        await self.client("Ann")
        other = await self.client()
        for bad in ("a", "x" * 17, "<script>", "ann", None):
            other.send(t="hello", name=bad)
            await other.expect("error")

    async def test_two_players_share_a_battle_and_rejoin(self):
        ann, bob = await self.client("Ann"), await self.client("Bob")
        ann.send(t="create")
        room = (await ann.expect("room"))["id"]
        bob.send(t="join", room=room)
        await bob.expect("room")
        bob.send(t="start")
        self.assertIn("host", (await bob.expect("error"))["msg"])
        ann.send(t="start", difficulty="veteran")
        first = (await ann.expect("start"))["map"]
        self.assertEqual(first, (await bob.expect("start"))["map"])

        tiles = first["tiles"]
        x, y = next((x, y) for y, row in enumerate(tiles) for x, c in enumerate(row) if c == ".")
        bob.send(t="build", kind="sentry", x=x, y=y)
        state = await ann.expect("state", lambda m: m["towers"])
        self.assertEqual(state["towers"][0][6], "Bob")

        ann.send(t="call")
        await bob.expect("state", lambda m: m["enemies"])

        bob.close()
        await ann.expect("state", lambda m: not m["players"][1]["online"])
        bob = await self.client("bob")  # different capitals, same seat
        bob.send(t="join", room=room)
        state = await bob.expect("state")
        self.assertEqual([p["name"] for p in state["players"]], ["Ann", "Bob"])
        self.assertTrue(state["players"][1]["online"])

        # A restarted battle gets a new map.
        self.lobby.rooms[room].game.phase = "lost"
        ann.send(t="start")
        second = (await ann.expect("start"))["map"]
        self.assertNotEqual(first["seed"], second["seed"])

    async def test_newcomer_to_a_finished_battle_waits_for_the_next(self):
        ann = await self.client("Ann")
        ann.send(t="create")
        room = (await ann.expect("room"))["id"]
        ann.send(t="start")
        await ann.expect("start")
        self.lobby.rooms[room].game.phase = "lost"
        cal = await self.client("Cal")
        cal.send(t="join", room=room)
        self.assertEqual((await cal.expect("room"))["status"], "over")
        ann.send(t="start")
        await cal.expect("start")
        state = await cal.expect("state")
        self.assertEqual([p["name"] for p in state["players"]], ["Ann", "Cal"])

    async def test_host_chooses_the_map_size(self):
        ann, bob = await self.client("Ann"), await self.client("Bob")
        ann.send(t="create")
        room = (await ann.expect("room"))["id"]
        bob.send(t="join", room=room)
        await bob.expect("room")
        bob.send(t="start", map={"size": "large"})
        self.assertIn("host", (await bob.expect("error"))["msg"])
        for bad in ({"size": "huge"}, {"size": ["large"]}, {"colour": "red"}, "large", 5):
            ann.send(t="start", map=bad)
            await ann.expect("error")
        ann.send(t="start", map={"size": "large"})
        large = (await bob.expect("start"))["map"]
        await ann.expect("start")
        self.assertEqual((large["w"], large["h"], large["options"]), (36, 24, {"size": "large"}))
        # Restarting without options falls back to the default, medium.
        self.lobby.rooms[room].game.phase = "lost"
        ann.send(t="start")
        medium = (await ann.expect("start"))["map"]
        self.assertEqual((medium["w"], medium["h"]), (27, 18))
        self.lobby.rooms[room].game.phase = "lost"
        ann.send(t="start", map={"size": "small"})
        small = (await ann.expect("start"))["map"]
        self.assertEqual((small["w"], small["h"]), (21, 15))

    async def test_host_chooses_the_mode(self):
        ann, bob = await self.client("Ann"), await self.client("Bob")
        ann.send(t="create")
        room = (await ann.expect("room"))["id"]
        bob.send(t="join", room=room)
        await bob.expect("room")
        for bad in ("hard", 1, ["endless"], None):
            ann.send(t="start", mode=bad)
            await ann.expect("error")
        ann.send(t="start", mode="endless")
        await bob.expect("start")
        self.assertEqual((await bob.expect("state"))["mode"], "endless")
        self.assertEqual(self.lobby.rooms[room].game.mode, "endless")
        # Restarting without a mode goes back to the campaign.
        self.lobby.rooms[room].game.phase = "lost"
        ann.send(t="start")
        await bob.expect("start")
        self.assertEqual(self.lobby.rooms[room].game.mode, "campaign")

    async def test_host_options_are_shared_and_only_the_host_changes_them(self):
        ann, bob = await self.client("Ann"), await self.client("Bob")
        ann.send(t="create")
        room = await ann.expect("room")
        self.assertEqual(room["settings"], {"difficulty": "veteran", "mode": "campaign", "map": {"size": "medium"},
                                            "privacy": "public", "curses": [], "seed": None})
        self.assertFalse(room["locked"])
        bob.send(t="join", room=room["id"])
        await bob.expect("room")
        bob.send(t="settings", mode="endless")
        self.assertIn("host", (await bob.expect("error"))["msg"])
        for bad in ({"difficulty": "hard"}, {"mode": 1}, {"map": {"size": "huge"}}, {"privacy": "friends"},
                    {"privacy": ["solo"]}):
            ann.send(t="settings", **bad)
            await ann.expect("error")
        ann.send(t="settings", difficulty="martyr", mode="endless", map={"size": "small"})
        seen = await bob.expect("room", lambda m: m["settings"]["mode"] == "endless")
        self.assertEqual(seen["settings"], {"difficulty": "martyr", "mode": "endless", "map": {"size": "small"},
                                            "privacy": "public", "curses": [], "seed": None})
        for bad in ({"curses": "unmending"}, {"curses": ["nonsense"]}, {"curses": [["unmending"]]}, {"curses": 1}):
            ann.send(t="settings", **bad)
            await ann.expect("error")
        ann.send(t="settings", curses=["unmending", "unmending"])
        seen = await bob.expect("room", lambda m: m["settings"]["curses"])
        self.assertEqual(seen["settings"]["curses"], ["unmending"])
        ann.send(t="start")  # the room's options are used
        await bob.expect("start")
        state = await bob.expect("state")
        self.assertEqual((state["mode"], state["difficulty"]), ("endless", "martyr"))
        self.assertEqual(state["curses"], ["unmending"])
        ann.send(t="settings", mode="campaign")
        self.assertIn("under way", (await ann.expect("error"))["msg"])

    async def test_host_can_choose_the_map_seed(self):
        ann, bob = await self.client("Ann"), await self.client("Bob")
        ann.send(t="create")
        room = await ann.expect("room")
        self.assertIsNone(room["settings"]["seed"])  # random unless the host says otherwise
        for bad in ({"seed": -1}, {"seed": 2**31}, {"seed": "12ab"}, {"seed": 1.5}, {"seed": True}, {"seed": [1]}, {"seed": "-5"}):
            ann.send(t="settings", **bad)
            self.assertIn("seed", (await ann.expect("error"))["msg"])
        ann.send(t="settings", seed="  424242 ")  # typed into a text box
        await ann.expect("room", lambda m: m["settings"]["seed"] == 424242)
        ann.send(t="settings", seed="")  # empty means random again
        await ann.expect("room", lambda m: m["settings"]["seed"] is None)
        ann.send(t="settings", seed=424242)
        await ann.expect("room", lambda m: m["settings"]["seed"] == 424242)
        ann.send(t="start")
        first = (await ann.expect("start"))["map"]
        self.assertEqual(first["seed"], 424242)
        bob.send(t="create")
        await bob.expect("room")
        bob.send(t="start", seed=424242)  # a seed in the start message is used for that battle
        second = (await bob.expect("start"))["map"]
        self.assertEqual(first, second)  # the same seed and options make the same map

    async def test_citadel_choices_are_validated_shared_and_resolved_when_the_battle_starts(self):
        ann, bob = await self.client("Ann"), await self.client("Bob")
        ann.send(t="create")
        room = await ann.expect("room")
        self.assertEqual(room["citadels"], [None])  # automatic until a player picks
        for bad in (-1, 2**31, "12ab", 1.5, True, [1]):
            ann.send(t="citadel", design=bad)
            self.assertIn("seed", (await ann.expect("error"))["msg"])
        ann.send(t="citadel", design=" 4242 ")
        await ann.expect("room", lambda m: m["citadels"] == [4242])
        ann.send(t="citadel", design="Classic")
        await ann.expect("room", lambda m: m["citadels"] == ["classic"])
        ann.send(t="citadel", design=None)
        await ann.expect("room", lambda m: m["citadels"] == [None])
        ann.send(t="citadel", design=77)
        await ann.expect("room", lambda m: m["citadels"] == [77])
        ann.send(t="start")  # a shared citadel in co-op: the host's pick
        started = (await ann.expect("start"))["map"]
        self.assertEqual(started["designs"], [77])
        ann.send(t="citadel", design=5)
        self.assertIn("before the battle", (await ann.expect("error"))["msg"])
        # PvP: a pick is kept, automatic seats get random ones, and the same map seed brings the same ones back
        bob.send(t="create"); bob_room = (await bob.expect("room"))["id"]
        cat = await self.client("Cat")
        cat.send(t="join", room=bob_room); await cat.expect("room")
        bob.send(t="citadel", design="classic"); await bob.expect("room", lambda m: m["citadels"] == ["classic", None])
        bob.send(t="start", mode="pvp", seed=31337)
        first = (await bob.expect("start"))["map"]["designs"]
        self.assertEqual(first[0], "classic")
        self.assertIsInstance(first[1], int)

    async def test_private_rooms_need_the_password(self):
        ann, bob, cal = await self.client("Ann"), await self.client("Bob"), await self.client("Cal")
        ann.send(t="create")
        room = (await ann.expect("room"))["id"]
        ann.send(t="settings", privacy="private")  # no password yet: refused, still public
        self.assertIn("password", (await ann.expect("error"))["msg"])
        self.assertEqual(self.lobby.rooms[room].settings["privacy"], "public")
        ann.send(t="settings", privacy="private", password="x" * 33)
        await ann.expect("error")
        ann.send(t="settings", privacy="private", password="hunter2")
        info = await ann.expect("room", lambda m: m["locked"])
        self.assertNotIn("hunter2", json.dumps(info))  # the password is never sent back out
        listing = await bob.expect("rooms", lambda m: m["rooms"] and m["rooms"][0]["locked"])
        self.assertNotIn("hunter2", json.dumps(listing))
        for attempt in ({}, {"password": ""}, {"password": "HUNTER2"}, {"password": "hunter"}):
            bob.send(t="join", room=room, **attempt)
            await bob.expect("error")
        bob.send(t="join", room=room, password=["hunter2"])
        await bob.expect("error")
        bob.send(t="join", room=room, password="hunter2")
        await bob.expect("room", lambda m: m.get("you") == "Bob")
        # The password stays when the host changes something else, and goes when the room stops being private.
        ann.send(t="settings", difficulty="recruit", privacy="private")
        await ann.expect("room", lambda m: m["settings"]["difficulty"] == "recruit")
        cal.send(t="join", room=room, password="hunter2")
        await cal.expect("room", lambda m: m.get("you") == "Cal")
        ann.send(t="settings", privacy="public")
        info = await ann.expect("room", lambda m: not m["locked"])
        self.assertIsNone(self.lobby.rooms[room].password)
        self.assertEqual(info["settings"]["privacy"], "public")

    async def test_solo_rooms_are_hidden_and_closed_to_others(self):
        ann, bob = await self.client("Ann"), await self.client("Bob")
        ann.send(t="create")
        room = (await ann.expect("room"))["id"]
        await bob.expect("rooms", lambda m: len(m["rooms"]) == 1)
        ann.send(t="settings", privacy="solo")
        await bob.expect("rooms", lambda m: m["rooms"] == [])
        bob.send(t="join", room=room)
        await bob.expect("error")
        bob.send(t="join", room=room, password="anything")
        await bob.expect("error")
        # Choosing solo leaves people already in the room alone; beginning the battle removes them.
        carl = await self.client("Carl")
        carl.send(t="join", room=room)
        await carl.expect("error")  # closed to newcomers
        self.assertEqual(len(self.lobby.rooms[room].members), 1)
        ann.send(t="settings", privacy="public")
        await ann.expect("room", lambda m: m["settings"]["privacy"] == "public")
        bob.send(t="join", room=room)
        await bob.expect("room", lambda m: m.get("you") == "Bob")
        ann.send(t="settings", privacy="solo")
        await ann.expect("room", lambda m: m["settings"]["privacy"] == "solo")
        self.assertEqual(len(self.lobby.rooms[room].members), 2)  # Bob is still there
        ann.send(t="settings", mode="pvp")
        await ann.expect("room", lambda m: m["settings"]["mode"] == "pvp")
        ann.send(t="start")
        self.assertIn("solo", (await ann.expect("error"))["msg"])
        self.assertEqual(len(self.lobby.rooms[room].members), 2)  # a refused start removes nobody
        ann.send(t="settings", mode="campaign")
        await ann.expect("room", lambda m: m["settings"]["mode"] == "campaign")
        ann.send(t="start")
        await ann.expect("start")
        self.assertIn("solo", (await bob.expect("error"))["msg"])
        await bob.expect("left")
        self.assertEqual([m.name for m in self.lobby.rooms[room].members], ["Ann"])
        self.assertEqual(list(self.lobby.rooms[room].game.players), ["Ann"])
        # A player who was seated in the battle can come back to it after a dropped connection.
        ann.close()
        await asyncio.sleep(0.1)
        ann2 = await self.client("Ann")
        ann2.send(t="join", room=room)
        await ann2.expect("room", lambda m: m.get("you") == "Ann")
        # Going back to public lists it again.
        ann2.send(t="settings", privacy="public")
        await ann2.expect("error")  # a battle is under way, so options are fixed
        self.assertEqual(self.lobby.rooms[room].settings["privacy"], "solo")

    async def test_players_choose_their_own_colours(self):
        ann, bob, cal = await self.client("Ann"), await self.client("Bob"), await self.client("Cal")
        ann.send(t="create")
        room = await ann.expect("room")
        self.assertEqual(room["colours"], [0])
        bob.send(t="join", room=room["id"])
        info = await bob.expect("room")
        self.assertEqual(info["colours"], [0, 1])  # the first free one
        self.assertEqual(info["id"], room["id"])
        bob.send(t="colour", colour=0)  # Ann has it
        self.assertIn("colour", (await bob.expect("error"))["msg"])
        for bad in (12, -1, True, "1", None, 1.0):
            bob.send(t="colour", colour=bad)
            await bob.expect("error")
        bob.send(t="colour", colour=9)
        seen = await ann.expect("room", lambda m: m["colours"] == [0, 9])
        ann.send(t="colour", colour=1)  # Bob's old colour is free again
        await bob.expect("room", lambda m: m["colours"] == [1, 9])
        cal.send(t="join", room=room["id"])
        self.assertEqual((await cal.expect("room", lambda m: m.get("you") == "Cal"))["colours"], [1, 9, 0])
        # The battle uses them, and they cannot change in it.
        ann.send(t="start")
        state = await cal.expect("state")
        self.assertEqual([p["colour"] for p in state["players"]], [1, 9, 0])
        ann.send(t="colour", colour=5)
        self.assertIn("before", (await ann.expect("error"))["msg"])
        # Someone who drops out and comes back has their colour back, and a latecomer is given a free one.
        bob.close()
        await asyncio.sleep(0.1)
        dan = await self.client("Dan")
        dan.send(t="join", room=room["id"])
        await dan.expect("room", lambda m: m.get("you") == "Dan")
        seat = [p["colour"] for p in (await dan.expect("state"))["players"]]
        self.assertEqual(seat, [1, 9, 0, 2])  # not Bob's 9, which he is still holding
        bob2 = await self.client("Bob")
        bob2.send(t="join", room=room["id"])
        await bob2.expect("room", lambda m: m.get("you") == "Bob")
        self.assertEqual(self.lobby.rooms[room["id"]].game.players["Bob"].colour, 9)

    async def test_the_welcome_carries_the_biggest_map_seed(self):
        c = await self.client()
        c.send(t="hello", name="Ann")
        self.assertEqual((await c.expect("welcome"))["content"]["maxMapSeed"], mapgen.MAX_SEED)

    async def test_map_seeds_are_limited_to_what_the_map_generators_own(self):
        ws = await self.client("Bob")
        ws.send(t="create")
        await ws.expect("room")
        ws.send(t="settings", seed=mapgen.MAX_SEED + 1)
        self.assertIn(str(mapgen.MAX_SEED), (await ws.expect("error"))["msg"])
        ws.send(t="settings", seed=mapgen.MAX_SEED)
        await ws.expect("room", lambda m: m["settings"]["seed"] == mapgen.MAX_SEED)

    async def test_the_welcome_carries_the_palette(self):
        c = await self.client()
        c.send(t="hello", name="Ann")
        self.assertEqual((await c.expect("welcome"))["content"]["palette"], C.PALETTE)

    async def test_bad_input_does_not_hurt_the_server(self):
        c = await self.client("Eve")
        c.send_raw(b"not json")
        c.send_raw(b"[1,2]")
        c.send(t="create")
        await c.expect("room")
        c.send(t="start", difficulty={"a": 1})
        await c.expect("error")
        c.send(t="start")
        await c.expect("start")
        for msg in ({"t": "build", "kind": [], "x": 1, "y": 1}, {"t": "build", "kind": "sentry", "x": 1.5, "y": 1},
                    {"t": "strike", "x": float("nan"), "y": 1},
                    {"t": "strike", "x": 10 ** 400, "y": 1}, {"t": "upgrade", "id": "1"}, {"t": []}):
            c.send(**msg)
            await c.expect("error")
        c.send_raw(b"x" * 5000)  # oversized: connection is dropped

        async def drained():
            while await c.reader.read(65536):
                pass
        await asyncio.wait_for(drained(), 5)
        await self.client("Fay")  # server still serves others

    async def test_ping_is_answered(self):
        c = await self.client()
        c.send_raw(b"hi", opcode=9)
        self.assertEqual(await asyncio.wait_for(c.frame(), 5), (10, b"hi"))

    async def test_snapshots_carry_only_what_changed(self):
        ann = await self.client("Ann")
        ann.send(t="create")
        await ann.expect("room")
        ann.send(t="start", difficulty="veteran")
        tiles = (await ann.expect("start"))["map"]["tiles"]
        first = await ann.expect("state")
        for key in ("towers", "players", "enemies", "events"):
            self.assertIn(key, first["sent"])
        quiet = await ann.expect("state", lambda m: "towers" not in m["sent"] and "players" not in m["sent"])
        self.assertEqual(quiet["towers"], [])  # carried forward by the client, not resent
        self.assertLess(len(json.dumps({k: quiet[k] for k in quiet["sent"] if k in quiet})), 400)

        x, y = next((x, y) for y, row in enumerate(tiles) for x, c in enumerate(row) if c == ".")
        ann.send(t="build", kind="sentry", x=x, y=y)
        built = await ann.expect("state", lambda m: "towers" in m["sent"] and m["towers"])
        self.assertEqual((built["towers"][0][2], built["towers"][0][3]), (x, y))
        # A turret that turns is a small `aim` entry, not a new tower list.
        room = next(iter(self.lobby.rooms.values()))
        tower = next(iter(room.game.towers.values()))
        tower.angle = 3.0
        turned = await ann.expect("state", lambda m: "aim" in m["sent"])
        self.assertEqual(turned["aim"], [[tower.id, 4]])
        self.assertNotIn("towers", turned["sent"])

    async def test_a_late_joiner_gets_the_whole_state(self):
        ann, bob = await self.client("Ann"), await self.client("Bob")
        ann.send(t="create")
        room = (await ann.expect("room"))["id"]
        ann.send(t="start", difficulty="veteran")
        await ann.expect("start")
        await ann.expect("state", lambda m: "towers" not in m["sent"])  # ann is already on deltas
        bob.send(t="join", room=room)
        await bob.expect("start")
        joined = await bob.expect("state")
        for key in ("towers", "players", "enemies"):
            self.assertIn(key, joined["sent"])

    async def test_websocket_compression(self):
        ann = await self.client("Ann", deflate=True)
        self.assertTrue(ann.negotiated)
        ann.send(t="create")
        await ann.expect("room")
        ann.send(t="start", difficulty="veteran")
        await ann.expect("start")
        await ann.expect("state")
        self.assertGreater(ann.packed_frames, 0)       # the welcome, room or state messages were deflated
        ann.send(t="chat", text="hello from a deflated frame")  # and the server reads deflated input too
        chat = await ann.expect("chat")
        self.assertEqual(chat["text"], "hello from a deflated frame")
        plain = await self.client("Bob")                # a client that did not ask gets plain frames
        plain.send(t="create")
        await plain.expect("room")
        self.assertEqual(plain.packed_frames, 0)

    async def test_websocket_rejects_oversized_deflated_input(self):
        ann = await self.client("Ann", deflate=True)
        ann.send_raw(json.dumps({"t": "chat", "text": "x" * 20000}).encode(), pack=True)  # tiny on the wire, huge inflated
        with self.assertRaises((asyncio.IncompleteReadError, ConnectionError, asyncio.TimeoutError)):
            await asyncio.wait_for(ann.expect("never"), 3)

    async def test_static_files_revalidate_and_compress(self):
        plain = await self.http("/app.js")
        etag = next(l.split(": ", 1)[1] for l in plain.decode("latin-1").split("\r\n") if l.startswith("ETag"))
        self.assertNotIn(b"Content-Encoding", plain)
        same = await self.http("/app.js", f"If-None-Match: {etag}\r\n")
        self.assertTrue(same.startswith(b"HTTP/1.1 304"))
        self.assertTrue(same.endswith(b"\r\n\r\n"))          # no body
        packed = await self.http("/app.js", "Accept-Encoding: gzip, deflate\r\n")
        head, _, body = packed.partition(b"\r\n\r\n")
        self.assertIn(b"Content-Encoding: gzip", head)
        self.assertIn(b"Vary: Accept-Encoding", head)
        self.assertEqual(gzip.decompress(body), plain.partition(b"\r\n\r\n")[2])
        wav = await self.http("/audio/music_sanctum.wav", "Accept-Encoding: gzip\r\n")
        self.assertNotIn(b"Content-Encoding", wav)             # audio is already dense
        self.assertIn(b"ETag", wav)
        self.assertTrue((await self.http("/audio/music_sanctum.wav", "If-None-Match: " + etag + "\r\n")).startswith(b"HTTP/1.1 200"))


class WireTests(unittest.TestCase):
    def test_extension_offers(self):
        self.assertTrue(negotiate_deflate("permessage-deflate; client_max_window_bits"))
        self.assertTrue(negotiate_deflate("x-foo, permessage-deflate; server_no_context_takeover"))
        self.assertFalse(negotiate_deflate(""))
        self.assertFalse(negotiate_deflate("permessage-deflate; server_max_window_bits=10"))  # we keep a full window
        self.assertFalse(negotiate_deflate("permessage-deflate; mystery=1"))

    def test_unmask_matches_the_textbook_loop(self):
        for n in (0, 1, 3, 4, 5, 125, 4096):
            data, mask = os.urandom(n), os.urandom(4)
            self.assertEqual(unmask(data, mask), bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

if __name__ == "__main__":
    unittest.main()
