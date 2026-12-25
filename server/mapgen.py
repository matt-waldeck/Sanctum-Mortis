"""Random battlefield generation.

Paths are self-avoiding walks on a coarse lattice (one node every 3 tiles).
That guarantees lanes never touch each other by accident and always leaves
at least two tiles between parallel stretches for building towers.
"""
import heapq
import math
import random
import secrets

SPACING = 3

# Everything that scales with the size of the map. "medium" is the original
# 27 x 18 battlefield: do not change its numbers or the maps that existing
# seeds produce will change. Lengths are in lattice nodes (one node per 3 tiles).
SIZES = {
    "small": {
        "label": "Small", "cols": 7, "rows": 5,
        "length": (10, 16),      # target lane length, chosen per map
        "reach": 4,              # the main lane must end in this column or further right
        "spread": 4,             # ...and cover at least this many rows
        "ruins": (9, 15), "relics": (3, 5),
        "min_open": 40,          # open tiles touching a lane, or the map is rejected
    },
    "medium": {
        "label": "Medium", "cols": 9, "rows": 6,
        "length": (15, 25), "reach": 5, "spread": 5,
        "ruins": (14, 24), "relics": (4, 7), "min_open": 60,
    },
    "large": {
        "label": "Large", "cols": 12, "rows": 8,
        "length": (28, 44), "reach": 7, "spread": 7,
        "ruins": (26, 44), "relics": (7, 12), "min_open": 100,
    },
}

# Host-chosen settings for a new map. To add a parameter, add it here, read it in
# generate() / _try_generate(), and the lobby and client will pick it up.
OPTIONS = {
    "size": {"default": "medium", "values": list(SIZES)},
}


def clean_options(raw=None):
    """Validate host-supplied map options. Missing keys get their default.

    Raises ValueError for an unknown key or value.
    """
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("Malformed map options.")
    for key in raw:
        if key not in OPTIONS:
            raise ValueError(f"Unknown map option: {key}.")
    out = {}
    for key, spec in OPTIONS.items():
        value = raw.get(key, spec["default"])
        if not isinstance(value, str) or value not in spec["values"]:
            raise ValueError(f"Unknown map {key}.")
        out[key] = value
    return out

GROUND, PATH, BLOCKED, RELIC = ".", "#", "x", "*"

BIOMES = ["ash", "ice", "rust", "blight"]
_NAME_A = ["Kar", "Vel", "Mor", "Hask", "Ul", "Dre", "Sep", "Ost", "Gall", "Nyx", "Thar", "Cor"]
_NAME_B = ["oth", "ador", "anis", "gard", "ium", "esh", "arrow", "vane", "ek", "ulon"]
_NAME_C = ["Primus", "Secundus", "Tertius", "Quartus", "Extremis", "Minoris", "IX", "XII"]


def new_seed():
    return secrets.randbits(31)


def _neighbours(node, spec):
    x, y = node
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nx, ny = x + dx, y + dy
        if 0 <= nx < spec["cols"] and 0 <= ny < spec["rows"]:
            yield (nx, ny)


def _walk(rng, spec, start, used, done, budget=2000):
    """Randomised depth-first search for a self-avoiding walk ending where done() is true."""
    path = [start]
    seen = set(used) | {start}

    def options(node, prev):
        opts = [n for n in _neighbours(node, spec) if n not in seen]
        rng.shuffle(opts)
        # Favour going straight now and then so lanes are not pure squiggle.
        if prev and rng.random() < 0.35:
            ahead = (2 * node[0] - prev[0], 2 * node[1] - prev[1])
            if ahead in opts:
                opts.remove(ahead)
                opts.append(ahead)  # popped first
        return opts

    stack = [options(start, None)]
    while stack and budget > 0:
        budget -= 1
        if not stack[-1]:
            stack.pop()
            seen.discard(path.pop())
            continue
        node = stack[-1].pop()
        if node in seen:
            continue
        prev = path[-1]
        path.append(node)
        seen.add(node)
        if done(path):
            return path
        stack.append(options(node, prev))
    return None


def _centre(node):
    return (node[0] * SPACING + 1, node[1] * SPACING + 1)


def _edge_tile(node, spec):
    """The map-edge tile next to a border node."""
    x, y = _centre(node)
    if node[0] == 0:
        return (0, y)
    if node[0] == spec["cols"] - 1:
        return (spec["cols"] * SPACING - 1, y)
    if node[1] == 0:
        return (x, 0)
    return (x, spec["rows"] * SPACING - 1)


def _is_border(node, spec):
    return node[0] in (0, spec["cols"] - 1) or node[1] in (0, spec["rows"] - 1)


def _expand(nodes, spec):
    """Turn coarse nodes into a contiguous list of tiles, starting at the map edge."""
    tiles = [_edge_tile(nodes[0], spec), _centre(nodes[0])]
    for node in nodes[1:]:
        tx, ty = _centre(node)
        x, y = tiles[-1]
        while (x, y) != (tx, ty):
            x += (tx > x) - (tx < x)
            y += (ty > y) - (ty < y)
            tiles.append((x, y))
    return tiles


def _lanes(rng, spec):
    for _ in range(200):
        target = rng.randint(*spec["length"])
        main = _walk(rng, spec, (0, rng.randrange(spec["rows"])), (),
                     lambda p: (len(p) >= target and p[-1][0] >= spec["reach"]
                                and len({y for _, y in p}) >= spec["spread"]))
        if main is None:
            continue
        lanes = [main]
        if rng.random() < 0.5:
            branch = _branch(rng, spec, main)
            if branch:
                lanes.append(branch)
        return lanes
    raise RuntimeError("could not generate a path")


def _branch(rng, spec, main):
    """A second lane from another edge that merges into the main one."""
    merge_points = list(range(int(len(main) * 0.25), int(len(main) * 0.65)))
    rng.shuffle(merge_points)
    for m in merge_points:
        # Walk backwards from the merge node out to a border.
        walk = _walk(rng, spec, main[m], set(main),
                     lambda p: len(p) >= 5 and _is_border(p[-1], spec), budget=600)
        if walk:
            return walk[::-1] + main[m + 1:]
    return None


def generate(seed=None, options=None, players=None):
    """Build a map. The same seed and options (and player count, for PvP) always give the same map.

    With `players` set this is a PvP map: one citadel per player, all joined by one road network.
    """
    seed = new_seed() if seed is None else seed
    options = clean_options(options)
    rng = random.Random(seed)
    if players is not None:
        return _generate_pvp(rng, seed, options, players)
    spec = SIZES[options["size"]]
    for _ in range(50):
        result = _try_generate(rng, spec)
        if result:
            result["seed"] = seed
            result["options"] = options
            result["biome"] = rng.choice(BIOMES)
            result["name"] = f"{rng.choice(_NAME_A)}{rng.choice(_NAME_B)} {rng.choice(_NAME_C)}"
            return result
    raise RuntimeError(f"could not generate a map for seed {seed}")


def _try_generate(rng, spec):
    width, height = spec["cols"] * SPACING, spec["rows"] * SPACING
    paths = [_expand(lane, spec) for lane in _lanes(rng, spec)]
    flip_x, flip_y = rng.random() < 0.5, rng.random() < 0.5

    def flip(t):
        return (width - 1 - t[0] if flip_x else t[0], height - 1 - t[1] if flip_y else t[1])

    paths = [[flip(t) for t in p] for p in paths]
    grid = [[GROUND] * width for _ in range(height)]
    on_path = {t for p in paths for t in p}
    for x, y in on_path:
        grid[y][x] = PATH

    cx, cy = paths[0][-1]
    keep = {(cx + dx, cy + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)}

    def free(x, y):
        return 0 <= x < width and 0 <= y < height and grid[y][x] == GROUND

    for x, y in keep:
        if free(x, y):
            grid[y][x] = BLOCKED

    # Ruins and rock outcrops.
    for _ in range(rng.randint(*spec["ruins"])):
        x, y = rng.randrange(width), rng.randrange(height)
        for _ in range(rng.randint(1, 4)):
            if free(x, y):
                grid[y][x] = BLOCKED
            dx, dy = rng.choice(((1, 0), (-1, 0), (0, 1), (0, -1)))
            x, y = x + dx, y + dy

    near = [(x, y) for y in range(height) for x in range(width)
            if grid[y][x] == GROUND and any((x + dx, y + dy) in on_path
                                            for dx in (-1, 0, 1) for dy in (-1, 0, 1))]
    if len(near) < spec["min_open"]:
        return None
    for x, y in rng.sample(near, rng.randint(*spec["relics"])):
        grid[y][x] = RELIC

    return {
        "w": width,
        "h": height,
        "tiles": ["".join(row) for row in grid],
        "paths": [[list(t) for t in p] for p in paths],
        "citadel": [cx, cy],
    }


# ---------------------------------------------------------------------------
# PvP maps
#
# One road network on the same lattice: a tree (plus a few loops) whose leaves are the
# players' citadels and the two gates where waves are generated. Citadels and gates are always
# leaves, so a route between two citadels never runs through a third. Every route a unit can
# take (gate to citadel, citadel to citadel) is precomputed as an entry in `paths`.
# ---------------------------------------------------------------------------
PVP_GATES = 2
PVP_MAX_PLAYERS = 6
PVP_SPEC = {
    # nodes: lattice nodes per (player + 1), which sets the field size. depth: how many tiles of
    # road, measured from its citadel, a player's territory covers. min_open: free ground tiles
    # each territory must hold.
    "small": {"nodes": 8, "depth": 18, "relics": (2, 3), "min_open": 30},
    "medium": {"nodes": 12, "depth": 24, "relics": (2, 4), "min_open": 44},
    "large": {"nodes": 17, "depth": 30, "relics": (3, 5), "min_open": 60},
}
REACH = 3.5  # a territory takes in ground this close to its road
MIN_CITADEL_GAP = 3.4  # lattice units (about 10 tiles) between any two citadels


def pvp_lattice(size, players):
    """(columns, rows) of the lattice for a PvP field."""
    area = PVP_SPEC[size]["nodes"] * (players + 1)
    cols = max(7, math.ceil(math.sqrt(area * 1.5)))
    return cols, max(5, math.ceil(area / cols))


def _gap(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _cheap_route(rng, spec, start, goals, blocked, wobble=2.5):
    """Cheapest route over the lattice from `start` to the first node in `goals`.

    Entering each node costs a random amount, so routes wind about instead of running
    straight. Never passes through `blocked`. Returns the node list or None.
    """
    cost = {}

    def enter(node):
        if node not in cost:
            cost[node] = 1.0 + rng.random() * wobble
        return cost[node]

    best, prev, heap, tick = {start: 0.0}, {}, [(0.0, 0, start)], 0
    while heap:
        d, _, node = heapq.heappop(heap)
        if d > best[node]:
            continue
        if node in goals and node != start:
            route = [node]
            while route[-1] != start:
                route.append(prev[route[-1]])
            return route[::-1]
        for nb in _neighbours(node, spec):
            if nb in blocked:
                continue
            nd = d + enter(nb)
            if nd < best.get(nb, 1e18):
                best[nb], prev[nb] = nd, node
                tick += 1
                heapq.heappush(heap, (nd, tick, nb))
    return None


def _hop_distances(adj, source):
    dist, queue = {source: 0}, [source]
    for node in queue:
        for nb in sorted(adj[node]):
            if nb not in dist:
                dist[nb] = dist[node] + 1
                queue.append(nb)
    return dist


def _try_network(rng, cols, rows, players):
    """Pick the terminals and grow the road tree. Returns (citadels, gates, adjacency) or None."""
    spec = {"cols": cols, "rows": rows}
    nodes = [(x, y) for x in range(cols) for y in range(rows)]
    citadels = [rng.choice(nodes)]
    while len(citadels) < players:
        options = [c for c in rng.sample(nodes, min(len(nodes), 60)) if c not in citadels]
        citadels.append(max(options, key=lambda c: min(_gap(c, o) for o in citadels) + rng.random() * 1.5))
    if min(_gap(a, b) for i, a in enumerate(citadels) for b in citadels[i + 1:]) < MIN_CITADEL_GAP:
        return None
    border = [n for n in nodes if _is_border(n, spec) and n not in citadels]
    gates = []
    for _ in range(PVP_GATES):
        pool = [b for b in border if b not in gates]
        gates.append(max(pool, key=lambda b: min(_gap(b, o) for o in citadels + gates) + rng.random() * 1.5))
    if min(_gap(g, c) for g in gates for c in citadels) < 2.0:
        return None
    terminals = set(citadels) | set(gates)
    order = citadels + gates

    # The trunk joins two far-apart terminals; every other terminal attaches to it.
    pairs = [rng.sample(order, 2) for _ in range(8)]
    a, b = max(pairs, key=lambda p: _gap(*p))
    trunk = _cheap_route(rng, spec, a, {b}, terminals - {a, b}, wobble=3.5)
    if trunk is None or len(trunk) < 5:
        return None
    adj = {}

    def link(route):
        for u, v in zip(route, route[1:]):
            adj.setdefault(u, set()).add(v)
            adj.setdefault(v, set()).add(u)

    link(trunk)
    rest = [t for t in order if t not in (a, b)]
    rng.shuffle(rest)
    for t in rest:
        joins = {n for n in adj if n not in terminals}
        route = _cheap_route(rng, spec, t, joins, terminals - {t})
        if route is None:
            return None
        link(route)

    # A couple of loops, so some routes have a choice. Terminals stay leaves.
    for _ in range(rng.choice([0, 1, 1, 2])):
        inner = sorted(n for n in adj if n not in terminals)
        start = rng.choice(inner)
        far = _hop_distances(adj, start)
        goals = {n for n in inner if far[n] >= 6}
        if not goals:
            continue
        blocked = terminals | (set(adj) - goals - {start})
        route = _cheap_route(rng, spec, start, goals, blocked)
        if route and len(route) >= 4:
            link(route)
    if any(len(adj[t]) != 1 for t in terminals):
        return None
    return citadels, gates, adj


def _route_nodes(adj, source, target):
    """Fewest-hops route between two nodes (the same hops always give the same tile length)."""
    prev, queue = {source: None}, [source]
    for node in queue:
        if node == target:
            break
        for nb in sorted(adj[node]):
            if nb not in prev:
                prev[nb] = node
                queue.append(nb)
    route = [target]
    while route[-1] != source:
        route.append(prev[route[-1]])
    return route[::-1]


def _walk_tiles(start_tile, nodes):
    """Tiles from `start_tile` through the centres of `nodes`, one tile at a time."""
    tiles = [start_tile]
    for node in nodes:
        tx, ty = _centre(node)
        x, y = tiles[-1]
        while (x, y) != (tx, ty):
            x += (tx > x) - (tx < x)
            y += (ty > y) - (ty < y)
            tiles.append((x, y))
    return tiles


def _generate_pvp(rng, seed, options, players):
    if not isinstance(players, int) or not 2 <= players <= PVP_MAX_PLAYERS:
        raise ValueError(f"PvP needs 2 to {PVP_MAX_PLAYERS} players.")
    size = options["size"]
    pspec = PVP_SPEC[size]
    cols, rows = pvp_lattice(size, players)
    lattice = {"cols": cols, "rows": rows}
    for _ in range(200):
        net = _try_network(rng, cols, rows, players)
        if net is None:
            continue
        result = _finish_pvp(rng, lattice, pspec, *net)
        if result:
            result.update(seed=seed, options=options, players=players, biome=rng.choice(BIOMES),
                          name=f"{rng.choice(_NAME_A)}{rng.choice(_NAME_B)} {rng.choice(_NAME_C)}")
            return result
    raise RuntimeError(f"could not generate a PvP map for seed {seed}")


def _finish_pvp(rng, lattice, pspec, citadels, gates, adj):
    width, height = lattice["cols"] * SPACING, lattice["rows"] * SPACING
    grid = [[GROUND] * width for _ in range(height)]
    roads, drawn = [], set()
    for u in sorted(adj):
        for v in sorted(adj[u]):
            if (v, u) in drawn:
                continue
            drawn.add((u, v))
            tiles = _walk_tiles(_centre(u), [v])
            roads.append([list(tiles[0]), list(tiles[-1])])
            for x, y in tiles:
                grid[y][x] = PATH
    for g in gates:
        stub = [_edge_tile(g, lattice), _centre(g)]
        roads.append([list(t) for t in stub])
        for x, y in _walk_tiles(stub[0], [g]):
            grid[y][x] = PATH
    on_path = {(x, y) for y in range(height) for x in range(width) if grid[y][x] == PATH}

    # Every route a unit can take. Gate routes first, then citadel to citadel.
    paths, gate_routes, troop_routes = [], [], []
    for g in gates:
        row = []
        for c in citadels:
            nodes = _route_nodes(adj, g, c)
            paths.append([list(t) for t in _walk_tiles(_edge_tile(g, lattice), nodes)])
            row.append(len(paths) - 1)
        gate_routes.append(row)
    for i, a in enumerate(citadels):
        row = []
        for j, b in enumerate(citadels):
            if i == j:
                row.append(None)
                continue
            nodes = _route_nodes(adj, a, b)
            paths.append([list(t) for t in _walk_tiles(_centre(a), nodes[1:])])
            row.append(len(paths) - 1)
        troop_routes.append(row)

    centres = [_centre(c) for c in citadels]
    for cx, cy in centres:  # the keep around each citadel
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if grid[cy + dy][cx + dx] == GROUND:
                    grid[cy + dy][cx + dx] = BLOCKED

    def free(x, y):
        return 0 <= x < width and 0 <= y < height and grid[y][x] == GROUND

    for _ in range(rng.randint(int(width * height * 0.03), int(width * height * 0.05))):  # ruins and rock
        x, y = rng.randrange(width), rng.randrange(height)
        for _ in range(rng.randint(1, 4)):
            if free(x, y):
                grid[y][x] = BLOCKED
            dx, dy = rng.choice(((1, 0), (-1, 0), (0, 1), (0, -1)))
            x, y = x + dx, y + dy

    # Territories: ground within REACH of the first `depth` tiles of road out of each citadel.
    # Where two overlap, the nearer citadel (by road) takes the tile. Only the owner can build there.
    claimed = _claims(grid, centres, pspec["depth"], on_path)
    zones = [[] for _ in centres]
    for (x, y), (i, road, d2) in claimed.items():
        if grid[y][x] == GROUND:
            zones[i].append((road, d2, x, y))
    if any(len(z) < pspec["min_open"] for z in zones):
        return None
    # Equal shares: the biggest territories lose their furthest ground until all are the same size.
    share = min(len(z) for z in zones)
    owner = {}
    for i, zone in enumerate(zones):
        zone.sort()
        zones[i] = [(x, y) for _, _, x, y in zone[:share]]
        for t in zones[i]:
            owner[t] = i
    relics = rng.randint(*pspec["relics"])
    for i, zone in enumerate(zones):  # every player gets the same number of relics, beside the road
        beside = [t for t in zone if any((t[0] + dx, t[1] + dy) in on_path for dx in (-1, 0, 1) for dy in (-1, 0, 1))]
        if len(beside) < relics:
            return None
        for x, y in rng.sample(beside, relics):
            grid[y][x] = RELIC
    claims = [["."] * width for _ in range(height)]
    for (x, y), i in owner.items():
        if grid[y][x] in (GROUND, RELIC):
            claims[y][x] = str(i)

    return {
        "w": width, "h": height, "tiles": ["".join(row) for row in grid],
        "paths": paths, "roads": roads,
        "routes": {"gate": gate_routes, "troop": troop_routes},
        "citadels": [list(c) for c in centres],
        "gates": [list(_edge_tile(g, lattice)) for g in gates],
        "claims": ["".join(row) for row in claims],
    }


def _claims(grid, centres, depth, on_path):
    """{tile: (player index, road distance, squared distance)} for ground within a territory."""
    height, width = len(grid), len(grid[0])
    reaches = []
    for c in centres:  # road distance out from each citadel, up to `depth`
        dist, queue = {c: 0}, [c]
        for x, y in queue:
            if dist[(x, y)] >= depth:
                continue
            for nb in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if nb in on_path and nb not in dist:
                    dist[nb] = dist[(x, y)] + 1
                    queue.append(nb)
        reaches.append(dist)
    best = {}  # tile -> (squared distance to road, road distance, player)
    span = math.ceil(REACH)
    for p in sorted(on_path):
        owners = [(d[p], i) for i, d in enumerate(reaches) if p in d]
        if not owners:
            continue
        road, i = min(owners)
        for y in range(max(0, p[1] - span), min(height, p[1] + span + 1)):
            for x in range(max(0, p[0] - span), min(width, p[0] + span + 1)):
                d2 = (x - p[0]) ** 2 + (y - p[1]) ** 2
                if grid[y][x] in (GROUND, BLOCKED) and d2 <= REACH * REACH:
                    key = (d2, road, i)
                    if (x, y) not in best or key < best[(x, y)]:
                        best[(x, y)] = key
    return {t: (k[2], k[1], k[0]) for t, k in best.items()}
