"""Game data: towers, enemies and waves. Tune balance here."""

# Bump when the messages between client and server change in a way an old app.js
# cannot cope with. The server sends it in `welcome`; the client warns on a mismatch.
PROTOCOL = 2
MAX_WAVES = 20
MODES = ("campaign", "endless")  # campaign ends in victory at MAX_WAVES; endless only ends in defeat
MAX_PLAYERS = 6
START_REQUISITION = 260
START_LIVES = 20
FIRST_BUILD_TIME = 30.0
BUILD_TIME = 15.0
SELL_REFUND = 0.7
DIFFICULTIES = {"recruit": 0.7, "veteran": 1.0, "martyr": 1.25}  # enemy health factor
RELIC_RANGE_BONUS = 1.25

STRIKE_COOLDOWN = 75.0
STRIKE_DELAY = 1.2
STRIKE_RADIUS = 2.0
STRIKE_BASE_DAMAGE = 220
STRIKE_DAMAGE_PER_WAVE = 35

# Each level lists the cost to reach it. Ranges and radii are in tiles.
TOWERS = {
    "sentry": {
        "name": "Gatling Sentry", "desc": "Rapid fire. Cheap. Weak against armour.",
        "levels": [
            {"cost": 80, "damage": 9, "rate": 3.0, "range": 2.8},
            {"cost": 70, "damage": 14, "rate": 3.5, "range": 3.0},
            {"cost": 140, "damage": 22, "rate": 4.5, "range": 3.2},
        ],
    },
    "pyre": {
        "name": "Pyre Censer", "desc": "Burns clustered foes. Ignores armour. Short range.",
        "levels": [
            {"cost": 110, "damage": 9, "rate": 2.0, "range": 2.0, "splash": 1.0},
            {"cost": 90, "damage": 15, "rate": 2.2, "range": 2.2, "splash": 1.1},
            {"cost": 170, "damage": 25, "rate": 2.5, "range": 2.4, "splash": 1.2},
        ],
    },
    "mortar": {
        "name": "Siege Mortar", "desc": "Long-range blast. Cannot fire up close.",
        "levels": [
            {"cost": 150, "damage": 45, "rate": 0.45, "range": 5.5, "splash": 1.3, "min_range": 1.5},
            {"cost": 120, "damage": 80, "rate": 0.5, "range": 6.0, "splash": 1.4, "min_range": 1.5},
            {"cost": 240, "damage": 140, "rate": 0.55, "range": 6.5, "splash": 1.7, "min_range": 1.5},
        ],
    },
    "lance": {
        "name": "Sunlance", "desc": "Slow, searing beam. Pierces armour.",
        "levels": [
            {"cost": 180, "damage": 100, "rate": 0.55, "range": 4.0},
            {"cost": 160, "damage": 190, "rate": 0.6, "range": 4.4},
            {"cost": 300, "damage": 360, "rate": 0.65, "range": 4.8},
        ],
    },
    "obelisk": {
        "name": "Null Obelisk", "desc": "Slows every foe nearby. Deals no damage.",
        "levels": [
            {"cost": 100, "slow": 0.30, "range": 2.0},
            {"cost": 90, "slow": 0.40, "range": 2.3},
            {"cost": 150, "slow": 0.50, "range": 2.6},
        ],
    },
    "storm": {
        "name": "Storm Reliquary", "desc": "Lightning that leaps between foes.",
        "levels": [
            {"cost": 200, "damage": 28, "rate": 1.1, "range": 3.0, "chain": 3},
            {"cost": 170, "damage": 46, "rate": 1.2, "range": 3.2, "chain": 4},
            {"cost": 320, "damage": 75, "rate": 1.35, "range": 3.4, "chain": 5},
        ],
    },
    # Does not fight. "income" is requisition per second paid to the tower's owner
    # while they are online, in build phases and waves alike. It has no range.
    "tithe": {
        "name": "Tithe Shrine", "desc": "Gathers offerings for its owner. Deals no damage.",
        "levels": [
            {"cost": 90, "income": 0.3},
            {"cost": 80, "income": 0.55},
            {"cost": 140, "income": 0.85},
        ],
    },
}

# speed: tiles per second. armor: flat damage removed from each hit.
ENEMIES = {
    "cultist": {"name": "Hollow Cultist", "hp": 45, "speed": 1.3, "armor": 0, "bounty": 5, "leak": 1},
    "skitter": {"name": "Skitterling", "hp": 28, "speed": 2.4, "armor": 0, "bounty": 3, "leak": 1},
    "brute": {"name": "Flesh Brute", "hp": 210, "speed": 0.95, "armor": 3, "bounty": 13, "leak": 2},
    "husk": {"name": "Iron Husk", "hp": 440, "speed": 0.75, "armor": 10, "bounty": 26, "leak": 3},
    "choir": {"name": "Plague Cantor", "hp": 160, "speed": 1.05, "armor": 0, "bounty": 20, "leak": 2,
              "heal": 14, "heal_radius": 1.8},
    "boss": {"name": "Abomination", "hp": 2600, "speed": 0.6, "armor": 6, "bounty": 150, "leak": 10,
             "boss": True},
}

# One entry per wave: (enemy, count, seconds between spawns)
WAVES = [
    [("cultist", 10, 1.1)],
    [("cultist", 15, 0.9)],
    [("skitter", 20, 0.45)],
    [("cultist", 14, 0.8), ("brute", 3, 2.0)],
    [("brute", 7, 1.6), ("cultist", 12, 0.7)],
    [("skitter", 36, 0.3)],
    [("cultist", 24, 0.6), ("choir", 2, 3.0)],
    [("brute", 10, 1.3), ("skitter", 20, 0.35)],
    [("husk", 4, 3.0), ("cultist", 20, 0.6)],
    [("cultist", 18, 0.6), ("boss", 1, 1.0)],
    [("skitter", 45, 0.25), ("brute", 8, 1.2)],
    [("husk", 8, 2.0), ("choir", 3, 2.0)],
    [("cultist", 50, 0.35)],
    [("brute", 18, 0.9), ("choir", 4, 1.5)],
    [("husk", 7, 1.8), ("boss", 1, 1.0)],
    [("skitter", 70, 0.2)],
    [("husk", 12, 1.5), ("brute", 12, 0.8)],
    [("cultist", 35, 0.4), ("choir", 6, 1.0), ("brute", 12, 0.9)],
    [("husk", 16, 1.2), ("skitter", 40, 0.25)],
    [("brute", 14, 0.8), ("husk", 8, 1.4), ("boss", 3, 6.0)],
]


# Endless mode: waves past MAX_WAVES replay waves 6 to 20 in a loop (so a boss
# comes every 5 waves, at 25, 30, 35, ...), with more enemies as the run goes on.
# Health already grows with the wave number (below), so the extra numbers are
# capped to keep the simulation cheap.
ENDLESS_LOOP_FROM = 6
ENDLESS_COUNT_GROWTH = 0.02  # extra enemies per wave beyond MAX_WAVES, as a fraction
ENDLESS_COUNT_CAP = 1.5      # normal enemy counts never exceed this multiple of the template
ENDLESS_BOSS_EVERY = 10      # one more boss per this many waves beyond MAX_WAVES


def wave_spec(wave):
    """The (enemy, count, seconds between spawns) entries for a 1-based wave number."""
    if wave <= MAX_WAVES:
        return WAVES[wave - 1]
    loop = WAVES[ENDLESS_LOOP_FROM - 1:]
    extra = wave - MAX_WAVES
    growth = min(ENDLESS_COUNT_CAP, 1.0 + ENDLESS_COUNT_GROWTH * extra)
    spec = []
    for kind, count, gap in loop[(extra - 1) % len(loop)]:
        if ENEMIES[kind].get("boss"):
            spec.append((kind, count + extra // ENDLESS_BOSS_EVERY, gap))
        else:
            spec.append((kind, round(count * growth), gap / growth))
    return spec


def wave_clear_bonus(wave):
    """Requisition for every online player when a wave is cleared. Stops growing after MAX_WAVES."""
    return 35 + 5 * min(wave, MAX_WAVES)


def wave_hp_multiplier(wave):
    n = wave - 1
    return 1.0 + 0.13 * n + 0.014 * n * n


def player_scaling(players):
    """(enemy count multiplier, enemy hp multiplier) for the number of players."""
    extra = max(0, players - 1)
    return 1.0 + 0.5 * extra, 1.0 + 0.15 * extra
