"""Browser smoke test for the pixel renderer.

Starts the real server, opens the page in headless Chromium, enters a battle and checks the
low-resolution buffer, the scale and the sprite loader. Skipped when Playwright or a browser
is not installed (pip install playwright; playwright install chromium).

Set SANCTUM_SHOTS to a directory to also save screenshots there.
"""
import os
import socket
import subprocess
import sys
import time
import unittest
import urllib.request
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

ROOT = Path(__file__).resolve().parent.parent


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipIf(sync_playwright is None, "playwright is not installed")
class PixelRendererTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        env = dict(os.environ, HOST="127.0.0.1", PORT=str(cls.port))
        cls.server = subprocess.Popen([sys.executable, "-m", "server"], cwd=ROOT, env=env,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/healthz", timeout=0.5)
                break
            except OSError:
                time.sleep(0.1)
        else:
            cls.server.kill()
            raise RuntimeError("server did not start")
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as exc:  # no browser binary installed
            cls.pw.stop()
            cls.server.kill()
            raise unittest.SkipTest(f"chromium is not available: {exc}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.kill()
        cls.server.wait()

    names = iter(range(1, 1000))

    def open_battle(self, width, height, dpr=1):
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=dpr)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        self.errors = []
        page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.goto(f"http://127.0.0.1:{self.port}/")
        page.fill("#name", f"Tester{next(self.names)}")
        page.click("#login-form button.primary")
        page.click("#create")
        page.click("#start")
        page.wait_for_selector("#game:not([hidden])")
        page.wait_for_function("window.SM && window.SM.view")
        page.wait_for_timeout(400)  # a few frames
        return page

    def shot(self, page, name):
        out = os.environ.get("SANCTUM_SHOTS")
        if out:
            Path(out).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(Path(out) / name))

    def test_buffer_and_scale(self):
        page = self.open_battle(1500, 850)
        view = page.evaluate("window.SM.view")
        px, (bw, bh), (cw, ch) = view["px"], view["buffer"], view["canvas"]
        self.assertEqual(px, 16)
        self.assertEqual((bw % px, bh % px), (0, 0))
        self.assertEqual((cw, ch), (round(bw * view["scale"]), round(bh * view["scale"])))
        # the canvas shows the whole map and nothing else: its CSS size is exactly the map's
        css = page.evaluate("(() => { const r = document.getElementById('canvas').getBoundingClientRect(); return [r.width, r.height]; })()")
        self.assertAlmostEqual(css[0], bw * view["scale"] / view["dpr"], delta=1)
        self.assertAlmostEqual(css[1], bh * view["scale"] / view["dpr"], delta=1)
        # it fits inside the field
        field = page.evaluate("(() => { const r = document.getElementById('field').getBoundingClientRect(); return [r.width, r.height]; })()")
        self.assertLessEqual(css[0], field[0] + 1)
        self.assertLessEqual(css[1], field[1] + 1)
        self.shot(page, "battle-1500x850.png")
        self.assertEqual(self.errors, [])

    def test_scale_follows_window(self):
        page = self.open_battle(1500, 850)
        big = page.evaluate("window.SM.view")
        page.set_viewport_size({"width": 700, "height": 500})
        page.wait_for_timeout(300)
        small = page.evaluate("window.SM.view")
        self.assertLess(small["scale"], big["scale"])
        self.assertEqual(small["buffer"], big["buffer"])  # the picture itself never changes size
        self.shot(page, "battle-700x500.png")
        self.assertEqual(self.errors, [])

    def test_whole_number_scale_on_a_sharp_screen(self):
        page = self.open_battle(1500, 850, dpr=2)
        view = page.evaluate("window.SM.view")
        self.assertEqual(view["scale"], int(view["scale"]))
        self.assertEqual(self.errors, [])

    def test_sprite_loader(self):
        page = self.open_battle(1000, 700)
        result = page.evaluate("""() => {
          const S = window.SM.Sprites, pix = (c, x, y) => [...c.getContext('2d').getImageData(x, y, 1, 1).data];
          const east = S.get('sentry', { owner: '#4fa3c7', angle: 0 });
          const facings = new Set();
          for (let i = 0; i < 8; i++) facings.add(S.get('sentry', { angle: i * Math.PI / 4 }).toDataURL());
          return {
            size: [east.width, east.height],
            owner: pix(east, 6, 7),                       // the player-colour pixel of the sentry
            other: pix(S.get('sentry', { owner: '#b4524a' }), 6, 7),
            facings: facings.size,
            frames: new Set([0, 1].map(f => S.get('cultist', { frame: f }).toDataURL())).size,
            ashGround: window.SM.Palette.variant('ash').css.get('c'),
            desertGround: window.SM.Palette.variant('desert').css.get('c'),
            glyphs: window.SM.Palette.LEGEND.size,
            sheet: [S.preview().width, S.preview().height],
          };
        }""")
        self.assertEqual(result["size"], [16, 16])
        self.assertEqual(result["owner"][:3], [0x4f, 0xa3, 0xc7])   # the owner ramp's base shade is the colour itself
        self.assertNotEqual(result["owner"], result["other"])
        self.assertEqual(result["facings"], 8)                        # eight distinct facings
        self.assertEqual(result["frames"], 2)                         # the animation has two different frames
        self.assertNotEqual(result["ashGround"], result["desertGround"])
        self.assertGreater(result["glyphs"], 40)
        self.assertEqual(self.errors, [])

    def test_terrain_painter(self):
        page = self.open_battle(1000, 700)
        result = page.evaluate("""() => {
          const T = SM.Terrain, url = c => c.toDataURL();
          const rows = ["#####.....", "#.~~~.x...", "#.~~~.....", "###=###...", "..~~~.*...", "..~~~.....", ".........."];
          const wet = { w: 10, h: 7, tiles: rows, seed: 9, biome: "ash", paths: [[[0, 0]]], citadel: [9, 6] };
          const dry = { ...wet, tiles: rows.map(r => r.replace(/[~=]/g, "#")) };
          const a = T.render(wet), b = T.render(wet), c = T.render(dry);
          const odd = T.render({ ...wet, tiles: rows.map(r => r.replace("x", "?")) });
          return {
            size: [a.base.width, a.base.height],
            frames: a.water.length, framesDiffer: new Set(a.water.map(url)).size,
            hasDeck: !!a.deck, dryWater: c.water, dryDeck: c.deck,
            same: url(a.base) === url(b.base) && url(a.water[1]) === url(b.water[1]) && url(a.deck) === url(b.deck),
            biomesDiffer: url(T.render({ ...wet, biome: "desert" }).base) !== url(a.base),
            unknownTile: odd.base.width,
          };
        }""")
        self.assertEqual(result["size"], [160, 112])
        self.assertEqual(result["frames"], 3)
        self.assertEqual(result["framesDiffer"], 3)       # the shimmer really changes between frames
        self.assertTrue(result["hasDeck"])
        self.assertIsNone(result["dryWater"])             # no water, no water layer
        self.assertIsNone(result["dryDeck"])
        self.assertTrue(result["same"])                   # same map, same picture, every time
        self.assertTrue(result["biomesDiffer"])
        self.assertEqual(result["unknownTile"], 160)      # an unknown tile character is just ground
        self.assertEqual(self.errors, [])

    def test_tower_sprites(self):
        page = self.open_battle(1000, 700)
        result = page.evaluate("""() => {
          const T = SM.Towers, url = (k, o) => T.canvas(k, o).toDataURL(), turn = i => i * Math.PI / 4;
          const out = { kinds: T.kinds, size: [T.canvas('sentry').width, T.canvas('sentry').height], facings: {}, frames: {} };
          for (const k of ['sentry', 'pyre', 'mortar', 'lance']) out.facings[k] = new Set([...Array(8).keys()].map(i => url(k, { angle: turn(i) }))).size;
          for (const k of ['pyre', 'obelisk', 'storm', 'tithe']) out.frames[k] = new Set([...Array(8).keys()].map(i => url(k, { time: i * 0.5 }))).size;
          out.fixedFacing = new Set([...Array(8).keys()].map(i => url('obelisk', { angle: turn(i) }))).size;
          out.ranks = url('lance', { ranks: [0, 0, 0] }) !== url('lance', { ranks: [1, 0, 0] }) && url('lance', { ranks: [0, 1, 0] }) !== url('lance', { ranks: [0, 0, 1] });
          out.owner = url('sentry', { owner: '#4fa3c7' }) !== url('sentry', { owner: '#b4524a' });
          out.threeBarrels = url('sentry', { ranks: [1, 2, 0] }) !== url('sentry', { ranks: [1, 1, 0] });
          out.shortColour = url('sentry', { owner: '#fff' }).length > 100;
          const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d'); g.scale(64, 64);
          for (const k of T.kinds) { T.draw(g, k, 0.5, 0.5, [1, 2, 3], 0, '#4fa3c7', 1.2, false); T.draw(g, k, 0.5, 0.5, [0, 0, 0], 0, '#4fa3c7', 1.2, true); }
          out.painted = [...g.getImageData(0, 0, 64, 64).data].some(v => v > 0);
          return out;
        }""")
        self.assertEqual(result["kinds"], ["sentry", "pyre", "mortar", "lance", "obelisk", "storm", "tithe"])
        self.assertEqual(result["size"], [16, 16])
        for kind, n in result["facings"].items():
            self.assertEqual(n, 8, kind)               # an aiming tower has eight different facings
        for kind, n in result["frames"].items():
            self.assertGreater(n, 1, kind)             # an animated tower really changes over time
        self.assertEqual(result["fixedFacing"], 1)     # one that does not aim ignores the angle
        self.assertTrue(result["ranks"])
        self.assertTrue(result["owner"])
        self.assertTrue(result["threeBarrels"])
        self.assertTrue(result["shortColour"])
        self.assertTrue(result["painted"])
        self.assertEqual(self.errors, [])

    def test_unit_sprites(self):
        page = self.open_battle(1000, 700)
        result = page.evaluate("""() => {
          const U = SM.Units, url = (k, o) => U.canvas(k, o).toDataURL(), all = [...U.enemies, ...U.troops];
          const out = { sizes: {}, walk: {}, facings: {}, owner: {} };
          for (const k of all) {
            out.sizes[k] = U.canvas(k).width;
            out.walk[k] = new Set([0, 1, 2, 3].map(i => url(k, { time: i / 6, owner: '#4fa3c7' }))).size;
            out.facings[k] = new Set([0, 1, 2, 3].map(i => url(k, { angle: i * Math.PI / 2, owner: '#4fa3c7' }))).size;
            out.owner[k] = url(k, { owner: '#4fa3c7' }) !== url(k, { owner: '#b4524a' });
          }
          out.stagger = url('cultist', { time: 0, id: 0 }) !== url('cultist', { time: 0, id: 1 });
          const c = document.createElement('canvas'); c.width = c.height = 128; const g = c.getContext('2d'); g.scale(16, 16);
          for (const hp of [1, 0.6, 0.3, 0.05]) { U.bar(g, 2, 2, hp, false); U.bar(g, 5, 5, hp, true); }
          for (const f of [0, 1, 2, 3]) U.status(g, 3, 3, f, 0.4, 7);
          for (const k of all) { U.draw(g, k, 3, 3, 0.7, 1.1, 4, '#4fa3c7'); U.draw(g, k, 3, 3, 0, 0, 1, '#fff', true); }
          out.painted = [...g.getImageData(0, 0, 128, 128).data].some(v => v > 0);
          return out;
        }""")
        for kind in ["boss", "walker"]:
            self.assertEqual(result["sizes"][kind], 32)
        for kind in ["cultist", "skitter", "brute", "husk", "choir", "conscript", "outrider", "zealot", "legionary"]:
            self.assertEqual(result["sizes"][kind], 16)
        for kind, n in result["walk"].items():
            self.assertGreaterEqual(n, 2, kind)        # the walk cycle changes the picture
        for kind, n in result["facings"].items():
            self.assertEqual(n, 4, kind)               # four different ways to face
        for kind in ["conscript", "outrider", "zealot", "legionary", "walker"]:
            self.assertTrue(result["owner"][kind], kind)      # troops wear their owner's colour
        for kind in ["cultist", "skitter", "brute", "husk", "choir", "boss"]:
            self.assertFalse(result["owner"][kind], kind)     # enemies do not
        self.assertTrue(result["stagger"])             # neighbours do not step in unison
        self.assertTrue(result["painted"])
        self.assertEqual(self.errors, [])

    def test_effects(self):
        page = self.open_battle(1000, 700)
        result = page.evaluate("""() => {
          const FX = SM.Effects, out = { partial: [], blank: [] };
          const run = (name, fn) => {   // paint on a clear canvas: something must appear, and every pixel must be fully opaque
            const c = document.createElement('canvas'); c.width = 160; c.height = 112; const g = c.getContext('2d'); g.scale(16, 16);
            for (const k of [0.05, 0.4, 0.9]) fn(g, k);
            const d = g.getImageData(0, 0, 160, 112).data; let lit = 0;
            for (let i = 3; i < d.length; i += 4) { if (d[i] > 0) lit++; if (d[i] > 0 && d[i] < 255) { out.partial.push(name); break; } }
            if (!lit) out.blank.push(name);
          };
          run('shot', (g, k) => FX.shot(g, 1, 2, 5, 2));
          run('beam', (g, k) => FX.beam(g, 1, 2, 6, 2.5, k));
          run('flame', (g, k) => FX.flame(g, 1, 2, 4.5, 2.3, k));
          run('lob', (g, k) => FX.lob(g, 1, 3, 6, 3, k));
          run('chain', (g, k) => FX.chain(g, 1, 1, [[3, 2.5], [5, 1.5]], k));
          run('boom', (g, k) => FX.boom(g, 4, 3, 1.5, false, k));
          run('strike', (g, k) => FX.boom(g, 4, 3, 1.5, true, k));
          run('mark', (g, k) => FX.mark(g, 4, 3, 1.5, k));
          run('die', (g, k) => FX.die(g, 4, 3, 'boss', k));
          run('pulse', (g, k) => FX.pulse(g, 4, 3, 0.3, 1.2, k, 'I'));
          run('fall', (g, k) => FX.fall(g, 4, 3, k));
          run('hit', (g, k) => FX.hit(g, 4, 4, 12, k));
          run('range', (g, k) => FX.range(g, 4, 3, 2.5, 1, true));
          run('text', (g, k) => FX.text(g, 'Hello, (World)!', 4, 3, '#e4dac4'));
          out.width = [FX.textWidth('AB'), FX.textWidth('')];
          out.letters = [...'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'].every(ch => FX.GLYPHS[ch] && FX.GLYPHS[ch].length === 15);
          const c = document.createElement('canvas'); c.width = c.height = 32; const g = c.getContext('2d');
          FX.textPx(g, 'a', 8, 8, '#fff'); const a = g.getImageData(0, 0, 32, 32).data;
          g.clearRect(0, 0, 32, 32); FX.textPx(g, 'A', 8, 8, '#fff'); const b = g.getImageData(0, 0, 32, 32).data;
          out.caseless = a.every((v, i) => v === b[i]);
          return out;
        }""")
        self.assertEqual(result["partial"], [])    # no alpha blending: effects are made of solid pixels
        self.assertEqual(result["blank"], [])      # and every one of them draws something
        self.assertEqual(result["width"], [7, -1])
        self.assertTrue(result["letters"])
        self.assertTrue(result["caseless"])
        self.assertEqual(self.errors, [])

    def test_pixel_ui(self):
        for width, height in ((1400, 820), (390, 844)):
            page = self.open_battle(width, height)
            result = page.evaluate("""() => ({
              font: document.fonts.check('8px "Press Start 2P"'),
              family: getComputedStyle(document.body).fontFamily,
              radius: [...document.querySelectorAll('button')].map(b => getComputedStyle(b).borderRadius).filter(r => r !== '0px').length,
              overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
              icon: [document.querySelector('#armoury canvas').width, document.querySelector('#armoury canvas').height],
            })""")
            self.assertTrue(result["font"], width)                 # Press Start 2P really loaded
            self.assertIn("Press Start 2P", result["family"])
            self.assertEqual(result["radius"], 0)                  # square corners everywhere
            self.assertLessEqual(result["overflow"], 0, width)     # nothing pushes the page sideways, even on a phone
            self.assertEqual(result["icon"], [32, 32])
            self.assertEqual(self.errors, [])
        for path, kind in (("/fonts/press-start-2p-latin.woff2", "font/woff2"), ("/fonts/press-start-2p-latin-ext.woff2", "font/woff2"), ("/fonts/OFL.txt", "text/plain")):
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=3) as r:
                self.assertEqual(r.status, 200)
                self.assertTrue(r.headers["Content-Type"].startswith(kind), path)
                self.assertGreater(len(r.read()), 1000)


if __name__ == "__main__":
    unittest.main()
