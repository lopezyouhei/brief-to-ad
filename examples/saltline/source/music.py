"""Makes the demo's music bed, so the example has no licence attached to it.

uv run python examples/saltline/source/music.py examples/saltline/music.m4a
"""

import subprocess
import sys

import numpy as np

RATE = 48_000
BEAT = 60 / 104
CHORDS = [(57, 60, 64, 67), (53, 57, 60, 64), (48, 55, 60, 64), (55, 59, 62, 69)]
rng = np.random.default_rng(4)
track = np.zeros(int(RATE * BEAT * 32))


def tone(note: int, seconds: float, decay: float, harmonics: int) -> np.ndarray:
    t = np.arange(int(RATE * seconds)) / RATE
    pitch = 440 * 2 ** ((note - 69) / 12)
    wave = sum(np.sin(2 * np.pi * pitch * k * t) / k**2 for k in range(1, harmonics + 1))
    return wave * np.exp(-t * decay) * np.minimum(1, t * 200)


def add(sound: np.ndarray, beat: float, volume: float) -> None:
    # Wrap around the end so the loop has no seam.
    at = (int(beat * BEAT * RATE) + np.arange(len(sound))) % len(track)
    track[at] += sound * volume


t = np.arange(int(RATE * 0.3)) / RATE
kick = np.sin(2 * np.pi * (48 * t + 3 * (1 - np.exp(-t * 28)))) * np.exp(-t * 13)
noise = rng.standard_normal(int(RATE * 0.12))
fade = np.arange(len(noise)) / RATE
hat = np.diff(noise, prepend=0) * np.exp(-fade * 70)
clap = noise * np.exp(-fade * 32)

for bar in range(8):
    chord = CHORDS[bar % 4]
    add(tone(chord[0] - 12, BEAT * 3.5, 1.2, 4), bar * 4, 0.5)
    add(tone(chord[0] - 12, BEAT, 3, 4), bar * 4 + 2.5, 0.35)
    for note in chord:
        add(tone(note, BEAT * 4, 0.9, 3), bar * 4, 0.10)
    for eighth, step in enumerate((0, 2, 1, 3, 2, 1, 3, 2)):
        add(tone(chord[step] + 12, 0.6, 7, 5), bar * 4 + eighth / 2, 0.20)
        add(hat, bar * 4 + eighth / 2, 0.05 if eighth % 2 else 0.025)
    for beat in range(4):
        add(kick, bar * 4 + beat, 0.55)
    add(clap, bar * 4 + 1, 0.07)
    add(clap, bar * 4 + 3, 0.07)

pcm = (track / np.abs(track).max() * 0.8 * 32767).astype("<i2").tobytes()
command = f"ffmpeg -v error -y -f s16le -ar {RATE} -ac 1 -i - -c:a aac -b:a 128k".split()
subprocess.run([*command, sys.argv[1]], input=pcm, check=True)
