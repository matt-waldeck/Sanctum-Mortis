"""Retake the five README screenshots in headless Chromium.

Starts a throw-away server on a spare port with the game clock sped up (this script only; the
real server is untouched), plays a two-player campaign with a simple tower placer, and saves
the shots to screenshots/. Needs Playwright:  pip install playwright && playwright install chromium

Run from the repository root:  python tools/take_screenshots.py [output-dir]
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "screenshots")
SPEED = 5                       # game seconds per real second, for this script only
KEYS = {"sentry": "1", "pyre": "2", "mortar": "3", "lance": "4", "obelisk": "5", "storm": "6"}
COST = {"sentry": 80, "pyre": 110, "mortar": 150, "lance": 180, "obelisk": 100, "storm": 200}
PLAN = {"Severin": ["sentry", "sentry", "pyre", "mortar", "lance", "sentry", "pyre", "mortar", "lance", "storm"] * 3,
        "Maud": ["sentry", "obelisk", "sentry", "storm", "lance", "pyre", "sentry", "obelisk", "storm", "mortar"] * 3}


class Player:
    def __init__(self, browser, base, name, width=1440, height=900):
        self.name, self.frames, self.map = name, [], None
        self.ctx = browser.new_context(viewport={"width": width, "height": height})
        self.page = self.ctx.new_page()
        self.page.on("websocket", lambda w: w.on("framereceived", self._frame))
        self.page.goto(base)

    def _frame(self, data):
        msg = json.loads(data if isinstance(data, str) else data.decode())
        if msg.get("t") == "start":
            self.map = msg["map"]
        elif msg.get("t") == "state":
            for key in ("towers", "players"):  # the server leaves out what has not changed
                if key not in msg and self.state:
                    msg[key] = self.state[key]
            self.state = msg

    state = None

    def login(self):
        self.page.fill("#name", self.name)
        self.page.click("#login-form button.primary")

    def req(self):
        me = [p for p in self.state["players"] if p["name"] == self.name] if self.state else []
        return me[0]["req"] if me else 0

    def tile_at(self, x, y):
        box = self.page.locator("#canvas").bounding_box()
        t = self.page.evaluate("window.SM.view.tile")
        return box["x"] + (x + 0.5) * t, box["y"] + (y + 0.5) * t

    def build(self, kind, x, y):
        self.page.keyboard.press(KEYS[kind])
        self.page.mouse.click(*self.tile_at(x, y))
        self.page.keyboard.press("Escape")

    def say(self, text):
        self.page.fill("#chat-input", text)
        self.page.press("#chat-input", "Enter")


def spots(m, taken, radius=3.2):
    """Open tiles ranked by how much road they cover (relic tiles get a bonus)."""
    road = [p for path in m["paths"] for p in path]
    out = []
    for y, row in enumerate(m["tiles"]):
        for x, ch in enumerate(row):
            if ch in ".*" and (x, y) not in taken:
                cover = sum((px - x) ** 2 + (py - y) ** 2 <= radius ** 2 for px, py in road)
                out.append((cover + (3 if ch == "*" else 0), x, y))
    return sorted(out, reverse=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    boot = ("import asyncio, server.game as g; o = g.Game.tick; g.Game.tick = lambda s, dt: o(s, dt * %d); "
            "import server.__main__ as m; asyncio.run(m.main())" % SPEED)
    server = subprocess.Popen([sys.executable, "-c", boot], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              env=dict(os.environ, HOST="127.0.0.1", PORT=str(port)))
    base = f"http://127.0.0.1:{port}/"
    for _ in range(50):
        try:
            urllib.request.urlopen(base + "healthz", timeout=0.5)
            break
        except OSError:
            time.sleep(0.1)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()

            # 1. login
            lone = Player(browser, base, "Severin")
            lone.page.wait_for_timeout(500)
            lone.page.screenshot(path=str(OUT / "01-login.png"))

            # 4. defeat: a lone defender on the hardest setting calls wave after wave and builds nothing
            lone.login()
            lone.page.click("#create")
            lone.page.select_option("#difficulty", "martyr")
            lone.page.click("#start")
            lone.page.wait_for_selector("#game:not([hidden])")
            for _ in range(600):
                if lone.page.is_visible("#end"):
                    break
                lone.page.keyboard.press("Space")
                lone.page.wait_for_timeout(250)
            lone.page.wait_for_timeout(4500)       # let the "already attacking" toast fade
            lone.page.screenshot(path=str(OUT / "04-defeat.png"))
            lone.ctx.close()
            time.sleep(1.0)

            # 2. the war room, with two defenders
            a = Player(browser, base, "Severin")
            b = Player(browser, base, "Maud")
            a.login()
            a.page.click("#create")
            b.login()
            b.page.locator("#rooms button").first.click()
            a.page.select_option("#difficulty", "recruit")
            a.page.wait_for_timeout(700)
            a.page.screenshot(path=str(OUT / "02-war-room.png"))

            # 3. battle
            a.page.click("#start")
            for p in (a, b):
                p.page.wait_for_selector("#game:not([hidden])")
            a.page.wait_for_timeout(500)
            taken, placed = set(), {a.name: 0, b.name: 0}
            deadline = time.time() + 150
            while time.time() < deadline:
                st = a.state
                if st["wave"] >= 9 and len(st["enemies"]) >= 14 and st["phase"] != "build":
                    break
                for p in (a, b):
                    taken |= {(t[2], t[3]) for t in a.state["towers"]}
                    kind = PLAN[p.name][placed[p.name]]
                    if p.req() >= COST[kind]:
                        _, x, y = spots(a.map, taken)[0 if placed[p.name] < 3 else placed[p.name] % 4]
                        p.build(kind, x, y)
                        taken.add((x, y))
                        placed[p.name] += 1
                if st["phase"] == "build" and len(st["towers"]) >= 4:
                    a.page.keyboard.press("Space")
                a.page.wait_for_timeout(200)
            a.say("<b>hold the line</b>")
            b.say("Mind the north gate.")
            a.page.wait_for_timeout(1200)
            a.page.screenshot(path=str(OUT / "03-battle.png"))

            # 5. the phone layout: the same battle from a narrow window
            b.page.set_viewport_size({"width": 390, "height": 940})
            b.page.wait_for_timeout(700)
            b.page.screenshot(path=str(OUT / "05-phone-layout.png"))
            browser.close()
    finally:
        server.terminate()
    print("saved to", OUT)


if __name__ == "__main__":
    main()
