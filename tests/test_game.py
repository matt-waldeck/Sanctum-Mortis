import unittest

from server import content as C
from server import mapgen
from server.game import Enemy, Game, Rejected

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
        self.assertEqual(self.g.players["ann"].req, C.START_REQUISITION - C.TOWERS["sentry"]["cost"])
        with self.assertRaises(Rejected):
            self.g.build("bob", "sentry", *self.spot)

    def test_ownership_and_leaving(self):
        t = self.g.build("ann", "sentry", *self.spot)
        for action in (lambda who, tid: self.g.upgrade(who, tid, "power"), self.g.sell):
            with self.assertRaises(Rejected):
                action("bob", t.id)
        self.g.players["ann"].online = False
        self.g.upgrade("bob", t.id, "power")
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

    def test_a_big_leak_ends_the_battle_at_zero_lives_not_below(self):
        g = Game(["a"], seed=3)
        g.lives = 2
        e = Enemy(g._new_id(), "husk", 0, C.ENEMIES["husk"], 1e9, 0)  # leaks 3
        e.d = len(g.map["paths"][0]) - 1.5  # half a tile from the citadel
        g.enemies.append(e)
        g.tick(1.0)
        self.assertEqual((g.phase, g.lives), ("lost", 0))
        self.assertEqual(g.snapshot()["lives"], 0)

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
        g = Game(["a", "b", "c"], seed=3, mode="endless")  # three players: no small-game bonus
        g.wave, g.phase = 60, "wave"
        before = g.players["a"].req
        g.tick(0.1)
        self.assertEqual(g.players["a"].req - before, 135)
        g.add_player("late")
        self.assertEqual(g.players["late"].req, C.START_REQUISITION + 25 * C.MAX_WAVES)

    def test_small_games_earn_a_little_extra(self):
        self.assertEqual([C.income_multiplier(n) for n in (1, 2, 3, 6)], [1.25, 1.12, 1.0, 1.0])
        # Wave-clear bonus.
        for names, factor in ((["a"], 1.25), (["a", "b"], 1.12), (["a", "b", "c"], 1.0)):
            g = Game(names, seed=3, mode="endless")
            g.wave, g.phase = 5, "wave"
            before = g.players["a"].req
            g.tick(0.1)
            self.assertAlmostEqual(g.players["a"].req - before, C.wave_clear_bonus(5) * factor)
        # Bounties: income per player stays flat across player counts apart from the bonus.
        totals = {}
        for names in (["a"], ["a", "b"], ["a", "b", "c", "d"]):
            g = Game(names, seed=3)
            g._start_wave()
            totals[len(names)] = sum(s[4] for s in g.spawns)
        self.assertAlmostEqual(totals[2] / totals[1], 1.12 / 1.25, places=2)
        self.assertAlmostEqual(totals[4] / totals[1], 1 / 1.25, places=2)

    def test_pvp_gets_no_small_game_bonus(self):
        g = Game(["a", "b"], seed=3, mode="pvp")
        g.wave, g.phase = 5, "wave"
        before = g.players["a"].req
        g.tick(0.1)
        self.assertAlmostEqual(g.players["a"].req - before, C.wave_clear_bonus(5))

    def test_tithe_shrine_pays_its_online_owner(self):
        g = Game(["ann", "bob"], seed=5)
        t = g.build("ann", "tithe", *best_tile(g, "tithe"))
        before = {n: p.req for n, p in g.players.items()}
        run(g, 10)
        self.assertAlmostEqual(g.players["ann"].req - before["ann"], 10 * C.TOWERS["tithe"]["base"]["income"], places=3)
        self.assertEqual(g.players["bob"].req, before["bob"])  # income is not shared
        g.upgrade("ann", t.id, "power")
        before = g.players["ann"].req
        run(g, 10)
        self.assertAlmostEqual(g.players["ann"].req - before, 10 * C.TOWERS["tithe"]["tracks"]["power"]["steps"][0]["value"], places=3)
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
            if "income" in C.TOWERS[kind]["base"]:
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


def pvp(players=3, seed=3, size="medium", hold=True, **kw):
    """A PvP battle. By default the first wave is put off, so only what a test sends moves."""
    g = Game([f"p{i}" for i in range(players)], seed=seed, mode="pvp", map_options={"size": size}, **kw)
    if hold:
        g.countdown = 1e6
    return g


def spot(g, who, kind="sentry"):
    return best_tile(g, kind, who)


class PvpMapTests(unittest.TestCase):
    def test_roads_join_every_citadel_and_never_touch_by_accident(self):
        for size in mapgen.SIZES:
            for players in range(2, 7):
                for seed in range(40):
                    self.check_map(mapgen.generate(seed, {"size": size}, players=players), players, f"{size}/{players}/{seed}")

    def check_map(self, m, players, label):
        tiles = [tuple(c) for c in m["citadels"]]
        self.assertEqual(len(tiles), players, label)
        self.assertEqual(len(m["gates"]), 2, label)
        links = {}
        for path in m["paths"]:
            self.assertEqual(len(set(map(tuple, path))), len(path), label)
            for a, b in zip(path, path[1:]):
                self.assertEqual(abs(a[0] - b[0]) + abs(a[1] - b[1]), 1, label)
                links.setdefault(tuple(a), set()).add(tuple(b))
                links.setdefault(tuple(b), set()).add(tuple(a))
            for x, y in path:
                self.assertEqual(m["tiles"][y][x], mapgen.PATH, label)
        for x, y in links:  # no road tile touches another except along a road
            near = {(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)} & links.keys()
            self.assertEqual(near, links[(x, y)], label)
        for i, c in enumerate(tiles):
            self.assertEqual(len(links[c]), 1, label)  # a citadel is the end of a road, never on the way
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if (dx, dy) != (0, 0) and (c[0] + dx, c[1] + dy) not in links:
                        self.assertEqual(m["tiles"][c[1] + dy][c[0] + dx], mapgen.BLOCKED, label)
            for g, row in enumerate(m["routes"]["gate"]):
                path = m["paths"][row[i]]
                self.assertEqual((tuple(path[0]), tuple(path[-1])), (tuple(m["gates"][g]), c), label)
            for j, idx in enumerate(m["routes"]["troop"][i]):
                if i == j:
                    self.assertIsNone(idx, label)
                else:
                    self.assertEqual((tuple(m["paths"][idx][0]), tuple(m["paths"][idx][-1])), (c, tiles[j]), label)
        for g in m["gates"]:
            self.assertEqual(len(links[tuple(g)]), 1, label)
            self.assertTrue(g[0] in (0, m["w"] - 1) or g[1] in (0, m["h"] - 1), label)
        shares = [sum(row.count(str(i)) for row in m["claims"]) for i in range(players)]
        self.assertEqual(len(set(shares)), 1, label)  # every player gets the same amount of ground
        self.assertGreater(shares[0], 20, label)
        for y, row in enumerate(m["claims"]):
            for x, ch in enumerate(row):
                if ch != ".":
                    self.assertIn(m["tiles"][y][x], (mapgen.GROUND, mapgen.RELIC), label)
                    self.assertLess(int(ch), players, label)

    def test_deterministic_and_sized_by_player_count(self):
        self.assertEqual(mapgen.generate(9, {"size": "small"}, players=4), mapgen.generate(9, {"size": "small"}, players=4))
        self.assertNotEqual(mapgen.generate(9, players=4)["tiles"], mapgen.generate(9, players=5)["tiles"])
        small, large = mapgen.generate(5, {"size": "small"}, players=6), mapgen.generate(5, {"size": "large"}, players=6)
        self.assertLess(small["w"] * small["h"], large["w"] * large["h"])
        for bad in (1, 7, 0, "3", None.__class__):
            with self.assertRaises(ValueError):
                mapgen.generate(1, players=bad)


class CitadelDesignTests(unittest.TestCase):
    def test_co_op_takes_the_hosts_pick_and_defaults_to_the_original(self):
        self.assertEqual(Game(["a", "b"], seed=1).map["designs"], ["classic"])
        self.assertEqual(Game(["a", "b"], seed=1, citadels={"a": 99, "b": 5}).map["designs"], [99])
        self.assertEqual(Game(["a", "b"], seed=1, citadels={"a": "classic", "b": 5}).map["designs"], ["classic"])

    def test_pvp_seats_get_their_pick_or_a_random_design_that_follows_the_map_seed(self):
        a = Game(["a", "b", "c"], seed=4, mode="pvp", citadels={"b": "classic", "c": 1234}).map["designs"]
        self.assertEqual(a[1:], ["classic", 1234])
        self.assertIsInstance(a[0], int)
        self.assertEqual(Game(["a", "b", "c"], seed=4, mode="pvp").map["designs"][0], a[0])  # same seed, same design
        self.assertNotEqual(Game(["a", "b", "c"], seed=5, mode="pvp").map["designs"][0], a[0])
        designs = Game(["a", "b", "c", "d"], seed=4, mode="pvp").map["designs"]
        self.assertEqual(len(set(designs)), 4)  # each seat is different

    def test_automatic_citadels_come_from_the_newest_generator(self):
        newest = (C.CITADEL_VERSIONS - 1) * C.CITADEL_SPAN
        for seed in range(30):
            for design in Game(["a", "b", "c"], seed=seed, mode="pvp").map["designs"]:
                self.assertTrue(newest <= design < newest + C.CITADEL_SPAN)

    def test_bad_citadel_picks_are_refused(self):
        for bad in (-1, 2**31, 1.5, True, "x"):
            with self.assertRaises(ValueError):
                Game(["a"], seed=1, citadels={"a": bad})


class PvpRuleTests(unittest.TestCase):
    def test_needs_two_to_six_players(self):
        for n in (1, 7):
            with self.assertRaises(ValueError):
                Game([f"p{i}" for i in range(n)], mode="pvp")

    def test_building_is_limited_to_your_own_ground(self):
        g = pvp()
        mine, theirs = spot(g, "p0"), spot(g, "p1")
        g.build("p0", "sentry", *mine)
        with self.assertRaises(Rejected):
            g.build("p0", "sentry", *theirs)
        for name in ("p0", "p1", "p2"):  # claims are disjoint
            self.assertTrue(all(g.map["claims"][t.y][t.x] == str(g.players[name].index) for t in g.towers.values() if t.owner == name))

    def test_a_troop_pays_walks_lands_and_pays_its_sender(self):
        g = pvp()
        a, b = g.players["p0"], g.players["p1"]
        before = (a.req, b.lives)
        e = g.send_troop("p0", "conscript", "p1")
        spec = C.TROOPS["conscript"]
        self.assertEqual(a.req, before[0] - spec["cost"])
        self.assertEqual(e.target, b)
        run(g, 120)
        self.assertEqual(b.lives, before[1] - spec["damage"])
        self.assertEqual((a.sent, a.landed, a.dealt), (1, 1, spec["damage"]))
        self.assertGreaterEqual(a.req, before[0] - spec["cost"] + spec["arrive"])
        self.assertFalse(any(e.owner == "p0" for e in g.enemies))

    def test_heavier_troops_are_slower_and_hit_harder(self):
        order = sorted(C.TROOPS.values(), key=lambda t: t["speed"])
        self.assertGreater(order[0]["damage"], order[-1]["damage"])  # slowest hits harder than fastest
        self.assertGreater(order[0]["hp"], order[-1]["hp"])
        g = pvp(2)
        g.players["p0"].req = 5000
        g.send_troop("p0", "walker", "p1")
        g.send_troop("p0", "outrider", "p1")
        run(g, 30)
        fast = [e for e in g.enemies if e.kind == "outrider"]
        slow = [e for e in g.enemies if e.kind == "walker"]
        self.assertTrue(not fast or fast[0].d > slow[0].d)  # the outrider is ahead, or has already landed

    def test_sending_rules(self):
        g = pvp()
        for who, kind, to in (("p0", "conscript", "p0"), ("p0", "conscript", "nobody"), ("p0", "dragon", "p1")):
            with self.assertRaises(Rejected):
                g.send_troop(who, kind, to)
        g.players["p0"].req = 5
        with self.assertRaises(Rejected):
            g.send_troop("p0", "conscript", "p1")
        co_op = Game(["a", "b"], seed=3)
        with self.assertRaises(Rejected):
            co_op.send_troop("a", "conscript", "b")
        with self.assertRaises(Rejected):
            co_op.upgrade_troop("a", "conscript", "speed")

    def test_no_friendly_fire_and_the_killer_takes_the_bounty(self):
        g = pvp()
        e = g.send_troop("p0", "conscript", "p1")
        g._damage(e, 10_000, "p0")
        self.assertFalse(e.dead)
        before = g.players["p2"].req
        g._damage(e, 10_000, "p2")
        self.assertTrue(e.dead)
        self.assertEqual(g.players["p2"].req, before + e.bounty)
        self.assertEqual((g.players["p2"].kills, g.players["p1"].req, g.players["p0"].kills),
                         (1, C.START_REQUISITION, 0))  # nobody else is paid

    def test_towers_ignore_their_owners_troops_but_shoot_rivals(self):
        g = pvp(2)
        g.players["p0"].req = g.players["p1"].req = 2000
        for _ in range(4):
            g.build("p0", "sentry", *spot(g, "p0"))
            g.build("p1", "sentry", *spot(g, "p1"))
        mine = g.send_troop("p0", "conscript", "p1")
        theirs = g.send_troop("p1", "conscript", "p0")
        run(g, 3)  # both are still leaving home, inside range of their own sender's towers
        self.assertEqual(mine.hp, mine.max_hp)
        self.assertEqual(theirs.hp, theirs.max_hp)
        run(g, 60)  # and each then walks into the other's guns
        self.assertGreater(g.players["p0"].kills + g.players["p1"].kills, 0)
        self.assertTrue(mine.dead and theirs.dead)

    def test_a_citadel_falls_and_the_last_one_wins(self):
        g = pvp(3)
        g.build("p1", "sentry", *spot(g, "p1"))
        g.players["p1"].lives = 0
        g._check_falls()
        self.assertFalse(g.players["p1"].alive)
        self.assertEqual([t for t in g.towers.values() if t.owner == "p1"], [])  # its towers go with it
        self.assertFalse(g.over)
        with self.assertRaises(Rejected):
            g.send_troop("p0", "conscript", "p1")  # already fallen
        with self.assertRaises(Rejected):
            g.build("p1", "sentry", *spot(g, "p1"))
        g.players["p2"].lives = 1
        g.send_troop("p0", "conscript", "p2")
        run(g, 120)
        self.assertEqual((g.phase, g.winner), ("won", "p0"))
        self.assertEqual(g.snapshot()["winner"], "p0")
        self.assertFalse(g.players["p2"].alive)

    def test_if_the_last_citadels_fall_together_the_sturdier_one_wins(self):
        g = pvp(2)
        g.players["p0"].lives, g.players["p1"].lives = -3, -9
        g._check_falls()
        self.assertEqual((g.phase, g.winner), ("won", "p0"))

    def test_waves_target_every_living_citadel_from_both_gates(self):
        g = pvp(3, hold=False)
        g.players["p2"].lives = 0
        g.players["p2"].alive = False
        g.call_wave("p0")
        lanes = {}
        for _, kind, lane, hp, bounty, seat in g.spawns:
            lanes.setdefault(seat, set()).add(lane)
        self.assertEqual(set(lanes), {0, 1})  # not the fallen player
        for seat, used in lanes.items():
            self.assertEqual(used, {row[seat] for row in g.map["routes"]["gate"]})  # both generators feed each citadel

    def test_fodder_that_leaks_hurts_its_target_and_pays_nobody(self):
        g = pvp(2, hold=False)
        g.call_wave("p0")
        before = {n: (p.req, p.lives) for n, p in g.players.items()}
        run(g, 400)
        self.assertLess(g.players["p0"].lives, before["p0"][1])
        self.assertLess(g.players["p1"].lives, before["p1"][1])

    def test_troops_do_not_hold_a_wave_open(self):
        g = pvp(2, hold=False)
        g.call_wave("p0")
        g.spawns.clear()
        g.enemies.clear()
        g.players["p0"].req = 1000
        g.send_troop("p0", "legionary", "p1")
        g.tick(0.05)
        self.assertEqual(g.phase, "build")
        self.assertEqual(len(g.enemies), 1)

    def test_no_gifts_no_late_joiners_and_no_commanding_rivals(self):
        g = pvp()
        with self.assertRaises(Rejected):
            g.gift("p0", "p1", 50)
        with self.assertRaises(Rejected):
            g.add_player("stranger")
        t = g.build("p0", "sentry", *spot(g, "p0"))
        g.players["p0"].online = False
        for act in (lambda: g.upgrade("p1", t.id, "power"), lambda: g.set_mode("p1", t.id, "last")):
            with self.assertRaises(Rejected):
                act()
        g.add_player("p0")
        self.assertTrue(g.players["p0"].online)


class PacingTests(unittest.TestCase):
    def test_martyr_gives_less_time_between_waves(self):
        times = {}
        for difficulty in C.DIFFICULTIES:
            g = Game(["a"], seed=3, difficulty=difficulty)
            g.call_wave("a")
            g.enemies.clear(); g.spawns.clear()
            g.tick(0.05)
            self.assertEqual(g.phase, "build")
            times[difficulty] = g.countdown
        self.assertLess(times["martyr"], times["veteran"])
        self.assertEqual(times["veteran"], times["recruit"])
        self.assertAlmostEqual(times["martyr"], C.build_time("martyr"), places=1)


class BreakdownTests(unittest.TestCase):
    def setUp(self):
        self.g = Game(["a", "b"], seed=3)
        self.g.players["a"].req = 5000
        self.t = self.g.build("a", "sentry", *best_tile(self.g, "sentry"))

    def test_towers_can_break_as_a_wave_begins(self):
        self.g.rng.random = lambda: 0.0  # the unluckiest roll
        self.g.call_wave("a")
        self.assertTrue(self.t.broken)
        self.assertEqual(self.g.snapshot()["towers"][0][11], C.repair_cost("sentry", C.TOWERS["sentry"]["cost"]))  # broken: the repair price
        self.assertEqual([e[0] for e in self.g.drain_events() if e[0] == "broke"], ["broke"])

    def test_the_chance_is_one_in_a_hundred(self):
        broke = 0
        for seed in range(40):
            g = Game(["a"], seed=seed)
            g.players["a"].req = 10 ** 6
            for _ in range(25):
                g.build("a", "sentry", *best_tile(g, "sentry"))
            g.call_wave("a")
            broke += sum(t.broken for t in g.towers.values())
        self.assertTrue(3 <= broke <= 20, broke)  # 1000 rolls at 1%

    def test_a_broken_tower_does_nothing(self):
        self.t.broken = True
        for kind in ("obelisk", "tithe"):
            self.g.build("a", kind, *best_tile(self.g, kind)).broken = True
        before = self.g.players["a"].req
        self.g._collect_income(10)
        self.assertEqual(self.g.players["a"].req, before)  # a broken shrine pays nothing
        self.g.call_wave("a")
        run(self.g, 40)
        self.assertEqual(self.g.players["a"].kills, 0)
        self.assertTrue(all(e.slow == 0 for e in self.g.enemies))
        with self.assertRaises(Rejected):
            self.g.upgrade("a", self.t.id, "power")

    def test_repair_costs_a_fraction_and_beats_replacing(self):
        d = C.TOWERS["sentry"]
        self.assertEqual(C.repair_cost("sentry", d["cost"]), round(d["cost"] * C.REPAIR_FRACTION))
        for kind, spec in C.TOWERS.items():
            full = spec["cost"] + sum(step["cost"] for track in spec["tracks"].values() for step in track["steps"])
            for invested in (spec["cost"], (spec["cost"] + full) // 2, full):
                replace_loss = invested - int(invested * C.SELL_REFUND)  # selling first always loses this much
                self.assertLess(C.repair_cost(kind, invested), replace_loss, (kind, invested))
            self.assertGreater(C.repair_cost(kind, full), 3 * C.repair_cost(kind, spec["cost"]), kind)  # upgrades make it dearer
        self.assertGreaterEqual(C.repair_cost("tithe", 315), 60)  # a fully upgraded shrine is not a rounding error
        self.t.broken = True
        before = self.g.players["a"].req
        self.g.repair("a", self.t.id)
        self.assertFalse(self.t.broken)
        self.assertEqual(self.g.players["a"].req, before - C.repair_cost("sentry", d["cost"]))
        with self.assertRaises(Rejected):
            self.g.repair("a", self.t.id)  # not broken any more

    def test_repair_cost_grows_with_upgrades_and_is_in_the_snapshot(self):
        self.g.players["a"].req = 5000
        self.g.upgrade("a", self.t.id, "power")
        self.g.upgrade("a", self.t.id, "speed")
        self.assertEqual(self.t.invested, C.TOWERS["sentry"]["cost"] + C.upgrade_cost(C.TOWERS["sentry"], "power", 0)
                         + C.upgrade_cost(C.TOWERS["sentry"], "speed", 0))
        entry = lambda: next(e for e in self.g.snapshot()["towers"] if e[0] == self.t.id)
        self.assertEqual(entry()[11], 0)  # working: nothing to repair
        self.t.broken = True
        price = C.repair_cost("sentry", self.t.invested)
        self.assertGreater(price, C.repair_cost("sentry", C.TOWERS["sentry"]["cost"]))
        self.assertEqual(entry()[11], price)
        before = self.g.players["a"].req
        self.g.repair("a", self.t.id)
        self.assertEqual(self.g.players["a"].req, before - price)

    def test_the_unmending_curse_forbids_repairs(self):
        g = Game(["a"], seed=3, curses=["unmending"])
        g.players["a"].req = 5000
        t = g.build("a", "sentry", *best_tile(g, "sentry"))
        t.broken = True
        with self.assertRaises(Rejected):
            g.repair("a", t.id)
        self.assertTrue(t.broken)
        self.assertEqual(g.players["a"].req, 5000 - C.TOWERS["sentry"]["cost"])
        with self.assertRaises(Rejected):
            g.upgrade("a", t.id, "power")  # still wants repairing first
        g.sell("a", t.id)  # the way out: dismantle it and build again
        self.assertNotIn(t.id, g.towers)
        self.assertEqual(g.snapshot()["curses"], ["unmending"])
        self.assertNotIn("curses", Game(["a"], seed=3).snapshot())
        for bad in (["nonsense"], [3]):
            with self.assertRaises(ValueError):
                Game(["a"], curses=bad)

    def test_repair_keeps_upgrades_and_follows_ownership_rules(self):
        self.g.upgrade("a", self.t.id, "power")
        self.t.broken = True
        self.g.players["b"].req = 500
        self.g.players["a"].online = True
        with self.assertRaises(Rejected):
            self.g.repair("b", self.t.id)  # a is present, so b may not touch it
        self.g.players["a"].online = False
        self.g.repair("b", self.t.id)  # an absent owner's tower can be kept going by an ally
        self.assertEqual(self.t.power, 1)
        pv = pvp(2)
        pv.players["p0"].req = pv.players["p1"].req = 500
        pt = pv.build("p0", "sentry", *spot(pv, "p0"))
        pt.broken = True
        pv.players["p0"].online = False
        with self.assertRaises(Rejected):
            pv.repair("p1", pt.id)  # never a rival's


class CurseTests(unittest.TestCase):
    def game(self, *curses, **kw):
        g = Game(["a"], seed=3, curses=list(curses), **kw)
        g.players["a"].req = 5000
        return g

    def first_wave(self, g, wave=1):
        g.wave = wave - 1
        g._start_wave()
        return list(g.spawns)

    def test_every_curse_has_a_name_and_a_description(self):
        for key, curse in C.CURSES.items():
            self.assertTrue(curse["name"] and curse["desc"], key)
            self.assertTrue(Game(["a"], curses=[key]).curses == {key})

    def test_restless_dead_walk_faster(self):
        speeds = {}
        for curses in ([], ["restless_dead"]):
            g = self.game(*curses)
            g.call_wave("a")
            run(g, 3)
            speeds[bool(curses)] = {e.speed for e in g.enemies}
        self.assertEqual(speeds[False], {C.ENEMIES["cultist"]["speed"]})
        self.assertEqual(speeds[True], {C.ENEMIES["cultist"]["speed"] * C.CURSE_SPEED})

    def test_thick_blood_doubles_health_including_bosses(self):
        for wave in (1, 10):
            plain = self.first_wave(self.game(), wave)
            thick = self.first_wave(self.game("thick_blood"), wave)
            self.assertEqual([e[1] for e in plain], [e[1] for e in thick])
            for before, after in zip(plain, thick):
                self.assertAlmostEqual(after[3], before[3] * C.CURSE_HEALTH, msg=(wave, before[1]))
        pv = pvp(2, curses=["thick_blood"])
        base = pvp(2)
        for g in (pv, base):
            g.wave = 0
            g._start_wave()
        self.assertAlmostEqual(pv.spawns[0][3], base.spawns[0][3] * C.CURSE_HEALTH)

    def test_rotting_iron_breaks_towers_five_times_as_often(self):
        for curses, broken in (([], False), (["rotting_iron"], True)):
            g = self.game(*curses)
            t = g.build("a", "sentry", *best_tile(g, "sentry"))
            g.rng.random = lambda: 0.03  # above 1%, below 5%
            g._wear()
            self.assertEqual(t.broken, broken, curses)

    def test_tarnished_spoils_pay_three_quarters(self):
        paid = {}
        for curses in ([], ["tarnished_spoils"]):
            g = self.game(*curses)
            before = g.players["a"].req
            e = Enemy(g._new_id(), "cultist", 0, C.ENEMIES["cultist"], 1.0, 20.0)
            g.enemies.append(e)
            g._damage(e, 99, "a")
            paid[bool(curses)] = g.players["a"].req - before
        self.assertEqual(paid[False], 20.0)
        self.assertEqual(paid[True], 20.0 * C.CURSE_PAYOUT)

    def test_abomination_march_adds_a_boss_to_waves_without_one(self):
        for wave in range(1, C.MAX_WAVES + 1):
            bosses = sum(count for kind, count, _ in C.wave_spec(wave) if kind == "boss")
            march = [e[1] for e in self.first_wave(self.game("abomination_march"), wave)]
            self.assertEqual(march.count("boss"), bosses or 1, wave)  # one added, or the wave's own bosses kept
        self.assertNotIn("boss", [e[1] for e in self.first_wave(self.game(), 1)])
        pv = pvp(2, curses=["abomination_march"])
        pv.wave = 0
        pv._start_wave()
        self.assertIn("boss", [e[1] for e in pv.spawns])

    def test_ruinous_toll_doubles_upgrades_and_repairs(self):
        plain, toll = self.game(), self.game("ruinous_toll")
        towers = {}
        for name, g in (("plain", plain), ("toll", toll)):
            t = towers[name] = g.build("a", "sentry", *best_tile(g, "sentry"))
            before = g.players["a"].req
            g.upgrade("a", t.id, "power")
            g.upgrade("a", t.id, "speed")
            towers[name + "spent"] = before - g.players["a"].req
        self.assertEqual(towers["tollspent"], towers["plainspent"] * 2)
        self.assertEqual(towers["toll"].invested - 80, towers["tollspent"])  # a refund follows what was paid
        self.assertEqual(towers["toll"].listed, towers["plain"].listed)  # but repairs follow list prices
        for name, g in (("plain", plain), ("toll", toll)):
            towers[name].broken = True
            before = g.players["a"].req
            self.assertEqual(g.snapshot()["towers"][0][11], g.repair_price(towers[name]))
            g.repair("a", towers[name].id)
            towers[name + "fix"] = before - g.players["a"].req
        self.assertEqual(towers["tollfix"], towers["plainfix"] * 2)
        self.assertEqual(toll.snapshot()["costMult"], C.CURSE_COST)
        self.assertNotIn("costMult", plain.snapshot())
        # Troop upgrades too, in PvP.
        p1, p2 = pvp(2), pvp(2, curses=["ruinous_toll"])
        for g in (p1, p2):
            g.players["p0"].req = 5000
            g.upgrade_troop("p0", "conscript", "speed")
        self.assertEqual(5000 - p2.players["p0"].req, 2 * (5000 - p1.players["p0"].req))
        with self.assertRaises(Rejected):
            toll.players["a"].req = 1
            toll.upgrade("a", towers["toll"].id, "range")


class ColourTests(unittest.TestCase):
    def test_default_colours_follow_the_seat(self):
        g = Game(["a", "b", "c"], seed=3)
        self.assertEqual([p.colour for p in g.players.values()], [0, 1, 2])
        self.assertEqual([q["colour"] for q in g.snapshot()["players"]], [0, 1, 2])

    def test_chosen_colours_are_used_and_must_be_valid_and_distinct(self):
        g = Game(["a", "b"], seed=3, colours={"a": 7, "b": 0})
        self.assertEqual([q["colour"] for q in g.snapshot()["players"]], [7, 0])
        for bad in ({"a": 12, "b": 0}, {"a": -1}, {"a": 3, "b": 3}):
            with self.assertRaises(ValueError):
                Game(["a", "b"], seed=3, colours=bad)

    def test_a_latecomer_gets_a_colour_nobody_holds(self):
        g = Game(["a", "b"], seed=3, colours={"a": 0, "b": 2})
        g.add_player("c")
        self.assertEqual(g.players["c"].colour, 1)
        g.add_player("d", 0)  # asked for a taken one
        self.assertEqual(g.players["d"].colour, 3)
        g.players["a"].online = False
        g.add_player("a", 5)  # a returning player keeps their own
        self.assertEqual(g.players["a"].colour, 0)
        self.assertGreaterEqual(len(C.PALETTE), C.MAX_PLAYERS)
        self.assertEqual(len(set(C.PALETTE)), len(C.PALETTE))


class UpgradeTrackTests(unittest.TestCase):
    def test_tower_tracks_are_independent(self):
        g = Game(["a"], seed=3)
        g.players["a"].req = 5000
        t = g.build("a", "sentry", *best_tile(g, "sentry"))
        base = dict(t.stats)
        g.upgrade("a", t.id, "speed")
        self.assertEqual((t.speed, t.power), (1, 0))
        self.assertGreater(t.stats["rate"], base["rate"])
        self.assertEqual(t.stats["damage"], base["damage"])
        g.upgrade("a", t.id, "power")
        self.assertGreater(t.stats["damage"], base["damage"])
        self.assertEqual(t.stats["range"], base["range"])  # range never grows
        spent = sum(C.TOWERS["sentry"]["tracks"][k]["steps"][0]["cost"] for k in ("speed", "power"))
        self.assertEqual(t.invested, C.TOWERS["sentry"]["cost"] + spent)
        for _ in range(C.MAX_RANK):
            for track in ("speed", "power"):
                try:
                    g.upgrade("a", t.id, track)
                except Rejected:
                    pass
        self.assertEqual((t.speed, t.power), (C.MAX_RANK, C.MAX_RANK))
        for track in ("speed", "power"):
            with self.assertRaises(Rejected):
                g.upgrade("a", t.id, track)
        self.assertEqual(t.stats["rate"], C.TOWERS["sentry"]["tracks"]["speed"]["steps"][-1]["value"])

    def test_range_is_its_own_track(self):
        g = Game(["a"], seed=3)
        g.players["a"].req = 5000
        t = g.build("a", "mortar", *best_tile(g, "mortar"))
        base = dict(t.stats)
        g.upgrade("a", t.id, "range")
        self.assertEqual((t.speed, t.power, t.reach), (0, 0, 1))
        self.assertGreater(t.stats["range"], base["range"])
        self.assertEqual((t.stats["damage"], t.stats["rate"], t.stats["splash"], t.stats["min_range"]),
                         (base["damage"], base["rate"], base["splash"], base["min_range"]))
        self.assertEqual(g.snapshot()["towers"][0][10], 1)  # rank is the last entry of a tower in a snapshot
        shrine = g.build("a", "tithe", *best_tile(g, "tithe"))
        with self.assertRaises(Rejected):
            g.upgrade("a", shrine.id, "range")  # no range, nothing to extend
        obelisk = g.build("a", "obelisk", *best_tile(g, "obelisk"))
        g.upgrade("a", obelisk.id, "range")
        self.assertGreater(obelisk.range, C.TOWERS["obelisk"]["base"]["range"])
        g2 = pvp(2)
        g2.players["p0"].req = 5000
        with self.assertRaises(Rejected):
            g2.upgrade_troop("p0", "conscript", "range")

    def test_utility_towers_only_have_the_track_that_means_something(self):
        g = Game(["a"], seed=3)
        g.players["a"].req = 5000
        for kind, missing in (("obelisk", "speed"), ("tithe", "speed")):
            t = g.build("a", kind, *best_tile(g, kind))
            with self.assertRaises(Rejected):
                g.upgrade("a", t.id, missing)
            g.upgrade("a", t.id, "power")
        with self.assertRaises(Rejected):
            g.upgrade("a", t.id, "luck")

    def test_every_track_improves_and_costs_more_each_step(self):
        for kind, d in C.TOWERS.items():
            for name, track in d["tracks"].items():
                values = [d["base"][track["stat"]]] + [s["value"] for s in track["steps"]]
                self.assertEqual(values, sorted(values), (kind, name))
                self.assertGreater(values[-1], values[0], (kind, name))
                costs = [s["cost"] for s in track["steps"]]
                self.assertEqual(costs, sorted(costs), (kind, name))
                self.assertEqual(len(costs), C.MAX_RANK)
        for kind, d in C.TROOPS.items():
            self.assertEqual(set(d["tracks"]), {"speed", "power"})
            self.assertGreater(d["tracks"]["speed"]["steps"][-1]["value"], d["speed"], kind)
            self.assertGreater(d["tracks"]["power"]["steps"][-1]["value"], d["hp"], kind)

    def test_troop_upgrades_apply_to_troops_sent_afterwards(self):
        g = pvp(2)
        p = g.players["p0"]
        p.req = 5000
        before = g.send_troop("p0", "zealot", "p1")
        paid = p.req
        g.upgrade_troop("p0", "zealot", "speed")
        g.upgrade_troop("p0", "zealot", "power")
        steps = C.TROOPS["zealot"]["tracks"]
        self.assertEqual(paid - p.req, steps["speed"]["steps"][0]["cost"] + steps["power"]["steps"][0]["cost"])
        self.assertEqual(p.ranks["zealot"], [1, 1])
        self.assertEqual(p.ranks["conscript"], [0, 0])  # per troop type
        after = g.send_troop("p0", "zealot", "p1")
        self.assertEqual((before.speed, before.hp), (C.TROOPS["zealot"]["speed"], C.TROOPS["zealot"]["hp"]))
        self.assertEqual((after.speed, after.hp), (steps["speed"]["steps"][0]["value"], steps["power"]["steps"][0]["value"]))
        for _ in range(C.MAX_RANK):
            try:
                g.upgrade_troop("p0", "zealot", "speed")
            except Rejected:
                break
        with self.assertRaises(Rejected):
            g.upgrade_troop("p0", "zealot", "speed")
        with self.assertRaises(Rejected):
            g.upgrade_troop("p0", "zealot", "armour")


class RegressionTests(unittest.TestCase):
    """Bugs that were found and fixed; each test fails on the old behaviour."""

    @staticmethod
    def pyre_with_dummy(names=("a",)):
        """A co-op game, a pyre, and a motionless enemy with enormous health that can be moved in and out of range."""
        g = Game(list(names), seed=1)
        t = g.build(names[0], "pyre", *best_tile(g, "pyre"))
        e = Enemy(g._new_id(), "husk", 0, C.ENEMIES["husk"], 1e9, 0)
        e.speed = 0.0
        g.enemies.append(e)
        path = g.map["paths"][0]
        near = min(range(len(path) - 1), key=lambda i: (path[i][0] - t.x) ** 2 + (path[i][1] - t.y) ** 2)
        far = len(path) - 2 if near < len(path) // 2 else 0

        def put(d):
            e.d = float(d)
            g._place(e)
        return g, t, e, put, near, far

    def test_a_burn_that_ran_out_leaves_no_rate_behind(self):
        g, t, e, put, near, far = self.pyre_with_dummy()
        t.power = C.MAX_RANK
        t.refresh()
        put(near)
        g.tick(0.05)
        strong = C.tower_stats("pyre", power=C.MAX_RANK)["damage"] * 0.5
        self.assertEqual(e.burn_dps, strong)
        put(far)  # out of reach: the burn runs its two seconds and goes out
        run(g, 3)
        self.assertEqual((e.burn_dps, e.burn_owner), (0.0, None))
        t.power = 0
        t.refresh()
        t.cooldown = 0.0
        put(near)  # set alight again, this time by a rank-0 pyre
        g.tick(0.05)
        self.assertEqual(e.burn_dps, C.tower_stats("pyre")["damage"] * 0.5)

    def test_the_fiercest_flame_keeps_the_credit_while_it_burns(self):
        g, t, e, put, near, far = self.pyre_with_dummy(("a", "b"))
        t.power = C.MAX_RANK
        t.refresh()
        put(near)
        g.tick(0.05)
        self.assertEqual(e.burn_owner, "a")
        t.owner, t.power, t.cooldown = "b", 0, 0.0  # a weaker pyre of someone else touches it
        t.refresh()
        g.tick(0.05)
        self.assertEqual(e.burn_owner, "a")
        self.assertEqual(e.burn_dps, C.tower_stats("pyre", power=C.MAX_RANK)["damage"] * 0.5)

    def test_healing_scales_with_the_healers_own_health(self):
        for mode in ("campaign", "pvp"):
            for difficulty in C.DIFFICULTIES:
                g = Game(["a", "b"], seed=4, mode=mode, difficulty=difficulty)
                g.wave = 6  # wave 7 has the Plague Cantors
                g._start_wave()
                while g.spawns:
                    g.tick(0.5)
                cantors = [e for e in g.enemies if e.kind == "choir"]
                self.assertTrue(cantors, (mode, difficulty))
                for e in cantors:
                    self.assertAlmostEqual(e.heal / e.max_hp, C.ENEMIES["choir"]["heal"] / C.ENEMIES["choir"]["hp"])

    def test_a_cantor_heals_its_own_side_and_never_a_rivals_troops(self):
        g = Game(["a", "b", "c"], seed=5, mode="pvp")
        route = g.map["routes"]["gate"][0][1]
        cantor = Enemy(g._new_id(), "choir", route, C.ENEMIES["choir"], 160, 0, target=g.players["b"])
        friend = Enemy(g._new_id(), "cultist", route, C.ENEMIES["cultist"], 45, 0, target=g.players["b"])
        g.players["a"].req = 1000
        troop = g.send_troop("a", "conscript", "b")
        for e in (cantor, friend, troop):
            e.lane, e.d = route, 10.0
            g._place(e)
        g.enemies += [cantor, friend]
        friend.hp = troop.hp = 10
        g._move_enemies(1.0)
        self.assertGreater(friend.hp, 10)
        self.assertEqual(troop.hp, 10)

    def test_only_players_present_when_a_wave_began_earn_its_bounties(self):
        g = Game(["a", "b", "c", "d"], seed=2)
        for name in ("b", "c", "d"):
            g.players[name].online = False
        g._start_wave()  # sized for one defender
        for name in ("c", "d"):
            g.players[name].online = True  # slipped back in after it started
        g.players["b"].online = True
        before = {n: p.req for n, p in g.players.items()}
        e = Enemy(g._new_id(), "cultist", 0, C.ENEMIES["cultist"], 1.0, 6.0)
        g.enemies.append(e)
        g._place(e)
        g._damage(e, 99, "a")
        self.assertEqual({n: p.req - before[n] for n, p in g.players.items()},
                         {"a": 6.0, "b": 0, "c": 0, "d": 0})

    def test_leaving_and_returning_mid_wave_keeps_your_share_but_latecomers_wait(self):
        g = Game(["a", "b"], seed=2)
        g._start_wave()
        g.players["b"].online = False
        g.players["b"].online = True  # was there at the start, so still counts
        g.add_player("late")
        before = {n: p.req for n, p in g.players.items()}
        e = Enemy(g._new_id(), "cultist", 0, C.ENEMIES["cultist"], 1.0, 4.0)
        g.enemies.append(e)
        g._place(e)
        g._damage(e, 99, "a")
        self.assertEqual({n: p.req - before[n] for n, p in g.players.items()}, {"a": 4.0, "b": 4.0, "late": 0})
        # The next wave counts everyone who is there, the latecomer included.
        g.wave_players = None
        g.phase = "build"
        g._start_wave()
        self.assertEqual(g.wave_players, {"a", "b", "late"})

    def test_attackers_stand_down_when_their_citadel_falls(self):
        g = Game(["a", "b", "c"], seed=5, mode="pvp")
        g._start_wave()
        while g.spawns:
            g.tick(0.5)
        self.assertTrue(any(e.target is g.players["c"] for e in g.enemies))
        g.players["c"].lives = 0
        g._check_falls()
        g.enemies = [e for e in g.enemies if not e.dead]
        self.assertFalse(any(e.target is g.players["c"] for e in g.enemies))
        self.assertTrue(any(e.target is g.players["a"] for e in g.enemies))  # everyone else's attackers carry on

    def test_a_wave_can_end_after_a_citadel_falls(self):
        g = Game(["a", "b", "c"], seed=5, mode="pvp")
        g._start_wave()
        while g.spawns:
            g.tick(0.5)
        g.players["c"].lives = 0
        g.tick(0.05)
        for e in g.enemies:
            if e.target is not g.players["c"]:
                g._damage(e, e.hp + 1, "a")  # the defenders kill everything that is not aimed at the dead citadel
        g.tick(0.05)
        self.assertEqual(g.phase, "build")  # ...and that is enough to end the wave


if __name__ == "__main__":
    unittest.main()
