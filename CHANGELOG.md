# Changelog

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
