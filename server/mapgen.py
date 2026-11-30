"""Random battlefield generation.

Paths are self-avoiding walks on a coarse lattice (one node every 3 tiles).
That guarantees lanes never touch each other by accident and always leaves
at least two tiles between parallel stretches for building towers.
"""
import random
import secrets

SPACING = 3
COARSE_W, COARSE_H = 9, 6
WIDTH, HEIGHT = COARSE_W * SPACING, COARSE_H * SPACING

GROUND, PATH, BLOCKED, RELIC = ".", "#", "x", "*"

BIOMES = ["ash", "ice", "rust", "blight"]
_NAME_A = ["Kar", "Vel", "Mor", "Hask", "Ul", "Dre", "Sep", "Ost", "Gall", "Nyx", "Thar", "Cor"]
_NAME_B = ["oth", "ador", "anis", "gard", "ium", "esh", "arrow", "vane", "ek", "ulon"]
_NAME_C = ["Primus", "Secundus", "Tertius", "Quartus", "Extremis", "Minoris", "IX", "XII"]


def new_seed():
    return secrets.randbits(31)


def _neighbours(node):
    x, y = node
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nx, ny = x + dx, y + dy
        if 0 <= nx < COARSE_W and 0 <= ny < COARSE_H:
            yield (nx, ny)


def _walk(rng, start, used, done, budget=2000):
    """Randomised depth-first search for a self-avoiding walk ending where done() is true."""
    path = [start]
    seen = set(used) | {start}

    def options(node, prev):
        opts = [n for n in _neighbours(node) if n not in seen]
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


def _edge_tile(node):
    """The map-edge tile next to a border node."""
    x, y = _centre(node)
    if node[0] == 0:
        return (0, y)
    if node[0] == COARSE_W - 1:
        return (WIDTH - 1, y)
    if node[1] == 0:
        return (x, 0)
    return (x, HEIGHT - 1)


def _is_border(node):
    return node[0] in (0, COARSE_W - 1) or node[1] in (0, COARSE_H - 1)


def _expand(nodes):
    """Turn coarse nodes into a contiguous list of tiles, starting at the map edge."""
    tiles = [_edge_tile(nodes[0]), _centre(nodes[0])]
    for node in nodes[1:]:
        tx, ty = _centre(node)
        x, y = tiles[-1]
        while (x, y) != (tx, ty):
            x += (tx > x) - (tx < x)
            y += (ty > y) - (ty < y)
            tiles.append((x, y))
    return tiles


def _lanes(rng):
    for _ in range(200):
        target = rng.randint(15, 25)
        main = _walk(rng, (0, rng.randrange(COARSE_H)), (),
                     lambda p: (len(p) >= target and p[-1][0] >= 5
                                and len({y for _, y in p}) >= 5))
        if main is None:
            continue
        lanes = [main]
        if rng.random() < 0.5:
            branch = _branch(rng, main)
            if branch:
                lanes.append(branch)
        return lanes
    raise RuntimeError("could not generate a path")


def _branch(rng, main):
    """A second lane from another edge that merges into the main one."""
    merge_points = list(range(int(len(main) * 0.25), int(len(main) * 0.65)))
    rng.shuffle(merge_points)
    for m in merge_points:
        # Walk backwards from the merge node out to a border.
        walk = _walk(rng, main[m], set(main), lambda p: len(p) >= 5 and _is_border(p[-1]), budget=600)
        if walk:
            return walk[::-1] + main[m + 1:]
    return None


def generate(seed=None):
    seed = new_seed() if seed is None else seed
    rng = random.Random(seed)
    for _ in range(50):
        result = _try_generate(rng)
        if result:
            result["seed"] = seed
            result["biome"] = rng.choice(BIOMES)
            result["name"] = f"{rng.choice(_NAME_A)}{rng.choice(_NAME_B)} {rng.choice(_NAME_C)}"
            return result
    raise RuntimeError(f"could not generate a map for seed {seed}")


def _try_generate(rng):
    paths = [_expand(lane) for lane in _lanes(rng)]
    flip_x, flip_y = rng.random() < 0.5, rng.random() < 0.5

    def flip(t):
        return (WIDTH - 1 - t[0] if flip_x else t[0], HEIGHT - 1 - t[1] if flip_y else t[1])

    paths = [[flip(t) for t in p] for p in paths]
    grid = [[GROUND] * WIDTH for _ in range(HEIGHT)]
    on_path = {t for p in paths for t in p}
    for x, y in on_path:
        grid[y][x] = PATH

    cx, cy = paths[0][-1]
    keep = {(cx + dx, cy + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)}

    def free(x, y):
        return 0 <= x < WIDTH and 0 <= y < HEIGHT and grid[y][x] == GROUND

    for x, y in keep:
        if free(x, y):
            grid[y][x] = BLOCKED

    # Ruins and rock outcrops.
    for _ in range(rng.randint(14, 24)):
        x, y = rng.randrange(WIDTH), rng.randrange(HEIGHT)
        for _ in range(rng.randint(1, 4)):
            if free(x, y):
                grid[y][x] = BLOCKED
            dx, dy = rng.choice(((1, 0), (-1, 0), (0, 1), (0, -1)))
            x, y = x + dx, y + dy

    near = [(x, y) for y in range(HEIGHT) for x in range(WIDTH)
            if grid[y][x] == GROUND and any((x + dx, y + dy) in on_path
                                            for dx in (-1, 0, 1) for dy in (-1, 0, 1))]
    if len(near) < 60:
        return None
    for x, y in rng.sample(near, rng.randint(4, 7)):
        grid[y][x] = RELIC

    return {
        "w": WIDTH,
        "h": HEIGHT,
        "tiles": ["".join(row) for row in grid],
        "paths": [[list(t) for t in p] for p in paths],
        "citadel": [cx, cy],
    }
