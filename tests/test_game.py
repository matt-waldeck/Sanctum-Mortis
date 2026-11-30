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
        for seed in range(500):
            m = mapgen.generate(seed)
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

    def test_every_tower_deals_damage_or_slows(self):
        for kind in C.TOWERS:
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
