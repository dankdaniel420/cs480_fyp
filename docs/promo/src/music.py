"""Original 60 s soundtrack for the Sentinel trailer, synthesised from scratch (no samples, no licence).

Every accent is placed on the trailer's own timeline (see scenes-a.js / scenes-b.js), so the music
follows the picture: a sleepy pad and clock ticks, the alarm, a riser under the alert flood, a hit when
it all folds into the red line, accents on the reactive → proactive bridge, then a 120 BPM groove with
hits on each scene change, blips on the pipeline counter and a final hit.

    uv run --with numpy --with scipy python docs/promo/src/music.py out.wav
"""

import sys
import wave

import numpy as np
from scipy.signal import butter, sosfilt

SR = 44100
DUR = 60.0
N = int(SR * DUR)
rng = np.random.default_rng(7)  # seeded: the same track every run
mix = np.zeros(N)


def t_axis(sec):
    return np.arange(int(sec * SR)) / SR


def filt(x, kind, f):
    return sosfilt(butter(2, f, btype=kind, fs=SR, output="sos"), x)


def put(sig, at, gain=1.0):
    i = int(at * SR)
    if i >= N:
        return
    j = min(N, i + len(sig))
    mix[i:j] += sig[: j - i] * gain


def decay(sec, d, a=0.002):
    t = t_axis(sec)
    return np.minimum(1, t / a) * np.exp(-t / d)


# ---- instruments ----
def kick(g=1.0):
    t = t_axis(0.45)
    f = 45 + 85 * np.exp(-t / 0.03)
    return g * (
        np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.16)
        + 0.3 * filt(rng.standard_normal(len(t)), "highpass", 3000) * np.exp(-t / 0.004)
    )


def clap():
    n = filt(rng.standard_normal(int(0.25 * SR)), "bandpass", [900, 5000])
    return 0.5 * n * decay(0.25, 0.07) + 0.25 * np.sin(2 * np.pi * 190 * t_axis(0.25)) * decay(0.25, 0.05)


def hat(d=0.035, g=0.18):
    return g * filt(rng.standard_normal(int(0.3 * SR)), "highpass", 7500) * decay(0.3, d)


def crash(g=0.35):
    return g * filt(rng.standard_normal(int(2.2 * SR)), "highpass", 4000) * decay(2.2, 0.7, 0.004)


def impact(g=1.0):
    t = t_axis(1.6)
    sub = np.sin(2 * np.pi * (40 + 30 * np.exp(-t / 0.08)) * t) * np.exp(-t / 0.6)
    body = filt(rng.standard_normal(len(t)), "lowpass", 900) * np.exp(-t / 0.25)
    return g * (0.9 * sub + 0.35 * body) + np.pad(kick(0.8), (0, len(t) - len(kick())))


def pluck(f, d=0.45, g=0.22):
    t = t_axis(d * 3)
    return g * (np.sin(2 * np.pi * f * t) + 0.35 * np.sin(4 * np.pi * f * t)) * np.exp(-t / d) * np.minimum(1, t / 0.003)


def bass(f, sec, g=0.32):
    t = t_axis(sec)
    saw = 2 * ((t * f) % 1) - 1
    env = np.minimum(1, t / 0.005) * np.minimum(1, (sec - t) / 0.03)
    return g * filt(saw, "lowpass", 420) * env


def pad(freqs, sec, g=0.08, cutoff=1800):
    t = t_axis(sec)
    x = sum(np.sin(2 * np.pi * f * k * t + k) for f in freqs for k in (0.9985, 1.0, 1.0015))
    env = np.minimum(1, t / 0.35) * np.minimum(1, (sec - t) / 0.5)
    return g * filt(x, "lowpass", cutoff) * env


def rise(sec, f0, f1, g=0.12):
    """A clean rising tone: a transition without the noise swish."""
    t = t_axis(sec)
    f = f0 + (f1 - f0) * (t / sec) ** 1.5
    return g * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / sec) ** 1.5


def riser(sec, g=0.35):
    t = t_axis(sec)
    noise = filt(rng.standard_normal(len(t)), "highpass", 1500) * (t / sec) ** 2.2
    sweep = np.sin(2 * np.pi * np.cumsum(200 + 1400 * (t / sec) ** 2) / SR) * (t / sec) ** 2 * 0.4
    return g * (noise + sweep)


# ---- harmony: Am – F – C – G, one chord per 2 s bar from the groove's downbeat ----
G0, BEAT = 6.6, 0.5
CHORDS = [
    (110.0, [220.0, 261.63, 329.63]),
    (87.31, [174.61, 220.0, 261.63]),
    (130.81, [261.63, 329.63, 392.0]),
    (98.0, [196.0, 246.94, 293.66]),
]


def chord_at(t):
    return CHORDS[int(max(0, t - G0) // 2) % 4]


# ---- S1 0–3.2: asleep, alarm, alert flood, fold ----
put(pad(CHORDS[0][1], 3.4, g=0.05, cutoff=700), 0.0)
for k in range(3):
    put(0.12 * filt(rng.standard_normal(int(0.01 * SR)), "highpass", 2500) * decay(0.01, 0.002), 0.05 + k * 0.5)  # clock ticks
ta = t_axis(1.45)
alarm = (
    (np.sin(2 * np.pi * 2600 * ta) * 0.6 + np.sin(2 * np.pi * 3900 * ta) * 0.25)
    * np.abs(np.sin(np.pi * 18 * ta))
    * np.minimum(1, (1.45 - ta) / 0.1)
)
put(0.22 * alarm, 1.1)
put(riser(1.25), 1.3)
for i in range(60):  # one tick per alert card, accelerating with the flood
    put(hat(0.02, 0.1), 1.3 + 1.2 * (1 - (1 - i / 60) ** 2))
put(riser(0.65, 0.3)[::-1][::-1] * np.linspace(0, 1, int(0.65 * SR)), 2.55)
put(impact(1.0), 3.2)
put(crash(0.25), 3.2)

# ---- Bridge 3.2–6.6: reactive struck through → proactive → "Save engineers time and energy." ----
put(pad(CHORDS[1][1], 3.6, g=0.06, cutoff=900), 3.2)
put(bass(87.31, 3.3, 0.25), 3.2)
for at in (4.2, 5.3, 6.0):
    put(kick(0.7), at)
put(clap() * 1.2, 3.2 + 0.95)  # the strike-through
put(pluck(440.0, 0.25, 0.14), 3.2 + 1.25)  # the arrow: a quick rising two-note pluck
put(pluck(659.25, 0.3, 0.14), 3.2 + 1.37)
for f in (659.25, 880.0, 1318.5):  # "Proactive"
    put(pluck(f, 0.5, 0.12), 3.2 + 1.5)
put(impact(0.55), 3.2 + 1.95)  # "Save engineers time and energy."
for f in (440.0, 659.25, 880.0):
    put(pluck(f, 0.6, 0.1), 3.2 + 1.95)
put(rise(0.6, 330.0, 880.0), 6.0)  # lead-in to the groove

# ---- the groove, 120 BPM from 5.8, with sections that thin out or drop ----
SECTIONS = [  # (start, end, drums, clap, hats, bass, pad gain)
    (6.6, 13.4, 1.0, True, True, True, 0.06),
    (13.4, 15.0, 0.0, False, False, True, 0.07),  # title: breathe
    (15.0, 41.2, 0.8, True, True, True, 0.05),  # demo: sits under the captions
    (41.2, 45.7, 1.0, True, True, True, 0.06),
    (45.7, 49.7, 0.9, False, False, True, 0.04),  # every interval: dark, stripped back
    (49.7, 56.0, 1.0, True, True, True, 0.06),
]
for s0, s1, drums, claps, hats_on, bass_on, pad_g in SECTIONS:
    b = G0 + np.ceil((s0 - G0) / BEAT - 1e-6) * BEAT
    while b < s1 - 1e-6:
        n = int(round((b - G0) / BEAT))
        if drums:
            put(kick(0.9 * drums), b)
            if claps and n % 2 == 1:
                put(clap(), b)
        if hats_on:
            put(hat(), b + BEAT / 2)
        if bass_on:
            root = chord_at(b)[0]
            put(bass(root, BEAT / 2 - 0.02), b)
            put(bass(root * (2 if n % 2 else 1), BEAT / 2 - 0.02), b + BEAT / 2)
        b += BEAT
    bar = G0 + np.floor((s0 - G0) / 2) * 2
    while bar < s1 - 1e-6:
        a, z = max(bar, s0), min(bar + 2, s1)
        put(pad(chord_at(bar + 0.01)[1], z - a + 0.3, g=pad_g), a)
        bar += 2

for k, f in enumerate((659.25, 783.99, 880.0, 1046.5, 1318.5)):  # pipeline counter 01→05
    put(pluck(f), G0 + 0.3 + 1.3 * k)
for at in (13.4, 41.2, 49.7):  # scene changes
    put(impact(0.7), at)
    put(crash(0.3), at)
put(impact(0.5), 15.0)
put(impact(0.5), 45.7)

# ---- end card 56–60: final hit, held chord, fade ----
put(impact(1.0), 56.0)
put(crash(0.35), 56.0)
put(pad(CHORDS[0][1], 4.0, g=0.08), 56.0)
put(bass(55.0, 3.0, 0.25), 56.0)

# ---- master: gentle saturation, normalise, fades ----
out = np.tanh(mix * 1.1)
out /= np.max(np.abs(out)) / 0.89
fade_in, fade_out = int(0.03 * SR), int(0.6 * SR)
out[:fade_in] *= np.linspace(0, 1, fade_in)
out[-fade_out:] *= np.linspace(1, 0, fade_out)
pcm = (out * 32767).astype("<i2")
with wave.open(sys.argv[1], "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(pcm.tobytes())
print(sys.argv[1], f"{DUR:.1f}s", f"peak {np.max(np.abs(out)):.2f}")
