"""Draws the video, frame by frame: moving photos, clips, titles, captions and transitions. The preview uses the same code, so it looks the same."""
from __future__ import annotations

import logging
import math
import re
import subprocess
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterator

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from ..tools.common import ffmpeg, quiet
from . import music, voice

log = logging.getLogger("nasko.video")
SIZES = {"vertical": (1080, 1920), "wide": (1920, 1080), "square": (1080, 1080)}
FADE = 0.4                      # how long two scenes overlap
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STYLES = ("bold", "boxed", "clean", "none")
LOOKS = ("none", "cinema", "warm", "cold", "bw", "vivid")
MOVES = ("zoom_in", "zoom_out", "left", "right", "up", "down", "still")
CUTS = ("fade", "cut", "slide", "zoom")


# ------------------------------------------------------------------ letters

@lru_cache(maxsize=64)
def font(size: int, heavy: bool = True) -> ImageFont.FreeTypeFont:
    names = ("seguibl.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf") if heavy else ("segoeuib.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def wrap(text: str, f, width: int) -> list[str]:
    lines, line = [], ""
    for w in text.split():
        trial = f"{line} {w}".strip()
        if line and f.getlength(trial) > width:
            lines.append(line)
            line = w
        else:
            line = trial
    return [*lines, line] if line else lines


def _fit(text: str, size: int, width: int, height: int, heavy: bool = True) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """The biggest letters that still fit."""
    while size > 14:
        f = font(size, heavy)
        lines = wrap(text, f, width)
        if len(lines) * size * 1.14 <= height and all(f.getlength(x) <= width for x in lines):
            return f, lines
        size = int(size * .92)
    f = font(14, heavy)
    return f, wrap(text, f, width)


def hexrgb(c: str, default: tuple[int, int, int] = (255, 214, 64)) -> tuple[int, int, int]:
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) if re.fullmatch(r"#[0-9a-fA-F]{6}", c or "") else default     # type: ignore[return-value]


def smooth(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


# ------------------------------------------------------------------ looks

def _look(img: Image.Image, look: str) -> Image.Image:
    if look == "bw":
        return ImageEnhance.Contrast(ImageOps.grayscale(img).convert("RGB")).enhance(1.12)
    if look == "vivid":
        return ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(1.35)).enhance(1.06)
    if look in ("warm", "cold", "cinema"):
        k = {"warm": (1.07, 1.0, .88), "cold": (.9, 1.0, 1.1), "cinema": (1.05, .99, .93)}[look]
        img = Image.merge("RGB", [ch.point([min(255, int(v * m + (6 * (1 - v / 255) if look == "cinema" and i == 2 else 0))) for v in range(256)]) for i, (ch, m) in enumerate(zip(img.split(), k))])
        return ImageEnhance.Contrast(img).enhance(1.1) if look == "cinema" else img
    return img


# ------------------------------------------------------------------ the pictures of a scene

class Photo:
    """A photo that slowly moves. fit='whole' shows all of it over a blurred copy, 'fill' fills the frame."""

    def __init__(self, path: Path, size: tuple[int, int], move: str, fit: str, look: str) -> None:
        w, h = size
        img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        img = _look(img, look)
        self.size, self.move = size, move if move in MOVES else "zoom_in"
        if fit == "whole":
            back = ImageOps.fit(img, (w // 8, h // 8)).filter(ImageFilter.GaussianBlur(max(2, w // 130)))
            back = ImageEnhance.Brightness(back.resize((w, h), Image.BICUBIC)).enhance(.55)
            front = img.copy()
            k = min(w / img.width, h / img.height)
            front = front.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.LANCZOS)
            back.paste(front, ((w - front.width) // 2, (h - front.height) // 2))
            img, self.room = back, 1.1
        else:
            self.room = 1.16
        k = max(w * self.room / img.width, h * self.room / img.height)
        self.img = img.resize((math.ceil(img.width * k), math.ceil(img.height * k)), Image.LANCZOS if k < 1 else Image.BICUBIC)

    def frame(self, p: float, seconds: float = 0) -> Image.Image:
        (w, h), W, H = self.size, self.img.width, self.img.height
        e = p * .85 + smooth(p) * .15
        zoom = {"zoom_in": 1 / self.room + (1 - 1 / self.room) * (1 - e), "zoom_out": 1 / self.room + (1 - 1 / self.room) * e}.get(self.move, .97)
        vw, vh = w * self.room * zoom, h * self.room * zoom
        x, y = (W - vw) / 2, (H - vh) / 2
        reach = min(W - vw, w * .34)
        if self.move in ("left", "right"):
            x = (W - reach) / 2 - vw / 2 + reach * (e if self.move == "right" else 1 - e)
        elif self.move in ("up", "down"):
            reach = min(H - vh, h * .3)
            y = (H - reach) / 2 - vh / 2 + reach * (e if self.move == "down" else 1 - e)
        elif H > vh * 1.25:                     # tall photos: heads are usually above the middle
            y = (H - vh) * .36
        return self.img.transform((w, h), Image.AFFINE, (vw / w, 0, x, 0, vh / h, y), Image.BILINEAR)


class Clip:
    """A piece of a video. Frames are read one after the other; asking for an earlier one starts again."""

    def __init__(self, path: Path, size: tuple[int, int], start: float, fit: str, look: str, fps: int, speed: float = 1) -> None:
        self.path, self.size, self.start, self.fit, self.look, self.fps, self.speed = path, size, start, fit, look, fps, max(.25, min(4, speed or 1))
        self.proc, self.at, self.last = None, -1, Image.new("RGB", size)

    def _open(self, n: int) -> None:
        self.close()
        w, h = self.size
        v = (f"split[a][b];[a]scale={w // 8}:{h // 8}:force_original_aspect_ratio=increase,crop={w // 8}:{h // 8},boxblur=6:2,scale={w}:{h},eq=brightness=-0.15[bg];[b]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2"
             if self.fit == "whole" else f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}")
        self.proc = subprocess.Popen([ffmpeg(), "-loglevel", "error", "-ss", f"{self.start + n / self.fps * self.speed:.3f}", "-i", str(self.path), "-an", "-vf", f"setpts=PTS/{self.speed},fps={self.fps},{v}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW)
        self.at = n - 1

    def frame(self, p: float, seconds: float = 0) -> Image.Image:
        n, (w, h) = int(round(seconds * self.fps)), self.size
        if self.proc is None or n < self.at or n > self.at + self.fps * 3:
            self._open(n)
        while self.at < n:
            raw = self.proc.stdout.read(w * h * 3) if self.proc and self.proc.stdout else b""
            self.at += 1
            if len(raw) < w * h * 3:            # the clip is over: its last picture stays
                break
            self.last = Image.frombytes("RGB", (w, h), raw)
        return _look(self.last, self.look)

    def close(self) -> None:
        if self.proc:
            self.proc.kill()
            if self.proc.stdout:
                self.proc.stdout.close()
            self.proc.wait(5)
            self.proc = None


class Card:
    """A coloured background for titles."""

    def __init__(self, size: tuple[int, int], accent: tuple[int, int, int]) -> None:
        w, h = size
        y, x = np.mgrid[0:h // 4, 0:w // 4].astype(np.float32)
        a = np.clip(1.15 - np.hypot((x / (w / 4) - .25) * 1.1, (y / (h / 4) - .2)) * 1.05, 0, 1)[..., None]
        base = np.array([13, 14, 19], np.float32)
        arr = base + (np.array(accent, np.float32) * .42) * a ** 1.8
        self.img = Image.fromarray(arr.clip(0, 255).astype(np.uint8)).resize((round(w * 1.1), round(h * 1.1)), Image.BICUBIC)
        self.size = size

    def frame(self, p: float, seconds: float = 0) -> Image.Image:
        w, h = self.size
        return self.img.crop((round(w * .1 * p), round(h * .05), round(w * .1 * p) + w, round(h * .05) + h))


# ------------------------------------------------------------------ words on top

class Text:
    """Captions and big titles as see-through layers. They are kept, because neighbouring frames share them."""

    def __init__(self, size: tuple[int, int], style: str, accent: tuple[int, int, int], where: str) -> None:
        self.size, self.style, self.accent, self.where = size, style if style in STYLES else "bold", accent, where
        self.keep: OrderedDict = OrderedDict()

    def _cached(self, key, make: Callable[[], tuple]) -> tuple:
        got = self.keep.get(key)
        if got is None:
            got = self.keep[key] = make()
            while len(self.keep) > 40:
                self.keep.popitem(last=False)
        return got

    def caption(self, group: tuple[str, ...], active: int) -> tuple[Image.Image, tuple[int, int]]:
        return self._cached(("c", group, active if self.style in ("bold", "boxed") else -1), lambda: self._caption(group, active))

    def _caption(self, group: tuple[str, ...], active: int) -> tuple[Image.Image, tuple[int, int]]:
        w, h = self.size
        base = round(min(w, h) * (.078 if self.style != "clean" else .05) * (1 if h >= w else .82))
        shown = [x.upper() for x in group] if self.style == "bold" else list(group)
        f, lines = _fit(" ".join(shown), base, round(w * .84), round(h * .2), self.style != "clean")
        size, pad = f.size, round(f.size * .42)
        lh = round(size * 1.18)
        img = Image.new("RGBA", (w, lh * len(lines) + pad * 2), (0, 0, 0, 0))
        d, i, space = ImageDraw.Draw(img), 0, f.getlength(" ")
        if self.style == "boxed":
            wide = max(f.getlength(x) for x in lines)
            d.rounded_rectangle(((w - wide) / 2 - pad, 0, (w + wide) / 2 + pad, img.height - 1), round(size * .35), fill=(12, 13, 17, 205))
        for n, line in enumerate(lines):
            x, y = (w - f.getlength(line)) / 2, pad + n * lh
            for word in line.split():
                on = i == active and self.style in ("bold", "boxed")
                fill = (*self.accent, 255) if on else (255, 255, 255, 255)
                d.text((x, y), word, font=f, fill=fill, stroke_width=0 if self.style == "boxed" else max(1, size // (9 if self.style == "bold" else 16)), stroke_fill=(8, 9, 12, 235))
                x += f.getlength(word) + space
                i += 1
        y = {"top": .13, "middle": .5, "bottom": .74 if h > w else .8}.get(self.where, .74)
        return img, (0, round(h * y - img.height / 2))

    def title(self, text: str, kind: str) -> tuple[Image.Image, tuple[int, int]]:
        return self._cached(("t", text, kind), lambda: self._title(text, kind))

    def _title(self, text: str, kind: str) -> tuple[Image.Image, tuple[int, int]]:
        w, h = self.size
        card = kind == "title"
        f, lines = _fit(text, round(min(w, h) * (.15 if card else .095)), round(w * .84), round(h * (.5 if card else .22)))
        lh, pad = round(f.size * 1.12), round(f.size * .3)
        img = Image.new("RGBA", (w, lh * len(lines) + pad * 2 + round(f.size * .5)), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        left = round(w * .08)
        for n, line in enumerate(lines):
            d.text((left if card else (w - f.getlength(line)) / 2, pad + n * lh), line, font=f, fill=(255, 255, 255, 255), stroke_width=0 if card else max(2, f.size // 12), stroke_fill=(8, 9, 12, 235))
        if card:
            y = pad + len(lines) * lh + round(f.size * .18)
            d.rounded_rectangle((left, y, left + round(w * .16), y + max(5, h // 200)), 4, fill=(*self.accent, 255))
        return img, (0, round(h * (.42 if card else .16) - img.height / 2) if h > w or card else round(h * .1))


def _fade(img: Image.Image, k: float) -> Image.Image:
    if k >= .995:
        return img
    out = img.copy()
    out.putalpha(img.getchannel("A").point([int(v * max(0, k)) for v in range(256)]))
    return out


def group_words(items: list[tuple[str, float, float]], most: int = 4, letters: int = 22) -> list[list[tuple[str, float, float]]]:
    """Two to four words at a time, never across the end of a sentence."""
    out: list[list] = []
    for w in items:
        g = out[-1] if out else None
        if not g or len(g) >= most or sum(len(x[0]) + 1 for x in g) + len(w[0]) > letters or g[-1][0][-1] in ".!?…" or w[1] - g[-1][2] > .7:
            out.append([w])
        else:
            g.append(w)
    return out


# ------------------------------------------------------------------ the whole film

class Film:
    """A project that is ready to be drawn. Give it a time, get a picture."""

    def __init__(self, plan: dict, folder: Path, size: tuple[int, int], fps: int) -> None:
        self.plan, self.size, self.fps, self.folder = plan, size, fps, folder
        self.accent = hexrgb(plan.get("accent", ""))
        self.scenes = plan["scenes"]
        self.starts = [s["at"] for s in self.scenes]
        self.total = self.scenes[-1]["at"] + self.scenes[-1]["length"] if self.scenes else 0
        self.text = Text(size, plan.get("captions", "bold"), self.accent, plan.get("caption_place", "bottom"))
        self.groups = [group_words([tuple(w) for w in s.get("words") or []], 4 if size[1] > size[0] else 7, 22 if size[1] > size[0] else 40) for s in self.scenes]
        self.made: dict[int, object] = {}

    def _picture(self, i: int):
        if i not in self.made:
            for old in [k for k in self.made if abs(k - i) > 1]:
                gone = self.made.pop(old)
                if isinstance(gone, Clip):
                    gone.close()
            s = self.scenes[i]
            f = self.folder / str(s.get("file") or "")
            look = s.get("look") or self.plan.get("look", "none")
            if s["kind"] == "clip" and f.is_file():
                self.made[i] = Clip(f, self.size, float(s.get("start") or 0), s.get("fit", "fill"), look, self.fps, float(s.get("speed") or 1))
            elif s["kind"] == "photo" and f.is_file():
                self.made[i] = Photo(f, self.size, s.get("move", "zoom_in"), s.get("fit", "fill"), look)
            else:
                self.made[i] = Card(self.size, self.accent)
        return self.made[i]

    def _scene(self, i: int, t: float) -> Image.Image:
        s = self.scenes[i]
        local = t - s["at"] + (FADE / 2 if i else 0)
        length = s["length"] + (FADE / 2 if i else 0) + FADE / 2
        return self._picture(i).frame(max(0.0, min(1.0, local / length)), local)

    def frame(self, t: float) -> Image.Image:
        n = len(self.scenes)
        i = max(0, sum(1 for a in self.starts if a <= t) - 1)
        s = self.scenes[i]
        img = self._scene(i, t).copy()
        # two scenes share the time around the cut
        j, k = -1, 0.0
        if i + 1 < n and t > self.starts[i + 1] - FADE / 2:
            j, k, how = i + 1, (t - (self.starts[i + 1] - FADE / 2)) / FADE, self.scenes[i + 1].get("cut") or self.plan.get("cut", "fade")
        elif i and t < self.starts[i] + FADE / 2:
            j, k, how = i - 1, (self.starts[i] + FADE / 2 - t) / FADE, s.get("cut") or self.plan.get("cut", "fade")
        if j >= 0 and how != "cut":
            other = self._scene(j, t)
            new, old, e = (other, img, smooth(k)) if j > i else (img, other, smooth(1 - k))
            w, h = self.size
            if how == "slide":
                x = round(w * (1 - e))
                mix = Image.new("RGB", self.size)
                mix.paste(old, (x - w, 0))
                mix.paste(new, (x, 0))
                img = mix
            elif how == "zoom":
                z = 1 + e * .35
                big = old.transform(self.size, Image.AFFINE, (1 / z, 0, w * (1 - 1 / z) / 2, 0, 1 / z, h * (1 - 1 / z) / 2), Image.BILINEAR)
                img = Image.blend(big, new, e)
            else:
                img = Image.blend(old, new, e)
        title = str(s.get("title") or "").strip()
        since, left = t - s["at"], s["at"] + s["length"] - t
        if title:
            stay = s["length"] if s["kind"] == "title" else min(s["length"], 3.2)
            k = min(smooth(since / .35), smooth((stay - since) / .3) if stay < s["length"] or i + 1 < n else 1)
            if k > 0:
                layer, (x, y) = self.text.title(title, s["kind"])
                layer = _fade(layer, k)
                img.paste(layer, (x, y + round((1 - smooth(since / .35)) * self.size[1] * .02)), layer)
        if self.plan.get("captions", "bold") != "none" and not (s["kind"] == "title" and title):
            for g in self.groups[i]:
                end = g[-1][2] + .12
                if g[0][1] - .04 <= t < end:
                    active = max(0, sum(1 for w in g if w[1] <= t + .03) - 1)
                    layer, (x, y) = self.text.caption(tuple(w[0] for w in g), active)
                    img.paste(layer, (x, y), layer)
                    break
        if t < .25:
            img = ImageEnhance.Brightness(img).enhance(max(.0, t / .25) if self.plan.get("fade_in") else 1)
        if left < .5 and i == n - 1:
            img = ImageEnhance.Brightness(img).enhance(max(0.0, left / .5))
        return img

    def close(self) -> None:
        for p in self.made.values():
            if isinstance(p, Clip):
                p.close()
        self.made.clear()


def _ordered(film: Film, count: int) -> Iterator[bytes]:
    """Frames in order. Photos are drawn on several cores; clips have to be read one after the other."""
    if any(s["kind"] == "clip" for s in film.scenes):
        for n in range(count):
            yield film.frame(n / film.fps).tobytes()
        return
    for i in range(len(film.scenes)):               # two neighbours are open at a time; prepare the first ones here
        if i < 2:
            film._picture(i)
    starts = [round((a - FADE) * film.fps) for a in film.starts]
    with ThreadPoolExecutor(4) as pool:
        waiting: deque = deque()
        for n in range(count):
            if n in starts and n:
                while waiting:                      # changing the open pictures is not for several threads at once
                    yield waiting.popleft().result()
                film._picture(starts.index(n))
            waiting.append(pool.submit(lambda t: film.frame(t).tobytes(), n / film.fps))
            if len(waiting) >= 12:
                yield waiting.popleft().result()
        while waiting:
            yield waiting.popleft().result()


def _encoder(preview: bool) -> list[str]:
    return ["-c:v", "libx264", "-preset", "ultrafast" if preview else "veryfast", "-crf", "27" if preview else "20"]


def soundtrack(plan: dict, folder: Path, seconds: float, dest: Path) -> bool:
    """Voice, music and the sound of the clips in one file. The music goes down while somebody talks. False = silent."""
    rate = music.RATE
    n = int(seconds * rate)
    mix, any_sound = np.zeros((n, 2), np.float32), False
    talk = np.zeros(n, np.float32)
    f = folder / "voice.wav"
    if plan.get("voice_on", True) and f.exists():
        data = voice._pcm(f.read_bytes())
        offset = float(plan.get("voice_at", 0))
        x = np.interp(np.arange(0, len(data), voice.RATE / rate), np.arange(len(data)), data).astype(np.float32) / 32768
        for s in plan["scenes"]:
            if s.get("said"):
                a, b = (int(v * rate) for v in s["said"])
                at = int((s["at"] + s.get("lead", 0) + offset) * rate)
                piece = x[a:b]
                piece = piece[:max(0, n - at)]
                mix[at:at + len(piece)] += piece[:, None] * 1.0
                talk[at:at + len(piece)] = np.maximum(talk[at:at + len(piece)], np.abs(piece))
                any_sound = True
    for s in plan["scenes"]:
        if s["kind"] == "clip" and s.get("sound", True) and s.get("volume", 1) > 0:
            raw = subprocess.run([ffmpeg(), "-loglevel", "error", "-ss", f"{float(s.get('start') or 0):.3f}", "-t", f"{s['length'] * float(s.get('speed') or 1):.3f}", "-i", str(folder / str(s["file"])), "-vn", *(["-af", f"atempo={max(.5, min(2, float(s['speed'])))}"] if s.get("speed") and s["speed"] != 1 else []),
                                  "-ac", "2", "-ar", str(rate), "-f", "s16le", "-"], capture_output=True, creationflags=_NO_WINDOW, timeout=300).stdout
            x = np.frombuffer(raw[:len(raw) // 4 * 4], dtype="<i2").reshape(-1, 2).astype(np.float32) / 32768
            at = int(s["at"] * rate)
            x = x[:min(int(s["length"] * rate), n - at)]
            if len(x):
                e = min(len(x) // 2, rate // 50)
                if e:
                    x[:e] *= np.linspace(0, 1, e)[:, None]
                    x[-e:] *= np.linspace(1, 0, e)[:, None]
                mix[at:at + len(x)] += x * float(s.get("volume", 1))
                any_sound = True
    m = None
    song = folder / str(plan.get("song") or "")
    if plan.get("song") and song.is_file():
        raw = subprocess.run([ffmpeg(), "-loglevel", "error", "-stream_loop", "-1", "-ss", f"{float(plan.get('song_start') or 0):.2f}", "-i", str(song), "-t", f"{seconds:.2f}", "-ac", "2", "-ar", str(rate), "-f", "s16le", "-"], capture_output=True, creationflags=_NO_WINDOW, timeout=300).stdout
        m = np.frombuffer(raw[:len(raw) // 4 * 4], dtype="<i2").reshape(-1, 2).astype(np.float32) / 32768
    elif plan.get("music", "none") in music.MOODS:
        m = music.compose(plan["music"], seconds, int(plan.get("music_seed") or 1)).astype(np.float32) / 32768
    if m is not None and len(m):
        any_sound = True
        m = m[:n]
        if talk.any():
            step = rate // 50
            blocks = np.array([talk[i:i + step].max() for i in range(0, n, step)], np.float32) > .02
            soft = np.convolve(np.pad(blocks.astype(np.float32), 12, mode="edge"), np.ones(25) / 25, "valid")
            duck = 1 - .68 * np.minimum(1, soft * 1.6)
            m = m * np.interp(np.arange(len(m)), np.arange(len(duck)) * step, duck)[:, None].astype(np.float32)
        r = min(len(m), int(1.5 * rate))
        m[-r:] *= np.linspace(1, 0, r)[:, None]
        mix[:len(m)] += m * float(plan.get("music_volume", .35)) * 1.1
    if not any_sound:
        return False
    peak = float(np.abs(mix).max())
    mix = mix / peak * .93 if peak > .93 else mix
    voice.save((mix * 32767).astype("<i2"), dest, rate, 2)
    return True


def make(plan: dict, folder: Path, dest: Path, preview: bool = False, progress: Callable[[float], None] | None = None, stop: Callable[[], bool] | None = None) -> dict:
    """Draw the whole video. preview: small and quick."""
    W, H = SIZES.get(plan.get("format", "vertical"), SIZES["vertical"])
    size, fps = ((W // 3 // 2 * 2, H // 3 // 2 * 2), 24) if preview else ((W, H), 30)
    film = Film(plan, folder, size, fps)
    count = max(1, round(film.total * fps))
    sound = dest.with_suffix(".mix.wav")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    has_sound = soundtrack(plan, folder, film.total, sound)
    cmd = [ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-", *(["-i", str(sound)] if has_sound else []),
           *_encoder(preview), "-pix_fmt", "yuv420p", *(["-c:a", "aac", "-b:a", "192k", "-shortest"] if has_sound else []), "-movflags", "+faststart", str(tmp)]
    errors = dest.with_suffix(".err.txt")
    with errors.open("wb") as err:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err, creationflags=_NO_WINDOW)
        try:
            for n, raw in enumerate(_ordered(film, count)):
                p.stdin.write(raw)              # type: ignore[union-attr]
                if n % fps == 0:
                    if progress:
                        progress(n / count)
                    if stop and stop():
                        raise InterruptedError("Stopped.")
            p.stdin.close()                     # type: ignore[union-attr]
            code = p.wait(180)
        except BaseException:
            p.kill()
            p.wait(5)
            raise
        finally:
            film.close()
    why = errors.read_text(encoding="utf-8", errors="replace").strip()
    for f in (errors, sound):
        f.unlink(missing_ok=True)
    if code or not tmp.exists():
        raise RuntimeError("The video couldn't be written: " + (why.splitlines() or ["unknown"])[-1][:200])
    tmp.replace(dest)
    return check(dest, film.total, has_sound)


def check(path: Path, seconds: float = 0, sound: bool = True) -> dict:
    """Is it really a playable video with a picture, the right length and sound?"""
    info = quiet([ffmpeg(), "-hide_banner", "-i", str(path)], 30).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
    length = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0
    size = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", info)
    problems = []
    if not size:
        problems.append("it has no picture")
    if seconds and abs(length - seconds) > 1.5:
        problems.append(f"it is {length:.0f} seconds long instead of {seconds:.0f}")
    if sound and "Audio:" not in info:
        problems.append("it has no sound")
    if size:
        raw = subprocess.run([ffmpeg(), "-loglevel", "error", "-ss", f"{length * .4:.2f}", "-i", str(path), "-frames:v", "1", "-vf", "scale=64:64", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, creationflags=_NO_WINDOW, timeout=60).stdout
        if len(raw) < 4096 or np.frombuffer(raw, np.uint8).std() < 2:
            problems.append("the picture is empty")
    return {"ok": not problems, "problems": problems, "seconds": round(length, 1), "size": f"{size[1]}x{size[2]}" if size else "", "sound": "Audio:" in info}
