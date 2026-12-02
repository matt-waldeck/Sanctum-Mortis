"""A simple computer player used to check game balance headlessly."""
from server import content as C
from server import mapgen
from server.game import Game, Rejected

BUILD_ORDER = ["sentry", "sentry", "obelisk", "pyre", "sentry", "mortar", "lance", "storm",
               "lance", "pyre", "storm", "mortar", "obelisk", "lance", "storm"]


def coverage(game, x, y, radius):
    return sum((tx - x) ** 2 + (ty - y) ** 2 <= radius ** 2
               for path in game.map["paths"] for tx, ty in path)


def best_tile(game, kind):
    radius = C.TOWERS[kind]["levels"][0].get("range")
    taken = {(t.x, t.y) for t in game.towers.values()}
    options = []
    for y, row in enumerate(game.map["tiles"]):
        for x, tile in enumerate(row):
            if tile in (mapgen.GROUND, mapgen.RELIC) and (x, y) not in taken:
                if radius is None:
                    # No range (an income tower): tuck it away from the lanes.
                    options.append((-coverage(game, x, y, 3.0), x, y))
                    continue
                r = radius * (C.RELIC_RANGE_BONUS if tile == mapgen.RELIC else 1)
                options.append((coverage(game, x, y, r), x, y))
    _, x, y = max(options)
    return x, y


def act(game, name, state, order=BUILD_ORDER):
    """Alternate between new emplacements and upgrades, spending when affordable."""
    p = game.players[name]
    mine = [t for t in game.towers.values() if t.owner == name]
    upgradable = [t for t in mine if t.level < 3]
    if len(mine) >= 6 and upgradable and (state["n"] % 2 or len(mine) >= 22):
        t = min(upgradable, key=lambda t: (t.level, -coverage(game, t.x, t.y, t.range)))
        if p.req >= C.TOWERS[t.kind]["levels"][t.level]["cost"]:
            game.upgrade(name, t.id)
            state["n"] += 1
        return
    kind = order[len(mine) % len(order)]
    if p.req >= C.TOWERS[kind]["levels"][0]["cost"]:
        game.build(name, kind, *best_tile(game, kind))
        state["n"] += 1


def play(seed, players=1, strikes=True, build=True, dt=1 / 20, size="medium", order=BUILD_ORDER,
         mode="campaign", stop_wave=None, time_limit=3600):
    """Play a battle with bots. Endless battles need a stop_wave or a time_limit to end."""
    names = [f"bot{i}" for i in range(players)]
    game = Game(names, seed, map_options={"size": size}, mode=mode)
    states = {n: {"n": 0} for n in names}
    step = 0
    while not game.over and game.time < time_limit and not (stop_wave and game.wave >= stop_wave):
        if step % 10 == 0 and build:
            for n in names:
                act(game, n, states[n], order)
        if strikes and step % 20 == 0 and len(game.enemies) > 8:
            lead = min(game.enemies, key=lambda e: e.remaining)
            for n in names:
                try:
                    game.strike(n, lead.x, lead.y)
                    break
                except Rejected:
                    pass
        game.tick(dt)
        game.drain_events()
        step += 1
    return game
