import unittest

from server import content as C
from server import mapgen
from server.game import Game, Rejected

from .bot import best_tile, play


def run(game, seconds):
    for _ in range(int(seconds * 20)):
        game.tick(1 / 20)


class MapTests(unittest.TestCase):
    def test_same_seed_same_map_and_new_games_differ(self):
        self.assertEqual(mapgen.generate(7), mapgen.generate(7))
        self.assertNotEqual(Game(["a"]).map["tiles"], Game(["a"]).map["tiles"])

    def test_lanes_are_connected_and_never_touch_by_accident(self):
        for size in mapgen.SIZES:
            self.check_lanes(size)

    def test_sizes_scale_the_map(self):
        dims = {}
        for size, spec in mapgen.SIZES.items():
            m = mapgen.generate(11, {"size": size})
            dims[size] = (m["w"], m["h"])
            self.assertEqual((m["w"], m["h"]), (spec["cols"] * 3, spec["rows"] * 3))
            self.assertEqual(len(m["tiles"]), m["h"])
            self.assertTrue(all(len(row) == m["w"] for row in m["tiles"]))
            self.assertEqual(m["options"], {"size": size})
        self.assertEqual(dims["medium"], (27, 18))  # the original battlefield
        self.assertLess(dims["small"][0] * dims["small"][1], dims["medium"][0] * dims["medium"][1])
        self.assertLess(dims["medium"][0] * dims["medium"][1], dims["large"][0] * dims["large"][1])
        self.assertEqual(mapgen.generate(7), mapgen.generate(7, {"size": "medium"}))  # medium is the default
        self.assertNotEqual(mapgen.generate(7, {"size": "small"})["tiles"], mapgen.generate(7)["tiles"])

    def test_bad_map_options_are_refused(self):
        for bad in ({"size": "huge"}, {"size": 3}, {"colour": "red"}, "large", ["large"]):
            with self.assertRaises(ValueError):
                mapgen.clean_options(bad)
        self.assertEqual(mapgen.clean_options(None), {"size": "medium"})

    def check_lanes(self, size):
        for seed in range(500):
            m = mapgen.generate(seed, {"size": size})
            links = {}
            for path in m["paths"]:
                self.assertEqual(path[-1], m["citadel"], seed)
                self.assertEqual(len(set(map(tuple, path))), len(path), seed)
                self.assertTrue(path[0][0] in (0, m["w"] - 1) or path[0][1] in (0, m["h"] - 1), seed)
                for a, b in zip(path, path[1:]):
                    self.assertEqual(abs(a[0] - b[0]) + abs(a[1] - b[1]), 1, seed)
                    links.setdefault(tuple(a), set()).add(tuple(b))
                    links.setdefault(tuple(b), set()).add(tuple(a))
            for x, y in links:
                near = {(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)} & links.keys()
                self.assertEqual(near, links[(x, y)], seed)


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.g = Game(["ann", "bob"], seed=3)
        self.spot = best_tile(self.g, "sentry")

    def test_build_rules(self):
        x, y = self.g.map["paths"][0][5]
        with self.assertRaises(Rejected):
            self.g.build("ann", "sentry", x, y)
        with self.assertRaises(Rejected):
            self.g.build("ann", "sentry", -1, 0)
        self.g.build("ann", "sentry", *self.spot)
        self.assertEqual(self.g.players["ann"].req, C.START_REQUISITION - 80)
        with self.assertRaises(Rejected):
            self.g.build("bob", "sentry", *self.spot)

    def test_ownership_and_leaving(self):
        t = self.g.build("ann", "sentry", *self.spot)
        for action in (self.g.upgrade, self.g.sell):
            with self.assertRaises(Rejected):
                action("bob", t.id)
        self.g.players["ann"].online = False
        self.g.upgrade("bob", t.id)
        with self.assertRaises(Rejected):
            self.g.sell("bob", t.id)
        self.g.add_player("ann")
        self.g.sell("ann", t.id)
        self.assertEqual(self.g.towers, {})

    def test_gift_cannot_create_money(self):
        for amount in (-50, 0, 10_000):
            with self.assertRaises(Rejected):
                self.g.gift("ann", "bob", amount)
        self.g.gift("ann", "bob", 50)
        self.assertEqual(sum(p.req for p in self.g.players.values()), 2 * C.START_REQUISITION)

    def test_strike_kills_and_recharges(self):
        self.g.call_wave("ann")
        run(self.g, 3)
        e = self.g.enemies[0]
        self.g.strike("ann", e.x, e.y)
        with self.assertRaises(Rejected):
            self.g.strike("ann", e.x, e.y)
        run(self.g, C.STRIKE_DELAY + 0.1)
        self.assertGreater(self.g.players["ann"].kills, 0)

    def test_undefended_citadel_falls(self):
        g = play(seed=1, build=False, strikes=False)
        self.assertEqual((g.phase, g.lives), ("lost", 0))

    def test_waves_one_to_twenty_are_the_table(self):
        for wave in range(1, C.MAX_WAVES + 1):
            self.assertEqual(C.wave_spec(wave), C.WAVES[wave - 1])

    def test_endless_waves_are_valid_for_a_long_time(self):
        def bosses(spec):
            return sum(c for k, c, _ in spec if C.ENEMIES[k].get("boss"))

        def normal(spec):
            return [c for k, c, _ in spec if not C.ENEMIES[k].get("boss")]

        for wave in range(C.MAX_WAVES + 1, 400):
            spec = C.wave_spec(wave)
            self.assertTrue(spec)
            for kind, count, gap in spec:
                self.assertIn(kind, C.ENEMIES)
                self.assertGreater(count, 0)
                self.assertGreater(gap, 0)
            self.assertEqual(bosses(spec) > 0, wave % 5 == 0, wave)  # a boss every fifth wave, never otherwise
        # Same place in the loop, 20 laps apart: normal counts have stopped growing, bosses have not.
        early, late, later = (C.wave_spec(C.MAX_WAVES + 15 * n) for n in (1, 20, 21))
        self.assertEqual(normal(late), normal(later))
        self.assertGreater(bosses(late), bosses(early))

    def test_campaign_is_won_at_the_last_wave_but_endless_goes_on(self):
        campaign, endless = Game(["a"], seed=3), Game(["a"], seed=3, mode="endless")
        for g in (campaign, endless):
            g.wave, g.phase = C.MAX_WAVES, "wave"
            g.tick(0.1)
        self.assertEqual(campaign.phase, "won")
        self.assertEqual(endless.phase, "build")
        endless.call_wave("a")
        self.assertEqual((endless.wave, endless.phase), (C.MAX_WAVES + 1, "wave"))
        with self.assertRaises(ValueError):
            Game(["a"], mode="hard")

    def test_clear_bonus_and_latecomer_help_stop_growing(self):
        self.assertEqual(C.wave_clear_bonus(1), 40)
        self.assertEqual(C.wave_clear_bonus(C.MAX_WAVES), 135)
        self.assertEqual(C.wave_clear_bonus(C.MAX_WAVES + 40), 135)
        g = Game(["a"], seed=3, mode="endless")
        g.wave, g.phase = 60, "wave"
        before = g.players["a"].req
        g.tick(0.1)
        self.assertEqual(g.players["a"].req - before, 135)
        g.add_player("late")
        self.assertEqual(g.players["late"].req, C.START_REQUISITION + 25 * C.MAX_WAVES)

    def test_tithe_shrine_pays_its_online_owner(self):
        g = Game(["ann", "bob"], seed=5)
        t = g.build("ann", "tithe", *best_tile(g, "tithe"))
        before = {n: p.req for n, p in g.players.items()}
        run(g, 10)
        self.assertAlmostEqual(g.players["ann"].req - before["ann"], 10 * C.TOWERS["tithe"]["levels"][0]["income"], places=3)
        self.assertEqual(g.players["bob"].req, before["bob"])  # income is not shared
        g.upgrade("ann", t.id)
        before = g.players["ann"].req
        run(g, 10)
        self.assertAlmostEqual(g.players["ann"].req - before, 10 * C.TOWERS["tithe"]["levels"][1]["income"], places=3)
        g.players["ann"].online = False  # nothing accrues while the owner is away
        before = g.players["ann"].req
        run(g, 5)
        self.assertEqual(g.players["ann"].req, before)

    def test_tithe_shrine_does_not_fight(self):
        g = Game(["a"], seed=5)
        g.players["a"].req = 1000
        t = g.build("a", "tithe", *best_tile(g, "tithe"))
        g.call_wave("a")
        run(g, 30)
        fired = {"shot", "beam", "flame", "chain", "lob", "boom"}
        self.assertFalse([e for e in g.drain_events() if e[0] in fired])
        self.assertEqual(g.players["a"].kills, 0)
        self.assertEqual(t.range, 0)
        self.assertEqual(t.angle, 0.0)

    def test_every_tower_deals_damage_or_slows(self):
        for kind in C.TOWERS:
            if "income" in C.TOWERS[kind]["levels"][0]:
                continue  # covered by the tithe tests
            g = Game(["a"], seed=5)
            g.players["a"].req = 1000
            g.build("a", kind, *best_tile(g, kind))
            g.call_wave("a")
            touched = False
            for _ in range(20 * 60):
                g.tick(1 / 20)
                touched |= any(e.hp < e.max_hp or e.slow for e in g.enemies) or g.players["a"].kills > 0
            self.assertTrue(touched, kind)


if __name__ == "__main__":
    unittest.main()
