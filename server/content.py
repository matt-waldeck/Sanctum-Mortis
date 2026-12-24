"""Game data: towers, enemies and waves. Tune balance here."""

# Bump when the messages between client and server change in a way an old app.js
# cannot cope with. The server sends it in `welcome`; the client warns on a mismatch.
PROTOCOL = 8
MAX_SEED = 2**31 - 1  # the biggest map seed: what the map generator can produce, so any seed shown in a battle can be typed back in
# Citadel seeds carry the version of the citadel generator in static/citadels.js: generator N owns the seeds from N * CITADEL_SPAN up.
# Raise CITADEL_VERSIONS when a new generator is added there (a test checks the two agree).
CITADEL_VERSIONS = 1
CITADEL_SPAN = 2**31
MAX_CITADEL_SEED = CITADEL_VERSIONS * CITADEL_SPAN - 1
MAX_WAVES = 20
MODES = ("campaign", "endless", "pvp")  # campaign wins at MAX_WAVES; endless only ends in defeat; pvp is last citadel standing
MAX_PLAYERS = 6
START_REQUISITION = 260
START_LIVES = 20
FIRST_BUILD_TIME = 30.0
BUILD_TIME = 15.0  # seconds between waves; see build_time() for the difficulty's share
BUILD_TIME_BY_DIFFICULTY = {"recruit": 15.0, "veteran": 15.0, "martyr": 8.0}
SELL_REFUND = 0.7
# Wear: when a wave begins, each tower has this chance to break down. A broken tower does nothing until
# its owner pays to repair it: a fraction of its purchase price plus a larger fraction of everything spent
# on upgrades, so a fully upgraded tower is a real expense. Even so, repairing always costs less than
# replacing: selling loses SELL_REFUND's shortfall (30% of everything invested) and a new tower starts
# without its upgrades.
BREAKDOWN_CHANCE = 0.01
REPAIR_FRACTION = 0.2           # of the purchase price
REPAIR_UPGRADE_FRACTION = 0.25  # of the requisition spent on upgrades
# Player colours. A player picks one in the room; no two players in a room share one. The first six are the
# defaults, handed out in order. The list is sent to clients, which draw everything from it.
PALETTE = ["#d8a93c", "#4fa3c7", "#b4524a", "#7fae57", "#9a77c4", "#d9d3c1",
           "#e0762f", "#2fb59b", "#d66aa5", "#5f6fd6", "#c7d94a", "#f0b8a0"]

# Curses: optional extra challenges the host switches on in the room. The order here is the order shown.
# Their strengths are named here so the rules in game.py and the texts below always agree.
CURSE_SPEED = 1.3              # restless_dead: wave enemies' walking speed
CURSE_HEALTH = 2.0             # thick_blood: wave enemies' health
CURSE_BREAKDOWN_CHANCE = 0.05  # rotting_iron: per tower per wave, instead of BREAKDOWN_CHANCE
CURSE_PAYOUT = 0.75            # tarnished_spoils: share of each kill's bounty that is paid
CURSE_COST = 2.0               # ruinous_toll: factor on every upgrade and repair price
CURSES = {
    "unmending": {"name": "Unmending",
                  "desc": "Broken towers cannot be repaired. Dismantle them and build again."},
    "restless_dead": {"name": "Restless Dead",
                      "desc": f"Enemies walk {round((CURSE_SPEED - 1) * 100)}% faster."},
    "thick_blood": {"name": "Thick Blood",
                    "desc": f"Enemies have {CURSE_HEALTH:g}x health."},
    "rotting_iron": {"name": "Rotting Iron",
                     "desc": f"Towers have a {CURSE_BREAKDOWN_CHANCE:.0%} chance of breaking down each wave, "
                             f"instead of {BREAKDOWN_CHANCE:.0%}."},
    "tarnished_spoils": {"name": "Tarnished Spoils",
                         "desc": f"Kills pay out only {CURSE_PAYOUT:.0%} of the usual requisition."},
    "abomination_march": {"name": "Abomination's March",
                          "desc": "Every wave includes a boss. Waves that already have one are unchanged."},
    "ruinous_toll": {"name": "Ruinous Toll",
                     "desc": f"All upgrades and repairs cost {CURSE_COST:g}x as much."},
}
DIFFICULTIES = {"recruit": 0.7, "veteran": 1.0, "martyr": 1.25}  # enemy health factor
RELIC_RANGE_BONUS = 1.25

STRIKE_COOLDOWN = 75.0
STRIKE_DELAY = 1.2
STRIKE_RADIUS = 2.0
STRIKE_BASE_DAMAGE = 220
STRIKE_DAMAGE_PER_WAVE = 35

# ---- upgrades -------------------------------------------------------------
# Every troop type has two independent upgrade tracks, and every tower has up to three:
#   speed: fire rate for towers, movement speed for troops
#   power: damage for towers, health for troops
#   range: towers only; how far they reach (not for towers without a range)
# Each track has MAX_RANK steps. A step is (cost, multiplier on the base stat). For towers the
# cost is a fraction of the tower's price; for troops it is a multiple of the type's "upgrade" price.
MAX_RANK = 3
SPEED_STEPS = [(0.40, 1.30), (0.65, 1.65), (1.00, 2.05)]
POWER_STEPS = [(0.50, 1.75), (0.80, 2.70), (1.20, 3.90)]
RANGE_STEPS = [(0.20, 1.18), (0.35, 1.36), (0.55, 1.55)]
TROOP_SPEED_STEPS = [(1.0, 1.15), (1.8, 1.30), (3.0, 1.50)]
TROOP_POWER_STEPS = [(1.2, 1.40), (2.1, 1.90), (3.4, 2.60)]


def _scaled(value, mult):
    return round(value * mult) if isinstance(value, int) else round(value * mult, 2)


def _track(stat, label, base_value, price, steps):
    return {"stat": stat, "label": label,
            "steps": [{"cost": round(price * f), "value": _scaled(base_value, m)} for f, m in steps]}


def _tower(name, desc, cost, base, speed=("rate", "Fire rate"), power=("damage", "Damage"), power_steps=POWER_STEPS):
    """A tower. `base` holds its rank 0 stats; ranges, splash and chain length never change."""
    tracks = {}
    if speed:
        tracks["speed"] = _track(speed[0], speed[1], base[speed[0]], cost, SPEED_STEPS)
    if power:
        tracks["power"] = _track(power[0], power[1], base[power[0]], cost, power_steps)
    if "range" in base:
        tracks["range"] = _track("range", "Range", base["range"], cost, RANGE_STEPS)
    return {"name": name, "desc": desc, "cost": cost, "base": base, "tracks": tracks}


# Ranges and radii are in tiles. A tower with no "rate" never fires (obelisk, tithe); one with no
# "range" has range 0 and no range circle. A tower lacking a track simply cannot be upgraded that way
# (splash radius and chain length never change).
TOWERS = {
    "sentry": _tower("Gatling Sentry", "Rapid fire. Cheap. Weak against armour.", 80,
                     {"damage": 9, "rate": 3.0, "range": 2.8}),
    "pyre": _tower("Pyre Censer", "Burns clustered foes. Ignores armour. Short range.", 110,
                   {"damage": 9, "rate": 2.0, "range": 2.0, "splash": 1.0}),
    "mortar": _tower("Siege Mortar", "Long-range blast. Cannot fire up close.", 150,
                     {"damage": 45, "rate": 0.45, "range": 5.5, "splash": 1.3, "min_range": 1.5}),
    "lance": _tower("Sunlance", "Slow, searing beam. Pierces armour.", 180,
                    {"damage": 100, "rate": 0.55, "range": 4.0}),
    # Does not fight. "slow" is the fraction of speed removed from every foe in range.
    "obelisk": _tower("Null Obelisk", "Slows every foe nearby. Deals no damage.", 100,
                      {"slow": 0.30, "range": 2.0}, speed=None, power=("slow", "Slow"),
                      power_steps=[(0.45, 1.25), (0.70, 1.50), (1.10, 1.75)]),
    "storm": _tower("Storm Reliquary", "Lightning that leaps between foes.", 200,
                    {"damage": 28, "rate": 1.1, "range": 3.0, "chain": 4}),
    # Does not fight. "income" is requisition per second paid to the tower's owner while they
    # are online, in build phases and waves alike. It has no range.
    "tithe": _tower("Tithe Shrine", "Gathers offerings for its owner. Deals no damage.", 90,
                    {"income": 0.3}, speed=None, power=("income", "Income"),
                    power_steps=[(0.50, 1.8), (0.80, 2.8), (1.20, 3.5)]),
}


def tower_stats(kind, speed=0, power=0, reach=0):
    """The tower's stats at the given upgrade ranks (0 to MAX_RANK on each track)."""
    t = TOWERS[kind]
    stats = dict(t["base"])
    for key, rank in (("speed", speed), ("power", power), ("range", reach)):
        track = t["tracks"].get(key)
        if track and rank:
            stats[track["stat"]] = track["steps"][rank - 1]["value"]
    return stats


def repair_cost(kind, invested):
    """Price of repairing a tower of this kind that has `invested` requisition in it (purchase price plus upgrades)."""
    cost = TOWERS[kind]["cost"]
    return max(1, round(cost * REPAIR_FRACTION + max(0, invested - cost) * REPAIR_UPGRADE_FRACTION))


def upgrade_cost(kind_data, track, rank):
    """Price of the next step on a track (tower or troop entry), or None if it cannot go higher."""
    t = kind_data["tracks"].get(track)
    if t is None or rank >= len(t["steps"]):
        return None
    return t["steps"][rank]["cost"]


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

# ---- PvP ------------------------------------------------------------------
# In a PvP battle every player has a citadel of their own, all joined by one road network.
# Two gates (wave generators) keep sending ordinary enemies at every living citadel, and
# players send troops of their own at each other.
PVP_MIN_PLAYERS = 2
PVP_CITADEL_HEALTH = 100
PVP_WAVE_COUNT = 0.8      # fodder per player, relative to a solo co-op wave
PVP_WAVE_HP = 0.7         # fodder health relative to co-op

# Troops: "damage" is the citadel health taken when one lands; "arrive" is the requisition its sender
# receives; "bounty" is paid to whoever kills it. "upgrade" is the base price of its upgrade steps.
# Faster troops hit softer. Stats are fixed when a troop is sent.
TROOPS = {
    "conscript": {"name": "Penal Conscript", "desc": "Cheap, expendable chaff. Soaks up fire.",
                  "cost": 20, "hp": 160, "speed": 1.6, "armor": 0, "damage": 1, "arrive": 10, "bounty": 4, "upgrade": 40},
    "outrider": {"name": "Dust Outrider", "desc": "Fastest of all. Fragile, and barely scratches a citadel.",
                 "cost": 30, "hp": 140, "speed": 3.2, "armor": 0, "damage": 1, "arrive": 17, "bounty": 6, "upgrade": 60},
    "zealot": {"name": "Ash Zealot", "desc": "Fanatic charger. Quick, lightly armoured, hits hard enough to hurt.",
               "cost": 70, "hp": 560, "speed": 2.2, "armor": 0, "damage": 3, "arrive": 40, "bounty": 14, "upgrade": 90},
    "legionary": {"name": "Iron Legionary", "desc": "Plate and bolter drill. Slow, tough, hurts a citadel.",
                  "cost": 130, "hp": 1700, "speed": 1.15, "armor": 4, "damage": 8, "arrive": 75, "bounty": 26, "upgrade": 130},
    "walker": {"name": "Bastion Walker", "desc": "Siege engine on legs. Ponderous, nearly unstoppable, ruinous.",
               "cost": 320, "hp": 4200, "speed": 0.8, "armor": 10, "damage": 22, "arrive": 190, "bounty": 64, "upgrade": 200},
}
for _t in TROOPS.values():
    _t["tracks"] = {
        "speed": _track("speed", "March speed", _t["speed"], _t["upgrade"], TROOP_SPEED_STEPS),
        "power": _track("hp", "Health", _t["hp"], _t["upgrade"], TROOP_POWER_STEPS),
    }


def troop_stats(kind, speed=0, power=0):
    """A troop type's hp and speed at the given upgrade ranks, plus its fixed stats."""
    t = TROOPS[kind]
    stats = {k: v for k, v in t.items() if k != "tracks"}
    if speed:
        stats["speed"] = t["tracks"]["speed"]["steps"][speed - 1]["value"]
    if power:
        stats["hp"] = t["tracks"]["power"]["steps"][power - 1]["value"]
    return stats


def build_time(difficulty):
    """Seconds between waves. Martyr leaves less time to prepare."""
    return BUILD_TIME_BY_DIFFICULTY.get(difficulty, BUILD_TIME)


def pvp_wave_hp_multiplier(wave):
    """Fodder health growth in PvP: gentler than co-op, because the battle has no final wave."""
    n = wave - 1
    return 1.0 + 0.08 * n + 0.006 * n * n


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


# Small co-op games earn a little extra from bounties and wave-clear bonuses. Bounties already shrink as
# the enemy count grows with the player count, so income per player is flat, but a lone defender (or a pair)
# faces more enemy health per player and gets no help from allies' towers. Bot-tuned: solo won 13 of 24
# without it. Not used in PvP.
SMALL_GAME_INCOME = {1: 1.25, 2: 1.12}


def income_multiplier(players):
    """Factor on co-op bounties and wave-clear bonuses for the number of online players."""
    return SMALL_GAME_INCOME.get(players, 1.0)


def wave_hp_multiplier(wave):
    n = wave - 1
    return 1.0 + 0.13 * n + 0.014 * n * n


def player_scaling(players):
    """(enemy count multiplier, enemy hp multiplier) for the number of players."""
    extra = max(0, players - 1)
    return 1.0 + 0.5 * extra, 1.0 + 0.15 * extra
