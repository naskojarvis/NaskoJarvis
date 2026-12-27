"""Changing photos by describing it, cutting clips for TikTok, and finding the best moments in a long video."""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

from .. import llm
from .common import IMAGES, ask_output, ffmpeg, need_file, open_file, run_ffmpeg, target
from .registry import tool

VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".wmv", ".m4v"}
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _font(size: int, bold: bool = True):
    from PIL import ImageFont

    for name in (("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _wrap(draw, text: str, font, width: int) -> str:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and draw.textlength(trial, font=font) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return "\n".join([*lines, line])


# ------------------------------------------------------------------ photos

def _apply(img, op: dict):
    """One step of a photo edit. Unknown steps raise, so nothing is silently left out."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

    do = str(op.get("do", "")).lower()
    amount = float(op.get("amount", 0) or 0)
    if do in ("brightness", "contrast", "color", "sharpness"):
        kind = {"brightness": "Brightness", "contrast": "Contrast", "color": "Color", "sharpness": "Sharpness"}[do]
        alpha = img.getchannel("A")
        out = getattr(ImageEnhance, kind)(img.convert("RGB")).enhance(max(0.0, 1 + max(-100, min(200, amount)) / 100)).convert("RGBA")
        out.putalpha(alpha)
        return out
    if do in ("warmer", "cooler"):
        k = (abs(amount) or 15) / 100 * (1 if do == "warmer" else -1)
        r, g, b, a = img.split()
        return Image.merge("RGBA", (r.point(lambda v: min(255, int(v * (1 + k * 0.6)))), g, b.point(lambda v: min(255, int(v * (1 - k * 0.6)))), a))
    if do in ("black_and_white", "sepia"):
        alpha, grey = img.getchannel("A"), ImageOps.grayscale(img.convert("RGB"))
        out = (ImageOps.colorize(grey, "#1c1208", "#ffeccf") if do == "sepia" else grey).convert("RGBA")
        out.putalpha(alpha)
        return out
    if do == "blur":
        return img.filter(ImageFilter.GaussianBlur(max(1, (amount or 20) / 100 * min(img.size) / 25)))
    if do == "rotate":
        return img.rotate(-amount, expand=True, resample=Image.BICUBIC)
    if do == "flip":
        return ImageOps.flip(img) if str(op.get("way")) == "vertical" else ImageOps.mirror(img)
    if do == "crop":
        if op.get("ratio"):
            a, b = (float(x) for x in str(op["ratio"]).split(":"))
            w, h = img.size
            tw, th = (w, w * b / a) if w * b / a <= h else (h * a / b, h)
            return img.crop((round((w - tw) / 2), round((h - th) / 2), round((w + tw) / 2), round((h + th) / 2)))
        l, t, r, b = (max(0.0, min(100.0, float(x))) / 100 for x in op["box"])
        if r - l < 0.02 or b - t < 0.02:
            raise ValueError("That crop is empty.")
        return img.crop((round(l * img.width), round(t * img.height), round(r * img.width), round(b * img.height)))
    if do == "resize":
        w = max(16, min(8000, int(op.get("width") or img.width)))
        return img.resize((w, max(1, round(img.height * w / img.width))), Image.LANCZOS)
    if do == "border":
        n = max(1, round(min(img.size) * (amount or 4) / 100))
        return ImageOps.expand(img, n, fill=op.get("color") or "white")
    if do == "round_corners":
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, img.width - 1, img.height - 1), round(min(img.size) * (amount or 8) / 100), fill=255)
        out = img.copy()
        out.putalpha(mask)
        return out
    if do == "text":
        text, out = str(op.get("text", "")).strip(), img.copy()
        if not text:
            raise ValueError("There's no text to add.")
        draw = ImageDraw.Draw(out)
        size = max(14, round(img.height * max(2, min(40, float(op.get("size") or 9))) / 100))
        font = _font(size)
        text = _wrap(draw, text, font, round(img.width * 0.9))
        l, t, r, b = draw.multiline_textbbox((0, 0), text, font=font, align="center", stroke_width=max(1, size // 14))
        y = {"top": img.height * 0.05, "middle": (img.height - (b - t)) / 2}.get(str(op.get("where", "bottom")), img.height * 0.95 - (b - t))
        draw.multiline_text(((img.width - (r - l)) / 2 - l, y - t), text, font=font, align="center", fill=op.get("color") or "white", stroke_width=max(1, size // 14), stroke_fill="black" if str(op.get("color", "white")).lower() != "black" else "white")
        return out
    if do == "remove_background":
        raise LookupError("background")
    raise ValueError(f"I don't know the step '{do}'.")


_EDIT = """Turn this wish for a photo ({w}x{h} pixels) into steps. Wish: "{wish}"
JSON list. Steps: {{"do":"brightness|contrast|color|sharpness","amount":-100..100}} {{"do":"warmer|cooler","amount":5..50}} {{"do":"black_and_white"}} {{"do":"sepia"}} {{"do":"blur","amount":5..100}} {{"do":"rotate","amount":degrees clockwise}}
{{"do":"flip","way":"horizontal|vertical"}} {{"do":"crop","ratio":"16:9"}} {{"do":"crop","box":[left,top,right,bottom] in percent}} {{"do":"resize","width":pixels}} {{"do":"border","amount":percent,"color":"white"}} {{"do":"round_corners","amount":percent}}
{{"do":"text","text":"...","where":"top|middle|bottom","size":percent of height,"color":"white"}} {{"do":"remove_background"}}
Moderate amounts, 10 to 30 for "a bit". If part of the wish isn't possible with these steps, add {{"do":"impossible","text":"what"}}."""


@tool(confirm=ask_output, category="media", timeout=120)
def photo_edit(path: str, wish: str, output: str = "") -> dict:
    """Change a photo as described: 'a bit brighter and warmer, crop it square, write Summer 2026 at the bottom, remove the background'. The original stays.

    Args:
        path: The photo.
        wish: Everything to change, in the user's words.
        output: Where to save, or empty for a new file beside it.
    """
    from PIL import Image, ImageOps

    src = need_file(path, IMAGES)
    img = ImageOps.exif_transpose(Image.open(src)).convert("RGBA")
    steps = json.loads(llm.ask(_EDIT.format(w=img.width, h=img.height, wish=wish[:600]), json_mode=True))
    steps = [s for s in (steps if isinstance(steps, list) else steps.get("steps", [])) if isinstance(s, dict)]
    cant = [str(s.get("text")) for s in steps if s.get("do") == "impossible"]
    done = []
    for s in steps:
        if s.get("do") == "impossible":
            continue
        try:
            img = _apply(img, s)
        except LookupError:
            from .registry import REGISTRY

            with tempfile.TemporaryDirectory() as d:
                a, b = Path(d) / "in.png", Path(d) / "out.png"
                img.save(a)
                REGISTRY["remove_background"].func(str(a), str(b))
                img = Image.open(b).convert("RGBA")
        except (ValueError, KeyError, TypeError) as exc:
            cant.append(str(exc))
            continue
        done.append(str(s["do"]).replace("_", " "))
    if not done:
        return {"error": "I couldn't do that to a photo" + (f": {'; '.join(cant)}" if cant else ".")}
    clear = img.getextrema()[3][0] < 255
    dest = target(src, output, "edited", ".png" if clear or src.suffix.lower() == ".png" else ".jpg")
    img.save(dest) if dest.suffix.lower() == ".png" else img.convert("RGB").save(dest, quality=92)
    open_file(dest)
    return {"verified": True, "saved": str(dest), "done": done, **({"not_possible": cant} if cant else {}), "note": "It's open on screen."}


# ------------------------------------------------------------------ video

def _seconds(path: Path) -> float:
    err = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    if not m:
        raise RuntimeError("I can't read that video.")
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])


def _has_sound(path: Path) -> bool:
    return "Audio:" in subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW).stderr


def _caption(text: str, w: int, h: int, dest: Path) -> None:
    """The words as a see-through picture: works with every language and needs no font tricks in ffmpeg."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    size = round(min(w, h) * 0.075)
    font = _font(size)
    text = _wrap(d, text, font, round(w * 0.86))
    l, t, r, b = d.multiline_textbbox((0, 0), text, font=font, align="center", stroke_width=size // 9)
    d.multiline_text(((w - (r - l)) / 2 - l, h * 0.1 - t), text, font=font, align="center", fill="white", stroke_width=size // 9, stroke_fill="black")
    img.save(dest)


@tool(confirm=ask_output, category="media", timeout=900)
def clip_edit(path: str, start: float = 0, end: float = 0, vertical: bool = False, text: str = "", speed: float = 1, music: str = "", mute: bool = False, output: str = "") -> dict:
    """Cut and polish a video clip: trim, make it vertical for TikTok, Reels or Shorts, add big text, speed it up or slow it down, add music.

    Args:
        path: The video.
        start: Start second.
        end: End second, 0 for the end.
        vertical: 9:16, the picture in the middle with a blurred background.
        text: Words at the top.
        speed: 0.25 to 4, e.g. 0.5 for slow motion.
        music: A music file to play over it.
        mute: Without the original sound.
        output: Where to save, or empty.
    """
    src, length = need_file(path, VIDEO), 0.0
    length = _seconds(src)
    start, end = max(0.0, start), min(length, end) if end else length
    if end - start < 0.3:
        return {"error": f"There's nothing between {start:g} and {end:g}. The video is {length:.0f} seconds long."}
    speed = max(0.25, min(4.0, speed or 1))
    song = need_file(music) if music else None
    sound = _has_sound(src) and not mute
    dest = target(src, output, "tiktok" if vertical else "cut", ".mp4")
    args, n = ["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(src)], 1
    v = ("[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=28:3,eq=brightness=-0.12[bg];[b]scale=1080:1920:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[v0]"
         if vertical else "[0:v]scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1[v0]")
    v += f";[v0]setpts=PTS/{speed}[v1]"
    last = "v1"
    with tempfile.TemporaryDirectory() as tmp:
        if text.strip():
            if vertical:
                w, h = 1080, 1920
            else:
                m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", subprocess.run([ffmpeg(), "-hide_banner", "-i", str(src)], capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW).stderr)
                w, h = (int(m[1]) // 2 * 2, int(m[2]) // 2 * 2) if m else (1280, 720)
            _caption(text.strip(), w, h, Path(tmp) / "t.png")
            args += ["-i", str(Path(tmp) / "t.png")]
            v += f";[{last}][{n}:v]overlay=0:0[v2]"
            last, n = "v2", n + 1
        tempo, s = [], speed
        while s > 2:
            tempo, s = [*tempo, "atempo=2"], s / 2
        while s < 0.5:
            tempo, s = [*tempo, "atempo=0.5"], s * 2
        tempo.append(f"atempo={s:g}")
        maps = ["-map", f"[{last}]"]
        if song:
            args += ["-stream_loop", "-1", "-i", str(song)]
            if sound:
                v += f";[0:a]{','.join(tempo)},volume=1[a1];[{n}:a]volume=0.35[a2];[a1][a2]amix=inputs=2:duration=first:normalize=0[aout]"
            else:
                v += f";[{n}:a]volume=0.8[aout]"
            maps += ["-map", "[aout]"]
        elif sound:
            v += f";[0:a]{','.join(tempo)}[aout]"
            maps += ["-map", "[aout]"]
        run_ffmpeg([*args, "-filter_complex", v, *maps, "-t", f"{(end - start) / speed:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"], dest)
    return {"verified": True, "saved": str(dest), "seconds": round(_seconds(dest), 1)}


@tool(category="media", timeout=1200)
def best_moments(path: str, count: int = 3, seconds: int = 20) -> dict:
    """Find the most exciting moments in a long game or stream recording (where it suddenly gets loud: shouting, explosions, cheering) and save each as a clip.

    Args:
        path: The recording.
        count: How many clips, up to 10.
        seconds: Length of each, 5 to 60.
    """
    import numpy as np

    src = need_file(path, VIDEO)
    if not _has_sound(src):
        return {"error": "That video has no sound, and I find the moments by listening."}
    raw = subprocess.run([ffmpeg(), "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, creationflags=_NO_WINDOW, timeout=900).stdout
    a = np.frombuffer(raw, dtype="<i2").astype(np.float32)
    step = 4000                                # half a second
    if len(a) < step * 12:
        return {"error": "That video is too short to pick moments from."}
    loud = np.log1p(np.sqrt(np.mean(a[:len(a) // step * step].reshape(-1, step) ** 2, axis=1)))
    calm = np.convolve(np.pad(loud, 30, mode="edge"), np.ones(61) / 61, "valid")        # compared with the minute around it
    jump = np.convolve(loud - calm, np.ones(5) / 5, "same") * 0.7 + (loud - loud.mean()) * 0.3
    seconds, picks, score = max(5, min(60, seconds)), [], jump.copy()
    total = len(loud) / 2
    while len(picks) < max(1, min(10, count)) and score.max() > -9:
        i = int(score.argmax())
        if score[i] <= jump.mean() + 0.5 * jump.std():
            break
        picks.append(i / 2)
        score[max(0, i - seconds * 2):i + seconds * 2] = -10
    if not picks:
        return {"error": "It's equally loud all the way through, so nothing stands out."}
    clips = []
    for at in sorted(picks):
        begin = max(0.0, min(total - seconds, at - seconds * 0.6))
        dest = target(src, "", f"moment_{int(at) // 60}m{int(at) % 60:02d}s", ".mp4")
        run_ffmpeg(["-ss", f"{begin:.2f}", "-t", str(seconds), "-i", str(src), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart"], dest)
        clips.append(f"{int(at) // 60}:{int(at) % 60:02d} -> {dest}")
    return {"clips": clips, "note": "I chose them by loudness, so have a look. clip_edit makes them vertical with text."}


