"""Background music that Nasko composes himself, so nobody can claim a video because of its music."""
from __future__ import annotations

import numpy as np

RATE = 44_100
MOODS = {       # beats a minute, chords (notes over the root), root note, drums, sound
    "chill": (84, [(0, 3, 7, 10), (-4, 0, 3, 7), (-9, -5, -2, 2), (-2, 2, 5, 9)], 57, "soft", "keys"),
    "upbeat": (118, [(0, 4, 7), (7, 11, 14), (9, 12, 16), (5, 9, 12)], 60, "four", "pluck"),
    "epic": (92, [(0, 3, 7), (-4, 0, 3), (3, 7, 10), (-2, 2, 5)], 50, "big", "strings"),
    "calm": (70, [(0, 4, 7, 11), (5, 9, 12, 16), (-3, 0, 4, 7), (7, 11, 14)], 55, "none", "pad"),
    "gaming": (140, [(0, 3, 7), (0, 3, 7), (-4, 0, 3), (-2, 2, 5)], 52, "trap", "saw"),
    "happy": (108, [(0, 4, 7), (5, 9, 12), (0, 4, 7), (7, 11, 14)], 62, "four", "keys"),
    "mystery": (76, [(0, 3, 7), (1, 5, 8), (0, 3, 7), (-1, 3, 6)], 49, "soft", "strings"),
}


def _hz(note: float) -> float:
    return 440 * 2 ** ((note - 69) / 12)


def _env(n: int, attack: float, release: float) -> np.ndarray:
    e = np.ones(n, np.float32)
    a, r = min(n, max(1, int(attack * RATE))), min(n, max(1, int(release * RATE)))
    e[:a] = np.linspace(0, 1, a)
    e[-r:] *= np.linspace(1, 0, r) ** 1.5
    return e


def _tone(kind: str, note: float, secs: float) -> np.ndarray:
    n, f = int(secs * RATE), _hz(note)
    t = np.arange(n, dtype=np.float32) / RATE
    if kind == "keys":
        s = sum(np.sin(2 * np.pi * f * k * t) * a * np.exp(-t * (1.6 + k)) for k, a in ((1, 1), (2, .45), (3, .16), (5, .05)))
        return (s * _env(n, .006, .12)).astype(np.float32)
    if kind == "pluck":
        s = sum(np.sin(2 * np.pi * f * k * t) * (.8 ** k) * np.exp(-t * (3.5 + 1.7 * k)) for k in range(1, 7))
        return (s * _env(n, .003, .05)).astype(np.float32)
    if kind == "saw":
        s = sum(np.sin(2 * np.pi * f * d * k * t) / k * np.exp(-t * k * .5) for k in range(1, 8) for d in (.996, 1.004)) * .5
        return (s * _env(n, .01, .1)).astype(np.float32)
    slow = kind == "strings"
    s = sum(np.sin(2 * np.pi * f * d * k * t + k) / k ** (1.5 if slow else 2.2) for k in range(1, 6 if slow else 4) for d in (.997, 1, 1.0035)) / 2.4
    return (s * _env(n, .35 if slow else .6, .5)).astype(np.float32)


def _drum(kind: str, rng) -> np.ndarray:
    if kind == "kick":
        t = np.arange(int(.32 * RATE)) / RATE
        return (np.sin(2 * np.pi * (46 * t + 34 * (1 - np.exp(-t * 32)) / 8)) * np.exp(-t * 11)).astype(np.float32)
    n = int({"hat": .05, "snare": .2, "clap": .16, "boom": 1.1}[kind] * RATE)
    t, noise = np.arange(n) / RATE, rng.standard_normal(n)
    if kind == "hat":
        return (np.diff(noise, prepend=0) * np.exp(-t * 95) * .3).astype(np.float32)
    if kind == "boom":
        return (np.sin(2 * np.pi * 41 * t) * np.exp(-t * 3.2) + np.convolve(noise, np.ones(60) / 60, "same") * np.exp(-t * 7) * .8).astype(np.float32)
    return (np.diff(noise, prepend=0) * np.exp(-t * 24) * .4 + np.sin(2 * np.pi * 185 * t) * np.exp(-t * 28) * (.5 if kind == "snare" else 0)).astype(np.float32)


def bpm(mood: str) -> int:
    return MOODS.get(mood, MOODS["chill"])[0]


def compose(mood: str, seconds: float, seed: int = 1) -> np.ndarray:
    """int16 stereo, exactly this long, with a soft start and end. The same seed gives the same piece."""
    tempo, chords, root, drums, sound = MOODS.get(mood, MOODS["chill"])
    rng = np.random.default_rng(seed)
    beat = 60 / tempo
    total = int(seconds * RATE)
    left, right = np.zeros(total + RATE * 4, np.float32), np.zeros(total + RATE * 4, np.float32)

    def put(s: np.ndarray, at: float, gain: float, pan: float = 0.0) -> None:
        i = int(at * RATE)
        if i < total:
            j = min(len(left), i + len(s))
            left[i:j] += s[:j - i] * gain * (1 - max(0, pan))
            right[i:j] += s[:j - i] * gain * (1 + min(0, pan))

    kit = {k: _drum(k, rng) for k in ("kick", "hat", "snare", "clap", "boom")}
    bars = int(seconds / (beat * 4)) + 2
    root += int(rng.integers(-2, 3))
    scale = sorted({c % 12 for ch in chords for c in ch})
    riff = [int(rng.integers(0, len(scale))) for _ in range(8)]
    rhythm = [i for i in range(8) if rng.random() < (.62 if sound in ("pluck", "saw", "keys") else .3)] or [0, 3, 6]
    cache: dict = {}

    def tone(kind: str, note: float, secs: float) -> np.ndarray:
        key = (kind, note, round(secs, 3))
        if key not in cache:
            cache[key] = _tone(kind, note, secs)
        return cache[key]

    for b in range(bars):
        t0, ch = b * beat * 4, chords[b % len(chords)]
        full = b >= 2 and (b % 16) not in (14, 15)              # starts small, breathes now and then
        for k, c in enumerate(ch):
            put(tone("pad" if sound in ("pluck", "saw") else sound, root + c, beat * 4.1), t0, .10 if sound == "keys" else .075, (-1) ** k * .35)
        for x in ((0, 2.5) if drums != "none" else (0,)):
            put(tone("keys", root + ch[0] - 24 if root + ch[0] - 24 > 26 else root + ch[0] - 12, beat * 1.6), t0 + x * beat, .3)
        if b >= 1:
            for i in rhythm:
                note = root + 12 + scale[riff[(i + (b % 2) * 3) % 8]]
                put(tone("pluck" if sound in ("pluck", "saw") else "keys", note, beat * .9), t0 + i * beat / 2 + float(rng.normal(0, .004)), .085, .4 if i % 2 else -.4)
        if drums in ("four", "soft") and full:
            for q in range(4):
                if drums == "four" or q in (0, 2):
                    put(kit["kick"], t0 + q * beat, .5 if drums == "four" else .34)
                if q % 2:
                    put(kit["clap" if drums == "four" else "snare"], t0 + q * beat, .22 if drums == "four" else .12, .1)
                put(kit["hat"], t0 + (q + .5) * beat, .28, -.3)
        elif drums == "trap" and full:
            for q in (0, 1.5, 2.75):
                put(kit["kick"], t0 + q * beat, .55)
            put(kit["snare"], t0 + 2 * beat, .3)
            for q in range(16):
                put(kit["hat"], t0 + q * beat / 4, .2 if q % 2 == 0 else .11, .3)
        elif drums == "big" and b >= 1:
            put(kit["boom"], t0, .5)
            if full:
                put(kit["boom"], t0 + 2.5 * beat, .3)
                put(kit["snare"], t0 + 3.5 * beat, .14)
    out = np.stack([left[:total], right[:total]], axis=1)
    delay = int(beat * .75 * RATE)
    if total > delay * 3:
        out[delay:] += out[:-delay, ::-1] * .2                  # a little room
    out = np.tanh(out / max(1e-6, float(np.percentile(np.abs(out), 99.6))) * .8)
    a, r = min(total, int(.4 * RATE)), min(total, int(1.8 * RATE))
    out[:a] *= np.linspace(0, 1, a)[:, None]
    out[total - r:] *= np.linspace(1, 0, r)[:, None]
    return (out * 30_000).astype("<i2")


def beats(data: np.ndarray, rate: int) -> list[float]:
    """Times of the strong beats in any piece of music (mono or stereo samples)."""
    mono = data.astype(np.float32).mean(axis=1) if data.ndim > 1 else data.astype(np.float32)
    step = rate // 100
    n = len(mono) // step
    if n < 300:
        return []
    e = np.log1p(np.sqrt(np.mean(mono[:n * step].reshape(n, step) ** 2, axis=1)))
    rise = np.maximum(0, np.diff(e, prepend=e[0]))
    rise -= np.convolve(rise, np.ones(40) / 40, "same")
    rise = np.maximum(0, rise)
    lags = range(33, 91)                                        # 66 to 180 beats a minute
    best = max(lags, key=lambda g: float(np.dot(rise[g:], rise[:-g])) * (1 - abs(g - 52) / 160))
    phase = max(range(best), key=lambda p: float(rise[p::best].sum()))
    out, at = [], phase
    while at < n:
        a = max(0, at - 5)
        at = a + int(rise[a:at + 6].argmax()) if rise[a:at + 6].max() > 0 else at
        out.append(at / 100)
        at += best
    return out
