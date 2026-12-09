# Sanctum Mortis audio

## Design intent

The current sound palette is gothic-industrial rather than high-fantasy: low bowed-string-like drones, hollow choir tones, iron bells, restrained war drums, mechanical weapon transients and heavy citadel impacts. The music and effects in `static/audio/` were synthesised specifically for this project and are delivered as local WAV files. The optional source generator is `tools/generate_audio.py`; it runs only during asset authoring and requires NumPy. Run it from the repository root with `python tools/generate_audio.py` to regenerate the current set. NumPy is not used by the game server or browser runtime.

## Runtime architecture

- `static/audio.js` owns Web Audio setup, asset loading, music crossfades, sound-effect voices, volume buses and saved player preferences.
- `static/app.js` reports semantic game events to `window.SanctumAudio`; it does not construct sounds or know how playback works.
- `server/web.py` serves the audio files from an explicit static-file whitelist. The normal Docker image copies the complete `static/` directory.
- Audio is client-side and per browser. It does not travel over the WebSocket and does not add server work during a match.
- Browsers unlock Web Audio after a user's first interaction. Music defaults to a restrained level, effects are separately adjustable, and the last settings are stored in local storage.

## Music cues

| Audio key | Asset | Use |
|---|---|---|
| `sanctum` | `music_sanctum.wav` | Login, lobby, war room and preparation phase; looping, 32 seconds |
| `battle` | `music_battle.wav` | Active enemy wave; looping, 32 seconds |
| `victory` | `music_victory.wav` | Co-op victory or PvP win; one-shot cue |
| `defeat` | `music_defeat.wav` | Citadel lost or PvP defeat; one-shot cue |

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

## Future theme swaps

For the v2.0.0 retro redesign, keep the semantic audio keys and the `window.SanctumAudio` API stable. Replace the WAV files in place with 8-bit/chiptune versions, or update the filename values in the `ASSETS` map in `static/audio.js`. This lets the visual redesign and audio reskin evolve independently. New gameplay mechanics can add a semantic event mapping in `SanctumAudio.event()` without changing the server's game rules.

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
