"""Sanctum Mortis chiptune generator (v2.0.0).

Writes every WAV in static/audio/ from three classic channel types: pulse (square, with
12.5 / 25 / 50 % duty), triangle (4-bit stepped) and noise (an LFSR, long or "metallic"
short mode). Envelopes and pitch slides update 60 times a second and volume has 16 levels,
which is where most of the crunch comes from. Everything is rendered at 4x the file rate and
averaged down, so high notes stay gritty without folding back as harsh aliasing.

Run from the repository root:  python tools/generate_audio.py
Needs NumPy; the game server and browser do not. File names and semantic keys are unchanged
from v1 (see agent/AUDIO.md), so audio.js and server/web.py need no edits.
"""
import wave
from pathlib import Path

import numpy as np

OUT = Path('static/audio')
SR = 22050                 # file sample rate
OS = 4                     # oversampling while rendering
SRI = SR * OS
TICK = 60                  # envelope / pitch update rate, like a console frame clock
LEVELS = 16                # volume steps


def mtof(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def _lfsr(short):
    reg, out = 1, []
    for _ in range(93 if short else 32767):
        bit = (reg ^ (reg >> (6 if short else 1))) & 1
        reg = (reg >> 1) | (bit << 14)
        out.append(1.0 if reg & 1 else -1.0)
    return np.array(out)


LFSR = {False: _lfsr(False), True: _lfsr(True)}


# ---------------------------------------------------------------- voices
def _grid(dur):
    return np.arange(int(dur * SRI)) / SRI


def _freq(f, t):
    """Constant or callable(t) pitch, held between 60 Hz ticks."""
    if callable(f):
        return np.asarray(f(np.floor(t * TICK) / TICK), dtype=float) * np.ones_like(t)
    return float(f) * np.ones_like(t)


def _env(t, dur, attack=0.0, decay=0.0, sustain=0.0, release=0.02, levels=LEVELS):
    te = np.floor(t * TICK) / TICK
    e = np.ones_like(te)
    if attack:
        e *= np.minimum(1.0, te / attack)
    if decay:
        e *= sustain + (1 - sustain) * np.exp(-te / decay)
    if release:
        e *= np.clip((dur - t) / release, 0, 1)
    return np.round(e * levels) / levels


def pulse(f, dur, duty=0.5, amp=1.0, **env):
    t = _grid(dur)
    ph = (np.cumsum(_freq(f, t)) / SRI) % 1.0
    w = (np.where(ph < duty, 1.0, 0.0) - duty) / max(duty, 1 - duty)   # zero mean, like AC-coupled hardware
    return amp * w * _env(t, dur, **env)


def tri(f, dur, amp=1.0, **env):
    t = _grid(dur)
    ph = (np.cumsum(_freq(f, t)) / SRI) % 1.0
    w = 2 * np.abs(2 * ph - 1) - 1
    w = np.round((w + 1) / 2 * 15) / 15 * 2 - 1                       # 4-bit
    env.setdefault('levels', 8)
    return amp * w * _env(t, dur, **env)


def noise(rate, dur, short=False, amp=1.0, **env):
    t = _grid(dur)
    tab = LFSR[short]
    idx = (np.cumsum(_freq(rate, t)) / SRI).astype(np.int64) % len(tab)
    return amp * tab[idx] * _env(t, dur, **env)


def add_at(dst, src, at, gain=1.0):
    i = int(round(at * SRI))
    if 0 <= i < len(dst):
        j = min(len(dst), i + len(src))
        dst[i:j] += src[:j - i] * gain


def silence(dur):
    return np.zeros(int(dur * SRI))


def write(name, x, peak=0.8, looping=False, fade_out=0.008):
    x = np.asarray(x, dtype=float)
    m = (len(x) // OS) * OS
    x = x[:m].reshape(-1, OS, *x.shape[1:]).mean(axis=1)
    x = x * (peak / max(1e-9, float(np.max(np.abs(x)))))
    if not looping:                                                     # no clicks on one-shots
        shape = (-1,) + (1,) * (x.ndim - 1)
        a, b = int(0.002 * SR), min(len(x), int(fade_out * SR))
        x[:a] *= np.linspace(0, 1, a).reshape(shape)
        x[-b:] *= np.linspace(1, 0, b).reshape(shape)
    pcm = (np.clip(x, -1, 1) * 32767).astype('<i2')
    with wave.open(str(OUT / (name + '.wav')), 'wb') as f:
        f.setnchannels(1 if x.ndim == 1 else 2)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(pcm.tobytes())


def loop(left, right, length):
    """Fold anything that rang past the end back onto the start so the loop has no seam."""
    n = int(length * SRI)
    out = []
    for ch in (left, right):
        head, tail = ch[:n].copy(), ch[n:]
        head[:len(tail)] += tail
        out.append(head)
    return np.stack(out, axis=1)


def cut(left, right, length):
    """One-shots: keep the first `length` seconds."""
    n = int(length * SRI)
    return np.stack([left[:n], right[:n]], axis=1)


def place(L, R, src, at, pan=0.0, gain=1.0):
    add_at(L, src, at, gain * min(1.0, 1 - pan))
    add_at(R, src, at, gain * min(1.0, 1 + pan))


# ---------------------------------------------------------------- music
# D minor, with a major dominant (A) for the dark Phrygian-dominant pull back to the tonic.
# bass root (midi), arpeggio base (midi), chord-tone intervals
DM = (38, 62, (0, 3, 7, 12))
BB = (34, 58, (0, 4, 7, 12))
GM = (31, 55, (0, 3, 7, 12))
A7 = (33, 57, (0, 4, 7, 12))


def vib(base, delay=0.3, depth=0.006, rate=5.5):
    return lambda t: base * (1 + depth * np.sin(2 * np.pi * rate * t) * np.clip((t - delay) / 0.3, 0, 1))


def music_sanctum():
    bpm, bars = 60, 8
    st = 60.0 / bpm / 4                       # one 16th note
    length = bars * 16 * st                   # 32 s
    L, R = silence(length + 3), silence(length + 3)
    chords = [DM, BB, GM, A7]
    for bar in range(bars):
        root, arp_base, iv = chords[bar // 2]
        t0 = bar * 16 * st
        # triangle bass: a slow tread
        for s, off, ln in [(0, 0, 6), (6, 0, 2), (8, 0, 6), (14, 12, 2)]:
            n = tri(mtof(root + off), ln * st * 0.92, 0.95, release=0.03)
            place(L, R, n, t0 + s * st)
        # pulse arpeggio with a dotted echo on the other side
        for k, tone in enumerate([0, 1, 2, 3, 2, 1, 2, 1]):
            n = pulse(mtof(arp_base + iv[tone]), 1.7 * st, 0.25, 0.20, decay=0.14, sustain=0.0)
            place(L, R, n, t0 + 2 * k * st, pan=0.35)
            place(L, R, n, t0 + (2 * k + 3) * st, pan=-0.35, gain=0.4)
        # percussion: low thump, dry tick, a soft metallic hit
        place(L, R, tri(lambda t: 38 + 90 * np.exp(-t / 0.035), 0.2, 1.0, decay=0.07, levels=16), t0)
        if bar % 2:
            place(L, R, tri(lambda t: 38 + 90 * np.exp(-t / 0.035), 0.2, 0.7, decay=0.07, levels=16), t0 + 10 * st)
        place(L, R, noise(9000, 0.14, False, 0.38, decay=0.04), t0 + 8 * st)
        for s in (4, 12):
            place(L, R, noise(15000, 0.04, True, 0.16, decay=0.012), t0 + s * st)
    # lead: a sparse dirge on a thin 12.5% pulse
    phrase = [
        (0, 69, 8), (8, 74, 8), (16, 72, 4), (20, 69, 12),
        (32, 74, 8), (40, 72, 4), (44, 70, 4), (48, 65, 14),
        (64, 67, 8), (72, 70, 8), (80, 74, 14),
        (96, 76, 6), (102, 74, 2), (104, 73, 8), (112, 69, 8), (120, 73, 4),
    ]
    for s, m, ln in phrase:
        n = pulse(vib(mtof(m)), ln * st * 0.95, 0.125, 0.5, decay=1.2, sustain=0.55, release=0.06)
        place(L, R, n, s * st, pan=-0.1)
    # a low wind swell before the loop point
    place(L, R, noise(lambda t: 2600 - 900 * t, 2.2, False, 0.22, attack=2.0), length - 2.2)
    write('music_sanctum', loop(L, R, length), 0.55, looping=True)


def music_battle():
    bpm, bars = 128, 16
    st = 60.0 / bpm / 4
    length = bars * 16 * st                   # 30 s
    L, R = silence(length + 3), silence(length + 3)
    chords = [DM, DM, BB, A7]
    kick = lambda t: 40 + 100 * np.exp(-t / 0.03)
    for bar in range(bars):
        root, arp_base, iv = chords[bar % 4]
        t0 = bar * 16 * st
        # driving triangle eighths
        for k, off in enumerate([0, 0, 12, 0, 0, 0, 12, 0]):
            place(L, R, tri(mtof(root + off), 1.6 * st, 0.95, release=0.02), t0 + 2 * k * st)
        # drums: kick, snare, hats; a stutter on the turnaround
        kicks = [0, 8] + ([10] if bar % 4 == 3 else [6] if bar % 2 else [])
        for s in kicks:
            place(L, R, tri(kick, 0.14, 1.0, decay=0.06, levels=16), t0 + s * st)
        for s in (4, 12):
            place(L, R, noise(8500, 0.14, False, 0.85, decay=0.045), t0 + s * st)
            place(L, R, tri(190, 0.05, 0.4, decay=0.03), t0 + s * st)
        for s in range(0, 16, 2):
            place(L, R, noise(15000, 0.04, True, 0.26 if s % 4 == 0 else 0.15, decay=0.012), t0 + s * st)
        # 16th pulse arpeggio, echoed
        for k, tone in enumerate([0, 1, 2, 3, 2, 1, 2, 3, 0, 1, 2, 3, 2, 1, 3, 2]):
            n = pulse(mtof(arp_base + iv[tone]), 0.95 * st, 0.25, 0.15, decay=0.05)
            place(L, R, n, t0 + k * st, pan=0.3)
            place(L, R, n, t0 + (k + 3) * st, pan=-0.3, gain=0.35)
    # lead riff over the four-bar loop of chords; the first pass is left bare
    riff = [
        [(0, 74, 3), (4, 74, 2), (6, 77, 2), (8, 76, 3), (12, 74, 2), (14, 72, 2)],
        [(0, 74, 3), (4, 74, 2), (6, 77, 2), (8, 81, 4), (12, 79, 2), (14, 77, 2)],
        [(0, 74, 3), (4, 72, 2), (6, 70, 2), (8, 72, 3), (12, 70, 2), (14, 65, 2)],
        [(0, 73, 3), (4, 76, 2), (6, 73, 2), (8, 69, 4), (12, 73, 2), (14, 76, 2)],
    ]
    for bar in range(4, bars):
        for s, m, ln in riff[bar % 4]:
            n = pulse(mtof(m), ln * st * 0.9, 0.125 if bar < 12 else 0.5, 0.5, decay=0.3, sustain=0.5, release=0.02)
            place(L, R, n, (bar * 16 + s) * st, pan=-0.1)
    write('music_battle', loop(L, R, length), 0.55, looping=True)


def stinger_victory():
    st = 60.0 / 100 / 4
    L, R = silence(7), silence(7)
    lead = [(0, 62, 1), (1, 65, 1), (2, 69, 1), (3, 74, 1), (4, 77, 2), (6, 74, 2), (8, 78, 8)]   # F# at the end: D major
    for s, m, ln in lead:
        place(L, R, pulse(mtof(m), ln * st, 0.25, 0.6, decay=0.5 if ln > 2 else 0, sustain=0.5, release=0.03), s * st, pan=-0.1)
    for s, m, ln in [(8, 62, 10), (8, 69, 10)]:
        place(L, R, pulse(mtof(m), ln * st, 0.5, 0.28, decay=0.8, sustain=0.4, release=0.05), s * st, pan=0.2)
    place(L, R, tri(mtof(38), 8 * st, 1.0), 0)
    place(L, R, tri(mtof(38), 10 * st, 1.0, release=0.1), 8 * st)
    place(L, R, tri(mtof(50), 8 * st, 0.6), 8 * st)
    place(L, R, noise(lambda t: 8000 * np.exp(-t / 0.4) + 800, 0.9, False, 0.5, decay=0.3), 8 * st)
    write('music_victory', cut(L, R, 3.1), 0.52, fade_out=0.3)


def stinger_defeat():
    st = 60.0 / 50 / 4
    L, R = silence(10), silence(10)
    lead = [(0, 74, 4), (4, 72, 4), (8, 70, 4), (12, 69, 10)]
    for s, m, ln in lead:
        f = lambda t, m=m, ln=ln: mtof(m) * np.where(t > ln * st * 0.55, 1 - 0.45 * (t - ln * st * 0.55) / (ln * st * 0.45 + 1e-9), 1.0)
        place(L, R, pulse(f, ln * st, 0.125, 0.55, decay=1.0, sustain=0.5, release=0.1), s * st, pan=-0.1)
    for s, m, ln in [(0, 38, 8), (8, 34, 8), (16, 33, 12)]:
        place(L, R, tri(mtof(m), ln * st, 1.0, release=0.1), s * st)
    place(L, R, noise(lambda t: 1800 * np.exp(-t / 1.6) + 250, 5.5, False, 0.4, attack=0.3, decay=2.5, sustain=0.0), 0.3)
    place(L, R, pulse(lambda t: 220 * 2 ** (-t / 0.9) + 28, 4.0, 0.5, 0.45, decay=2.2, sustain=0.0, release=0.4), 3.5, pan=0.2)
    write('music_defeat', cut(L, R, 8.7), 0.35, fade_out=0.4)


# ---------------------------------------------------------------- effects
def mix(dur, *parts):
    buf = silence(dur)
    for src, at, *g in parts:
        add_at(buf, src, at, g[0] if g else 1.0)
    return buf


def sfx():
    write('sfx_ui_click', pulse(880, 0.04, 0.5, 1.0, decay=0.012, release=0.01), 0.32)
    write('sfx_ui_confirm', mix(0.2, (pulse(440, 0.07, 0.25, 1.0), 0), (pulse(660, 0.12, 0.25, 1.0, decay=0.07), 0.07)), 0.42)
    write('sfx_ui_error', mix(0.4, (pulse(147, 0.12, 0.5, 1.0), 0), (pulse(110, 0.24, 0.5, 1.0, decay=0.2), 0.13),
                              (noise(3000, 0.3, True, 0.25, decay=0.1), 0.0)), 0.5)

    write('sfx_tower_shot', mix(0.14,
          (noise(lambda t: np.maximum(1500, 9000 - 30000 * t), 0.12, False, 0.9, decay=0.035), 0),
          (pulse(lambda t: 70 + 330 * np.exp(-t / 0.05), 0.1, 0.25, 0.6, decay=0.04), 0)), 0.4)
    write('sfx_tower_beam', mix(0.45,
          (pulse(lambda t: np.where(t < 0.18, 300 + 8333 * t, 1800 - 6500 * (t - 0.18)), 0.4, 0.125, 0.7, release=0.1), 0),
          (tri(70, 0.4, 0.6, release=0.1), 0)), 0.7)
    write('sfx_tower_flame', mix(0.8,
          (noise(lambda t: 5200 - 3000 * t, 0.7, False, 0.9, attack=0.08, decay=0.5, sustain=0.1), 0),
          (tri(60, 0.5, 0.4, decay=0.3), 0)), 0.3)
    zaps = [(pulse(lambda t, a=a: a * 2 ** (-t / 0.05), 0.09, 0.25, 0.8, decay=0.05), 0.09 * i) for i, a in enumerate([2400, 1900, 2200, 1500])]
    write('sfx_tower_chain', mix(0.55, *zaps, (noise(12000, 0.4, True, 0.22, decay=0.12), 0.0)), 0.65)
    write('sfx_tower_mortar', mix(0.5,
          (tri(lambda t: 40 + 110 * np.exp(-t / 0.05), 0.3, 1.0, decay=0.12), 0),
          (noise(4000, 0.2, False, 0.6, decay=0.06), 0),
          (pulse(lambda t: 1000 - 1800 * t, 0.4, 0.125, 0.25, release=0.1), 0.05)), 0.61)

    write('sfx_explosion', mix(1.2,
          (noise(lambda t: 12000 * np.exp(-t / 0.5) + 400, 1.1, False, 1.0, decay=0.45), 0),
          (tri(lambda t: 80 * np.exp(-t / 0.4) + 28, 0.9, 0.9, decay=0.4), 0)), 0.62)
    write('sfx_orbital_strike', mix(2.5,
          (tri(lambda t: 55 * 2 ** (-t / 1.2) + 22, 2.2, 1.0, decay=1.0), 0),
          (noise(lambda t: 10000 * np.exp(-t / 0.7) + 300, 2.2, False, 0.9, decay=1.0), 0),
          (pulse(lambda t: 1800 * np.exp(-t * 2.2) + 90, 1.2, 0.125, 0.4, decay=0.5), 0)), 0.77)
    write('sfx_strike_mark', mix(0.45, *[(pulse(f, 0.08, 0.25, 0.9, decay=0.05), 0.11 * i) for i, f in enumerate([880, 880, 1318])]), 0.68)

    write('sfx_enemy_die', mix(0.3,
          (pulse(lambda t: 700 * np.exp(-t / 0.1) + 90, 0.25, 0.25, 0.8, decay=0.1), 0),
          (noise(6000, 0.12, True, 0.5, decay=0.04), 0)), 0.85)
    steps = [(mtof(m), 0.12 * i) for i, m in enumerate([69, 65, 62, 57, 50])]
    write('sfx_boss_die', mix(1.6,
          (noise(lambda t: 9000 * np.exp(-t / 0.5) + 300, 1.4, False, 0.8, decay=0.55), 0),
          (tri(lambda t: 30 + 170 * np.exp(-t / 0.3), 1.2, 1.0, decay=0.5), 0),
          *[(pulse(f, 0.12, 0.5, 0.5, decay=0.08), at) for f, at in steps]), 0.84)
    write('sfx_enemy_leak', mix(0.55,
          (pulse(110, 0.18, 0.5, 0.9), 0), (pulse(82, 0.32, 0.5, 0.9, decay=0.25), 0.19),
          (noise(2500, 0.4, True, 0.35, decay=0.2), 0)), 0.38)
    write('sfx_tower_break', mix(0.55,
          (noise(lambda t: 7000 * np.exp(-t / 0.2) + 500, 0.5, False, 0.9, decay=0.15), 0),
          *[(pulse(f, 0.08, 0.25, 0.5), 0.08 * i) for i, f in enumerate([523, 392, 262, 131])]), 0.5)
    write('sfx_tower_repair', mix(0.4,
          *[(pulse(f, 0.08, 0.25, 0.8, decay=0.05), 0.07 * i) for i, f in enumerate([392, 523, 659])],
          (tri(196, 0.28, 0.6, decay=0.2), 0)), 0.8)
    write('sfx_citadel_hit', mix(0.6,
          (tri(lambda t: 35 + 90 * np.exp(-t / 0.06), 0.55, 1.0, decay=0.25), 0),
          (noise(3000, 0.3, False, 0.7, decay=0.1), 0)), 0.72)
    falls = [(mtof(m), 0.22 * i) for i, m in enumerate([62, 57, 53, 50, 45, 38])]
    write('sfx_citadel_fall', mix(2.6,
          (noise(lambda t: 6000 * np.exp(-t / 0.8) + 300, 2.2, False, 0.9, decay=1.0), 0),
          (tri(lambda t: np.maximum(24, 120 * 0.5 ** (t / 0.7)), 2.4, 1.0, decay=1.2), 0),
          *[(pulse(f, 0.22, 0.5, 0.5, decay=0.15), at) for f, at in falls]), 0.6)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    music_sanctum()
    music_battle()
    stinger_victory()
    stinger_defeat()
    sfx()
    print('Generated', len(list(OUT.glob('*.wav'))), 'assets')
    for p in sorted(OUT.glob('*.wav')):
        print(p.name, round(p.stat().st_size / 1024), 'KB')


if __name__ == '__main__':
    main()
