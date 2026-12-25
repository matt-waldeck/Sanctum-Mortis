"""Battlefield generation: the entry point, and the version of the generator a seed belongs to.

A map seed someone has saved has to make the same map for ever, but the generator will change as the game does. So generators are
versioned and the version lives in the seed: generator N owns the seeds from N * SPAN up to (N + 1) * SPAN - 1. Version 0 is
mapgen_v0.py, which owns 0 to 2147483647, the seeds every earlier build made. To change how maps are made, never edit a shipped
generator: copy the newest as the next file (mapgen_v1.py), change the copy, and append it to GENERATORS. New random seeds, and
Random in the lobby, then come from the newest generator while every older seed keeps making exactly the map it always did.
tests/test_mapgen_versions.py pins each shipped generator with fingerprints of real maps and fails if one changes.

What identifies a map is the seed together with the battlefield size and, in PvP, the number of players; those are inputs to the
generator, not part of the seed. The generators only make the layout. Everything drawn from it (the painting, the towers, the waves)
can change from release to release without touching what a seed means.
"""
import secrets

from . import mapgen_v0

GENERATORS = [mapgen_v0]  # append only: see above
SPAN = 2**31  # how many seeds each generator version owns
VERSIONS = len(GENERATORS)
MAX_SEED = VERSIONS * SPAN - 1

_newest = GENERATORS[-1]
# What a map is made of and what a host can ask for, taken from the newest generator. Options only ever grow (a new size, a new key):
# a generator that lacks one refuses it rather than guessing, see generate().
GROUND, PATH, BLOCKED, RELIC = _newest.GROUND, _newest.PATH, _newest.BLOCKED, _newest.RELIC
SIZES, OPTIONS, BIOMES = _newest.SIZES, _newest.OPTIONS, _newest.BIOMES
PVP_MAX_PLAYERS = _newest.PVP_MAX_PLAYERS
clean_options = _newest.clean_options


def new_seed():
    """A random seed from the newest generator."""
    return (VERSIONS - 1) * SPAN + secrets.randbelow(SPAN)


def generate(seed=None, options=None, players=None):
    """Build a map. The same seed and options (and player count, for PvP) always give the same map, whatever has changed since.

    With `players` set this is a PvP map: one citadel per player, all joined by one road network. Raises ValueError for a seed that is
    not a whole number from 0 to MAX_SEED, or an option the seed's generator does not have.
    """
    seed = new_seed() if seed is None else seed
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= MAX_SEED:
        raise ValueError(f"A seed is a whole number from 0 to {MAX_SEED}.")
    version, inner = divmod(seed, SPAN)
    generator = GENERATORS[version]
    options = clean_options(options)
    for key, value in options.items():
        if value not in generator.OPTIONS.get(key, {}).get("values", ()):
            raise ValueError(f"That seed makes maps with the older generator, which has no map {key} {value!r}.")
    result = generator.generate(inner, options, players)
    result["seed"] = seed  # the whole seed, version included, so it can be typed back in
    return result
