"""Random battlefield generation.

Paths are self-avoiding walks on a coarse lattice (one node every 3 tiles).
That guarantees lanes never touch each other by accident and always leaves
at least two tiles between parallel stretches for building towers.
"""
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


def generate(seed=None, options=None):
    """Build a map. The same seed and options always give the same map."""
    seed = new_seed() if seed is None else seed
    options = clean_options(options)
    spec = SIZES[options["size"]]
    rng = random.Random(seed)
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
