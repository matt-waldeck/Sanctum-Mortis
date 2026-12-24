"""Authoritative game simulation. No networking and no wall clock in here."""
import math
import random

from . import content as C
from . import mapgen


class Rejected(Exception):
    """A player action that is not allowed; the message is shown to that player."""


class Player:
    def __init__(self, name, index=0, colour=None):
        self.name = name
        self.index = index  # seat number; PvP citadels and routes follow it
        self.colour = index % len(C.PALETTE) if colour is None else colour  # index into C.PALETTE
        self.req = float(C.START_REQUISITION)
        self.online = True
        self.strike_cd = 0.0
        self.kills = 0
        # PvP only
        self.lives = C.PVP_CITADEL_HEALTH  # this player's citadel health
        self.alive = True
        self.sent = 0       # troops sent
        self.landed = 0     # troops that reached a citadel
        self.dealt = 0      # citadel health taken by those troops
        self.ranks = {kind: [0, 0] for kind in C.TROOPS}  # troop upgrades: [speed, power]


class Tower:
    def __init__(self, tid, kind, x, y, owner, relic):
        self.id, self.kind, self.x, self.y, self.owner = tid, kind, x, y, owner
        self.relic = relic
        self.speed = 0  # upgrade ranks, 0 to C.MAX_RANK on each track
        self.power = 0
        self.reach = 0  # the "range" track
        self.invested = C.TOWERS[kind]["cost"]  # what was actually paid; the refund when dismantled follows it
        self.listed = C.TOWERS[kind]["cost"]    # the same at list prices, which repairs follow (curses can change prices)
        self.broken = False  # worn out: does nothing until repaired
        self.cooldown = 0.0
        self.mode = "first"
        self.angle = 0.0
        self.refresh()

    def refresh(self):
        """Recompute stats after an upgrade."""
        self.stats = C.tower_stats(self.kind, self.speed, self.power, self.reach)

    @property
    def range(self):
        return self.stats.get("range", 0.0) * (C.RELIC_RANGE_BONUS if self.relic else 1.0)


class Enemy:
    """Anything walking a lane: wave enemies, and in PvP the troops players send."""

    def __init__(self, eid, kind, lane, spec, hp, bounty, owner=None, target=None, damage=0, arrive=0):
        self.id, self.kind, self.lane = eid, kind, lane
        self.spec = spec          # stats: speed, armor, leak, heal...
        self.speed = spec["speed"]
        self.hp = self.max_hp = hp
        # Healing per second grows with the healer's own health scaling (wave, difficulty, players, PvP).
        self.heal = spec["heal"] * hp / spec["hp"] if "heal" in spec else 0.0
        self.bounty = bounty
        self.owner = owner        # name of the player who sent it; None for wave enemies
        self.owner_index = -1
        self.target = target      # PvP: the Player whose citadel it is walking to
        self.damage = damage      # PvP: citadel health taken on arrival
        self.arrive = arrive      # PvP: requisition for the sender on arrival
        self.d = 0.0  # distance travelled along the lane, in tiles
        self.x = self.y = 0.0
        self.remaining = 0.0
        self.slow = 0.0
        self.burn_time = 0.0
        self.burn_dps = 0.0
        self.burn_owner = None
        self.dead = False


def _auto_citadel(map_seed, seat):
    """A random citadel seed for a seat, from the newest generator, made from the map seed so a replayed map brings it back."""
    newest = (C.CITADEL_VERSIONS - 1) * C.CITADEL_SPAN
    return newest + random.Random(f"citadel:{map_seed}:{seat}").randrange(C.CITADEL_SPAN)


def citadel_designs(map_seed, names, pvp, choices):
    """What each citadel on the map looks like: "classic" (the original) or the seed of a generated one, in citadel order.

    `choices` maps a player's name to what they picked: None for automatic, "classic", or a seed. In PvP every seat has a citadel and
    automatic means a random one, made from the map seed so a replayed map brings the same citadels back. Otherwise there is one shared
    citadel and it takes the host's pick (the first name), automatic meaning the original. Drawing a seed is the client's job.
    """
    for choice in choices.values():
        if not (choice is None or choice == "classic" or (isinstance(choice, int) and not isinstance(choice, bool) and 0 <= choice <= C.MAX_CITADEL_SEED)):
            raise ValueError("Bad citadel.")
    if not pvp:
        pick = choices.get(names[0])
        return ["classic" if pick is None else pick]
    return [_auto_citadel(map_seed, i) if choices.get(n) is None else choices[n] for i, n in enumerate(names)]


class Game:
    def __init__(self, names, seed=None, difficulty="veteran", map_options=None, mode="campaign", curses=(), colours=None, citadels=None):
        if mode not in C.MODES:
            raise ValueError(f"Unknown mode: {mode}.")
        if any(c not in C.CURSES for c in curses):
            raise ValueError("Unknown curse.")
        self.curses = frozenset(curses)
        self.cost_mult = C.CURSE_COST if "ruinous_toll" in self.curses else 1
        self.payout = C.CURSE_PAYOUT if "tarnished_spoils" in self.curses else 1.0
        self.mode = mode
        self.pvp = mode == "pvp"
        if self.pvp and not C.PVP_MIN_PLAYERS <= len(names) <= C.MAX_PLAYERS:
            raise ValueError(f"PvP needs {C.PVP_MIN_PLAYERS} to {C.MAX_PLAYERS} players.")
        self.difficulty = difficulty
        self.map = mapgen.generate(seed, map_options, players=len(names) if self.pvp else None)
        self.rng = random.Random(self.map["seed"])  # breakdowns; same map seed, same luck
        self.map["designs"] = citadel_designs(self.map["seed"], names, self.pvp, citadels or {})
        colours = colours or {}  # name -> palette index; a seat without one gets the colour of its number
        if any(c not in range(len(C.PALETTE)) for c in colours.values()) or len(set(colours.values())) < len(colours):
            raise ValueError("Bad colours.")
        self.players = {n: Player(n, i, colours.get(n)) for i, n in enumerate(names)}
        self.seats = list(self.players.values())  # by seat number
        self.towers = {}
        self.enemies = []
        self.events = []
        self.pending = []  # delayed impacts: [time_left, kind, x, y, radius, damage, owner]
        self.spawns = []  # [time, kind, lane, hp, bounty, target seat], earliest first
        self.lives = 0 if self.pvp else C.START_LIVES  # shared in co-op; PvP citadels have their own
        self.winner = None
        self.wave = 0
        self.phase = "build"
        self.countdown = C.FIRST_BUILD_TIME
        self.time = 0.0
        self.wave_time = 0.0
        self.wave_players = None  # co-op: who was online when the wave began (None: every online player)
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

    def _active(self, name):
        """A player who may act: in PvP, one whose citadel still stands."""
        p = self._player(name)
        if self.pvp and not p.alive:
            raise Rejected("Your citadel has fallen.")
        return p

    def _tower(self, tid):
        t = self.towers.get(tid)
        if t is None:
            raise Rejected("That emplacement no longer exists.")
        return t

    def _may_command(self, player, tower):
        owner = self.players.get(tower.owner)
        # In co-op anyone may command an absent player's emplacements; against rivals, never.
        if tower.owner != player.name and (self.pvp or (owner and owner.online)):
            raise Rejected(f"That emplacement belongs to {tower.owner}.")

    @staticmethod
    def _pay(player, cost):
        if player.req < cost:
            raise Rejected("Not enough requisition.")
        player.req -= cost

    def online_count(self):
        return max(1, sum(p.online for p in self.players.values()))

    def add_player(self, name, colour=None):
        """Join or rejoin. A returning name gets its requisition, towers and colour back."""
        if name in self.players:
            self.players[name].online = True
            return
        if self.pvp:
            raise Rejected("A PvP battle is already under way and has no free seat.")
        if len(self.players) >= C.MAX_PLAYERS:
            raise Rejected("All seats in this battle are taken.")
        taken = {q.colour for q in self.players.values()}
        if colour is None or colour in taken:
            colour = next(c for c in range(len(C.PALETTE)) if c not in taken)
        p = Player(name, len(self.players), colour)
        p.req += 25 * min(self.wave, C.MAX_WAVES)  # latecomers get a little help
        self.players[name] = p
        self.seats.append(p)

    # ---- player actions ---------------------------------------------------
    def build(self, name, kind, x, y):
        p = self._active(name)
        if kind not in C.TOWERS:
            raise Rejected("Unknown emplacement.")
        if not (0 <= x < self.map["w"] and 0 <= y < self.map["h"]):
            raise Rejected("Outside the battlefield.")
        tile = self.map["tiles"][y][x]
        if tile not in (mapgen.GROUND, mapgen.RELIC):
            raise Rejected("You cannot build there.")
        if self.pvp and self.map["claims"][y][x] != str(p.index):
            raise Rejected("That ground is not yours to build on.")
        if any(t.x == x and t.y == y for t in self.towers.values()):
            raise Rejected("That ground is already occupied.")
        self._pay(p, C.TOWERS[kind]["cost"])
        t = Tower(self._new_id(), kind, x, y, name, tile == mapgen.RELIC)
        self.towers[t.id] = t
        return t

    def upgrade(self, name, tid, track="power"):
        """Raise one of a tower's tracks: "speed" (fire rate), "power" (damage) or "range"."""
        p, t = self._active(name), self._tower(tid)
        self._may_command(p, t)
        if t.broken:
            raise Rejected("Repair it first.")
        if track not in ("speed", "power", "range"):
            raise Rejected("Unknown improvement.")
        if track not in C.TOWERS[t.kind]["tracks"]:
            raise Rejected("This emplacement cannot be improved that way.")
        attr = "reach" if track == "range" else track
        listed = C.upgrade_cost(C.TOWERS[t.kind], track, getattr(t, attr))
        if listed is None:
            raise Rejected("Already at maximum rank.")
        cost = round(listed * self.cost_mult)
        self._pay(p, cost)
        setattr(t, attr, getattr(t, attr) + 1)
        t.invested += cost
        t.listed += listed
        t.refresh()

    def repair(self, name, tid):
        """Pay to bring a broken tower back into action."""
        p, t = self._active(name), self._tower(tid)
        self._may_command(p, t)
        if "unmending" in self.curses:
            raise Rejected("The Unmending curse forbids repairs. Dismantle it and build again.")
        if not t.broken:
            raise Rejected("That emplacement is not broken.")
        self._pay(p, self.repair_price(t))
        t.broken = False
        self.events.append(["fixed", t.id])

    def repair_price(self, tower):
        return round(C.repair_cost(tower.kind, tower.listed) * self.cost_mult)

    def sell(self, name, tid):
        p, t = self._player(name), self._tower(tid)
        if t.owner != name:
            raise Rejected("Only the owner can dismantle that.")
        p.req += int(t.invested * C.SELL_REFUND)
        del self.towers[tid]

    def set_mode(self, name, tid, mode):
        p, t = self._active(name), self._tower(tid)
        self._may_command(p, t)
        if mode not in ("first", "last", "strong"):
            raise Rejected("Unknown targeting order.")
        t.mode = mode

    def gift(self, name, to, amount):
        p = self._player(name)
        if self.pvp:
            raise Rejected("There is no charity between rivals.")
        other = self.players.get(to)
        if other is None or other is p or not other.online:
            raise Rejected("No such ally.")
        if amount <= 0:
            raise Rejected("Nothing to send.")
        self._pay(p, amount)
        other.req += amount

    def strike(self, name, x, y):
        p = self._active(name)
        if p.strike_cd > 0:
            raise Rejected("The orbital battery is still recharging.")
        if not (0 <= x <= self.map["w"] and 0 <= y <= self.map["h"]):
            raise Rejected("Outside the battlefield.")
        p.strike_cd = C.STRIKE_COOLDOWN
        damage = C.STRIKE_BASE_DAMAGE + C.STRIKE_DAMAGE_PER_WAVE * self.wave
        self.pending.append([C.STRIKE_DELAY, "strike", x, y, C.STRIKE_RADIUS, damage, name])
        self.events.append(["mark", round(x, 2), round(y, 2), C.STRIKE_RADIUS, C.STRIKE_DELAY])

    def call_wave(self, name):
        self._active(name)
        if self.phase != "build":
            raise Rejected("The enemy is already attacking.")
        bonus = int(self.countdown)
        for p in self.players.values():
            if p.online and (p.alive or not self.pvp):
                p.req += bonus
        self._start_wave()

    def send_troop(self, name, kind, to):
        """PvP: pay for one troop and send it down the road to a rival's citadel."""
        p = self._active(name)
        if not self.pvp:
            raise Rejected("Troops can only be sent in a PvP battle.")
        if kind not in C.TROOPS:
            raise Rejected("Unknown troop.")
        target = self.players.get(to)
        if target is None or target is p:
            raise Rejected("Choose a rival's citadel.")
        if not target.alive:
            raise Rejected("That citadel has already fallen.")
        stats = C.troop_stats(kind, *p.ranks[kind])
        self._pay(p, stats["cost"])
        e = Enemy(self._new_id(), kind, self.map["routes"]["troop"][p.index][target.index], stats, stats["hp"],
                  stats["bounty"], owner=name, target=target, damage=stats["damage"], arrive=stats["arrive"])
        e.owner_index = p.index
        self._place(e)
        self.enemies.append(e)
        p.sent += 1
        return e

    def upgrade_troop(self, name, kind, track):
        """PvP: raise a troop type's "speed" (march speed) or "power" (health) for troops sent from now on."""
        p = self._active(name)
        if not self.pvp:
            raise Rejected("Troops can only be improved in a PvP battle.")
        if kind not in C.TROOPS:
            raise Rejected("Unknown troop.")
        if track not in ("speed", "power"):
            raise Rejected("Unknown improvement.")
        slot = 0 if track == "speed" else 1
        cost = C.upgrade_cost(C.TROOPS[kind], track, p.ranks[kind][slot])
        if cost is None:
            raise Rejected("Already at maximum rank.")
        self._pay(p, round(cost * self.cost_mult))
        p.ranks[kind][slot] += 1

    # ---- simulation -------------------------------------------------------
    def _start_wave(self):
        self.wave += 1
        self.phase = "wave"
        self.wave_time = 0.0
        self._wear()
        if self.pvp:
            return self._start_pvp_wave()
        count_mult, hp_mult = C.player_scaling(self.online_count())
        income = C.income_multiplier(self.online_count())
        # The wave is sized for the players here now, so only they earn its bounties. Someone who joins
        # (or slips back in) after it began would be paid at rates meant for a smaller crowd.
        self.wave_players = {p.name for p in self.players.values() if p.online}
        hp_mult *= C.wave_hp_multiplier(self.wave) * C.DIFFICULTIES[self.difficulty] * self._curse_health()
        lanes = len(self.map["paths"])
        t, n = 0.5, 0
        for kind, count, gap in self._wave_spec():
            spec = C.ENEMIES[kind]
            if spec.get("boss"):
                # Bosses get tougher rather than more numerous.
                number, hp, bounty = count, spec["hp"] * hp_mult * count_mult ** 0.7, spec["bounty"] * income
            else:
                number = round(count * count_mult)
                hp, bounty = spec["hp"] * hp_mult, spec["bounty"] * income / count_mult
            for _ in range(number):
                self.spawns.append([t, kind, n % lanes, hp, bounty, None])
                t += gap / (1.0 if spec.get("boss") else count_mult)
                n += 1
            t += 1.5

    def _wave_spec(self):
        """This wave's enemies. Under Abomination's March a wave without a boss gets one."""
        spec = list(C.wave_spec(self.wave))
        if "abomination_march" in self.curses and not any(C.ENEMIES[kind].get("boss") for kind, _, _ in spec):
            spec.append(("boss", 1, 1.0))
        return spec

    def _curse_health(self):
        return C.CURSE_HEALTH if "thick_blood" in self.curses else 1.0

    def _wear(self):
        """Each tower has a small chance to break down as a wave begins."""
        chance = C.CURSE_BREAKDOWN_CHANCE if "rotting_iron" in self.curses else C.BREAKDOWN_CHANCE
        for t in self.towers.values():
            if not t.broken and self.rng.random() < chance:
                t.broken = True
                self.events.append(["broke", t.id, t.x, t.y, t.owner])

    def _start_pvp_wave(self):
        """Every living citadel gets its own wave, alternating between the two gates."""
        hp_mult = (C.pvp_wave_hp_multiplier(self.wave) * C.PVP_WAVE_HP * C.DIFFICULTIES[self.difficulty]
                   * self._curse_health())
        gates = self.map["routes"]["gate"]
        for p in self.seats:
            if not p.alive:
                continue
            t, n = 0.5, 0
            for kind, count, gap in self._wave_spec():
                spec = C.ENEMIES[kind]
                number = count if spec.get("boss") else max(1, round(count * C.PVP_WAVE_COUNT))
                for _ in range(number):
                    self.spawns.append([t, kind, gates[n % len(gates)][p.index], spec["hp"] * hp_mult,
                                        spec["bounty"], p.index])
                    t += gap
                    n += 1
                t += 1.5
        self.spawns.sort(key=lambda s: s[0])

    def _point(self, lane, d):
        """(x, y, tiles left) at distance `d` along a lane."""
        path = self.map["paths"][lane]
        last = len(path) - 1
        i = min(int(d), last - 1)
        f = min(d - i, 1.0)
        (ax, ay), (bx, by) = path[i], path[i + 1]
        return ax + (bx - ax) * f + 0.5, ay + (by - ay) * f + 0.5, last - d

    def _place(self, e):
        e.x, e.y, e.remaining = self._point(e.lane, e.d)

    def _damage(self, e, amount, owner, pierce=False):
        if e.dead or (owner is not None and e.owner == owner):  # no friendly fire
            return
        if not pierce:
            amount = max(amount * 0.15, amount - e.spec["armor"])
        e.hp -= amount
        if e.hp > 0:
            return
        e.dead = True
        if self.pvp:  # the bounty goes to whoever landed the kill
            killer = self.players.get(owner)
            if killer:
                killer.req += e.bounty * self.payout
                killer.kills += 1
        else:
            for p in self.players.values():
                if p.online and (self.wave_players is None or p.name in self.wave_players):
                    p.req += e.bounty * self.payout
            if owner in self.players:
                self.players[owner].kills += 1
        self.events.append(["die", round(e.x, 2), round(e.y, 2), e.kind])

    def _area(self, x, y, radius, foe_of=None):
        """Living enemies within `radius`. With `foe_of`, a player's own troops are left out."""
        r2 = radius * radius
        return [e for e in self.enemies if not e.dead and (e.x - x) ** 2 + (e.y - y) ** 2 <= r2
                and (foe_of is None or e.owner != foe_of)]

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
                _, kind, lane, hp, bounty, seat = self.spawns.pop(0)
                target = self.seats[seat] if seat is not None else None
                if target is not None and not target.alive:
                    continue  # its citadel fell while it was waiting
                spec = C.ENEMIES[kind]
                e = Enemy(self._new_id(), kind, lane, spec, hp, bounty, target=target, damage=spec["leak"])
                if "restless_dead" in self.curses:
                    e.speed *= C.CURSE_SPEED
                self._place(e)
                self.enemies.append(e)

        self._update_slows()
        self._move_enemies(dt)
        if self.pvp:
            self._check_falls()
        elif self.lives <= 0:
            self.lives = 0
            self.phase = "lost"
        if self.over:
            return
        self._fire_towers(dt)
        self._resolve_pending(dt)
        self.enemies = [e for e in self.enemies if not e.dead]

        # Troops sent by players do not hold a wave open; only the generators' enemies do.
        if self.phase == "wave" and not self.spawns and not any(e.owner is None for e in self.enemies):
            if self.wave >= C.MAX_WAVES and self.mode == "campaign":
                self.phase = "won"
                return
            bonus = C.wave_clear_bonus(self.wave)
            if not self.pvp:
                bonus *= C.income_multiplier(self.online_count())
            for p in self.players.values():
                if p.online and (p.alive or not self.pvp):
                    p.req += bonus
            self.phase = "build"
            self.countdown = C.build_time(self.difficulty)
            self.pending = [s for s in self.pending if s[1] == "strike"]

    def _collect_income(self, dt):
        """Passive income towers pay their owner, but only while the owner is online."""
        for t in self.towers.values():
            income = t.stats.get("income")
            owner = self.players.get(t.owner)
            if income and owner and owner.online and not t.broken:
                owner.req += income * dt

    def _update_slows(self):
        for e in self.enemies:
            e.slow = 0.0
        for t in self.towers.values():
            if t.kind == "obelisk" and not t.broken:
                for e in self._area(t.x + 0.5, t.y + 0.5, t.range, t.owner):
                    slow = t.stats["slow"] * (0.4 if e.spec.get("boss") else 1.0)
                    e.slow = max(e.slow, slow)  # obelisks do not stack

    def _move_enemies(self, dt):
        for e in self.enemies:
            if e.burn_time > 0:
                e.burn_time -= dt
                self._damage(e, e.burn_dps * dt, e.burn_owner, pierce=True)
                if e.burn_time <= 0:  # burnt out: a later, weaker flame must not inherit the old rate
                    e.burn_dps, e.burn_owner = 0.0, None
            if e.dead:
                continue
            e.d += e.speed * (1.0 - e.slow) * dt
            self._place(e)
            if e.remaining <= 0:
                e.dead = True
                self._arrive(e)
        for healer in self.enemies:
            if healer.dead or not healer.heal:
                continue
            amount = healer.heal * dt
            for e in self._area(healer.x, healer.y, healer.spec["heal_radius"]):
                if e is not healer and e.owner == healer.owner:  # never a rival's troops
                    e.hp = min(e.max_hp, e.hp + amount)

    def _arrive(self, e):
        """An enemy or troop reaches the end of its lane."""
        if not self.pvp:
            self.lives -= e.spec["leak"]
            self.events.append(["leak", e.spec["leak"]])
            return
        target = e.target
        if not target.alive:
            return
        target.lives -= e.damage
        self.events.append(["hit", target.index, e.damage, e.owner_index])
        if e.owner is not None:
            sender = self.players[e.owner]
            sender.landed += 1
            sender.dealt += e.damage
            if sender.alive:
                sender.req += e.arrive

    def _check_falls(self):
        fallen = [p for p in self.seats if p.alive and p.lives <= 0]
        if not fallen:
            return
        last_standing = max(fallen, key=lambda p: p.lives)  # only matters if everyone falls at once
        for p in fallen:
            p.alive, p.lives = False, 0
            for tid in [t.id for t in self.towers.values() if t.owner == p.name]:
                del self.towers[tid]
            self.events.append(["fall", p.index])
            for e in self.enemies:  # nothing left to attack there: do not hold the wave open for it
                if e.target is p:
                    e.dead = True
        alive = [p for p in self.seats if p.alive]
        if len(alive) <= 1:
            self.winner = (alive[0] if alive else last_standing).name
            self.phase = "won"

    def _pick_target(self, t):
        x, y = t.x + 0.5, t.y + 0.5
        candidates = self._area(x, y, t.range, t.owner)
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
            if t.broken or "rate" not in t.stats:  # broken towers, obelisks and tithe shrines never fire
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
                for e in self._area(target.x, target.y, s["splash"], t.owner):
                    e.burn_time = 2.0
                    if s["damage"] * 0.5 >= e.burn_dps:  # the fiercest flame sets the rate and gets the credit
                        e.burn_dps, e.burn_owner = s["damage"] * 0.5, t.owner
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
            near = [e for e in self._area(last.x, last.y, 1.8, t.owner) if e not in hit]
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
        last = len(self.map["paths"][target.lane]) - 1
        ahead = min(last, target.d + target.speed * (1.0 - target.slow) * flight)
        ax, ay, _ = self._point(target.lane, ahead)
        self.pending.append([flight, "shell", ax, ay, t.stats["splash"], t.stats["damage"], t.owner])
        self.events.append(["lob", t.id, round(ax, 2), round(ay, 2), flight])

    def _resolve_pending(self, dt):
        still = []
        for item in self.pending:
            item[0] -= dt
            if item[0] > 0:
                still.append(item)
                continue
            _, kind, x, y, radius, damage, owner = item
            for e in self._area(x, y, radius, owner):
                self._damage(e, damage, owner, pierce=(kind == "strike"))
            self.events.append(["boom", round(x, 2), round(y, 2), radius, kind])
        self.pending = still

    # ---- serialisation ----------------------------------------------------
    def drain_events(self):
        events, self.events = self.events, []
        return events

    def snapshot(self):
        snap = {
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
                         (1 if e.slow else 0) | (2 if e.burn_time > 0 else 0), e.owner_index]
                        for e in self.enemies],
            "towers": [[t.id, t.kind, t.x, t.y, t.speed, t.power, t.owner, t.mode, round(t.angle, 2), t.invested, t.reach,
                        self.repair_price(t) if t.broken else 0]  # [11]: what it costs to repair, 0 if working
                       for t in self.towers.values()],
            "players": [{"name": p.name, "req": int(p.req), "online": p.online,
                         "cd": round(p.strike_cd, 1), "kills": p.kills, "colour": p.colour}
                        for p in self.players.values()],
        }
        if self.curses:
            snap["curses"] = [k for k in C.CURSES if k in self.curses]
        if self.cost_mult != 1:
            snap["costMult"] = self.cost_mult  # the client multiplies upgrade prices by this
        if self.pvp:
            snap["winner"] = self.winner
            for entry, p in zip(snap["players"], self.players.values()):
                entry.update(hp=p.lives, alive=p.alive, sent=p.sent, landed=p.landed, dealt=p.dealt,
                             ranks=[p.ranks[k] for k in C.TROOPS])
        return snap
