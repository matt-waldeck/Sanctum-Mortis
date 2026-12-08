"""A simple computer player used to check game balance headlessly."""
from server import content as C
from server import mapgen
from server.game import Game, Rejected

BUILD_ORDER = ["sentry", "sentry", "obelisk", "pyre", "sentry", "mortar", "lance", "storm",
               "lance", "pyre", "storm", "mortar", "obelisk", "lance", "storm"]


def rank_of(tower, track):
    return tower.reach if track == "range" else getattr(tower, track)


def lanes_to(game, seat):
    """The paths that end at a PvP player's citadel (every route in, from the gates and from rivals)."""
    paths, routes = game.map["paths"], game.map["routes"]
    return ([paths[row[seat]] for row in routes["gate"]]
            + [paths[row[seat]] for row in routes["troop"] if row[seat] is not None])


def coverage(game, x, y, radius, paths=None):
    return sum((tx - x) ** 2 + (ty - y) ** 2 <= radius ** 2
               for path in (game.map["paths"] if paths is None else paths) for tx, ty in path)


def best_tile(game, kind, player=None):
    """The open tile that covers the most road. In PvP, `player` limits it to that player's territory."""
    radius = C.TOWERS[kind]["base"].get("range")
    taken = {(t.x, t.y) for t in game.towers.values()}
    paths = lanes_to(game, game.players[player].index) if game.pvp and player else None
    options = []
    for y, row in enumerate(game.map["tiles"]):
        for x, tile in enumerate(row):
            if game.pvp and player and game.map["claims"][y][x] != str(game.players[player].index):
                continue
            if tile in (mapgen.GROUND, mapgen.RELIC) and (x, y) not in taken:
                if radius is None:
                    # No range (an income tower): tuck it away from the lanes.
                    options.append((-coverage(game, x, y, 3.0, paths), x, y))
                    continue
                r = radius * (C.RELIC_RANGE_BONUS if tile == mapgen.RELIC else 1)
                options.append((coverage(game, x, y, r, paths), x, y))
    if not options:
        return None
    _, x, y = max(options)
    return x, y


def act(game, name, state, order=BUILD_ORDER):
    """Alternate between new emplacements and upgrades, spending when affordable."""
    p = game.players[name]
    if game.pvp and not p.alive:
        return
    mine = [t for t in game.towers.values() if t.owner == name]
    for t in mine:  # repairs come first: they are cheap
        if t.broken and p.req >= C.repair_cost(t.kind, t.invested):
            game.repair(name, t.id)
            return
    upgradable = [t for t in mine if any(C.upgrade_cost(C.TOWERS[t.kind], k, rank_of(t, k)) for k in ("speed", "power", "range"))]
    if len(mine) >= 6 and upgradable and (state["n"] % 2 or len(mine) >= (14 if game.pvp else 22)):
        t = min(upgradable, key=lambda t: (t.speed + t.power + t.reach, -coverage(game, t.x, t.y, t.range)))
        tracks = [k for k in ("power", "speed", "range") if C.upgrade_cost(C.TOWERS[t.kind], k, rank_of(t, k))]
        track = min(tracks, key=lambda k: rank_of(t, k))  # keep the tracks level, power first
        if p.req >= C.upgrade_cost(C.TOWERS[t.kind], track, rank_of(t, track)):
            game.upgrade(name, t.id, track)
            state["n"] += 1
        return
    kind = order[len(mine) % len(order)]
    if p.req >= C.TOWERS[kind]["cost"]:
        spot = best_tile(game, kind, name)
        if spot:
            game.build(name, kind, *spot)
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


TROOP_MIX = ["conscript", "conscript", "outrider", "zealot", "legionary", "walker"]


def play_pvp(seed, players=4, size="medium", aggression=0.5, dt=1 / 20, time_limit=3600, difficulty="veteran"):
    """Bots that build and upgrade towers, and spend a share of their spare requisition on troops.

    `aggression` is the chance, each second, that a bot sends something at the rival it likes least.
    """
    import random
    rng = random.Random(seed)
    names = [f"bot{i}" for i in range(players)]
    game = Game(names, seed, map_options={"size": size}, mode="pvp", difficulty=difficulty)
    states = {n: {"n": 0, "sent": 0} for n in names}
    step, worst = 0, 0.0
    import time as _time
    while not game.over and game.time < time_limit:
        if step % 10 == 0:
            for n in names:
                p = game.players[n]
                if not p.alive:
                    continue
                act(game, n, states[n])
                rivals = [r for r in names if r != n and game.players[r].alive]
                if rivals and len(game.towers) and rng.random() < aggression and p.req > 150:
                    kind = rng.choice(TROOP_MIX)
                    try:
                        game.send_troop(n, kind, min(rivals, key=lambda r: game.players[r].lives))
                    except Rejected:
                        pass
        if step % 20 == 0 and len(game.enemies) > 8:
            for n in names:
                if game.players[n].alive:
                    lead = min((e for e in game.enemies if e.owner != n), key=lambda e: e.remaining, default=None)
                    if lead:
                        try:
                            game.strike(n, lead.x, lead.y)
                        except Rejected:
                            pass
        t0 = _time.perf_counter()
        game.tick(dt)
        worst = max(worst, _time.perf_counter() - t0)
        game.drain_events()
        step += 1
    game.worst_tick = worst
    return game
