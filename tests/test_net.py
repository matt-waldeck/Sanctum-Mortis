"""Runs the real server on a local port and talks to it over real WebSockets."""
import asyncio
import base64
import json
import os
import struct
import unittest
from pathlib import Path

from server import __version__
from server import content as C
from server.lobby import Lobby
from server.web import Server, accept_key


class Client:
    @classmethod
    async def open(cls, port, name=None):
        self = cls()
        self.reader, self.writer = await asyncio.open_connection("127.0.0.1", port)
        key = base64.b64encode(os.urandom(16)).decode()
        self.writer.write((f"GET /ws HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = await self.reader.readuntil(b"\r\n\r\n")
        assert b"101" in head and accept_key(key).encode() in head
        if name:
            self.send(t="hello", name=name)
        return self

    def send_raw(self, payload, opcode=1):
        mask, n = os.urandom(4), len(payload)
        head = bytes([0x80 | opcode, 0x80 | n]) if n < 126 else bytes([0x80 | opcode, 0xFE]) + struct.pack("!H", n)
        self.writer.write(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def send(self, **msg):
        self.send_raw(json.dumps(msg).encode())

    async def frame(self):
        b1, b2 = await self.reader.readexactly(2)
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack("!H", await self.reader.readexactly(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", await self.reader.readexactly(8))[0]
        return b1 & 0x0F, await self.reader.readexactly(n)

    async def expect(self, kind, where=lambda m: True):
        async def find():
            while True:
                opcode, data = await self.frame()
                if opcode == 1:
                    msg = json.loads(data)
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

    async def client(self, name=None):
        c = await Client.open(self.port, name)
        self.clients.append(c)
        if name:
            await c.expect("welcome")
        return c

    async def http(self, path):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        writer.write(f"GET {path} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
        data = await reader.read()
        writer.close()
        return data

    async def test_static_files_and_no_traversal(self):
        for path in ("/", "/app.js", "/style.css", "/healthz"):
            self.assertTrue((await self.http(path)).startswith(b"HTTP/1.1 200"), path)
        page = await self.http("/")
        self.assertIn(f"Version {__version__}".encode(), page)
        self.assertNotIn(b"__VERSION__", page)
        self.assertRegex(page, rb'src="app\.js\?v=[0-9a-f]{10}"')
        self.assertRegex(page, rb'href="style\.css\?v=[0-9a-f]{10}"')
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


if __name__ == "__main__":
    unittest.main()
