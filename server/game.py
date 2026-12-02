"""Authoritative game simulation. No networking and no wall clock in here."""
import math

from . import content as C
from . import mapgen


class Rejected(Exception):
    """A player action that is not allowed; the message is shown to that player."""


class Player:
    def __init__(self, name):
        self.name = name
        self.req = float(C.START_REQUISITION)
        self.online = True
        self.strike_cd = 0.0
        self.kills = 0


class Tower:
    def __init__(self, tid, kind, x, y, owner, relic):
        self.id, self.kind, self.x, self.y, self.owner = tid, kind, x, y, owner
        self.relic = relic
        self.level = 1
        self.invested = C.TOWERS[kind]["levels"][0]["cost"]
        self.cooldown = 0.0
        self.mode = "first"
        self.angle = 0.0

    @property
    def stats(self):
        return C.TOWERS[self.kind]["levels"][self.level - 1]

    @property
    def range(self):
        return self.stats.get("range", 0.0) * (C.RELIC_RANGE_BONUS if self.relic else 1.0)


class Enemy:
    def __init__(self, eid, kind, lane, hp, bounty):
        self.id, self.kind, self.lane = eid, kind, lane
        self.spec = C.ENEMIES[kind]
        self.hp = self.max_hp = hp
        self.bounty = bounty
        self.d = 0.0  # distance travelled along the lane, in tiles
        self.x = self.y = 0.0
        self.remaining = 0.0
        self.slow = 0.0
        self.burn_time = 0.0
        self.burn_dps = 0.0
        self.burn_owner = None
        self.dead = False


class Game:
    def __init__(self, names, seed=None, difficulty="veteran", map_options=None, mode="campaign"):
        if mode not in C.MODES:
            raise ValueError(f"Unknown mode: {mode}.")
        self.mode = mode
        self.difficulty = difficulty
        self.map = mapgen.generate(seed, map_options)
        self.players = {n: Player(n) for n in names}
        self.towers = {}
        self.enemies = []
        self.events = []
        self.pending = []  # delayed impacts: [time_left, kind, x, y, radius, damage, owner]
        self.spawns = []  # [time, kind, lane, hp, bounty]
        self.lives = C.START_LIVES
        self.wave = 0
        self.phase = "build"
        self.countdown = C.FIRST_BUILD_TIME
        self.time = 0.0
        self.wave_time = 0.0
        self._next_id = 1

    # ---- helpers ----------------------------------------------------------
    def _new_id(self):
        self._next_id += 1
        return self._next_id

    @property
    def over(self):
        return self.phase in ("won", "lost")

    def _player(self, name):
        p = self.players.get(name)
        if p is None:
            raise Rejected("You are not part of this battle.")
        if self.over:
            raise Rejected("The battle is over.")
        return p

    def _tower(self, tid):
        t = self.towers.get(tid)
        if t is None:
            raise Rejected("That emplacement no longer exists.")
        return t

    def _may_command(self, player, tower):
        owner = self.players.get(tower.owner)
        if tower.owner != player.name and owner and owner.online:
            raise Rejected(f"That emplacement belongs to {tower.owner}.")

    @staticmethod
    def _pay(player, cost):
        if player.req < cost:
            raise Rejected("Not enough requisition.")
        player.req -= cost

    def online_count(self):
        return max(1, sum(p.online for p in self.players.values()))

    def add_player(self, name):
        """Join or rejoin. A returning name gets its requisition and towers back."""
        if name in self.players:
            self.players[name].online = True
            return
        if len(self.players) >= C.MAX_PLAYERS:
            raise Rejected("All seats in this battle are taken.")
        p = Player(name)
        p.req += 25 * min(self.wave, C.MAX_WAVES)  # latecomers get a little help
        self.players[name] = p

    # ---- player actions ---------------------------------------------------
    def build(self, name, kind, x, y):
        p = self._player(name)
        if kind not in C.TOWERS:
            raise Rejected("Unknown emplacement.")
        if not (0 <= x < self.map["w"] and 0 <= y < self.map["h"]):
            raise Rejected("Outside the battlefield.")
        tile = self.map["tiles"][y][x]
        if tile not in (mapgen.GROUND, mapgen.RELIC):
            raise Rejected("You cannot build there.")
        if any(t.x == x and t.y == y for t in self.towers.values()):
            raise Rejected("That ground is already occupied.")
        self._pay(p, C.TOWERS[kind]["levels"][0]["cost"])
        t = Tower(self._new_id(), kind, x, y, name, tile == mapgen.RELIC)
        self.towers[t.id] = t
        return t

    def upgrade(self, name, tid):
        p, t = self._player(name), self._tower(tid)
        self._may_command(p, t)
        levels = C.TOWERS[t.kind]["levels"]
        if t.level >= len(levels):
            raise Rejected("Already at maximum rank.")
        cost = levels[t.level]["cost"]
        self._pay(p, cost)
        t.level += 1
        t.invested += cost

    def sell(self, name, tid):
        p, t = self._player(name), self._tower(tid)
        if t.owner != name:
            raise Rejected("Only the owner can dismantle that.")
        p.req += int(t.invested * C.SELL_REFUND)
        del self.towers[tid]

    def set_mode(self, name, tid, mode):
        p, t = self._player(name), self._tower(tid)
        self._may_command(p, t)
        if mode not in ("first", "last", "strong"):
            raise Rejected("Unknown targeting order.")
        t.mode = mode

    def gift(self, name, to, amount):
        p = self._player(name)
        other = self.players.get(to)
        if other is None or other is p or not other.online:
            raise Rejected("No such ally.")
        if amount <= 0:
            raise Rejected("Nothing to send.")
        self._pay(p, amount)
        other.req += amount

    def strike(self, name, x, y):
        p = self._player(name)
        if p.strike_cd > 0:
            raise Rejected("The orbital battery is still recharging.")
        if not (0 <= x <= self.map["w"] and 0 <= y <= self.map["h"]):
            raise Rejected("Outside the battlefield.")
        p.strike_cd = C.STRIKE_COOLDOWN
        damage = C.STRIKE_BASE_DAMAGE + C.STRIKE_DAMAGE_PER_WAVE * self.wave
        self.pending.append([C.STRIKE_DELAY, "strike", x, y, C.STRIKE_RADIUS, damage, name])
        self.events.append(["mark", round(x, 2), round(y, 2), C.STRIKE_RADIUS, C.STRIKE_DELAY])

    def call_wave(self, name):
        self._player(name)
        if self.phase != "build":
            raise Rejected("The enemy is already attacking.")
        bonus = int(self.countdown)
        for p in self.players.values():
            if p.online:
                p.req += bonus
        self._start_wave()

    # ---- simulation -------------------------------------------------------
    def _start_wave(self):
        self.wave += 1
        self.phase = "wave"
        self.wave_time = 0.0
        count_mult, hp_mult = C.player_scaling(self.online_count())
        hp_mult *= C.wave_hp_multiplier(self.wave) * C.DIFFICULTIES[self.difficulty]
        lanes = len(self.map["paths"])
        t, n = 0.5, 0
        for kind, count, gap in C.wave_spec(self.wave):
            spec = C.ENEMIES[kind]
            if spec.get("boss"):
                # Bosses get tougher rather than more numerous.
                number, hp, bounty = count, spec["hp"] * hp_mult * count_mult ** 0.7, spec["bounty"]
            else:
                number = round(count * count_mult)
                hp, bounty = spec["hp"] * hp_mult, spec["bounty"] / count_mult
            for _ in range(number):
                self.spawns.append([t, kind, n % lanes, hp, bounty])
                t += gap / (1.0 if spec.get("boss") else count_mult)
                n += 1
            t += 1.5

    def _place(self, e):
        path = self.map["paths"][e.lane]
        last = len(path) - 1
        i = min(int(e.d), last - 1)
        f = min(e.d - i, 1.0)
        (ax, ay), (bx, by) = path[i], path[i + 1]
        e.x = ax + (bx - ax) * f + 0.5
        e.y = ay + (by - ay) * f + 0.5
        e.remaining = last - e.d

    def _damage(self, e, amount, owner, pierce=False):
        if e.dead:
            return
        if not pierce:
            amount = max(amount * 0.15, amount - e.spec["armor"])
        e.hp -= amount
        if e.hp > 0:
            return
        e.dead = True
        for p in self.players.values():
            if p.online:
                p.req += e.bounty
        if owner in self.players:
            self.players[owner].kills += 1
        self.events.append(["die", round(e.x, 2), round(e.y, 2), e.kind])

    def _area(self, x, y, radius):
        r2 = radius * radius
        return [e for e in self.enemies if not e.dead and (e.x - x) ** 2 + (e.y - y) ** 2 <= r2]

    def tick(self, dt):
        if self.over:
            return
        self.time += dt
        for p in self.players.values():
            p.strike_cd = max(0.0, p.strike_cd - dt)
        self._collect_income(dt)

        if self.phase == "build":
            self.countdown -= dt
            if self.countdown <= 0:
                self._start_wave()
        else:
            self.wave_time += dt
            while self.spawns and self.spawns[0][0] <= self.wave_time:
                _, kind, lane, hp, bounty = self.spawns.pop(0)
                e = Enemy(self._new_id(), kind, lane, hp, bounty)
                self._place(e)
                self.enemies.append(e)

        self._update_slows()
        self._move_enemies(dt)
        if self.lives <= 0:
            self.lives = 0
            self.phase = "lost"
            return
        self._fire_towers(dt)
        self._resolve_pending(dt)
        self.enemies = [e for e in self.enemies if not e.dead]

        if self.phase == "wave" and not self.spawns and not self.enemies:
            if self.wave >= C.MAX_WAVES and self.mode == "campaign":
                self.phase = "won"
                return
            for p in self.players.values():
                if p.online:
                    p.req += C.wave_clear_bonus(self.wave)
            self.phase = "build"
            self.countdown = C.BUILD_TIME
            self.pending = [s for s in self.pending if s[1] == "strike"]

    def _collect_income(self, dt):
        """Passive income towers pay their owner, but only while the owner is online."""
        for t in self.towers.values():
            income = t.stats.get("income")
            owner = self.players.get(t.owner)
            if income and owner and owner.online:
                owner.req += income * dt

    def _update_slows(self):
        for e in self.enemies:
            e.slow = 0.0
        for t in self.towers.values():
            if t.kind == "obelisk":
                for e in self._area(t.x + 0.5, t.y + 0.5, t.range):
                    slow = t.stats["slow"] * (0.4 if e.spec.get("boss") else 1.0)
                    e.slow = max(e.slow, slow)  # obelisks do not stack

    def _move_enemies(self, dt):
        for e in self.enemies:
            if e.burn_time > 0:
                e.burn_time -= dt
                self._damage(e, e.burn_dps * dt, e.burn_owner, pierce=True)
            if e.dead:
                continue
            e.d += e.spec["speed"] * (1.0 - e.slow) * dt
            self._place(e)
            if e.remaining <= 0:
                e.dead = True
                self.lives -= e.spec["leak"]
                self.events.append(["leak", e.spec["leak"]])
        for healer in self.enemies:
            if healer.dead or "heal" not in healer.spec:
                continue
            amount = healer.spec["heal"] * C.wave_hp_multiplier(self.wave) * dt
            for e in self._area(healer.x, healer.y, healer.spec["heal_radius"]):
                if e is not healer:
                    e.hp = min(e.max_hp, e.hp + amount)

    def _pick_target(self, t):
        x, y = t.x + 0.5, t.y + 0.5
        candidates = self._area(x, y, t.range)
        min_range = t.stats.get("min_range", 0)
        if min_range:
            candidates = [e for e in candidates if (e.x - x) ** 2 + (e.y - y) ** 2 >= min_range ** 2]
        if not candidates:
            return None
        if t.mode == "last":
            return max(candidates, key=lambda e: e.remaining)
        if t.mode == "strong":
            return max(candidates, key=lambda e: (e.hp, -e.remaining))
        return min(candidates, key=lambda e: e.remaining)

    def _fire_towers(self, dt):
        for t in self.towers.values():
            if "rate" not in t.stats:  # obelisks and tithe shrines never fire
                continue
            t.cooldown = max(0.0, t.cooldown - dt)
            if t.cooldown > 0:
                continue
            target = self._pick_target(t)
            if target is None:
                continue
            s = t.stats
            x, y = t.x + 0.5, t.y + 0.5
            t.angle = math.atan2(target.y - y, target.x - x)
            t.cooldown += 1.0 / s["rate"]
            tx, ty = round(target.x, 2), round(target.y, 2)
            if t.kind == "sentry":
                self.events.append(["shot", t.id, tx, ty])
                self._damage(target, s["damage"], t.owner)
            elif t.kind == "lance":
                self.events.append(["beam", t.id, tx, ty])
                self._damage(target, s["damage"], t.owner, pierce=True)
            elif t.kind == "pyre":
                self.events.append(["flame", t.id, tx, ty])
                for e in self._area(target.x, target.y, s["splash"]):
                    e.burn_time, e.burn_owner = 2.0, t.owner
                    e.burn_dps = max(e.burn_dps, s["damage"] * 0.5)
                    self._damage(e, s["damage"], t.owner, pierce=True)
            elif t.kind == "storm":
                self._chain(t, target)
            elif t.kind == "mortar":
                self._lob(t, target)

    def _chain(self, t, target):
        hit, damage = [target], t.stats["damage"]
        points = [[round(target.x, 2), round(target.y, 2)]]
        self._damage(target, damage, t.owner)
        while len(hit) < t.stats["chain"]:
            last = hit[-1]
            near = [e for e in self._area(last.x, last.y, 1.8) if e not in hit]
            if not near:
                break
            nxt = min(near, key=lambda e: (e.x - last.x) ** 2 + (e.y - last.y) ** 2)
            damage *= 0.75
            self._damage(nxt, damage, t.owner)
            hit.append(nxt)
            points.append([round(nxt.x, 2), round(nxt.y, 2)])
        self.events.append(["chain", t.id, points])

    def _lob(self, t, target):
        flight = 0.8
        # Lead the target: aim where it will be when the shell lands.
        ahead = Enemy(0, target.kind, target.lane, 1, 0)
        last = len(self.map["paths"][target.lane]) - 1
        ahead.d = min(last, target.d + target.spec["speed"] * (1.0 - target.slow) * flight)
        self._place(ahead)
        self.pending.append([flight, "shell", ahead.x, ahead.y, t.stats["splash"], t.stats["damage"], t.owner])
        self.events.append(["lob", t.id, round(ahead.x, 2), round(ahead.y, 2), flight])

    def _resolve_pending(self, dt):
        still = []
        for item in self.pending:
            item[0] -= dt
            if item[0] > 0:
                still.append(item)
                continue
            _, kind, x, y, radius, damage, owner = item
            for e in self._area(x, y, radius):
                self._damage(e, damage, owner, pierce=(kind == "strike"))
            self.events.append(["boom", round(x, 2), round(y, 2), radius, kind])
        self.pending = still

    # ---- serialisation ----------------------------------------------------
    def drain_events(self):
        events, self.events = self.events, []
        return events

    def snapshot(self):
        return {
            "t": "state",
            "time": round(self.time, 2),
            "phase": self.phase,
            "mode": self.mode,
            "difficulty": self.difficulty,
            "wave": self.wave,
            "countdown": round(max(0.0, self.countdown), 1),
            "lives": self.lives,
            "incoming": len(self.spawns),
            "enemies": [[e.id, e.kind, e.lane, round(e.d, 3), round(max(0.0, e.hp / e.max_hp), 3),
                         (1 if e.slow else 0) | (2 if e.burn_time > 0 else 0)]
                        for e in self.enemies],
            "towers": [[t.id, t.kind, t.x, t.y, t.level, t.owner, t.mode, round(t.angle, 2), t.invested]
                       for t in self.towers.values()],
            "players": [{"name": p.name, "req": int(p.req), "online": p.online,
                         "cd": round(p.strike_cd, 1), "kills": p.kills}
                        for p in self.players.values()],
        }
