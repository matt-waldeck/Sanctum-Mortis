# Sanctum Mortis audio

## Design intent

Since v2.0.0 the sound palette is 8-bit chiptune to match the pixel art, and it is meant to be dark, simple and gritty rather than bright: minor keys, a thin 12.5% pulse lead, a slow triangle bass, sparse noise percussion and short, blunt effects. The WAV files in `static/audio/` are synthesised by `tools/generate_audio.py` (originals made for this project, delivered as local files). Run it from the repository root with `python tools/generate_audio.py` to regenerate the whole set. It needs NumPy; the game server and browser do not.

## How the sounds are made

- Three channel types, as on a console: **pulse** (12.5%, 25% or 50% duty, zero-mean like AC-coupled hardware), **triangle** (4-bit stepped) and **noise** (a 15-bit LFSR; the short "metallic" mode is used for hats, crackle and buzz).
- Volume has 16 levels and envelopes and pitch slides change 60 times a second, so fades and sweeps are stepped, not smooth. Most of the grit comes from this.
- Everything is rendered at four times the file rate (22050 Hz) and averaged down, so high notes stay crisp without harsh aliasing.
- Music is stereo (arpeggio and its dotted echo are panned apart; the lead is slightly left). Effects are mono, so the engine can pan them by where they happen.
- Loops fold anything that rings past the end back onto the start, so there is no seam. One-shots get a short fade in and out, so there are no clicks.
- Music is in D minor with an A major chord before the tonic for a dark pull: Dm, Bb, Gm, A in the war room (60 BPM, 8 bars) and Dm, Dm, Bb, A in battle (128 BPM, 16 bars; the first four bars have no lead).
- Effect levels are matched to the loudness of the v1 set, so the per-event volumes in `audio.js` still balance. If you change a sound, check its RMS against its neighbours rather than its peak (square waves are much denser than noise at the same peak).

## Runtime architecture

- `static/audio.js` owns Web Audio setup, asset loading, music crossfades, sound-effect voices, volume buses and saved player preferences.
- `static/app.js` reports semantic game events to `window.SanctumAudio`; it does not construct sounds or know how playback works.
- `server/web.py` serves the audio files from an explicit static-file whitelist. The normal Docker image copies the complete `static/` directory.
- Audio is client-side and per browser. It does not travel over the WebSocket and does not add server work during a match.
- Browsers unlock Web Audio after a user's first interaction. Music defaults to a restrained level, effects are separately adjustable, and the last settings are stored in local storage.

## Music cues

| Audio key | Asset | Use |
|---|---|---|
| `sanctum` | `music_sanctum.wav` | Login, lobby, war room and preparation phase; looping, 32 seconds, 60 BPM |
| `battle` | `music_battle.wav` | Active enemy wave; looping, 30 seconds, 128 BPM |
| `victory` | `music_victory.wav` | Co-op victory or PvP win; one-shot cue, about 3 seconds |
| `defeat` | `music_defeat.wav` | Citadel lost or PvP defeat; one-shot cue, about 9 seconds |

## Sound effects

| Audio key | Asset | Trigger |
|---|---|---|
| `ui_click` | `sfx_ui_click.wav` | Buttons, menus and battlefield clicks |
| `ui_confirm` | `sfx_ui_confirm.wav` | Primary actions |
| `ui_error` | `sfx_ui_error.wav` | Toasted validation/error messages |
| `tower_shot` | `sfx_tower_shot.wav` | Gatling Sentry shot |
| `tower_beam` | `sfx_tower_beam.wav` | Sunlance beam |
| `tower_flame` | `sfx_tower_flame.wav` | Pyre Censer flame |
| `tower_chain` | `sfx_tower_chain.wav` | Storm Reliquary chain lightning |
| `tower_mortar` | `sfx_tower_mortar.wav` | Siege Mortar launch |
| `explosion` | `sfx_explosion.wav` | Ordinary explosion |
| `orbital_strike` | `sfx_orbital_strike.wav` | Orbital strike detonation |
| `strike_mark` | `sfx_strike_mark.wav` | Strike target marker |
| `enemy_die` | `sfx_enemy_die.wav` | Ordinary enemy death |
| `boss_die` | `sfx_boss_die.wav` | Abomination death |
| `enemy_leak` | `sfx_enemy_leak.wav` | Enemy reaches the citadel |
| `tower_break` | `sfx_tower_break.wav` | Tower breakdown |
| `tower_repair` | `sfx_tower_repair.wav` | Tower repair |
| `citadel_hit` | `sfx_citadel_hit.wav` | Citadel damage in PvP |
| `citadel_fall` | `sfx_citadel_fall.wav` | Citadel falls in PvP |

Sound effects have per-event throttles and voice limits to prevent large waves from turning into an uncontrolled wall of repeated samples. Where event coordinates are available, effects are panned across the stereo field.

## Changing the theme again

The semantic audio keys and the `window.SanctumAudio` API are stable, and the v2.0.0 chiptune set kept every file name. To restyle, regenerate the WAV files in place (or change the filename values in the `ASSETS` map in `static/audio.js`). New gameplay mechanics can add a semantic event mapping in `SanctumAudio.event()` without changing the server's game rules.

When adding an asset:

1. Put the WAV file in `static/audio/`.
2. Add its key and filename to `ASSETS` in `static/audio.js`.
3. Add the exact filename to `AUDIO_ASSETS` in `server/web.py` so the existing static whitelist serves it.
4. Map the key to a gameplay/UI event or music state.

## Browser testing checklist

- Reload the page and interact once to unlock audio.
- Confirm the sanctum loop plays in the login/lobby/room screens.
- Start a battle: preparation uses the sanctum cue; active waves crossfade to battle music.
- Trigger each tower, an explosion, an enemy leak, a repair and a citadel hit/fall.
- Confirm victory/defeat uses the matching one-shot cue.
- Change all three volume sliders, mute/unmute, and reload to verify preferences persist.
- Test with multiple players in separate browsers; audio is local and each browser controls its own mix.
