# Changelog

## 1.2.1

- **Breakdowns.** When a wave begins, each tower has a 1 in 100 chance to break down (obelisks and
  shrines too). A broken tower does not fire, slow or earn until repaired, and cannot be upgraded.
  Repair costs 15% of the tower's purchase price and keeps its upgrades; replacing it would lose at least
  30% of its price plus every upgrade. Others may repair an absent co-op player's tower, never a rival's.
- **Tower popup.** Clicking a tower opens a popup beside it with its current stats, a Repair button (only
  while broken), the speed, power and range upgrades, targeting and dismantle. The sidebar no longer shows
  tower details (build and troop details stay there). `F` repairs the selected tower.
- **Small changes.** The top-left labels now read "Citadel Integrity" and "Requisition Credits". The "+50" beside
  an ally's name is a "Send..." button that opens a dialog to type how many credits to send. Enter jumps
  straight to the chat box, even right after clicking a button, and Esc leaves it. On Martyr the pause
  between waves is 8 seconds instead of 15.
- **UI.** The map info dropdown now also shows the difficulty and the host, and a `?` beside it opens a
  list of every keyboard shortcut (PvP ones only in PvP). The Leave button and chat sit at the
  bottom of the side panel, and the chat window is taller.
- **Small-game income.** Co-op bounties and wave-clear bonuses are multiplied by 1.25 for a lone player and
  1.12 for two (`content.SMALL_GAME_INCOME`; PvP and 3+ players unchanged). Income per player was already
  equal at every player count, but a lone defender faces more enemy health per player and has no allies'
  towers to lean on. Bots, seeds 100-123: solo 13 of 24 wins before, 23 of 24 after; two players 23 of 24.
- **Fixes.** An expired burn no longer leaves its damage rate on the enemy, so a weak Pyre cannot re-ignite
  it at an old, stronger rate, and the fiercest flame keeps the kill credit. Plague Cantor healing now scales
  with the Cantor's own health (difficulty, player count and the PvP curve; before, PvP Cantors out-healed
  their gentler health), and a Cantor no longer heals a rival's troops. In co-op, a wave's bounties go only to
  players who were online when it began, so dropping out and slipping back in no longer pays solo-sized
  waves at full rates. In PvP, enemies and troops heading for a citadel that has fallen stand down instead of
  holding the wave open. The requisition readout no longer counts broken Tithe Shrines. The Docker workflow
  now runs the tests first. Bots, same seeds: win rates unchanged (solo 23 of 24, two players 23 of 24,
  four players 11 of 12).
- **Fuzz tests** (`tests/test_fuzz.py`). Random play in all three modes and 8,000 hostile protocol messages,
  checked against the rules rather than outcomes. Verified by planting thirteen bugs in the server
  (overspending, building on the road or on rival ground, stacked towers, surviving towers of a fallen
  player, NaN strikes, negative lives, money created or stolen by a gift, a refused build that still
  charges, and one of the fixes above undone). One turned out to be harmless (a finite strike off the map);
  the other twelve are all caught by the suite, nine of them by the fuzzers. Planting them found a blind spot
  (NaN strikes were almost never sent), which is now covered.

## 1.2.0

- **PvP mode.** The host can choose PvP (2 to 6 players, last citadel standing). Every player has a
  citadel of their own (100 health), all joined by one random road network. Two gates act as
  wave generators and keep sending ordinary enemies at every living citadel, so there is always
  fodder to kill for requisition. Kills pay only the player whose tower or strike made them.
  Players build only on their own tinted territory (equal ground for everyone). A fallen citadel
  takes its towers with it; the last standing wins. No gifts, no joining a running battle.
- **Troops.** In PvP a Towers / Troops tab appears above the armoury (`~` switches). Pick a troop
  with `1`-`5`, then click a rival's citadel: each click sends one troop down the road.
  Faster troops hit softer: Penal Conscript, Dust Outrider, Ash Zealot, Iron Legionary, Bastion
  Walker. A troop that lands takes citadel health and pays its sender a requisition bonus; a
  defender who kills one earns a bounty. Your towers never shoot your own troops.
- **Upgrade tracks.** Every tower upgrade is now a separate track, three ranks each: speed (fire
  rate), power (damage) and range (towers with a range). Troops have speed (march speed) and power
  (health). Keys `S`, `P` and `R` replace `U`. Obelisks (slow, range) and Tithe Shrines (income only)
  have fewer tracks; splash radius and chain length no longer grow. Troop upgrades are per troop type
  and apply to troops sent afterwards. Co-op was re-checked against the bots (solo 14 of 24 wins
  against 16 before, four players 6 of 6); the top end is higher, so there is more to spend money on.
- **Protocol 5.** Tower entries in `state` are `[id, kind, x, y, speed, power, owner, mode, angle, invested, range rank, broken]`;
  enemy entries gain a sender seat (-1 for wave enemies); `upgrade` takes a `track`; new `send` and
  `upgrade_troop`; new `repair` command; new `hit`, `fall`, `broke` and `fixed` events.

## 1.1.0

- **Battlefield size.** The host chooses a small (21 x 15), medium (27 x 18) or large
  (36 x 24) battlefield before the battle. Lane length, scenery and hallowed ground scale
  with it. Medium is the original map, and existing seeds still produce the same maps.
- **Endless mode.** The host can choose Endless instead of the 20-wave campaign. Waves keep
  coming with a boss every fifth wave until the citadel falls; the end screen shows waves
  cleared and the best this session.
- **Tithe Shrine**, a seventh emplacement (key `7`). It deals no damage and pays its owner
  requisition every second while they are online.
- **World details.** The top bar shows only the world name; click it for the world type,
  size and seed.
- **Protocol and caching.** `start` accepts `mode` and `map` options. The page requests
  versioned script and style URLs, and the client warns if its `app.js` does not match the
  server.

## 1.0.0

First release: co-operative tower defense for up to 6 players, 6 emplacements, 20 waves,
random maps, rooms with reconnecting seats.
