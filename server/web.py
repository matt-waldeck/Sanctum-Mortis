"""A small HTTP + WebSocket (RFC 6455) server built on asyncio, no dependencies."""
import asyncio
import base64
import hashlib
import logging
import struct
from pathlib import Path

from . import __version__

log = logging.getLogger("sanctum-mortis")

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
FILES = {  # fixed whitelist: no user input ever reaches the filesystem
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/audio.js": ("audio.js", "text/javascript; charset=utf-8"),
    "/pixel.js": ("pixel.js", "text/javascript; charset=utf-8"),
    "/palette.js": ("palette.js", "text/javascript; charset=utf-8"),
    "/sprites.js": ("sprites.js", "text/javascript; charset=utf-8"),
    "/terrain.js": ("terrain.js", "text/javascript; charset=utf-8"),
    "/towers.js": ("towers.js", "text/javascript; charset=utf-8"),
    "/units.js": ("units.js", "text/javascript; charset=utf-8"),
    "/effects.js": ("effects.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
# Explicit asset paths keep static serving on a fixed whitelist, never user-built paths.
AUDIO_ASSETS = (
    "music_sanctum.wav", "music_battle.wav", "music_victory.wav", "music_defeat.wav",
    "sfx_ui_click.wav", "sfx_ui_confirm.wav", "sfx_ui_error.wav",
    "sfx_tower_shot.wav", "sfx_tower_beam.wav", "sfx_tower_flame.wav",
    "sfx_tower_chain.wav", "sfx_tower_mortar.wav", "sfx_explosion.wav",
    "sfx_orbital_strike.wav", "sfx_enemy_die.wav", "sfx_boss_die.wav",
    "sfx_enemy_leak.wav", "sfx_tower_break.wav", "sfx_tower_repair.wav",
    "sfx_citadel_hit.wav", "sfx_citadel_fall.wav", "sfx_strike_mark.wav",
)
for asset in AUDIO_ASSETS:
    FILES[f"/audio/{asset}"] = (f"audio/{asset}", "audio/wav")
# Press Start 2P (SIL Open Font License; the licence text ships beside the files).
for font in ("press-start-2p-latin.woff2", "press-start-2p-latin-ext.woff2"):
    FILES[f"/fonts/{font}"] = (f"fonts/{font}", "font/woff2")
FILES["/fonts/OFL.txt"] = ("fonts/OFL.txt", "text/plain; charset=utf-8")
MAX_MESSAGE = 4096
MAX_CONNECTIONS = 300
PING_EVERY = 15.0  # browsers answer pings even in throttled background tabs
IDLE_TIMEOUT = 45.0
MAX_BUFFERED = 1_000_000

TEXT, BINARY, CLOSE, PING, PONG, CONT = 0x1, 0x2, 0x8, 0x9, 0xA, 0x0


def accept_key(key):
    return base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()


def encode_frame(opcode, payload):
    n = len(payload)
    if n < 126:
        head = struct.pack("!BB", 0x80 | opcode, n)
    elif n < 65536:
        head = struct.pack("!BBH", 0x80 | opcode, 126, n)
    else:
        head = struct.pack("!BBQ", 0x80 | opcode, 127, n)
    return head + payload


class WebSocket:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.closed = False

    def _write(self, opcode, payload):
        if self.closed or self.writer.is_closing():
            return
        if self.writer.transport.get_write_buffer_size() > MAX_BUFFERED:
            self.closed = True
            self.writer.transport.abort()  # client cannot keep up
            return
        self.writer.write(encode_frame(opcode, payload))

    def send_text(self, text):
        self._write(TEXT, text.encode())

    async def _frame(self):
        b1, b2 = await self.reader.readexactly(2)
        fin, opcode, masked, n = b1 & 0x80, b1 & 0x0F, b2 & 0x80, b2 & 0x7F
        if b1 & 0x70 or not masked:
            raise ValueError("protocol error")
        if n == 126:
            n = struct.unpack("!H", await self.reader.readexactly(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", await self.reader.readexactly(8))[0]
        if n > MAX_MESSAGE or (opcode >= CLOSE and (n > 125 or not fin)):
            raise ValueError("frame too large")
        mask = await self.reader.readexactly(4)
        data = await self.reader.readexactly(n)
        return bool(fin), opcode, bytes(b ^ mask[i % 4] for i, b in enumerate(data))

    async def keepalive(self):
        while not self.closed:
            await asyncio.sleep(PING_EVERY)
            self._write(PING, b"")

    async def messages(self):
        """Yield complete text messages until the connection ends."""
        parts, size = None, 0
        while not self.closed:
            fin, opcode, data = await asyncio.wait_for(self._frame(), IDLE_TIMEOUT)
            if opcode == CLOSE:
                self._write(CLOSE, data[:2])
                return
            if opcode == PING:
                self._write(PONG, data)
                continue
            if opcode == PONG:
                continue
            if opcode == TEXT and parts is None:
                parts, size = [data], len(data)
            elif opcode == CONT and parts is not None:
                parts.append(data)
                size += len(data)
            else:
                raise ValueError("unsupported frame")
            if size > MAX_MESSAGE or len(parts) > 64:
                raise ValueError("message too large")
            if fin:
                message, parts = b"".join(parts), None
                yield message.decode("utf-8")


class Server:
    def __init__(self, lobby):
        self.lobby = lobby
        self.connections = 0
        self.writers = set()
        self.files = {url: ((STATIC_DIR / name).read_bytes(), ctype)
                      for url, (name, ctype) in FILES.items()}
        # Version both client scripts and the stylesheet by content, so a browser, proxy
        # or CDN cannot pair an older client with a new page or a mismatched audio palette.
        digest = hashlib.sha1(b"".join(body for _, (body, _) in sorted(self.files.items()))).hexdigest()[:10]
        for url in ("/", "/index.html"):
            page, ctype = self.files[url]
            page = page.replace(b"__VERSION__", __version__.encode())
            for script in (b"app.js", b"audio.js", b"pixel.js", b"palette.js", b"sprites.js", b"terrain.js", b"towers.js", b"units.js", b"effects.js"):
                page = page.replace(b'src="' + script + b'"', b'src="' + script + f'?v={digest}"'.encode())
            page = page.replace(b'href="style.css"', f'href="style.css?v={digest}"'.encode())
            self.files[url] = (page, ctype)

    async def handle(self, reader, writer):
        self.writers.add(writer)
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
            lines = head.decode("latin-1").split("\r\n")
            method, target, _ = lines[0].split(" ", 2)
            headers = {}
            for line in lines[1:]:
                key, sep, value = line.partition(":")
                if sep:
                    headers[key.strip().lower()] = value.strip()
            path = target.split("?", 1)[0]
            if method not in ("GET", "HEAD"):
                self._respond(writer, "405 Method Not Allowed", b"method not allowed")
            elif path == "/ws":
                await self._websocket(reader, writer, headers)
            elif path == "/healthz":
                self._respond(writer, "200 OK", b"ok")
            elif path in self.files:
                body, ctype = self.files[path]
                self._respond(writer, "200 OK", body, ctype, head_only=method == "HEAD")
            else:
                self._respond(writer, "404 Not Found", b"not found")
            await asyncio.wait_for(writer.drain(), 10)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError,
                ConnectionError, ValueError):
            pass
        except Exception:
            log.exception("connection error")
        finally:
            self.writers.discard(writer)
            writer.close()

    @staticmethod
    def _respond(writer, status, body, ctype="text/plain", head_only=False):
        writer.write((
            f"HTTP/1.1 {status}\r\nContent-Type: {ctype}\r\nContent-Length: {len(body)}\r\n"
            "Cache-Control: no-cache\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\n\r\n"
        ).encode())
        if not head_only:
            writer.write(body)

    async def _websocket(self, reader, writer, headers):
        key = headers.get("sec-websocket-key")
        if not key or headers.get("upgrade", "").lower() != "websocket":
            return self._respond(writer, "400 Bad Request", b"expected a websocket")
        if self.connections >= MAX_CONNECTIONS:
            return self._respond(writer, "503 Service Unavailable", b"server full")
        writer.write((
            "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept_key(key)}\r\n\r\n").encode())
        ws = WebSocket(reader, writer)
        session = self.lobby.connect(ws)
        self.connections += 1
        keepalive = asyncio.create_task(ws.keepalive())
        try:
            async for message in ws.messages():
                self.lobby.receive(session, message)
        finally:
            keepalive.cancel()
            ws.closed = True
            self.connections -= 1
            self.lobby.disconnect(session)
