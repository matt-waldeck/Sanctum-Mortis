"""Map seeds must make the same map for ever. See the top of server/mapgen.py.

The fingerprints below are of real maps made by generator version 0, hashed over 8 seeds for each size and mode. If one fails you changed
server/mapgen_v0.py, which is frozen: undo that, and put the change in a new generator version instead.
"""
import hashlib
import json
import unittest
from unittest import mock

from server import mapgen

SEEDS = [0, 1, 7, 42, 99, 1234, 31337, 2147483647]

# generator version 0: "<size>/<coop or players>" -> hash of the maps made from SEEDS
VERSION_0 = {
    "small/coop": "c483fb6e07099bfc",
    "small/2p": "8bf1bd1a909c6974",
    "small/3p": "a007df26a5298c48",
    "small/4p": "a665aa7ebca83045",
    "small/5p": "b53c10e5dfac8cf9",
    "small/6p": "1dade32be256452b",
    "medium/coop": "722c99686eaa17e9",
    "medium/2p": "bebf763feb17d321",
    "medium/3p": "b6c1840ddafc777a",
    "medium/4p": "ea1fb410229d991f",
    "medium/5p": "0c5fb1e9697e6124",
    "medium/6p": "59022fbd6f810e9e",
    "large/coop": "b088b468f64fc067",
    "large/2p": "d310c3ab24a2f747",
    "large/3p": "c14be1875cc5ceb4",
    "large/4p": "e482b6a6fedc5570",
    "large/5p": "a2e1009cf85deb33",
    "large/6p": "8018221a6c71a9a1",
}


def fingerprint(size, players):
    h = hashlib.sha256()
    for seed in SEEDS:
        h.update(json.dumps(mapgen.generate(seed, {"size": size}, players=players), sort_keys=True).encode())
    return h.hexdigest()[:16]


class FrozenGeneratorTests(unittest.TestCase):
    def test_version_0_still_makes_the_maps_it_always_did(self):
        for key, expected in VERSION_0.items():
            size, mode = key.split("/")
            players = None if mode == "coop" else int(mode[:-1])
            with self.subTest(key):
                self.assertEqual(fingerprint(size, players), expected, "mapgen_v0.py is frozen; add a new generator version instead")


class Stub:
    """A stand-in for a future generator version, to test how seeds are routed to versions before one exists."""
    OPTIONS = {"size": {"default": "medium", "values": ["medium"]}}
    calls = []

    @classmethod
    def generate(cls, seed, options, players):
        cls.calls.append((seed, options, players))
        return {"tiles": ["."], "from": "stub"}


class VersionRoutingTests(unittest.TestCase):
    def test_seeds_are_whole_numbers_within_the_range(self):
        for bad in (-1, mapgen.MAX_SEED + 1, 1.5, True, "5", float("nan"), [1]):
            with self.assertRaises(ValueError, msg=repr(bad)):
                mapgen.generate(bad)
        self.assertEqual(mapgen.generate(mapgen.MAX_SEED)["seed"], mapgen.MAX_SEED)

    def test_random_seeds_come_from_the_newest_generator_and_are_reported_whole(self):
        newest = (mapgen.VERSIONS - 1) * mapgen.SPAN
        for _ in range(20):
            self.assertTrue(newest <= mapgen.new_seed() < newest + mapgen.SPAN)
        self.assertTrue(newest <= mapgen.generate()["seed"] < newest + mapgen.SPAN)
        self.assertEqual(mapgen.generate(77)["seed"], 77)

    def test_a_seed_goes_to_the_generator_that_owns_it_with_the_seed_inside_its_block(self):
        Stub.calls.clear()
        with mock.patch.object(mapgen, "GENERATORS", [mapgen.mapgen_v0, Stub]), mock.patch.object(mapgen, "VERSIONS", 2), \
                mock.patch.object(mapgen, "MAX_SEED", 2 * mapgen.SPAN - 1):
            old = mapgen.generate(5)
            new = mapgen.generate(mapgen.SPAN + 5, {"size": "medium"}, players=3)
            self.assertEqual(old["seed"], 5)
            self.assertNotEqual(old.get("from"), "stub")
            self.assertEqual((new["seed"], new["from"]), (mapgen.SPAN + 5, "stub"))  # reported whole, so it can be typed back in
            self.assertEqual(Stub.calls, [(5, {"size": "medium"}, 3)])  # the generator sees the seed within its own block
            with self.assertRaises(ValueError):  # an option an older generator lacks is refused, not guessed
                mapgen.generate(mapgen.SPAN + 5, {"size": "large"})
            self.assertEqual(mapgen.generate(mapgen.SPAN - 1, {"size": "large"})["seed"], mapgen.SPAN - 1)  # v0 still has it


if __name__ == "__main__":
    unittest.main()
